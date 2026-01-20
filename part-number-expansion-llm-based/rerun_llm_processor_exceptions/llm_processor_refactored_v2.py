import argparse
import csv
import hashlib
import os
import time
import json
from dataclasses import dataclass
from typing import Optional, Dict, Any
import sys

import openpyxl

from general import config


# New Custom Exception for Retry Logic
class LLMStreamError(Exception):
    """Custom exception for errors during LLM streaming that warrant a retry."""
    pass


# Retry Configuration
MAX_RETRIES = 5
RETRY_DELAY_SEC = 5

# ANSI color codes for terminal output
GREEN = '\033[92m'  # For streaming content (inferred part number)
PURPLE = '\033[95m'  # For LLM stream start/end headers AND the 'Additional:' value
RED = '\033[91m'  # For errors
BLUE = '\033[94m'  # For ODD row processing headers
CYAN = '\033[96m'  # For EVEN row processing headers
RESET_COLOR = '\033[0m'  # The true ANSI code to reset color to terminal default

# Conditional imports
try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    types = None

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None


# ---------- Configuration ----------
@dataclass
class AppConfig:
    file_path: str
    sheet_name: str
    data_start_row: int = 2
    max_rows_for_testing: int = 0


@dataclass
class BackendConfig:
    backend: str  # "gemini" or "runpod"
    model: str
    pod_id: Optional[str] = None
    gemini_ttl: str = "86400s"  # 24h


# ---------- Prompt building ----------
class PromptBuilder:
    def __init__(self, base_policy: str, spec_text: str):
        self.system_instruction = (
            f"{base_policy}\n\n{spec_text} \n\nExpand the additional part number(s) according to the system specification.\n"
        )

    def user_prompt(self, m_value: str) -> str:
        return f'Additional part number(s): "{m_value}"\n'


# ---------- Backends ----------
class InferenceClient:
    def stream(self, user_prompt: str) -> str:
        raise NotImplementedError


class RunpodClient(InferenceClient):
    def __init__(self, model: str, pod_id: str, system_instruction: str):
        if OpenAI is None:
            raise ImportError("The 'openai' library is required for RunpodClient.")
        self.client = OpenAI(api_key="not-needed-for-pod",
                             base_url=f"https://{pod_id}-8000.proxy.runpod.net/v1")
        self.model = model
        self.system_instruction = system_instruction

    def stream(self, user_prompt: str) -> str:
        out = ""
        # Start of LLM output is PURPLE
        print(f"\n{PURPLE}--- START of LLM Output (RunPod) ---{RESET_COLOR}", flush=True)
        try:
            stream = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": self.system_instruction},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.3,
                max_tokens=2048,
                stream=True,
            )
            for chunk in stream:
                delta = getattr(chunk.choices[0].delta, "content", None)
                if delta:
                    # Streaming content is GREEN
                    print(f"{GREEN}{delta}{RESET_COLOR}", end="", flush=True)
                    out += delta
            print(flush=True)  # Newline after streaming finishes

        except Exception as e:
            # Errors default to the system's error color, or we can use RED
            error_message = f"API Error: {e}"
            print(f"\n{RED}{error_message}{RESET_COLOR}", flush=True)
            # RAISE the custom exception for the Processor to handle retries
            raise LLMStreamError(error_message)

        # End of LLM output is PURPLE
        print(f"{PURPLE}--- END of LLM Output ---{RESET_COLOR}", flush=True)
        return out.strip()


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
                    return item.name
        except Exception as e:
            print(f"Warning: Failed to list Gemini caches (creating new cache): {e}")
            pass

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
            return cache.name
        except Exception as e:
            print(f"Error creating Gemini cache: {e}")
            return None


class GeminiClient(InferenceClient):
    # Set a low temperature for deterministic part number expansion
    DEFAULT_TEMPERATURE = 0.2

    def __init__(self, model: str, system_instruction: str, cache_mgr: GeminiCacheManager, cache_name: Optional[str]):
        self.model = model
        self.system_instruction = system_instruction
        self.client = cache_mgr.client
        self.types = cache_mgr.types
        self.cached_content_name = cache_name

    def stream(self, user_prompt: str) -> str:
        out = ""
        # Start of LLM output is PURPLE
        print(f"\n{PURPLE}--- START of LLM Output (Gemini) ---{RESET_COLOR}", flush=True)
        try:
            cfg_params = {'temperature': self.DEFAULT_TEMPERATURE}

            if self.cached_content_name:
                cfg_params['cached_content'] = self.cached_content_name
            else:
                cfg_params['system_instruction'] = self.system_instruction

            cfg = self.types.GenerateContentConfig(**cfg_params)

            stream = self.client.models.generate_content_stream(
                model=self.model,
                contents=user_prompt,
                config=cfg,
            )
            for chunk in stream:
                text = getattr(chunk, "text", None)
                if text:
                    # Streaming content is GREEN
                    print(f"{GREEN}{text}{RESET_COLOR}", end="", flush=True)
                    out += text

            print(flush=True)  # Newline after streaming finishes

        except Exception as e:
            # Errors default to the system's error color, or we can use RED
            error_message = f"API Error: {e}"
            print(f"\n{RED}{error_message}{RESET_COLOR}", flush=True)
            # RAISE the custom exception for the Processor to handle retries
            raise LLMStreamError(error_message)

        # End of LLM output is PURPLE
        print(f"{PURPLE}--- END of LLM Output ---{RESET_COLOR}", flush=True)
        return out.strip()


# ---------- Processor (with resume and memo file logic) ----------
class Processor:
    def __init__(self, app_cfg: AppConfig, infer: InferenceClient, prompt_builder: PromptBuilder, output_csv: str):
        self.app_cfg = app_cfg
        self.infer = infer
        self.prompt_builder = prompt_builder
        # Derive memo file name from output CSV name
        self.memo_file = output_csv.replace('.csv', '_memo.json')
        # Load memoization dictionary from file
        self.memo = self._load_memo()

    def _load_memo(self) -> Dict[str, str]:
        """Loads memoization data from a JSON file."""
        if not os.path.exists(self.memo_file):
            print(f"Memo file {self.memo_file} not found. Starting with empty memoization cache.")
            return {}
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
            # Ensure the directory exists before attempting to write the file
            os.makedirs(os.path.dirname(self.memo_file), exist_ok=True)

            with open(self.memo_file, 'w', encoding='utf-8') as f:
                json.dump(self.memo, f, indent=4)
            print(f"Saved {len(self.memo)} entries to memo file {self.memo_file}.")
        except Exception as e:
            # The 'Error saving memo file' print statement will now execute even if the main process crashes.
            print(f"Error saving memo file {self.memo_file}: {e}")

    @staticmethod
    def get_resume_start_row(output_csv: str, default_start_row: int) -> tuple[int, bool]:
        """
        Determines the starting row for processing by checking the last row in the output CSV.
        Returns the new start row and a flag indicating if the file needs a header.
        """
        if not os.path.exists(output_csv):
            print(f"Output file {output_csv} not found. Starting from default row {default_start_row}.")
            return default_start_row, True

        try:
            with open(output_csv, 'r', newline='', encoding='utf-8') as f:
                reader = csv.reader(f)
                rows = list(reader)

                # Check if the file is empty or only has a header
                if len(rows) <= 1:
                    print(
                        f"Output file {output_csv} exists but is empty/only has header. Starting from default row {default_start_row}.")
                    return default_start_row, True

                # The last row of data is at index len(rows) - 1.
                last_data_row = rows[-1]
                try:
                    # Get the Excel row number from the first column
                    last_processed_excel_row = int(last_data_row[0])
                    # Resume from the *next* Excel row number
                    resume_start_row = last_processed_excel_row + 1
                    print(f"Resuming from Excel row: {resume_start_row} (Last processed: {last_processed_excel_row})")
                    return resume_start_row, False  # Don't need header (appending)
                except (ValueError, IndexError):
                    print(
                        f"Warning: Last row of {output_csv} is malformed. Starting from default row {default_start_row}.")
                    return default_start_row, True

        except Exception as e:
            print(f"Error reading {output_csv} for resume check ({e}). Starting from default row {default_start_row}.")
            return default_start_row, True

    def run(self):
        start_time = time.time()  # Start time tracking
        output_csv = self.memo_file.replace('_memo.json', '.csv')

        # FIX: Use try...finally to ensure the memo file is saved on normal exit OR crash.
        try:
            # --- Resume Logic ---
            resume_start_row, write_header = self.get_resume_start_row(output_csv, self.app_cfg.data_start_row)

            # Adjust the min_row for openpyxl iteration
            min_excel_row = max(resume_start_row, self.app_cfg.data_start_row)
            print(f"Actual processing will start at Excel row: {min_excel_row}")
            # --- End Resume Logic ---

            # Load workbook and column indexes
            wb = openpyxl.load_workbook(self.app_cfg.file_path)
            ws = wb[self.app_cfg.sheet_name]
            col_m = openpyxl.utils.column_index_from_string('M')
            col_p = openpyxl.utils.column_index_from_string('P')

            max_row = ws.max_row
            if self.app_cfg.max_rows_for_testing > 0:
                max_row = min(max_row, self.app_cfg.data_start_row + self.app_cfg.max_rows_for_testing - 1)

            # Use 'a' for append mode.
            with open(output_csv, 'a', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)

                # Ensure output directory exists before writing CSV
                os.makedirs(os.path.dirname(output_csv), exist_ok=True)

                # Only write header if the file was new or determined to need one
                if write_header:
                    writer.writerow(
                        ['Excel Row Number', 'M (Additional Part Numbers)', 'P (Main Part Number)', 'Expanded Result'])

                for row in ws.iter_rows(min_row=min_excel_row, max_row=max_row):
                    excel_row_num = row[0].row
                    m_value = row[col_m - 1].value
                    main_part = row[col_p - 1].value

                    # Logic from reference script
                    if not main_part:
                        continue

                    expanded = ''
                    if isinstance(m_value, str) and m_value.strip():
                        # Strip leading/trailing whitespace for consistent memo keys
                        m_key = m_value.strip()

                        print(
                            f"\nProcessing Excel row {excel_row_num} | Main: {main_part} | Additional: {CYAN}{m_key}{RESET_COLOR}")

                        if m_key in self.memo:
                            expanded = self.memo[m_key]
                            print(f"--- Memoization Hit for row {excel_row_num} (M Value: {m_key}) ---")
                        else:
                            user_prompt = self.prompt_builder.user_prompt(m_key)

                            # --- RETRY LOGIC START ---
                            for attempt in range(1, MAX_RETRIES + 1):
                                try:
                                    expanded = self.infer.stream(user_prompt)
                                    self.memo[m_key] = expanded  # Store new result
                                    break  # Success, break the retry loop

                                except LLMStreamError as e:
                                    # Log the retry attempt and wait
                                    print(
                                        f"{RED}Retry Attempt {attempt}/{MAX_RETRIES} failed for row {excel_row_num}: {e}{RESET_COLOR}")
                                    if attempt < MAX_RETRIES:
                                        print(f"Waiting {RETRY_DELAY_SEC} seconds before retrying...")
                                        time.sleep(RETRY_DELAY_SEC)
                                    else:
                                        # Max retries reached, set a failure message and move on
                                        expanded = f"EXCEPTION: Max retries ({MAX_RETRIES}) reached. Last error: {e}"
                                        print(f"{RED}FATAL: {expanded}{RESET_COLOR}")
                                        self.memo[m_key] = expanded  # Store the fatal error message in memo
                                        break  # Stop retrying
                            # --- RETRY LOGIC END ---

                    else:
                        print(f"Skipping Excel row {excel_row_num} (empty M)")

                    writer.writerow([excel_row_num, m_value, main_part, expanded])
                    f.flush()  # Flush after every write

                print(f"\nProcessing complete. Total elapsed time: {time.time() - start_time:.2f} seconds")

        except Exception as e:
            # Re-raise the exception after running the finally block to inform the user of the crash
            print(f"{RED}\nCRITICAL ERROR: Processing failed. Attempting to save memoization cache.{RESET_COLOR}")
            raise e

        finally:
            # --- Save Memoization Cache ---
            # This ensures the cache is saved even if the loop fails due to an error (e.g., API crash).
            if self.memo:
                self._save_memo()
            # --- End Save Memoization Cache ---

        print(f"\nDone! Results written to {output_csv}")

    @staticmethod
    def load_spec(spec_path: str) -> str:
        with open(spec_path, 'r', encoding='utf-8') as f:
            return f.read().strip()


# ---------- Wiring (Setup function and entry points remain the same) ----------
def setup_client_and_config(args: Optional[argparse.Namespace] = None) -> tuple[
    AppConfig, InferenceClient, str, PromptBuilder]:
    """
    Central function to configure the application, load the spec, and initialize the LLM client.
    Can be run with argparse arguments or environment/config defaults.
    """

    # --- 1. Load Configuration ---
    if args:
        backend = args.backend
        model = args.model
        pod_id = args.pod_id
        gemini_ttl = args.ttl
        file_path = args.file
        sheet_name = args.sheet
        spec_path = args.spec
        output_csv = args.out
        data_start_row = 2
        max_rows_for_testing = 0
    else:
        backend = os.getenv("LLM_BACKEND", "gemini")
        model = os.getenv("RUNPOD_MODEL", "unsloth/gemma-3-27b-it") if backend == "runpod" else os.getenv(
            "GEMINI_MODEL", "gemini-2.5-flash")
        pod_id = os.getenv("POD_ID", None)
        gemini_ttl = os.getenv("GEMINI_CACHE_TTL", "86400s")

        # Assuming 'general.config' is a valid Python file with these attributes
        file_path = getattr(config, "FILE_PATH")
        sheet_name = getattr(config, "SHEET_NAME")
        # Ensure DATA_START_ROW is an integer
        data_start_row = int(getattr(config, "DATA_START_ROW", 7))
        max_rows_for_testing = int(getattr(config, "LLM_MAX_ROWS_FOR_TESTING", 0))

        # Use os.path.abspath(__file__) to reliably get the script's directory,
        # which is more robust than relying on os.getcwd() if the exists check fails.
        script_dir = os.path.dirname(os.path.abspath(__file__))
        spec_path = os.path.join(script_dir, "part-number-M-column-expansion-rules-spec.md")
        output_csv = os.path.join(script_dir, "expanded_parts.csv")

    # --- 2. Build System Prompt ---
    base_policy = (
        "You are an expert system for interpreting and expanding compressed automotive part numbers. "
        "Follow the provided specification exactly and output only the expanded result unless asked for rationale."
    )
    spec_text = Processor.load_spec(spec_path)
    prompt_builder = PromptBuilder(base_policy=base_policy, spec_text=spec_text)

    # --- 3. Initialize Inference Client ---
    if backend == "runpod":
        final_model = model or "unsloth/gemma-3-27b-it"
        if not pod_id:
            raise ValueError("backend=runpod requires --pod-id argument or POD_ID env var.")
        infer = RunpodClient(model=final_model, pod_id=pod_id, system_instruction=prompt_builder.system_instruction)
    else:
        final_model = model or "gemini-2.5-flash"
        spec_hash = hashlib.sha256(prompt_builder.system_instruction.encode("utf-8")).hexdigest()[:16]
        display_name = f"spec_{spec_hash}"
        cache_mgr = GeminiCacheManager(model=final_model, ttl=gemini_ttl)
        cache_name = cache_mgr.get_or_create_cache(system_instruction=prompt_builder.system_instruction,
                                                   display_name=display_name)
        infer = GeminiClient(model=final_model,
                             system_instruction=prompt_builder.system_instruction,
                             cache_mgr=cache_mgr,
                             cache_name=cache_name)

    app_cfg = AppConfig(
        file_path=file_path,
        sheet_name=sheet_name,
        data_start_row=data_start_row,
        max_rows_for_testing=max_rows_for_testing,
    )

    return app_cfg, infer, output_csv, prompt_builder


# ---------- Command Line Entry Point ----------
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=["gemini", "runpod"], default="gemini")
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--pod-id", type=str, default=None)
    parser.add_argument("--ttl", type=str, default="86400s")
    parser.add_argument("--file", type=str, required=True)
    parser.add_argument("--sheet", type=str, required=True)
    parser.add_argument("--spec", type=str, required=True)
    parser.add_argument("--out", type=str, default="expanded_parts.csv")
    args = parser.parse_args()

    # Use the centralized setup function
    app_cfg, infer, output_csv, prompt_builder = setup_client_and_config(args=args)

    # Initialize and run the processor
    processor = Processor(app_cfg=app_cfg, infer=infer, prompt_builder=prompt_builder, output_csv=output_csv)
    processor.run()


if __name__ == "__main__":
    # NOTE: To guarantee immediate streaming of output, run the script using:
    # python -u llm_processor_refactored_v2.py
    try:
        app_cfg, infer, out_csv, prompt_builder = setup_client_and_config()
        processor = Processor(app_cfg=app_cfg, infer=infer, prompt_builder=prompt_builder, output_csv=out_csv)
        processor.run()
    except Exception as e:
        print(f"An error occurred during execution: {e}")