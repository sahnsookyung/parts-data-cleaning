import argparse
import csv
import hashlib
import json
import os
import sys
import mimetypes  # Required for manual upload
import requests  # Required for manual upload
import time
from dataclasses import dataclass
from typing import Optional, Dict, Any, List, Tuple, Union

import openpyxl


# New Custom Exception for Retry Logic
class LLMStreamError(Exception):
    """Custom exception for errors during LLM calls (submission/retrieval) that warrant a retry."""
    pass


# Retry Configuration
MAX_RETRIES = 3
RETRY_DELAY_SEC = 5
BATCH_POLL_DELAY_SEC = 30

# ANSI color codes for terminal output
GREEN = '\033[92m'
PURPLE = '\033[95m'
RED = '\033[91m'
BLUE = '\033[94m'
CYAN = '\033[96m'
RESET_COLOR = '\033[0m'

# --- Check for API Key ---
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    print(
        f"{RED}ERROR: GEMINI_API_KEY environment variable not set. This is required for manual file upload.{RESET_COLOR}")
    sys.exit(1)
# ------------------------------

# Conditional imports
try:
    from google import genai
    from google.genai import types
    from google.genai.errors import APIError as GenAI_APIError
except ImportError:
    genai = None
    types = None
    GenAI_APIError = Exception
    print(f"{RED}ERROR: 'google-genai' library not found. Please install it: pip install google-genai{RESET_COLOR}")
    sys.exit(1)


# ---------- Configuration ----------
@dataclass
class AppConfig:
    file_path: str
    sheet_name: str
    data_start_row: int = 2
    max_rows_for_testing: int = 0
    dry_run: bool = False


@dataclass
class BackendConfig:
    model: str
    gemini_ttl: str = "86400s"


# ---------- Prompt building ----------
class PromptBuilder:
    def __init__(self, base_policy: str, spec_text: str):
        self.system_instruction = (
            f"{base_policy}\n\n{spec_text} \n\nExpand the additional part number(s) according to the system specification.\n"
        )

    def user_prompt(self, m_value: str) -> str:
        return f'Additional part number(s): "{m_value}"\n'


# ---------- Backends (Only Gemini) ----------
class InferenceClient:
    """Abstract base class for inference."""

    def submit_batch(self, user_prompts: List[str], system_instruction: str) -> str:
        """Submits a list of prompts as a batch job and returns the job name."""
        raise NotImplementedError

    def get_results(self, job_name: str) -> List[Tuple[str, Optional[str]]]:
        """Polls the batch job and returns a list of (input_prompt, result_text) tuples."""
        raise NotImplementedError

    def stream(self, user_prompt: str) -> str:
        raise NotImplementedError("Synchronous streaming is disabled in batch mode.")


class GeminiCacheManager:
    def __init__(self, model: str, ttl: str):
        if genai is None or types is None:
            raise ImportError("The 'google-genai' library is required for GeminiClient.")
        self.genai = genai
        self.types = types
        self.client = genai.Client()
        self.model = model
        self.ttl = ttl

    def get_or_create_cache(self, system_instruction: str, display_name: str) -> Optional[str]:
        try:
            for item in self.client.caches.list(config={"page_size": 50}):
                if getattr(item, "display_name", None) == display_name:
                    print(f"{CYAN}Found existing cache: {item.name}{RESET_COLOR}")
                    return item.name
        except Exception as e:
            print(f"Warning: Failed to list Gemini caches (creating new cache): {e}")
            pass

        print(f"{CYAN}Creating new cache: {display_name}...{RESET_COLOR}")
        cfg = self.types.CreateCachedContentConfig(
            contents=[self.types.Content(
                role="user",
                parts=[self.types.Part(text="Initial content for system cache.")]
            )],
            system_instruction=system_instruction,
            display_name=display_name,
            ttl=self.ttl,
        )

        try:
            cache = self.client.caches.create(model=self.model, config=cfg)
            print(f"{GREEN}Cache created: {cache.name}{RESET_COLOR}")
            return cache.name
        except Exception as e:
            print(f"{RED}Error creating Gemini cache: {e}{RESET_COLOR}")
            return None


class GeminiClient(InferenceClient):
    DEFAULT_TEMPERATURE = 0.2
    TEMP_DIR = os.path.join(os.getcwd(), "batch_requests_inputs")

    def __init__(self, model: str, system_instruction: str, cache_mgr: GeminiCacheManager, cache_name: Optional[str],
                 dry_run: bool = False):
        if genai is None or types is None:
            raise ImportError("The 'google-genai' library is required for GeminiClient.")

        self.model = model
        self.system_instruction = system_instruction
        self.client = cache_mgr.client
        self.types = cache_mgr.types
        self.cached_content_name = cache_name
        self.dry_run = dry_run
        self.api_key = GEMINI_API_KEY  # Store API key for manual requests

        os.makedirs(self.TEMP_DIR, exist_ok=True)

    def stream(self, user_prompt: str) -> str:
        raise NotImplementedError("Batch API is now used. Synchronous streaming is disabled.")

    def _manual_file_upload(self, file_path: str, display_name: str) -> str:
        """
        Manually uploads a file using the REST API (Resumable Protocol).
        Fixes 400 Bad Request by explicitly setting Content-Type in step 2.
        """
        print(f"{CYAN}Starting manual file upload for: {file_path}{RESET_COLOR}")

        # 1. Setup: Get file size and (fix) MIME type
        num_bytes = os.path.getsize(file_path)
        # Assuming your file is always JSONL for batch jobs
        mime_type = 'application/jsonl'

        # 2. Initial Resumable Request (to get upload URL)
        initial_url = "https://generativelanguage.googleapis.com/upload/v1beta/files"
        initial_headers = {
            "x-goog-api-key": self.api_key,
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(num_bytes),
            "X-Goog-Upload-Header-Content-Type": mime_type,  # Declares file type
            "Content-Type": "application/json",  # Content-Type for the metadata payload
        }
        initial_body = {
            "file": {
                "display_name": display_name
                # Note: If self._cached_system_prompt_file is defined,
                # ensure it is NOT accidentally put here unless intended for the file's metadata.
            }
        }

        try:
            response_start = requests.post(
                initial_url, headers=initial_headers, json=initial_body, timeout=30
            )
            response_start.raise_for_status()

            upload_url = response_start.headers.get('x-goog-upload-url')
            if not upload_url:
                raise LLMStreamError(
                    f"File upload failed: 'x-goog-upload-url' not found. Response: {response_start.text}")

        except requests.exceptions.RequestException as e:
            raise LLMStreamError(f"File upload (step 1: start) failed: {e}")

        # 3. Upload the actual bytes (THE FIX IS HERE)
        try:
            # Read the file content
            with open(file_path, 'rb') as f:
                file_data = f.read()

            upload_headers = {
                "Content-Length": str(num_bytes),
                # ✅ FIX: Explicitly set Content-Type to match the binary payload
                "Content-Type": mime_type,
                "X-Goog-Upload-Offset": "0",
                "X-Goog-Upload-Command": "upload, finalize",
            }

            print(f"{CYAN}Uploading {num_bytes} bytes to resumable URL...{RESET_COLOR}")
            response_upload = requests.post(
                upload_url, headers=upload_headers, data=file_data, timeout=120
            )
            response_upload.raise_for_status()

            # 4. Get the file name from the final response
            response_json = response_upload.json()
            uploaded_file_name = response_json.get('name')  # 'name' field is standard

            if not uploaded_file_name:
                # The 'file' wrapper is sometimes only present if the request is not resumable
                file_part = response_json.get('file', {})
                uploaded_file_name = file_part.get('name')

            if not uploaded_file_name:
                raise LLMStreamError(f"File upload (step 2) succeeded, but no 'name' found: {response_json}")

            print(f"{CYAN}File uploaded successfully: {uploaded_file_name}{RESET_COLOR}")
            return uploaded_file_name

        except requests.exceptions.RequestException as e:
            # This is the point where your 400 error occurred
            raise LLMStreamError(f"File upload (step 2: upload bytes) failed: {e}")

    def submit_batch(self, user_prompts: List[str], system_instruction: str) -> str:
        """Submits a list of prompts as a batch job and returns the job name, saving the input file locally."""
        print(f"\n{PURPLE}--- Submitting Batch Job ({len(user_prompts)} prompts) ---{RESET_COLOR}")

        # 1. Create and save the JSONL input file locally
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        local_file_name = f"batch_input_{timestamp}.jsonl"
        input_file_path = os.path.join(self.TEMP_DIR, local_file_name)

        print(f"{CYAN}Saving local batch request file for inspection: {input_file_path}{RESET_COLOR}")

        with open(input_file_path, "w") as f:
            for i, user_prompt in enumerate(user_prompts):
                # ✅ CORRECT JSONL STRUCTURE for Batch API
                request = {
                    # 1. System Instruction is here (acts as the cached prefix)
                    "systemInstruction": {
                        "parts": [{"text": system_instruction}]
                    },
                    # 2. Contents is the unique query
                    "contents": [
                        {"parts": [{"text": user_prompt}], "role": "user"}
                    ],
                    # 3. Generation Config is here
                    "generationConfig": {
                        "temperature": 0.2
                    },
                }

                jsonl_line = {
                    "key": f"request-{i + 1}",
                    "request": request
                }
                f.write(json.dumps(jsonl_line) + "\n")

        # --- DRY RUN EXIT POINT ---
        if self.dry_run:
            print(f"{GREEN}DRY RUN SUCCESSFUL: Batch request file created locally.{RESET_COLOR}")
            print(
                f"{GREEN}To execute the real job, pass the appropriate flag or parameter (dry_run=False).{RESET_COLOR}")
            return "batches/DRY-RUN-INSPECTION-ONLY"
        # ---------------------------

        # 2. Upload the file
        uploaded_file_name = None
        try:
            # --- ✅ USE MANUAL UPLOAD TO BYPASS SDK BUG ---
            uploaded_file_name = self._manual_file_upload(
                file_path=input_file_path,
                display_name=os.path.basename(input_file_path)
            )
            print(f"{GREEN}Input file manually uploaded: {uploaded_file_name}{RESET_COLOR}")

        except Exception as e:
            print(f"{RED}Error uploading input file for batch job: {e}{RESET_COLOR}")
            raise LLMStreamError(f"File upload failed: {e}")

        # 3. Create the batch job
        # Note: This config is now a fallback, as per-request configs in the
        # JSONL file take precedence.
        config_args = {'temperature': self.DEFAULT_TEMPERATURE}
        if not self.cached_content_name:
            config_args['system_instruction'] = system_instruction

        job_config = self.types.GenerateContentConfig(**config_args)

        job = None
        try:
            job = self.client.batches.create(
                model=self.model,
                src=uploaded_file_name,  # Use the file name returned from the manual upload
                config=job_config
            )
            print(f"{GREEN}Batch job submitted. Name: {job.name}. Output URI: {job.output_file_uri}{RESET_COLOR}")
            return job.name
        except GenAI_APIError as e:
            print(f"{RED}Error submitting batch job: {e}{RESET_COLOR}")
            raise LLMStreamError(f"Batch submission failed: {e}")
        finally:
            if uploaded_file_name:
                print(
                    f"{CYAN}NOTE: API Input file '{uploaded_file_name}' is NOT deleted and may incur storage costs/quota.{RESET_COLOR}")

    def get_results(self, job_name: str) -> List[Tuple[str, Optional[str]]]:
        """Polls the batch job and returns a list of (input_prompt, result_text) tuples."""

        if job_name == "batches/DRY-RUN-INSPECTION-ONLY":
            print(f"\n{GREEN}DRY RUN: Skipping result retrieval. Inspect the local .jsonl file.{RESET_COLOR}")
            return []

        print(f"\n{PURPLE}--- Polling Batch Job: {job_name} ---{RESET_COLOR}")

        # 1. Wait for job completion
        try:
            job = self.client.batches.get(name=job_name)
            completed_states = set([
                'JOB_STATE_SUCCEEDED',
                'JOB_STATE_FAILED',
                'JOB_STATE_CANCELLED',
                'JOB_STATE_EXPIRED',
            ])
            while job.state.name not in completed_states:
                print(f"Job status: {job.state.name}. Waiting {BATCH_POLL_DELAY_SEC} seconds...")
                time.sleep(BATCH_POLL_DELAY_SEC)
                job = self.client.batches.get(name=job_name)
        except GenAI_APIError as e:
            raise LLMStreamError(f"Failed to get batch job status for {job_name}: {e}")

        if job.error:
            error_message = f"Batch job failed with error: {job.error.message}"
            print(f"{RED}{error_message}{RESET_COLOR}")
            raise LLMStreamError(error_message)

        if job.state.name != 'JOB_STATE_SUCCEEDED':
            print(f"{RED}Job completed with state: {job.state.name}. Skipping result retrieval.{RESET_COLOR}")
            return []

        print(f"{PURPLE}Batch job completed! Retrieving results...{RESET_COLOR}")

        # 2. Download and parse results
        if not job.dest or not job.dest.file_name:
            raise LLMStreamError(f"Batch job succeeded, but no output file name was found in job.dest.")

        result_file_name = job.dest.file_name

        results: List[Tuple[str, Optional[str]]] = []
        output_file = None

        try:
            output_file = self.client.files.get(name=result_file_name)

            file_content_bytes = self.client.files.download(file=output_file.name)
            output_content = file_content_bytes.decode('utf-8')

            local_output_path = os.path.join(self.TEMP_DIR, f"output_{output_file.name.replace('files/', '')}.jsonl")
            with open(local_output_path, 'w', encoding='utf-8') as f:
                f.write(output_content)
            print(f"{GREEN}Raw batch output saved locally: {local_output_path}{RESET_COLOR}")

            for line in output_content.splitlines():
                if not line: continue
                result_data = json.loads(line)

                # Extraction of the original user prompt
                input_prompt = result_data.get('request', {}).get('contents', [{}])[0].get('parts', [{}])[0].get('text',
                                                                                                                 'N/A')

                response = result_data.get('response')
                generated_text: Optional[str] = None

                if response:
                    if response.get('candidates'):
                        try:
                            generated_text = response['candidates'][0]['content']['parts'][0]['text']
                        except (IndexError, KeyError):
                            generated_text = "GENERATION_FAILED: Malformed response structure."
                    else:
                        feedback = response.get('prompt_feedback', {}).get('block_reason', 'No feedback available')
                        generated_text = f"GENERATION_FAILED: {feedback}"
                else:
                    error_obj = result_data.get('error', {})
                    generated_text = f"REQUEST_ERROR: {error_obj.get('message', 'Unknown Error')}"

                results.append((input_prompt, generated_text if generated_text else 'N/A'))

        except GenAI_APIError as e:
            print(f"{RED}Error retrieving batch output file: {e}{RESET_COLOR}")
            raise LLMStreamError(f"Retrieving batch output failed: {e}")
        finally:
            if output_file:
                print(
                    f"{CYAN}NOTE: API Output file '{output_file.name}' is NOT deleted and may incur storage costs/quota.{RESET_COLOR}")

        return results


# ---------- Processor (Refactored for Batch) ----------
class Processor:
    def __init__(self, app_cfg: AppConfig, infer: 'GeminiClient', prompt_builder: PromptBuilder, output_csv: str):
        self.app_cfg = app_cfg
        self.infer: 'GeminiClient' = infer
        self.prompt_builder = prompt_builder
        self.memo_file = output_csv.replace('.csv', '_memo.json')
        self.memo = self._load_memo()

    def _load_memo(self) -> Dict[str, str]:
        """Loads memoization data from a JSON file."""
        if not os.path.exists(self.memo_file): return {}
        try:
            with open(self.memo_file, 'r', encoding='utf-8') as f:
                memo_data = json.load(f)
                print(f"Loaded {len(memo_data)} entries from memo file {self.memo_file}.")
                return memo_data
        except Exception as e:
            print(f"Warning: Could not load memo file {self.memo_file} ({e}). Starting with empty cache.")
            return {}

    def _save_memo(self):
        """Saves memoization data to a JSON file."""
        try:
            os.makedirs(os.path.dirname(self.memo_file), exist_ok=True)
            with open(self.memo_file, 'w', encoding='utf-8') as f:
                json.dump(self.memo, f, indent=4)
            print(f"Saved {len(self.memo)} entries to memo file {self.memo_file}.")
        except Exception as e:
            print(f"Error saving memo file {self.memo_file}: {e}")

    @staticmethod
    def get_resume_start_row(output_csv: str, default_start_row: int) -> tuple[int, bool]:
        """Determines the starting row for processing by checking the last row in the output CSV."""
        if not os.path.exists(output_csv): return default_start_row, True
        try:
            with open(output_csv, 'r', newline='', encoding='utf-8') as f:
                rows = list(csv.reader(f))
                if len(rows) <= 1: return default_start_row, True
                try:
                    last_processed_excel_row = int(rows[-1][0])
                    return last_processed_excel_row + 1, False
                except (ValueError, IndexError):
                    return default_start_row, True
        except Exception as e:
            return default_start_row, True

    def _process_in_batch(self, rows_to_process: List[Dict[str, Any]], output_csv: str, write_header: bool):
        """Collects prompts, submits the batch job, and writes results."""

        batch_prompts: List[str] = []
        rows_to_batch_map: Dict[str, Dict[str, Any]] = {}

        print(f"\n{BLUE}--- Stage 2: Checking Memoization and Building Batch ---{RESET_COLOR}")

        for row_data in rows_to_process:
            m_key = row_data['m_key']
            if m_key and m_key in self.memo:
                row_data['expanded'] = self.memo[m_key]
                print(f"Memo hit: Row {row_data['excel_row_num']} (M: {m_key})")
            elif m_key:
                prompt = self.prompt_builder.user_prompt(m_key)
                batch_prompts.append(prompt)
                row_data['is_in_batch'] = True
                rows_to_batch_map[m_key] = row_data

        print(f"Total data rows: {len(rows_to_process)}. Batch API calls needed: {len(batch_prompts)}")

        batch_results_map: Dict[str, str] = {}
        if batch_prompts:
            job_name = None
            for attempt in range(1, MAX_RETRIES + 1):
                try:
                    job_name = self.infer.submit_batch(batch_prompts, self.prompt_builder.system_instruction)

                    if self.infer.dry_run:
                        return

                    raw_results = self.infer.get_results(job_name)

                    for prompt, result in raw_results:
                        try:
                            m_key_start = prompt.find('Additional part number(s): "') + len(
                                'Additional part number(s): "')
                            m_key_end = prompt.rfind('"\n')
                            m_key = prompt[m_key_start:m_key_end].strip()
                        except Exception:
                            m_key = hashlib.sha256(prompt.encode('utf-8')).hexdigest()

                        batch_results_map[m_key] = result.strip()

                    with open(os.path.join(self.infer.TEMP_DIR, "last_batch_job.txt"), 'w') as f:
                        f.write(job_name)
                    print(f"{CYAN}Saved last job name: {job_name}{RESET_COLOR}")

                    break

                except LLMStreamError as e:
                    print(f"{RED}Retry Attempt {attempt}/{MAX_RETRIES} failed for Batch: {e}{RESET_COLOR}")
                    if attempt < MAX_RETRIES:
                        time.sleep(RETRY_DELAY_SEC)
                    else:
                        raise RuntimeError(f"FATAL: Max retries ({MAX_RETRIES}) reached for batch job.") from e

        print(f"\n{PURPLE}--- Stage 3: Merging Results and Writing Output ---{RESET_COLOR}")
        os.makedirs(os.path.dirname(output_csv), exist_ok=True)

        with open(output_csv, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            if write_header:
                writer.writerow(
                    ['Excel Row Number', 'M (Additional Part Numbers)', 'P (Main Part Number)', 'Expanded Result'])

            for row_data in rows_to_process:
                m_value = row_data['m_value']
                m_key = row_data['m_key']
                expanded = row_data.get('expanded', '')

                if row_data.get('is_in_batch'):
                    expanded = batch_results_map.get(m_key,
                                                     f"ERROR: Result for {m_key} not found in batch output or failed.")

                    if not expanded.startswith(("ERROR:", "GENERATION_FAILED:", "REQUEST_ERROR:")):
                        self.memo[m_key] = expanded

                writer.writerow([row_data['excel_row_num'], m_value, row_data['main_part'], expanded])
                f.flush()

    def run(self):
        start_time = time.time()
        output_csv = self.memo_file.replace('_memo.json', '.csv')

        try:
            resume_start_row, write_header = self.get_resume_start_row(output_csv, self.app_cfg.data_start_row)
            min_excel_row = max(resume_start_row, self.app_cfg.data_start_row)
            print(f"Actual processing will start at Excel row: {min_excel_row}")

            wb = openpyxl.load_workbook(self.app_cfg.file_path)
            ws = wb[self.app_cfg.sheet_name]
            col_m = openpyxl.utils.column_index_from_string('M')
            col_p = openpyxl.utils.column_index_from_string('P')

            max_row = ws.max_row
            if self.app_cfg.max_rows_for_testing > 0:
                max_row = min(max_row, self.app_cfg.data_start_row + self.app_cfg.max_rows_for_testing - 1)

            rows_to_process: List[Dict[str, Any]] = []
            print(f"\n{BLUE}--- Stage 1: Reading Excel and Collecting Data Rows ---{RESET_COLOR}")

            for row in ws.iter_rows(min_row=min_excel_row, max_row=max_row):
                excel_row_num = row[0].row
                m_value = row[col_m - 1].value
                main_part = row[col_p - 1].value

                if not main_part: continue

                m_key = str(m_value).strip() if isinstance(m_value, str) else ''

                rows_to_process.append({
                    'excel_row_num': excel_row_num,
                    'm_value': m_value,
                    'm_key': m_key,
                    'main_part': main_part
                })

            if rows_to_process:
                self._process_in_batch(rows_to_process, output_csv, write_header)

            if not self.app_cfg.dry_run:
                print(f"\nProcessing complete. Total elapsed time: {time.time() - start_time:.2f} seconds")
            else:
                print(f"\nDry Run Complete. Total collection time: {time.time() - start_time:.2f} seconds")


        except Exception as e:
            print(f"{RED}\nCRITICAL ERROR: Processing failed. Attempting to save memoization cache.{RESET_COLOR}")
            raise e

        finally:
            if self.memo and not self.app_cfg.dry_run:
                self._save_memo()
            elif self.app_cfg.dry_run:
                print(f"{CYAN}DRY RUN: Skipping memoization save.{RESET_COLOR}")

        if not self.app_cfg.dry_run:
            print(f"\n{GREEN}Done! Results written to {output_csv}.{RESET_COLOR}")
            print(
                f"{RED}**CRITICAL REMINDER**: Run 'cleanup_utility.py' to delete API files and avoid storage costs/quota.{RESET_COLOR}")
        else:
            print(f"\nDone with Dry Run. Check the last generated .jsonl file in the temporary directory.")

    @staticmethod
    def load_spec(spec_path: str) -> str:
        with open(spec_path, 'r', encoding='utf-8') as f:
            return f.read().strip()


# ---------- Wiring and Entry Points ----------
def setup_client_and_config(args: Optional[argparse.Namespace] = None, default_dry_run: bool = False) -> tuple[
    AppConfig, 'GeminiClient', str, PromptBuilder]:
    """Central function to configure the application."""
    dry_run = default_dry_run

    if args:
        model = args.model;
        gemini_ttl = args.ttl
        file_path = args.file;
        sheet_name = args.sheet;
        spec_path = args.spec;
        output_csv = args.out
        dry_run = args.dry_run;
        data_start_row = 2;
        max_rows_for_testing = 0
    else:
        model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash");
        gemini_ttl = os.getenv("GEMINI_CACHE_TTL", "86400s")

        try:
            from general import config
            file_path = getattr(config, "FILE_PATH");
            sheet_name = getattr(config, "SHEET_NAME")
            data_start_row = int(getattr(config, "DATA_START_ROW", 7))
            max_rows_for_testing = int(getattr(config, "LLM_MAX_ROWS_FOR_TESTING", 0))
        except (ImportError, AttributeError):
            print(
                f"{RED}Warning: Could not load configuration from 'general.config'. Using hardcoded defaults.{RESET_COLOR}")
            file_path = "data.xlsx";
            sheet_name = "Sheet1";
            data_start_row = 2;
            max_rows_for_testing = 0

        script_dir = os.path.dirname(os.path.abspath(__file__))

        spec_path = os.path.join(script_dir, os.pardir, "part-number-M-column-expansion-rules-spec.md")
        output_csv = os.path.join(script_dir, os.pardir, "expanded_parts.csv")

    base_policy = ("You are an expert system for interpreting and expanding compressed automotive part numbers. "
                   "Follow the provided specification exactly and output only the expanded result unless asked for rationale.")
    spec_text = Processor.load_spec(spec_path)
    prompt_builder = PromptBuilder(base_policy=base_policy, spec_text=spec_text)

    # Initialize Inference Client
    final_model = model or "gemini-2.5-flash"
    spec_hash = hashlib.sha256(prompt_builder.system_instruction.encode("utf-8")).hexdigest()[:16]
    display_name = f"spec_{spec_hash}"
    cache_mgr = GeminiCacheManager(model=final_model, ttl=gemini_ttl)
    cache_name = cache_mgr.get_or_create_cache(system_instruction=prompt_builder.system_instruction,
                                               display_name=display_name)
    infer = GeminiClient(model=final_model, system_instruction=prompt_builder.system_instruction,
                         cache_mgr=cache_mgr, cache_name=cache_name, dry_run=dry_run)

    app_cfg = AppConfig(file_path=file_path, sheet_name=sheet_name, data_start_row=data_start_row,
                        max_rows_for_testing=max_rows_for_testing, dry_run=dry_run)

    return app_cfg, infer, output_csv, prompt_builder


def run_processor(dry_run: bool = True, args: Optional[argparse.Namespace] = None):
    """Core function to setup and run the batch processor, controlled by the dry_run flag."""
    if dry_run and not args:
        print(f"{CYAN}Running without command-line arguments. Defaulting to DRY RUN mode.{RESET_COLOR}")

    app_cfg, infer, out_csv, prompt_builder = setup_client_and_config(args=args, default_dry_run=dry_run)
    processor = Processor(app_cfg=app_cfg, infer=infer, prompt_builder=prompt_builder, output_csv=out_csv)
    processor.run()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=str, default=None)
    parser.add_V("ttl", type=str, default="86400s")
    parser.add_argument("--file", type=str, required=True)
    parser.add_argument("--sheet", type=str, required=True)
    parser.add_argument("--spec", type=str, required=True)
    parser.add_argument("--out", type=str, default="expanded_parts.csv")
    parser.add_argument("--no-dry-run", dest="dry_run", action="store_false", default=True,
                        help="Run the actual batch job (Dry Run is default).")
    args = parser.parse_args()

    run_processor(dry_run=args.dry_run, args=args)


if __name__ == "__main__":
    try:
        is_cli_run = any(arg in sys.argv for arg in ["--file", "--sheet", "--spec"])

        if is_cli_run:
            main()
        else:
            run_processor(dry_run=False)

    except Exception as e:
        print(f"{RED}An error occurred during execution: {e}{RESET_COLOR}")