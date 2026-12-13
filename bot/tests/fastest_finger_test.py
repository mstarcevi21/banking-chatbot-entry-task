"""Scenario tests for the "Fastest Finger" prize game (Task 2).

Every test runs against the real Redis service, but in its own throw-away game
(game_id "test-<timestamp>-<name>"), so the real game configured in routes.yaml
is never touched. All test games are deleted at the end.

The action is called exactly the way the API calls it: the route is loaded
from routes.yaml and executed by core.actions.RouteActionRunner (a separate
Python process per call, JSON on stdin/stdout). The end-to-end part also runs
real messages through ChatEngine (semantic router + static route; no LLM call).

Run inside the API container (from the repository root on the host):

    docker compose exec -T api uv run python bot/tests/fastest_finger_test.py

Save a report on the host:

    docker compose exec -T api uv run python bot/tests/fastest_finger_test.py > bot/tests/results/fastest_finger.txt

Options:
    --skip-e2e     skip the ChatEngine part (needs Ollama embeddings)
    --parallel N   number of simultaneous entries in the concurrency test (default 20)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BOT_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BOT_DIR.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(BOT_DIR / "actions"))

import fastest_finger as ff  # noqa: E402
from core.actions import create_action_runner  # noqa: E402
from core.config_loader import load_bot_config  # noqa: E402
from core.models import ActionUserContext, ChatRuntimeContext  # noqa: E402

ENTRY_ROUTE = "fastest_finger_entry"
INFO_ROUTE = "fastest_finger_info"
EXPECTED_PRIZES = ["car", "laptop", "mobile_phone", "keychain", "keychain", "keychain"]
RUN_TAG = time.strftime("%Y%m%d%H%M%S")

results: list[tuple[str, bool, str]] = []
created_games: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> bool:
    results.append((name, bool(condition), detail))
    print(f"  [{'PASS' if condition else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not condition else ""))
    return bool(condition)


def new_game(name: str) -> str:
    game_id = f"test-{RUN_TAG}-{name}"
    created_games.append(game_id)
    return game_id


class Harness:
    """Runs a route's on_enter action through the real RouteActionRunner."""

    def __init__(self) -> None:
        self.config = load_bot_config(BOT_DIR)
        self.runner = create_action_runner(self.config)
        self.key_prefix = self.config.get_route(ENTRY_ROUTE).on_enter.config.get(
            "key_prefix", ff.DEFAULT_KEY_PREFIX
        )

    def route_for(self, route_id: str, game_id: str):
        route = self.config.get_route(route_id).model_copy(deep=True)
        route.on_enter.config["game_id"] = game_id
        # Parallel subprocesses start slowly in Docker on Windows/macOS; the
        # longer limit avoids false failures. The logic under test is the same.
        route.on_enter.timeout_seconds = 30
        return route

    def run(self, game_id: str, user_id=None, username=None, conversation="c1",
            route_id=ENTRY_ROUTE, message="I want to enter the prize game"):
        context = ChatRuntimeContext(
            conversation_id=conversation,
            user=ActionUserContext(
                user_id=user_id,
                username=username,
                is_anonymous=not (user_id or username),
            ),
        )
        return self.runner.run_on_enter(
            route=self.route_for(route_id, game_id),
            user_message=message,
            runtime_context=context,
        )


def outcome(result) -> str | None:
    return result.variables.get("outcome") if result else None


def show(label: str, result) -> None:
    print(f"    {label}: outcome={outcome(result)} rank={result.variables.get('rank')} "
          f"prize={result.variables.get('prize_code')}")
    print(f"      message: {result.assistant_message_override}")


def promises_prize(text: str | None) -> bool:
    text = (text or "").lower()
    return "you have won" in text or "your prize is" in text


# --- scenarios -----------------------------------------------------------------


def test_sequence(h: Harness) -> None:
    print("\n1) Required scenarios, one game, in order")
    game = new_game("sequence")
    client = ff.connect()

    r = h.run(game)
    show("anonymous user", r)
    check("anonymous user is rejected", outcome(r) == "anonymous_rejected" and r.ok)
    check("anonymous user gets the reason", "known" in (r.assistant_message_override or ""))
    check("anonymous attempt writes nothing to Redis", ff.prizes_awarded(client, h.key_prefix, game) == 0)

    r = h.run(game, user_id="u1", username="ana", conversation="c1")
    show("first known user (u1)", r)
    check("first user wins the car", outcome(r) == "won" and r.variables["rank"] == 1
          and r.variables["prize_code"] == "car")
    first_entry_id = r.variables.get("entry_id")

    r = h.run(game, user_id="u1", username="ana", conversation="c1")
    show("u1 again, same conversation", r)
    check("same user, same conversation -> already_entered with the original result",
          outcome(r) == "already_entered" and r.variables["rank"] == 1
          and r.variables["entry_id"] == first_entry_id and r.variables["prize_awarded"] is False)

    r = h.run(game, user_id="u1", username="ana", conversation="c2")
    show("u1 again, new conversation", r)
    check("same user, new conversation -> already_entered", outcome(r) == "already_entered"
          and r.variables["entry_id"] == first_entry_id)

    r = h.run(game, user_id=None, username="ana", conversation="c3")
    check("same user known only by username -> already_entered", outcome(r) == "already_entered")

    for number in range(2, 7):
        r = h.run(game, user_id=f"u{number}", username=f"user{number}", conversation=f"c{number}")
        show(f"user u{number}", r)
        check(f"user no. {number} gets prize {number} ({EXPECTED_PRIZES[number - 1]})",
              outcome(r) == "won" and r.variables["rank"] == number
              and r.variables["prize_code"] == EXPECTED_PRIZES[number - 1])

    r = h.run(game, user_id="u7", username="user7", conversation="c7")
    show("seventh user (u7)", r)
    check("seventh user -> exhausted", outcome(r) == "exhausted" and r.variables["prize_awarded"] is False)
    check("exhausted message does not promise a prize",
          "exhausted" in r.assistant_message_override and not promises_prize(r.assistant_message_override))

    r = h.run(game, user_id="u2", username="user2", conversation="c9")
    check("earlier winner after exhaustion still sees own prize",
          outcome(r) == "already_entered" and r.variables["prize_code"] == "laptop")

    winners = ff.list_winners(client, h.key_prefix, game)
    check("Redis holds exactly 6 winners", len(winners) == 6, f"got {len(winners)}")
    check("winners are in rank order 1..6 with the right prizes",
          [w["rank"] for w in winners] == list(range(1, 7))
          and [w["prize_code"] for w in winners] == EXPECTED_PRIZES)
    check("every winner is a different user", len({w["user_id"] for w in winners}) == 6)


def test_action_result_matches_redis(h: Harness) -> None:
    print("\n2) ActionResult matches the stored record")
    game = new_game("result")
    client = ff.connect()
    r = h.run(game, user_id="u42", username="marko")
    stored = ff.list_winners(client, h.key_prefix, game)[0]
    v = r.variables
    print("    variables:", json.dumps(v, ensure_ascii=False))
    check("ok=True and no error", r.ok and r.error is None)
    for field in ("outcome", "game_id", "rank", "prize_code", "prize_name", "entry_id",
                  "entered_at", "prizes_total", "entry_recorded", "prize_awarded", "processed_at"):
        check(f"variables contain '{field}'", field in v)
    check("rank / prize / entry_id / time equal the Redis record",
          (v["rank"], v["prize_code"], v["entry_id"], v["entered_at"])
          == (stored["rank"], stored["prize_code"], stored["entry_id"], stored["entered_at"]))
    check("game_id is the test game", v["game_id"] == game)
    check("message names the same prize as the variables", v["prize_name"] in r.assistant_message_override)
    check("user ID / username are not repeated in the result (rules, Art. 9)",
          "u42" not in json.dumps(v) and "marko" not in json.dumps(v)
          and "marko" not in (r.assistant_message_override or ""))


def test_concurrency(h: Harness, parallel: int) -> None:
    print(f"\n3) {parallel} different users enter at the same moment (separate processes)")
    game = new_game("parallel")
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        runs = list(pool.map(lambda i: h.run(game, user_id=f"p{i}", conversation=f"pc{i}"), range(parallel)))
    counts = Counter(outcome(r) for r in runs)
    print(f"    outcomes: {dict(counts)}")
    winners = [r.variables for r in runs if outcome(r) == "won"]
    check("exactly 6 winners", counts["won"] == 6, str(dict(counts)))
    check("all others get exhausted", counts["exhausted"] == parallel - 6, str(dict(counts)))
    check("ranks 1..6 each given once", sorted(w["rank"] for w in winners) == list(range(1, 7)))
    check("prize matches rank for every winner",
          all(w["prize_code"] == EXPECTED_PRIZES[w["rank"] - 1] for w in winners))

    print(f"\n4) The same user sends {parallel} entries at the same moment")
    game = new_game("same-user")
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        runs = list(pool.map(lambda i: h.run(game, user_id="twin", conversation=f"tc{i}"), range(parallel)))
    counts = Counter(outcome(r) for r in runs)
    print(f"    outcomes: {dict(counts)}")
    check("one win, all other entries already_entered",
          counts["won"] == 1 and counts["already_entered"] == parallel - 1, str(dict(counts)))
    check("Redis holds a single winner", ff.prizes_awarded(ff.connect(), h.key_prefix, game) == 1)

    print("\n5) Stress test of the Lua script: 300 entries from 200 users, 50 threads")
    game = new_game("stress")

    def enter(i: int):
        return ff.enter_game(ff.connect(), h.key_prefix, game, ff.DEFAULT_PRIZES, f"s{i % 200}", None)

    with ThreadPoolExecutor(max_workers=50) as pool:
        outcomes = Counter(o for o, _ in pool.map(enter, range(300)))
    winners = ff.list_winners(ff.connect(), h.key_prefix, game)
    print(f"    outcomes: {dict(outcomes)}")
    check("exactly 6 prizes, 6 different users, correct order",
          outcomes["won"] == 6 and len({w["user_id"] for w in winners}) == 6
          and [w["prize_code"] for w in winners] == EXPECTED_PRIZES)


def test_technical_error(h: Harness) -> None:
    print("\n6) Redis is unreachable")
    game = new_game("redis-down")
    saved = os.environ.get("REDIS_URL")
    os.environ["REDIS_URL"] = "redis://redis-does-not-exist:6379/0"
    try:
        r = h.run(game, user_id="u1", username="ana")
        info = h.run(game, user_id="u1", route_id=INFO_ROUTE)
    finally:
        if saved is None:
            os.environ.pop("REDIS_URL", None)
        else:
            os.environ["REDIS_URL"] = saved
    show("entry while Redis is down", r)
    check("ok=False with outcome=error", r.ok is False and outcome(r) == "error")
    check("error details are kept for diagnosis", bool(r.error))
    check("no prize in the variables", r.variables.get("prize_awarded") is False
          and "prize_code" not in r.variables)
    check("message says the entry is not confirmed and promises nothing",
          "not been confirmed" in r.assistant_message_override
          and not promises_prize(r.assistant_message_override))
    check("info route falls back to the static rules (no override)",
          info.ok is False and info.assistant_message_override is None)

    print("\n7) Action process fails before returning a result")
    route = h.config.get_route(ENTRY_ROUTE)
    check("static_response (fallback text) does not promise a prize",
          "not been confirmed" in route.static_response and not promises_prize(route.static_response))


def test_clear_intent(h: Harness) -> None:
    print("\n8) Only a clear wish to enter registers an entry (rules, Art. 5)")
    game = new_game("intent")
    client = ff.connect()
    not_entries = [
        ("How do I take part in the prize game?", "question_about_game"),
        ("What can I win in the Fastest Finger game?", "question_about_game"),
        ("Hi, is the giveaway still open?", "question_about_game"),
        ("Can anonymous users join the prize game?", "question_about_game"),
        ("I want to win a car", "game_not_mentioned"),
    ]
    for text, reason in not_entries:
        r = h.run(game, user_id="u1", message=text)
        print(f"    {text!r}: outcome={outcome(r)} intent_check={r.variables.get('intent_check')}")
        check(f"not an entry: {text!r}", outcome(r) == "clarification_needed"
              and r.variables.get("intent_check") == reason
              and not promises_prize(r.assistant_message_override))
    check("nothing was written to Redis", ff.prizes_awarded(client, h.key_prefix, game) == 0)
    entries = [
        "Sign me up for the Fastest Finger game",
        "Can you enter me in the prize game?",
        "Hello, I'd like to join the giveaway",
        "Could I join the prize game, please?",
    ]
    for number, text in enumerate(entries, start=1):
        r = h.run(game, user_id=f"i{number}", message=text)
        print(f"    {text!r}: outcome={outcome(r)}")
        check(f"clear entry: {text!r}", outcome(r) == "won" and r.variables["rank"] == number)


def test_info(h: Harness) -> None:
    print("\n9) Info route is read-only and shows live status")
    game = new_game("info")
    client = ff.connect()
    r = h.run(game, user_id="u1", route_id=INFO_ROUTE)
    check("info before any entry: 6 remaining", r.variables.get("prizes_remaining") == 6)
    check("info does not register an entry", ff.prizes_awarded(client, h.key_prefix, game) == 0)
    h.run(game, user_id="u1")
    r = h.run(game, user_id="u2", route_id=INFO_ROUTE)
    print(f"    status line: {r.llm_context}")
    check("info after one entry: 1 awarded, 5 remaining",
          r.variables.get("prizes_awarded") == 1 and r.variables.get("prizes_remaining") == 5)


def test_end_to_end(parallel_unused: int = 0) -> None:
    print("\n10) End to end through ChatEngine (router + route + action)")
    from core.chat_engine import ChatEngine

    engine = ChatEngine.from_bot_dir(str(BOT_DIR))
    game = new_game("e2e")
    for route_id in (ENTRY_ROUTE, INFO_ROUTE):
        engine.config.get_route(route_id).on_enter.config["game_id"] = game

    def say(text: str, user_id: str | None, conversation: str):
        ctx = ChatRuntimeContext(
            conversation_id=conversation,
            user=ActionUserContext(user_id=user_id, is_anonymous=user_id is None),
        )
        response = engine.chat(text, ctx)
        out = outcome(response.action_result)
        print(f"    [{user_id or 'anonymous'}] {text!r} -> {response.route_id} "
              f"({response.confidence:.3f}) outcome={out}")
        return response

    r = say("I would like to enter the Fastest Finger prize game", None, "e1")
    check("anonymous entry request -> entry route, rejected",
          r.route_id == ENTRY_ROUTE and outcome(r.action_result) == "anonymous_rejected")
    r = say("Sign me up for the prize game please", "e2e-user", "e2")
    check("known user -> entry route, wins the car",
          r.route_id == ENTRY_ROUTE and outcome(r.action_result) == "won" and "passenger car" in r.answer)
    r = say("What prizes can I win in the prize game?", "e2e-other", "e3")
    check("question about prizes -> info route, no entry",
          r.route_id == INFO_ROUTE and ff.prizes_awarded(ff.connect(), "fastest_finger", game) == 1)
    r = say("How do I take part in the prize game?", "e2e-asker", "e4")
    check("'How do I take part...' does not register an entry, whichever route it reaches",
          ff.prizes_awarded(ff.connect(), "fastest_finger", game) == 1)
    r = say("I want to win a car", "e2e-dreamer", "e5")
    check("'I want to win a car' does not register an entry",
          ff.prizes_awarded(ff.connect(), "fastest_finger", game) == 1)
    r = say("What is the monthly fee for a current account?", "e2e-user", "e2")
    check("unrelated question still goes to account_fees", r.route_id == "account_fees")
    r = say("I lost my card", "e2e-user", "e2")
    check("unrelated question still goes to card_blocking", r.route_id == "card_blocking")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skip-e2e", action="store_true")
    parser.add_argument("--parallel", type=int, default=20)
    args = parser.parse_args()

    print("Fastest Finger prize game - scenario tests")
    print(f"Run: {time.strftime('%Y-%m-%d %H:%M:%S')}  REDIS_URL={os.getenv('REDIS_URL', 'redis://localhost:6379/0')}")

    h = Harness()
    try:
        test_sequence(h)
        test_action_result_matches_redis(h)
        test_concurrency(h, args.parallel)
        test_technical_error(h)
        test_clear_intent(h)
        test_info(h)
        if not args.skip_e2e:
            test_end_to_end()
    finally:
        client = ff.connect()
        for game in created_games:
            ff.reset_game(client, h.key_prefix, game)
        print(f"\nCleaned up {len(created_games)} test games.")

    failed = [name for name, ok, _ in results if not ok]
    print(f"\nSUMMARY: {len(results) - len(failed)}/{len(results)} checks passed")
    for name in failed:
        print(f"  FAILED: {name}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
