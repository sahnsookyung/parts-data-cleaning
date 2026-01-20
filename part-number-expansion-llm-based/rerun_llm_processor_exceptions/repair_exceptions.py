#!/usr/bin/env python3
import argparse
import csv
import json
import os
import sys
import time
import inspect
from typing import Dict, List, Tuple, Set, Optional, Sequence

# --- Import LLM pipeline classes ---
try:
    from llm_processor_refactored_v2 import (
        PromptBuilder,
        GeminiCacheManager,
        GeminiClient,
        RunpodClient,
    )
except Exception as import_err:
    sys.stderr.write(
        f"[repair_inference] Could not import llm_processor_refactored_v2: {import_err}\n"
        "Ensure this module is on PYTHONPATH or installed in your environment.\n"
    )
    raise

EXCEPTION_TOKEN = "EXCEPTION"

DEFAULT_DATA_DIR = os.getenv("EXPANSION_DATA_DIR", "data")
DEFAULT_SPEC_DIR = os.getenv("EXPANSION_SPEC_DIR", "spec")
DEFAULT_MEMO_PATH = os.path.join(DEFAULT_DATA_DIR, "expanded_parts_memo.json")
DEFAULT_CSV_PATH = os.path.join(DEFAULT_DATA_DIR, "expanded_parts.csv")
DEFAULT_SPEC_CANDIDATES = [
    os.getenv("EXPANSION_SPEC_FILE", ""),
    os.path.join(DEFAULT_SPEC_DIR, "part-number-M-column-expansion-rules-spec.md"),
    "part-number-M-column-expansion-rules-spec.md",
]

def _first_existing(paths: Sequence[str]) -> Optional[str]:
    for p in paths:
        if p and os.path.exists(p):
            return p
    return None

def _ensure_parent_dir(path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

def _ensure_seed_files(memo_path: str, csv_path: str, spec_path: str) -> None:
    if not os.path.exists(memo_path):
        _ensure_parent_dir(memo_path)
        with open(memo_path, "w", encoding="utf-8") as f:
            json.dump({}, f, indent=4, ensure_ascii=False)
    if not os.path.exists(csv_path):
        _ensure_parent_dir(csv_path)
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Excel Row Number",
                "M Additional Part Numbers",
                "P Main Part Number",
                "Expanded Result",
            ])
    if not os.path.exists(spec_path):
        _ensure_parent_dir(spec_path)
        with open(spec_path, "w", encoding="utf-8") as f:
            f.write(
                "# Part-number M-column expansion rules (SPEC STUB)\n\n"
                "Define exact expansion rules for compressed automotive part numbers here.\n"
                "The LLM prompt will instruct the model to follow this spec verbatim.\n"
            )

def load_json_dict(path: str) -> Dict[str, str]:
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_json_dict(path: str, data: Dict[str, str]) -> None:
    _ensure_parent_dir(path)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
    os.replace(tmp, path)

def read_csv_rows(path: str) -> Tuple[List[List[str]], bool]:
    rows: List[List[str]] = []
    if not os.path.exists(path):
        return rows, False
    with open(path, "r", newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        for r in reader:
            rows.append(r)
    has_header = False
    if rows:
        hdr = [c.strip() for c in rows[0]]
        has_header = (
            len(hdr) >= 4 and
            hdr[0] == "Excel Row Number" and
            hdr[1] == "M Additional Part Numbers" and
            hdr[2] == "P Main Part Number" and
            hdr[3] == "Expanded Result"
        )
    return rows, has_header

def write_csv_rows(path: str, rows: List[List[str]]) -> None:
    _ensure_parent_dir(path)
    tmp = f"{path}.tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerows(rows)
    os.replace(tmp, path)

def collect_exception_targets(
    memo: Dict[str, str],
    csv_rows: List[List[str]],
    has_header: bool
) -> Tuple[Set[str], Dict[int, str]]:
    to_retry: Set[str] = set()
    csv_row_targets: Dict[int, str] = {}
    for k, v in memo.items():
        if isinstance(v, str) and EXCEPTION_TOKEN in v:
            to_retry.add(k)
    start = 1 if has_header else 0
    for idx in range(start, len(csv_rows)):
        r = csv_rows[idx]
        if not r:
            continue
        while len(r) < 4:
            r.append("")
        excel_row, m_value, p_main, expanded = r[0], r[1], r[2], r[3]
        if isinstance(expanded, str) and EXCEPTION_TOKEN in expanded:
            if isinstance(m_value, str) and m_value.strip():
                to_retry.add(m_value.strip())
                csv_row_targets[idx] = m_value.strip()
    return to_retry, csv_row_targets

def _collect_stream_output(stream_obj) -> str:
    if isinstance(stream_obj, str):
        return stream_obj
    try:
        chunks: List[str] = []
        for part in stream_obj:
            if isinstance(part, str):
                chunks.append(part)
            elif isinstance(part, dict):
                text = part.get("text") or part.get("delta") or part.get("content") or ""
                if isinstance(text, (list, tuple)):
                    text = "".join(str(t) for t in text)
                chunks.append(str(text))
            else:
                text = getattr(part, "text", None)
                chunks.append(str(text if text is not None else part))
        return "".join(chunks)
    except TypeError:
        return str(stream_obj)

def _resolve_defaults() -> Tuple[str, str, str]:
    memo_path = DEFAULT_MEMO_PATH
    csv_path = DEFAULT_CSV_PATH
    spec_existing = _first_existing(DEFAULT_SPEC_CANDIDATES)
    spec_path = spec_existing or os.path.join(DEFAULT_SPEC_DIR, "part-number-M-column-expansion-rules-spec.md")
    _ensure_seed_files(memo_path, csv_path, spec_path)
    return memo_path, csv_path, spec_path

def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Repair EXCEPTION results in memo JSON and CSV by re-running LLM inference.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    memo_default, csv_default, spec_default = _resolve_defaults()
    parser.add_argument("--memo", default=memo_default, help="Path to expanded_parts_memo.json")
    parser.add_argument("--csv", default=csv_default, help="Path to expanded_parts.csv")
    parser.add_argument("--spec", default=spec_default, help="Path to part-number-M-column-expansion-rules-spec.md")
    parser.add_argument("--backend", choices=["gemini", "runpod"], default=os.getenv("LLM_BACKEND", "gemini"))
    parser.add_argument("--model", default=None, help="Model name for the chosen backend")
    parser.add_argument("--pod-id", default=os.getenv("POD_ID", None), help="Runpod Pod ID if backend=runpod")
    parser.add_argument("--ttl", default=os.getenv("GEMINI_CACHE_TTL", "86400s"), help="Gemini cache TTL")
    parser.add_argument("--max-retries", type=int, default=int(os.getenv("REPAIR_MAX_RETRIES", "5")))
    parser.add_argument("--retry-delay-sec", type=int, default=int(os.getenv("REPAIR_RETRY_DELAY_SEC", "5")))
    parser.add_argument("--dry-run", action="store_true", help="Compute fixes but do not write files")
    return parser.parse_args(argv)

def build_inference_client_and_prompt(
    backend: str,
    model: str,
    pod_id: Optional[str],
    ttl: str,
    spec_path: str
):
    basepolicy = (
        "You are an expert system for interpreting and expanding compressed automotive part numbers. "
        "Follow the provided specification exactly and output only the expanded result unless asked for rationale."
    )
    with open(spec_path, "r", encoding="utf-8") as f:
        spectext = f.read().strip()

    # PromptBuilder construction: positional or keyword
    try:
        prompt = PromptBuilder(basepolicy, spectext)
    except TypeError:
        prompt = PromptBuilder(basepolicy=basepolicy, spectext=spectext)

    # Try typical system instruction compatibility names if needed
    system_instruction = getattr(prompt, "systeminstruction", None) or \
                        getattr(prompt, "system_instruction", None) or \
                        getattr(prompt, "system", None) or basepolicy

    if backend == "runpod":
        if not pod_id:
            raise ValueError("--pod-id is required when backend=runpod")
        client = RunpodClient(model=model, podid=pod_id, systeminstruction=system_instruction)
    else:
        cache_mgr = GeminiCacheManager(model=model, ttl=ttl)
        # --- The critical fix:
        # GeminiClient expects: (model: str, system_instruction: str, cache_mgr, cache_name: Optional[str])
        # We set cache_name=None!
        client = GeminiClient(model, system_instruction, cache_mgr, None)
    return client, prompt

def run_inference_with_retries(
    client,
    prompt_builder,
    m_value: str,
    max_retries: int,
    retry_delay_sec: int
) -> str:
    userprompt_func = getattr(prompt_builder, "userprompt", None) or \
                      getattr(prompt_builder, "user_prompt", None)
    userprompt = userprompt_func(m_value.strip()) if userprompt_func else str(m_value.strip())
    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            out = client.stream(userprompt)
            return _collect_stream_output(out).strip()
        except KeyboardInterrupt:
            raise
        except Exception as e:
            last_error = e
            if attempt < max_retries:
                time.sleep(retry_delay_sec)
            else:
                return f"{EXCEPTION_TOKEN}: Max retries ({max_retries}) reached. Last error: {e}"

def main(argv: Optional[Sequence[str]] = None) -> None:
    args = parse_args(argv)
    if args.backend == "runpod":
        model = args.model or os.getenv("RUNPOD_MODEL", "unsloth/gemma-3-27b-it")
    else:
        model = args.model or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    memo = load_json_dict(args.memo)
    csv_rows, has_header = read_csv_rows(args.csv)
    to_retry, csv_targets = collect_exception_targets(memo, csv_rows, has_header)
    if not to_retry:
        print("No EXCEPTION entries found; nothing to repair.")
        return
    client, prompt_builder = build_inference_client_and_prompt(
        backend=args.backend,
        model=model,
        pod_id=args.pod_id,
        ttl=args.ttl,
        spec_path=args.spec,
    )
    new_results: Dict[str, str] = {}
    for m in sorted(to_retry):
        result = run_inference_with_retries(
            client=client,
            prompt_builder=prompt_builder,
            m_value=m,
            max_retries=args.max_retries,
            retry_delay_sec=args.retry_delay_sec
        )
        new_results[m] = result
    for m, v in new_results.items():
        memo[m] = v
    for idx, m in csv_targets.items():
        if m in new_results:
            while len(csv_rows[idx]) < 4:
                csv_rows[idx].append("")
            csv_rows[idx][3] = new_results[m]
    if args.dry_run:
        print(f"Would update {len(new_results)} M-values, and {len(csv_targets)} CSV rows.")
        return
    save_json_dict(args.memo, memo)
    write_csv_rows(args.csv, csv_rows)
    print(f"Updated {args.memo} and {args.csv} successfully.")

if __name__ == "__main__":
    main()
