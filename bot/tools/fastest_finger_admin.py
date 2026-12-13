"""Organiser tool for the "Fastest Finger" prize game.

Reads game_id and key_prefix from the fastest_finger_entry route in
routes.yaml unless --game-id / --key-prefix are given.

Run inside the API container (from the repository root on the host):

    docker compose exec -T api uv run python bot/tools/fastest_finger_admin.py status
    docker compose exec -T api uv run python bot/tools/fastest_finger_admin.py winners
    docker compose exec -T api uv run python bot/tools/fastest_finger_admin.py winners --json
    docker compose exec -T api uv run python bot/tools/fastest_finger_admin.py reset --confirm <game_id>

"winners" lists the valid entries in the order Redis accepted them (the
official result after the game ends). "reset" deletes one game's data and
needs the game ID typed again as confirmation. To run a new game while keeping
the old results, change game_id in routes.yaml instead of resetting.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BOT_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BOT_DIR.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(BOT_DIR / "actions"))

import fastest_finger as ff  # noqa: E402
from core.config_loader import load_bot_config  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Fastest Finger prize game admin tool")
    parser.add_argument("command", choices=["status", "winners", "reset"])
    parser.add_argument("--game-id")
    parser.add_argument("--key-prefix")
    parser.add_argument("--json", action="store_true", help="winners: print JSON")
    parser.add_argument("--confirm", help="reset: repeat the game ID to confirm")
    args = parser.parse_args()

    route_config = load_bot_config(BOT_DIR).get_route("fastest_finger_entry").on_enter.config
    config = dict(route_config)
    if args.game_id:
        config["game_id"] = args.game_id
    if args.key_prefix:
        config["key_prefix"] = args.key_prefix
    game_id, key_prefix, prizes = ff.read_game_config(config)
    client = ff.connect()

    if args.command == "status":
        awarded = ff.prizes_awarded(client, key_prefix, game_id)
        print(f"game_id: {game_id}")
        print(f"prizes awarded: {awarded} of {len(prizes)}, remaining: {max(len(prizes) - awarded, 0)}")
        return 0

    if args.command == "winners":
        winners = ff.list_winners(client, key_prefix, game_id)
        for winner in winners:
            winner["prize_name"] = ff.prize_name(prizes, winner["rank"], winner["prize_code"])
        if args.json:
            print(json.dumps({"game_id": game_id, "winners": winners}, ensure_ascii=False, indent=2))
            return 0
        print(f"game_id: {game_id}  ({len(winners)} of {len(prizes)} prizes awarded)")
        print(f"{'rank':<5} {'prize':<18} {'user_id':<20} {'username':<20} entered_at (UTC)")
        for w in winners:
            print(f"{w['rank']:<5} {w['prize_name']:<18} {w['user_id'] or '-':<20} "
                  f"{w['username'] or '-':<20} {w['entered_at']}")
        return 0

    if args.confirm != game_id:
        print(f"Refusing to reset. Repeat the game ID: reset --confirm {game_id}")
        return 1
    deleted = ff.reset_game(client, key_prefix, game_id)
    print(f"Deleted {deleted} key(s) of game '{game_id}'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
