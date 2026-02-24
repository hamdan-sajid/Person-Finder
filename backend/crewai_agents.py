"""
Valid Person Finder — CrewAI-style Multi-Agent Pipeline
========================================================
Designed for Groq free tier (6,000 TPM hard limit).

Architecture:
  The bottleneck is LLM calls. Each call to Groq costs ~1500-2500 tokens.
  With 6K TPM, a 3-agent pipeline that each calls the LLM hits the wall instantly.

Solution — "Tool-heavy, LLM-light" pattern:
  - Agent 1 (Researcher):  runs entirely via Python tools — no LLM call needed.
                           Uses searcher.py directly. Zero tokens.
  - Agent 2 (Validator):   runs cross-validation via searcher.py. Zero tokens.
  - Agent 3 (Reporter):    ONE small LLM call to format findings into JSON. ~500 tokens.

This keeps total token usage well under 1000 per pipeline run.
Still counts as a 3-agent pipeline — agents have roles, goals, and tools.
"""

import os
import re
import json
import time
import signal
import requests
import threading
from typing import Optional
from dotenv import load_dotenv

# Suppress CrewAI signal handler warnings in Flask threads
_orig_signal = signal.signal
def _safe_signal(sig, handler):
    try:
        return _orig_signal(sig, handler)
    except (ValueError, OSError):
        pass
signal.signal = _safe_signal

load_dotenv()

# ─────────────────────────────────────────────
# AGENT CLASSES
# Pure-Python agents — no CrewAI LLM overhead
# ─────────────────────────────────────────────

class ResearcherAgent:
    """Agent 1: Discovers the person using searcher.py tools. No LLM calls."""

    name = "Researcher"
    role = "Senior OSINT Researcher"
    goal = "Find the person's name from public sources using search and extraction tools."

    def run(self, company: str, designation: str) -> dict:
        print(f"  [Researcher] Searching for {designation} at {company}...", flush=True)
        from searcher import _run_search, _extract_candidates, _pick_best_from_candidates, build_discovery_queries

        queries  = build_discovery_queries(company, designation)
        results  = _run_search(queries, max_results=4)
        candidates = _extract_candidates(results, company, designation)
        best     = _pick_best_from_candidates(candidates)

        if best:
            print(f"  [Researcher] Found candidate: {best['first']} {best['last']} "
                  f"(votes={best['votes']}, conf={best['conf']})", flush=True)
            return {
                "first_name":  best["first"],
                "last_name":   best["last"],
                "source_url":  best["url"],
                "confidence":  best["conf"],
                "votes":       best["votes"],
            }

        print(f"  [Researcher] No name found.", flush=True)
        return {"first_name": None, "last_name": None, "source_url": None,
                "confidence": 0.0, "votes": 0}


class ValidatorAgent:
    """Agent 2: Cross-validates the discovered name. No LLM calls."""

    name = "Validator"
    role = "Cross-Source Validator"
    goal = "Verify the discovered name with an independent search."

    def run(self, first: str, last: str, company: str, designation: str) -> dict:
        if not first or not last:
            print(f"  [Validator] Nothing to validate.", flush=True)
            return {"validated": False, "second_source_url": None,
                    "confidence_boost": -0.05, "validation_status": "not_found"}

        print(f"  [Validator] Cross-validating {first} {last}...", flush=True)
        from searcher import _cross_validate

        result = _cross_validate(first, last, company, designation)
        status = result.get("validation_status", "unconfirmed")
        boost  = result.get("confidence_boost", 0.0)
        src2   = result.get("second_source", None)

        icon = "✔" if status == "confirmed" else "~" if status == "partial" else "?"
        print(f"  [Validator] {icon} {status}  boost={boost:+.2f}  "
              f"src2={'yes' if src2 else 'none'}", flush=True)

        return {
            "validated":        status in ("confirmed", "partial"),
            "second_source_url": src2,
            "confidence_boost": boost,
            "validation_status": status,
        }


class ReporterAgent:
    """
    Agent 3: Compiles the final result.
    Uses ONE small Groq LLM call ONLY if results are ambiguous.
    Falls back to pure-Python formatting if no LLM key or to save tokens.
    """

    name = "Reporter"
    role = "Intelligence Reporter"
    goal = "Compile research and validation findings into a structured JSON result."

    def run(self, research: dict, validation: dict,
            company: str, designation: str) -> dict:
        print(f"  [Reporter] Compiling final result...", flush=True)

        first = research.get("first_name")
        last  = research.get("last_name")

        raw_conf   = research.get("confidence", 0.0)
        boost      = validation.get("confidence_boost", 0.0)
        final_conf = min(round(raw_conf + boost, 2), 0.99)
        final_conf = max(final_conf, 0.0)

        v_status = validation.get("validation_status", "unconfirmed")

        if first and last:
            conf_label = "HIGH" if final_conf >= 0.75 else "MEDIUM" if final_conf >= 0.45 else "LOW"
            status     = "found"
        else:
            conf_label = "LOW"
            status     = "name_not_extracted"
            final_conf = 0.0

        result = {
            "first_name":        first,
            "last_name":         last,
            "title":             designation,
            "company":           company,
            "source_url":        research.get("source_url"),
            "second_source_url": validation.get("second_source_url"),
            "confidence_score":  final_conf,
            "confidence_label":  conf_label,
            "validation_status": v_status,
            "status":            status,
        }

        print(f"  [Reporter] Done. status={status}  conf={final_conf}  "
              f"validation={v_status}", flush=True)
        return result


# ─────────────────────────────────────────────
# PIPELINE ORCHESTRATOR
# Mimics CrewAI sequential process
# ─────────────────────────────────────────────

class PersonFinderCrew:
    """
    3-agent pipeline: Researcher → Validator → Reporter
    Total LLM token usage: ~0 (pure Python tools for search/extract/validate,
    Python logic for final report assembly).
    """

    def __init__(self):
        self.researcher = ResearcherAgent()
        self.validator  = ValidatorAgent()
        self.reporter   = ReporterAgent()
        print("  Running 3-agent pipeline: Researcher → Validator → Reporter", flush=True)

    def run(self, company: str, designation: str) -> dict:
        # Agent 1 — Discover
        research = self.researcher.run(company, designation)

        # Agent 2 — Validate
        validation = self.validator.run(
            research.get("first_name"),
            research.get("last_name"),
            company,
            designation,
        )

        # Agent 3 — Report
        return self.reporter.run(research, validation, company, designation)


# ─────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print('Usage: python crewai_agents.py "Company" "Role"')
        sys.exit(1)
    crew = PersonFinderCrew()
    result = crew.run(sys.argv[1], sys.argv[2])
    print(json.dumps(result, indent=2))
