#!/usr/bin/env python3
"""Automated AI evaluation harness for TravelBuddy AI.

Usage:
  python evals/run_evals.py --mode offline --min-score 95
  python evals/run_evals.py --mode live --min-score 80
"""

import argparse
import json
from pathlib import Path
import sys
import time
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def run_offline_evals(dataset: dict[str, Any]) -> list[dict[str, Any]]:
    from backend import classify_intent, parse_budget_from_answer
    from tools.flight_tool import parse_route

    results: list[dict[str, Any]] = []

    # 1. Route & IATA extraction evals
    for case in dataset.get("route_cases", []):
        dep, arr = parse_route(case["query"])
        passed = dep == case["expected_dep"] and arr == case["expected_arr"]
        results.append(
            {
                "suite": "route_extraction",
                "id": case["id"],
                "passed": passed,
                "detail": f"got=({dep}, {arr}) expected=({case['expected_dep']}, {case['expected_arr']})",
            }
        )

    # 2. Multi-turn intent classification evals
    for case in dataset.get("intent_cases", []):
        intent = classify_intent(case["query"], case["has_existing_plan"])
        passed = intent == case["expected_intent"]
        results.append(
            {
                "suite": "intent_routing",
                "id": case["id"],
                "passed": passed,
                "detail": f"got={intent} expected={case['expected_intent']}",
            }
        )

    # 3. Structured budget parser evals
    valid_md = (
        "## Trip Summary\nGreat trip!\n\n"
        "```budget-json\n"
        '{"currency": "USD", "target_budget": 1500, "total_estimated": 1350, '
        '"items": [{"category": "Flights", "amount": 600, "notes": "Round-trip"}, '
        '{"category": "Hotels", "amount": 750, "notes": "5 nights"}]}\n'
        "```"
    )
    clean_md, budget = parse_budget_from_answer(valid_md)
    results.append(
        {
            "suite": "budget_parser",
            "id": "budget-01-valid",
            "passed": (
                "```budget-json" not in clean_md
                and budget is not None
                and budget["total_estimated"] == 1350
                and len(budget["items"]) == 2
            ),
            "detail": f"clean_has_fence={'```budget-json' in clean_md}, parsed={budget is not None}",
        }
    )

    broken_md = "## Trip Summary\nNice trip!\n```budget-json\n{not valid json}\n```"
    clean_broken, broken_budget = parse_budget_from_answer(broken_md)
    results.append(
        {
            "suite": "budget_parser",
            "id": "budget-02-graceful-fallback",
            "passed": "```budget-json" not in clean_broken and broken_budget is None,
            "detail": f"fallback_none={broken_budget is None}",
        }
    )

    return results


def run_live_evals(dataset: dict[str, Any]) -> list[dict[str, Any]]:
    from backend import close_travel_graph, run_travel_agent

    results: list[dict[str, Any]] = []
    try:
        for case in dataset.get("live_cases", []):
            start = time.perf_counter()
            output = run_travel_agent(
                user_input=case["query"],
                thread_id=f"eval_{case['id']}_{int(time.time())}",
            )
            elapsed = round(time.perf_counter() - start, 2)
            answer_lower = (output.get("answer") or "").lower()

            missing_sections = [
                sec
                for sec in case.get("required_sections", [])
                if sec.lower() not in answer_lower
            ]
            has_budget = output.get("budget_breakdown") is not None
            budget_ok = (not case.get("expect_budget_json")) or has_budget
            latency_ok = elapsed <= case.get("max_latency_s", 30)

            passed = (not missing_sections) and budget_ok and latency_ok
            results.append(
                {
                    "suite": "live_e2e",
                    "id": case["id"],
                    "passed": passed,
                    "detail": (
                        f"latency={elapsed}s missing_sections={missing_sections} "
                        f"budget_json={has_budget}"
                    ),
                }
            )
    finally:
        close_travel_graph()

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Run TravelBuddy AI evaluations")
    parser.add_argument(
        "--mode",
        choices=["offline", "live"],
        default="offline",
        help="Evaluation mode: offline (no API keys) or live (end-to-end LLM + DB)",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=95.0,
        help="Minimum passing percentage (0-100)",
    )
    parser.add_argument(
        "--report",
        type=str,
        default="",
        help="Optional path to write JSON evaluation report",
    )
    args = parser.parse_args()

    dataset_path = Path(__file__).resolve().parent / "golden_dataset.json"
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))

    if args.mode == "offline":
        results = run_offline_evals(dataset)
    else:
        results = run_live_evals(dataset)

    total = len(results)
    passed_count = sum(1 for r in results if r["passed"])
    score = round((passed_count / total) * 100, 2) if total else 0.0

    print(f"\n=== TravelBuddy AI Eval Report ({args.mode.upper()}) ===")
    for r in results:
        mark = "PASS" if r["passed"] else "FAIL"
        print(f"  [{mark}] {r['suite']}::{r['id']} — {r['detail']}")
    print(f"---------------------------------------------")
    print(f"Score: {passed_count}/{total} ({score:.2f}%) | Threshold: {args.min_score:.2f}%\n")

    if args.report:
        report_payload = {
            "mode": args.mode,
            "total": total,
            "passed": passed_count,
            "score": score,
            "threshold": args.min_score,
            "results": results,
        }
        Path(args.report).write_text(
            json.dumps(report_payload, indent=2), encoding="utf-8"
        )

    return 0 if score >= args.min_score else 1


if __name__ == "__main__":
    raise SystemExit(main())
