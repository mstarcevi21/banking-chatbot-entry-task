"""Routing evaluation for the banking chatbot.

Runs every test case from route_cases.yaml through the same semantic router
the API uses (same config, same embeddings model, same threshold) and reports,
per message: the expected route, the selected route, the similarity score and
the closest competing route. It does not call the LLM, so it is fast and
deterministic for a given routes.yaml.

Run inside the API container (from the repository root on the host):

    docker compose exec -T api uv run python bot/tests/eval_routes.py

Save a report on the host (redirect happens on the host side):

    docker compose exec -T api uv run python bot/tests/eval_routes.py > bot/tests/results/baseline.txt

Optional arguments:
    --cases PATH   use another cases file (default: route_cases.yaml next to this script)
    --group NAME   evaluate only cases from one group (e.g. baseline, account_fees)
    --fails-only   print only failing cases in the detailed table
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import yaml

BOT_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BOT_DIR.parent
sys.path.insert(0, str(PROJECT_ROOT))

from core.config_loader import load_bot_config  # noqa: E402
from core.semantic_router import SemanticRouter  # noqa: E402

# A winning score this close to the runner-up route is reported as ambiguous.
AMBIGUITY_MARGIN = 0.03


def load_cases(path: Path, group: str | None) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}

    cases = []
    for case in data.get("cases", []):
        if not case.get("text") or not case.get("expected"):
            raise ValueError(f"Every case needs 'text' and 'expected': {case}")
        case.setdefault("group", "baseline")
        case.setdefault("lang", "en")
        # "expected" may be a single route id or a list of equally acceptable
        # route ids (used where two routes intentionally share the same fact).
        expected = case["expected"]
        case["accepted"] = list(expected) if isinstance(expected, list) else [expected]
        case["expected"] = " | ".join(case["accepted"])
        if group is None or case["group"] == group:
            cases.append(case)
    return cases


def evaluate(router: SemanticRouter, cases: list[dict]) -> list[dict]:
    texts = [case["text"] for case in cases]
    raw = np.array(router.embedding_client.embed_texts(texts), dtype=np.float32)

    route_ids = [example.route_id for example in router.examples]
    results = []

    for case, vector in zip(cases, raw):
        norm = np.linalg.norm(vector)
        query = vector / norm if norm else vector
        scores = router.example_embeddings @ query

        # Best score per route (the router itself picks the single best example).
        best_per_route: dict[str, float] = {}
        best_example_per_route: dict[str, str] = {}
        for index, route_id in enumerate(route_ids):
            score = float(scores[index])
            if score > best_per_route.get(route_id, -1.0):
                best_per_route[route_id] = score
                best_example_per_route[route_id] = router.examples[index].example

        ranked = sorted(best_per_route.items(), key=lambda item: item[1], reverse=True)
        top_route, top_score = ranked[0]
        runner_route, runner_score = ranked[1] if len(ranked) > 1 else (None, 0.0)

        selected = top_route if top_score >= router.threshold else router.fallback_route_id

        results.append(
            {
                **case,
                "selected": selected,
                "score": top_score,
                "nearest_route": top_route,
                "matched_example": best_example_per_route[top_route],
                "runner_up": runner_route,
                "runner_up_score": runner_score,
                "margin": top_score - runner_score,
                "passed": selected in case["accepted"],
            }
        )
    return results


def print_report(results: list[dict], threshold: float, fails_only: bool) -> None:
    print(f"Routing evaluation | threshold = {threshold:.2f} | cases = {len(results)}")
    print("=" * 100)

    rows = [r for r in results if not r["passed"]] if fails_only else results
    for r in rows:
        status = "PASS" if r["passed"] else "FAIL"
        flags = []
        if r["selected"] != "fallback" and r["margin"] < AMBIGUITY_MARGIN:
            flags.append("AMBIGUOUS")
        if abs(r["score"] - threshold) < AMBIGUITY_MARGIN:
            flags.append("NEAR-THRESHOLD")
        flag_text = f" [{', '.join(flags)}]" if flags else ""

        print(f"{status} [{r['group']}/{r['lang']}] {r['text']}{flag_text}")
        print(f"     expected: {r['expected']:<22} selected: {r['selected']:<22} score: {r['score']:.3f}")
        print(f"     nearest example: {r['matched_example']!r} ({r['nearest_route']})")
        print(f"     runner-up: {r['runner_up']} ({r['runner_up_score']:.3f}), margin {r['margin']:.3f}")
        if r.get("note"):
            print(f"     note: {r['note']}")
        print()

    print("=" * 100)
    print("Summary by expected route")
    by_route: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        by_route[r["expected"]].append(r)
    for route_id in sorted(by_route):
        items = by_route[route_id]
        passed = sum(item["passed"] for item in items)
        print(f"  {route_id:<24} {passed:>3}/{len(items):<3} passed")

    for title, key in (("Summary by group", "group"), ("Summary by language", "lang")):
        print()
        print(title)
        buckets: dict[str, list[dict]] = defaultdict(list)
        for r in results:
            buckets[r[key]].append(r)
        for name in sorted(buckets):
            items = buckets[name]
            passed = sum(item["passed"] for item in items)
            print(f"  {name:<24} {passed:>3}/{len(items):<3} passed")

    total_passed = sum(r["passed"] for r in results)
    print()
    print(f"TOTAL: {total_passed}/{len(results)} passed ({100 * total_passed / max(len(results), 1):.0f} %)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cases", type=Path, default=Path(__file__).with_name("route_cases.yaml"))
    parser.add_argument("--group", default=None)
    parser.add_argument("--fails-only", action="store_true")
    args = parser.parse_args()

    config = load_bot_config(str(BOT_DIR))
    router = SemanticRouter.from_config(config)

    known_routes = {route.id for route in config.routes} | {config.fallback.id}
    cases = load_cases(args.cases, args.group)
    unknown = sorted({route for c in cases for route in c["accepted"]} - known_routes)
    if unknown:
        print(f"Warning: cases expect routes that are not in routes.yaml: {unknown}", file=sys.stderr)

    results = evaluate(router, cases)
    print_report(results, router.threshold, args.fails_only)
    return 0


if __name__ == "__main__":
    sys.exit(main())
