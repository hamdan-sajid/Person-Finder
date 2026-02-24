"""
Batch processor: runs the search pipeline on all rows in Test_data.xlsx
and outputs results to results.json and results_filled.xlsx
"""
import json
import time
import sys
import openpyxl
from searcher import search_person

INPUT_FILE = "../Test_data.xlsx"
OUTPUT_JSON = "results.json"
OUTPUT_XLSX = "results_filled.xlsx"

# ── Terminal colors ────────────────────────────────────────────────────────────
GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RESET  = "\033[0m"

def cprint(color, msg):
    print(f"{color}{msg}{RESET}")

def print_separator(char="─", width=65):
    print(DIM + char * width + RESET)


def process_batch(input_path: str):
    # ── Load workbook ──────────────────────────────────────────────────────────
    try:
        wb = openpyxl.load_workbook(input_path)
    except FileNotFoundError:
        cprint(RED, f"\n✗  File not found: {input_path}")
        cprint(YELLOW, "   Usage: python batch_process.py /path/to/Test_data.xlsx\n")
        sys.exit(1)

    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    data_rows = [r for r in rows[1:] if (r[0] or r[1])]
    total = len(data_rows)

    # ── Header ─────────────────────────────────────────────────────────────────
    print()
    print_separator("═")
    cprint(BOLD, "  Valid Person Finder — Batch Processor")
    print_separator("═")
    cprint(CYAN,  f"  Input file : {input_path}")
    cprint(CYAN,  f"  Records    : {total}")
    cprint(CYAN,  f"  Output JSON: {OUTPUT_JSON}")
    cprint(CYAN,  f"  Output XLSX: {OUTPUT_XLSX}")
    print_separator("═")
    print()

    # ── Output workbook ────────────────────────────────────────────────────────
    out_wb = openpyxl.Workbook()
    out_ws = out_wb.active
    out_ws.append(["Title", "Company Name", "First Name", "Last Name",
                   "Source URL", "Confidence", "Status"])

    all_results = []
    found_count = 0
    not_found_count = 0
    start_time = time.time()

    for i, row in enumerate(data_rows, start=1):
        designation = str(row[0] or "").strip()
        company     = str(row[1] or "").strip()

        # ── Row header ─────────────────────────────────────────────────────────
        print_separator()
        print(f"  {DIM}[{i}/{total}]{RESET}  {BOLD}{company}{RESET}")
        print(f"         Role: {DIM}{designation}{RESET}")
        print(f"         {DIM}Searching...{RESET}", end="", flush=True)

        row_start = time.time()
        result = search_person(company, designation)
        elapsed = time.time() - row_start

        first = result.get("first_name")
        last  = result.get("last_name")
        conf  = result.get("confidence_score", 0.0)
        status = result.get("status", "")
        source = result.get("source_url", "")

        # ── Result line ────────────────────────────────────────────────────────
        print(f"\r         ", end="")   # clear "Searching..."

        if first and last:
            found_count += 1
            conf_pct = f"{int(conf * 100)}%"
            conf_color = GREEN if conf >= 0.75 else YELLOW if conf >= 0.45 else RED
            print(
                f"{GREEN}✓  {BOLD}{first} {last}{RESET}"
                f"  {conf_color}[{conf_pct}]{RESET}"
                f"  {DIM}({elapsed:.1f}s){RESET}"
            )
            if source:
                # Truncate long URLs for readability
                src_display = source if len(source) <= 60 else source[:57] + "..."
                print(f"         {DIM}↗  {src_display}{RESET}")
        else:
            not_found_count += 1
            label = "no results" if status == "no_results" else "name not extracted"
            print(f"{YELLOW}–  Not found  {DIM}({label}, {elapsed:.1f}s){RESET}")

        all_results.append(result)
        out_ws.append([
            designation, company,
            first or "", last or "",
            result.get("source_url") or "",
            result.get("second_source_url") or "",
            conf,
            result.get("validation_status", status),
        ])

        # Small delay to be polite to search APIs
        if i < total:
            time.sleep(1.2)

    # ── Save files ─────────────────────────────────────────────────────────────
    with open(OUTPUT_JSON, "w") as f:
        json.dump(all_results, f, indent=2)
    out_wb.save(OUTPUT_XLSX)

    total_time = time.time() - start_time

    # ── Summary ────────────────────────────────────────────────────────────────
    print()
    print_separator("═")
    cprint(BOLD, "  SUMMARY")
    print_separator("═")
    cprint(GREEN,  f"  ✓  Found          : {found_count}/{total}")
    cprint(YELLOW, f"  –  Not found      : {not_found_count}/{total}")
    cprint(CYAN,   f"  ⏱  Total time     : {total_time:.1f}s  ({total_time/total:.1f}s avg/record)")
    print_separator()
    cprint(CYAN,   f"  Saved → {OUTPUT_JSON}")
    cprint(CYAN,   f"  Saved → {OUTPUT_XLSX}")
    print_separator("═")
    print()

    return all_results


if __name__ == "__main__":
    input_file = sys.argv[1] if len(sys.argv) > 1 else INPUT_FILE
    process_batch(input_file)
