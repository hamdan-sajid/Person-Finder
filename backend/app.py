"""
Valid Person Finder - Flask API
Endpoints:
  POST /api/search          - Single search (basic pipeline)
  POST /api/search/agentic  - Single search (CrewAI multi-agent pipeline)
  POST /api/batch           - Batch process Test_data.xlsx (basic pipeline)
  POST /api/batch/agentic   - Batch process Test_data.xlsx (CrewAI pipeline)
  GET  /api/health          - Health check
"""
import os
import time
from flask import Flask, request, jsonify
from flask_cors import CORS
from searcher import search_person
import openpyxl

# Absolute path to the Excel test data file in the project root
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST_DATA_PATH = os.path.join(BASE_DIR, "Test data.xlsx")

app = Flask(__name__)
CORS(app)

_crew_pipeline = None
_pipeline_lock = __import__('threading').Lock()

def get_crew_pipeline():
    """Thread-safe lazy initialization of CrewAI pipeline."""
    global _crew_pipeline
    if _crew_pipeline is None:
        with _pipeline_lock:
            if _crew_pipeline is None:
                # Patch signal module before crewai imports to suppress thread warnings
                import signal as _signal
                _orig = _signal.signal
                def _safe(sig, handler):
                    try: return _orig(sig, handler)
                    except (ValueError, OSError): pass
                _signal.signal = _safe
                from crewai_agents import PersonFinderCrew
                _signal.signal = _orig  # restore after import
                _crew_pipeline = PersonFinderCrew()
    return _crew_pipeline


# ── Terminal colors ────────────────────────────────────────────────────────────
GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RESET  = "\033[0m"

def log(color, msg):
    print(f"{color}{msg}{RESET}", flush=True)

def log_separator(char="─", width=65):
    print(DIM + char * width + RESET, flush=True)

def log_batch_row(i, total, company, designation, result, elapsed):
    """Print a single batch row result to the terminal."""
    first  = result.get("first_name")
    last   = result.get("last_name")
    conf   = result.get("confidence_score", 0.0)
    status = result.get("status", "")
    source = result.get("source_url", "")

    log_separator()
    print(f"  {DIM}[{i}/{total}]{RESET}  {BOLD}{company}{RESET}", flush=True)
    print(f"         Role: {DIM}{designation}{RESET}", flush=True)

    if first and last:
        conf_pct    = f"{int(conf * 100)}%"
        conf_color  = GREEN if conf >= 0.75 else YELLOW if conf >= 0.45 else RED
        vstatus     = result.get("validation_status", "unconfirmed")
        v_color     = GREEN if vstatus == "confirmed" else YELLOW if vstatus == "partial" else RED
        v_icon      = "✔ confirmed" if vstatus == "confirmed" else "~ partial" if vstatus == "partial" else "? unconfirmed"
        second_src  = result.get("second_source_url", "")
        print(
            f"         {GREEN}✓  {BOLD}{first} {last}{RESET}"
            f"  {conf_color}[{conf_pct}]{RESET}"
            f"  {v_color}[{v_icon}]{RESET}"
            f"  {DIM}({elapsed:.1f}s){RESET}",
            flush=True
        )
        if source:
            src_display = source if len(source) <= 60 else source[:57] + "..."
            print(f"         {DIM}↗  source 1: {src_display}{RESET}", flush=True)
        if second_src:
            src2_display = second_src if len(second_src) <= 60 else second_src[:57] + "..."
            print(f"         {DIM}↗  source 2: {src2_display}{RESET}", flush=True)
    else:
        label = "no results" if status == "no_results" else "name not extracted"
        print(f"         {YELLOW}–  Not found  {DIM}({label}, {elapsed:.1f}s){RESET}", flush=True)


def run_batch(rows, search_fn):
    """
    Shared batch logic used by both /api/batch endpoints.
    Prints live terminal feedback and returns list of results.
    """
    data_rows = [r for r in rows[1:] if (r[0] or r[1])]
    total = len(data_rows)
    results = []
    found_count = 0
    batch_start = time.time()

    print(flush=True)
    log_separator("═")
    log(BOLD, "  Batch Processing Started")
    log_separator("═")
    log(CYAN, f"  Records to process: {total}")
    log_separator("═")

    for i, row in enumerate(data_rows, start=1):
        designation = str(row[0] or "").strip()
        company     = str(row[1] or "").strip()
        if not company or not designation:
            continue

        row_start = time.time()
        result = search_fn(company, designation)
        elapsed = time.time() - row_start

        log_batch_row(i, total, company, designation, result, elapsed)
        results.append(result)

        if result.get("first_name"):
            found_count += 1

    total_time = time.time() - batch_start

    # Summary
    not_found = total - found_count
    print(flush=True)
    log_separator("═")
    log(BOLD, "  BATCH COMPLETE")
    log_separator("═")
    log(GREEN,  f"  ✓  Found       : {found_count}/{total}")
    log(YELLOW, f"  –  Not found   : {not_found}/{total}")
    log(CYAN,   f"  ⏱  Total time  : {total_time:.1f}s  ({total_time/total:.1f}s avg/record)")
    log_separator("═")
    print(flush=True)

    return results


# ── Routes ─────────────────────────────────────────────────────────────────────

@app.route("/api/search", methods=["POST"])
def search():
    data = request.get_json()
    company     = data.get("company", "").strip()
    designation = data.get("designation", "").strip()
    if not company or not designation:
        return jsonify({"error": "company and designation are required"}), 400

    log(CYAN, f"\n  → Search request: {BOLD}{company}{RESET}{CYAN} | {designation}{RESET}")
    start = time.time()
    result = search_person(company, designation)
    elapsed = time.time() - start

    first = result.get("first_name")
    last  = result.get("last_name")
    conf  = result.get("confidence_score", 0.0)

    if first and last:
        conf_color = GREEN if conf >= 0.75 else YELLOW if conf >= 0.45 else RED
        vstatus = result.get("validation_status", "")
        v_icon = "✔" if vstatus == "confirmed" else "~" if vstatus == "partial" else "?"
        log(GREEN, f"  ✓  {BOLD}{first} {last}{RESET}  {conf_color}[{int(conf*100)}%]{RESET}  {DIM}validation:{vstatus} ({v_icon})  ({elapsed:.1f}s){RESET}")
        if result.get("second_source_url"):
            log(DIM, f"     2nd source: {result['second_source_url'][:70]}")
    else:
        log(YELLOW, f"  –  Not found  {DIM}({result.get('status')}, {elapsed:.1f}s){RESET}")

    return jsonify(result)


@app.route("/api/batch", methods=["POST"])
def batch_search():
    xlsx_path = TEST_DATA_PATH
    if not os.path.exists(xlsx_path):
        log(RED, "  ✗  Test data file not found")
        return jsonify({"error": "Test data file not found"}), 404

    wb   = openpyxl.load_workbook(xlsx_path)
    rows = list(wb.active.iter_rows(values_only=True))
    results = run_batch(rows, search_person)
    return jsonify({"results": results, "count": len(results)})


@app.route("/api/search/agentic", methods=["POST"])
def agentic_search():
    data = request.get_json()
    company     = data.get("company", "").strip()
    designation = data.get("designation", "").strip()
    if not company or not designation:
        return jsonify({"error": "company and designation are required"}), 400
    if not os.getenv("GROQ_API_KEY") and not os.getenv("ANTHROPIC_API_KEY") and not os.getenv("OPENAI_API_KEY"):
        return jsonify({"error": "Agentic mode requires ANTHROPIC_API_KEY or OPENAI_API_KEY in .env"}), 503

    log(CYAN, f"\n  → CrewAI request: {BOLD}{company}{RESET}{CYAN} | {designation}{RESET}")
    log(DIM,  "    Running 3-agent pipeline: Researcher → Validator → Reporter")
    start = time.time()
    try:
        pipeline = get_crew_pipeline()
        result   = pipeline.run(company, designation)
        result["mode"] = "crewai_agentic"
        elapsed  = time.time() - start

        first = result.get("first_name")
        last  = result.get("last_name")
        conf  = result.get("confidence_score", 0.0)
        if first and last:
            conf_color = GREEN if conf >= 0.75 else YELLOW if conf >= 0.45 else RED
            log(GREEN, f"  ✓  {BOLD}{first} {last}{RESET}  {conf_color}[{int(conf*100)}%]{RESET}  {DIM}({elapsed:.1f}s){RESET}")
        else:
            log(YELLOW, f"  –  Not found  {DIM}({elapsed:.1f}s){RESET}")

        return jsonify(result)
    except Exception as e:
        log(RED, f"  ✗  CrewAI error: {e}")
        return jsonify({"error": str(e), "mode": "crewai_agentic"}), 500


@app.route("/api/batch/agentic", methods=["POST"])
def agentic_batch():
    if not os.getenv("GROQ_API_KEY") and not os.getenv("ANTHROPIC_API_KEY") and not os.getenv("OPENAI_API_KEY"):
        return jsonify({"error": "Agentic mode requires ANTHROPIC_API_KEY or OPENAI_API_KEY in .env"}), 503

    xlsx_path = TEST_DATA_PATH
    if not os.path.exists(xlsx_path):
        log(RED, "  ✗  Test data file not found")
        return jsonify({"error": "Test data file not found"}), 404

    try:
        pipeline = get_crew_pipeline()
        wb   = openpyxl.load_workbook(xlsx_path)
        rows = list(wb.active.iter_rows(values_only=True))

        def agentic_search_fn(company, designation):
            r = pipeline.run(company, designation)
            r["mode"] = "crewai_agentic"
            return r

        results = run_batch(rows, agentic_search_fn)
        return jsonify({"results": results, "count": len(results), "mode": "crewai_agentic"})
    except Exception as e:
        log(RED, f"  ✗  Batch error: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/health", methods=["GET"])
def health():
    has_anthropic = bool(os.getenv("ANTHROPIC_API_KEY"))
    has_openai    = bool(os.getenv("OPENAI_API_KEY"))
    return jsonify({
        "status": "ok",
        "agentic_mode_available": has_anthropic or has_openai,
        "llm_provider": "anthropic" if has_anthropic else ("openai" if has_openai else "none"),
    })


if __name__ == "__main__":
    log_separator("═")
    log(BOLD, "  Valid Person Finder — API Server")
    log_separator("═")
    log(CYAN, "  Listening on http://localhost:5000")
    log(CYAN, "  Single search : POST /api/search")
    log(CYAN, "  Batch         : POST /api/batch")
    log(CYAN, "  CrewAI search : POST /api/search/agentic")
    log(CYAN, "  CrewAI batch  : POST /api/batch/agentic")
    log_separator("═")
    print()
    app.run(debug=False, port=5000)
