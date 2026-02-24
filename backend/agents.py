"""
Valid Person Finder - Agentic Layer (Bonus)
Multi-agent pipeline: Researcher → Validator → Reporter
"""
import time
from searcher import search_person, build_queries, extract_name_from_text, fetch_page_text
try:
    from ddgs import DDGS
except ImportError:
    from duckduckgo_search import DDGS
from typing import Optional


class ResearcherAgent:
    """Searches for person using multiple query strategies."""

    def run(self, company: str, designation: str) -> dict:
        print(f"[Researcher] Searching: {company} | {designation}")
        result = search_person(company, designation)
        result["_queries"] = build_queries(company, designation)
        return result


class ValidatorAgent:
    """Cross-validates found name against a second source."""

    def run(self, research_result: dict) -> dict:
        first = research_result.get("first_name")
        last = research_result.get("last_name")
        company = research_result.get("company", "")
        designation = research_result.get("title", "")

        if not first or not last:
            research_result["validation"] = "skipped_no_name"
            return research_result

        # Cross-validate: search full name + company
        validation_query = f'"{first} {last}" "{company}"'
        confirmed = False
        second_source = None

        with DDGS() as ddgs:
            try:
                time.sleep(0.5)
                vresults = list(ddgs.text(validation_query, max_results=5))
                for vr in vresults:
                    snippet = vr.get("body", "") + " " + vr.get("title", "")
                    if first.lower() in snippet.lower() and last.lower() in snippet.lower():
                        if company.lower() in snippet.lower():
                            confirmed = True
                            second_source = vr.get("href")
                            break
            except Exception:
                pass

        if confirmed:
            research_result["confidence_score"] = min(research_result.get("confidence_score", 0.5) + 0.15, 0.99)
            research_result["validation"] = "confirmed"
            research_result["second_source_url"] = second_source
        else:
            research_result["confidence_score"] = max(research_result.get("confidence_score", 0.5) - 0.1, 0.0)
            research_result["validation"] = "unconfirmed"

        return research_result


class ReporterAgent:
    """Formats the final structured output."""

    def run(self, validated_result: dict) -> dict:
        conf = validated_result.get("confidence_score", 0)
        if conf >= 0.8:
            confidence_label = "HIGH"
        elif conf >= 0.5:
            confidence_label = "MEDIUM"
        else:
            confidence_label = "LOW"

        return {
            "first_name": validated_result.get("first_name"),
            "last_name": validated_result.get("last_name"),
            "title": validated_result.get("title"),
            "company": validated_result.get("company"),
            "source_url": validated_result.get("source_url"),
            "second_source_url": validated_result.get("second_source_url"),
            "confidence_score": validated_result.get("confidence_score", 0.0),
            "confidence_label": confidence_label,
            "validation_status": validated_result.get("validation", "unknown"),
            "status": validated_result.get("status", "unknown"),
        }


class PersonFinderPipeline:
    """Orchestrates the multi-agent pipeline."""

    def __init__(self):
        self.researcher = ResearcherAgent()
        self.validator = ValidatorAgent()
        self.reporter = ReporterAgent()

    def run(self, company: str, designation: str) -> dict:
        # Step 1: Research
        research = self.researcher.run(company, designation)

        # Step 2: If weak result, refine query
        if research.get("status") == "no_results" or not research.get("first_name"):
            print("[Researcher] Initial search weak, refining...")
            # Try broader query
            refined = search_person(company, designation.split("&")[0].strip())
            if refined.get("first_name"):
                research = refined

        # Step 3: Validate
        validated = self.validator.run(research)

        # Step 4: Report
        final = self.reporter.run(validated)
        return final


if __name__ == "__main__":
    pipeline = PersonFinderPipeline()
    test_cases = [
        ("Facebook", "CEO"),
        ("Tesla", "CEO"),
        ("Lions Sports Travel", "CEO"),
    ]
    for company, designation in test_cases:
        result = pipeline.run(company, designation)
        print(result)
        print()
