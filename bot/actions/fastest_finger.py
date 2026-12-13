"""Route action for the "Fastest Finger" prize game (Task 2).

Two modes, selected by ``config.mode`` in routes.yaml:

* ``enter`` (default) - registers the user's entry and immediately returns the
  outcome: ``won``, ``already_entered``, ``exhausted``, ``anonymous_rejected``,
  ``clarification_needed`` (the message was a question about the game or did
  not mention the game, so nothing was written) or ``error``.
* ``info`` - read-only: returns the rules summary from the config plus the
  live number of prizes still available. Never registers an entry.

State model (all keys namespaced by ``key_prefix`` and ``game_id``):

* ``<prefix>:<game_id>:winners`` - Redis Stream, one message per valid entry,
  in the order Redis accepted them. Fields: rank, prize_code, user_id,
  username. The auto-generated stream ID (millisecond timestamp + sequence)
  is the entry ID and records when the entry was accepted. ``XLEN`` is the
  number of prizes already awarded. This is the official record of the game
  and is what the organiser reads after the game ends (``XRANGE``).
* ``<prefix>:<game_id>:entries`` - Hash: participant identifier -> JSON
  record (rank, prize_code, entry_id). A user is stored under every
  identifier the system knows for them ("user_id:<id>" and
  "username:<name>"), so the same person cannot win twice by appearing once
  with a username only and later with a user ID.

Every decision (has this user entered? is the pool empty? which prize is
next? record it) happens inside ONE Lua script. Redis runs a script
atomically, so two entries arriving at the same moment are serialised: the
first one gets rank N, the second rank N+1, and no prize can be given twice.

A new game is started by changing ``game_id`` in routes.yaml; the old game's
keys stay in Redis for later checks. Tools: bot/tools/fastest_finger_admin.py.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from typing import Any

import redis

from core.actions_sdk import ActionInput, ActionResult, run_action

DEFAULT_KEY_PREFIX = "fastest_finger"

# Prize order from Article 6 of the (simulated) game rules. routes.yaml
# normally provides the list; this is only used if the config omits it.
DEFAULT_PRIZES: list[dict[str, str]] = [
    {"code": "car", "name": "a passenger car"},
    {"code": "laptop", "name": "a laptop"},
    {"code": "mobile_phone", "name": "a mobile phone"},
    {"code": "keychain", "name": "a keychain"},
    {"code": "keychain", "name": "a keychain"},
    {"code": "keychain", "name": "a keychain"},
]

GAME_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")

# Clear-intent check (rules, Article 5: the user must clearly say they want to
# enter). The semantic router cannot reliably tell "How do I take part in the
# prize game?" from "I want to take part in the prize game" (scores 0.911 vs
# 0.900), so the action double-checks before it writes anything.
GAME_WORDS = (
    "game", "giveaway", "contest", "competition", "fastest finger", "prize",
    "raffle", "sweepstake", "nagradn", "najbr",
)
QUESTION_WORDS = {
    "how", "what", "who", "whom", "when", "where", "why", "which",
    "is", "are", "does", "do", "did", "was", "were", "has", "have",
}
LEADING_FILLER = {"hi", "hello", "hey", "ok", "okay", "so", "and", "well", "please"}
# "Can you enter me ..." / "Could I join ..." are polite requests, but
# "Can anonymous users join ...?" is a question about someone else.
MODAL_WORDS = {"can", "could", "may", "will", "would"}
REQUEST_SUBJECTS = {"you", "i", "we"}

# KEYS[1] entries hash, KEYS[2] winners stream
# ARGV[1] prize count, ARGV[2] user_id, ARGV[3] username,
# ARGV[4] number of identifiers (n), ARGV[5 .. 4+n] identifiers,
# ARGV[5+n ..] prize codes in award order
ENTER_SCRIPT = """
local prize_count = tonumber(ARGV[1])
local id_count = tonumber(ARGV[4])

for i = 1, id_count do
  local existing = redis.call('HGET', KEYS[1], ARGV[4 + i])
  if existing then
    -- link any identifier seen for the first time to the same entry
    for j = 1, id_count do
      redis.call('HSETNX', KEYS[1], ARGV[4 + j], existing)
    end
    return {'already_entered', existing}
  end
end

local awarded = redis.call('XLEN', KEYS[2])
if awarded >= prize_count then
  return {'exhausted', tostring(awarded)}
end

local rank = awarded + 1
local prize_code = ARGV[4 + id_count + rank]
local entry_id = redis.call('XADD', KEYS[2], '*',
  'rank', rank,
  'prize_code', prize_code,
  'user_id', ARGV[2],
  'username', ARGV[3])

local record = cjson.encode({rank = rank, prize_code = prize_code, entry_id = entry_id})
for i = 1, id_count do
  redis.call('HSET', KEYS[1], ARGV[4 + i], record)
end

return {'won', record}
"""


class GameConfigError(ValueError):
    pass


# --- helpers shared with the tests and the admin tool ------------------------


def connect(redis_url: str | None = None) -> redis.Redis:
    """Redis client with short timeouts, so a dead Redis fails fast and
    cleanly instead of hitting the action's hard timeout."""
    url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
    return redis.Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )


def game_keys(key_prefix: str, game_id: str) -> dict[str, str]:
    return {
        "entries": f"{key_prefix}:{game_id}:entries",
        "winners": f"{key_prefix}:{game_id}:winners",
    }


def read_game_config(config: dict[str, Any]) -> tuple[str, str, list[dict[str, str]]]:
    game_id = str(config.get("game_id", "")).strip()
    if not GAME_ID_PATTERN.match(game_id):
        raise GameConfigError(
            "config.game_id must be 1-64 characters: letters, digits, '_', '.', '-'."
        )

    key_prefix = str(config.get("key_prefix", DEFAULT_KEY_PREFIX)).strip()
    if not GAME_ID_PATTERN.match(key_prefix):
        raise GameConfigError("config.key_prefix has invalid characters.")

    raw_prizes = config.get("prizes") or DEFAULT_PRIZES
    prizes: list[dict[str, str]] = []
    for prize in raw_prizes:
        code = str(prize.get("code", "")).strip()
        if not code:
            raise GameConfigError("Every prize needs a 'code'.")
        prizes.append({"code": code, "name": str(prize.get("name") or code)})

    return game_id, key_prefix, prizes


def participant_identifiers(user_id: str | None, username: str | None) -> list[str]:
    identifiers = []
    if user_id:
        identifiers.append(f"user_id:{user_id}")
    if username:
        identifiers.append(f"username:{username}")
    return identifiers


def unclear_intent_reason(text: str) -> str | None:
    """Returns why a message is not a clear wish to enter, or None if it is."""
    lowered = (text or "").lower()
    if not any(word in lowered for word in GAME_WORDS):
        return "game_not_mentioned"
    words = [w for w in re.findall(r"[a-z']+", lowered)]
    while words and words[0] in LEADING_FILLER:
        words.pop(0)
    if words and words[0] in QUESTION_WORDS:
        return "question_about_game"
    if words and words[0] in MODAL_WORDS and (len(words) < 2 or words[1] not in REQUEST_SUBJECTS):
        return "question_about_game"
    return None


def entry_time_iso(entry_id: str) -> str:
    """Stream IDs start with the Redis server time in milliseconds."""
    milliseconds = int(entry_id.split("-", 1)[0])
    return (
        datetime.fromtimestamp(milliseconds / 1000, tz=timezone.utc)
        .isoformat(timespec="milliseconds")
    )


def enter_game(
    client: redis.Redis,
    key_prefix: str,
    game_id: str,
    prizes: list[dict[str, str]],
    user_id: str | None,
    username: str | None,
) -> tuple[str, dict[str, Any]]:
    """Atomically register an entry. Returns (outcome, record)."""
    identifiers = participant_identifiers(user_id, username)
    if not identifiers:
        raise ValueError("A known user needs a user_id or a username.")

    keys = game_keys(key_prefix, game_id)
    script = client.register_script(ENTER_SCRIPT)
    outcome, payload = script(
        keys=[keys["entries"], keys["winners"]],
        args=[
            len(prizes),
            user_id or "",
            username or "",
            len(identifiers),
            *identifiers,
            *[prize["code"] for prize in prizes],
        ],
    )

    if outcome == "exhausted":
        return outcome, {"prizes_awarded": int(payload)}

    record = json.loads(payload)
    record["rank"] = int(record["rank"])
    return outcome, record


def prizes_awarded(client: redis.Redis, key_prefix: str, game_id: str) -> int:
    return int(client.xlen(game_keys(key_prefix, game_id)["winners"]))


def list_winners(client: redis.Redis, key_prefix: str, game_id: str) -> list[dict[str, Any]]:
    winners = []
    for entry_id, fields in client.xrange(game_keys(key_prefix, game_id)["winners"]):
        winners.append(
            {
                "rank": int(fields.get("rank", 0)),
                "prize_code": fields.get("prize_code"),
                "user_id": fields.get("user_id") or None,
                "username": fields.get("username") or None,
                "entry_id": entry_id,
                "entered_at": entry_time_iso(entry_id),
            }
        )
    return winners


def reset_game(client: redis.Redis, key_prefix: str, game_id: str) -> int:
    keys = game_keys(key_prefix, game_id)
    return int(client.delete(keys["entries"], keys["winners"]))


# --- chatbot messages ----------------------------------------------------------


def prize_name(prizes: list[dict[str, str]], rank: int, prize_code: str) -> str:
    if 1 <= rank <= len(prizes) and prizes[rank - 1]["code"] == prize_code:
        return prizes[rank - 1]["name"]
    for prize in prizes:
        if prize["code"] == prize_code:
            return prize["name"]
    return prize_code


MESSAGES = {
    "won": (
        "Congratulations! Your entry in the Fastest Finger prize game has been "
        "recorded as valid entry no. {rank} of {total}, and you have won {prize}. "
        "Each user can win only one prize, so any further entry from your account "
        "will not count as a new entry. (This is a demo prize game with simulated rules.)"
    ),
    "already_entered": (
        "You have already entered the Fastest Finger prize game. Your entry was "
        "recorded as no. {rank} and your prize is {prize}. A repeated entry does not "
        "count as a new entry and cannot win an additional prize."
    ),
    "exhausted": (
        "Thank you for your interest! Unfortunately, all {total} prizes in the "
        "Fastest Finger prize game have already been awarded. The prize pool is "
        "exhausted, so new entries can no longer win a prize."
    ),
    "anonymous_rejected": (
        "Only known (signed-in) users can take part in the Fastest Finger prize game, "
        "because every participant must be identified by a user ID or username. "
        "You are chatting anonymously, so I cannot register your entry. Please start "
        "a new conversation as a known user and ask to enter again."
    ),
    "clarification_needed": (
        "It sounds like you are asking about the Fastest Finger prize game rather than "
        "asking to enter it, so I have not registered an entry. Only known users can take "
        "part, each user only once, and the first six valid entries win a prize (a car, "
        "a laptop, a mobile phone and three keychains). If you want to take part, just "
        "write: \"I want to enter the prize game\"."
    ),
    "error": (
        "Sorry, your entry in the Fastest Finger prize game could not be processed "
        "right now because of a technical issue. Your entry has not been confirmed, "
        "so I cannot promise you a prize. Please try again a little later. If your "
        "entry was in fact recorded, trying again will show you its result."
    ),
}


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="milliseconds")


# --- action handlers -----------------------------------------------------------


def handle_enter(action_input: ActionInput) -> ActionResult:
    base: dict[str, Any] = {"mode": "enter", "processed_at": _now_iso()}

    try:
        game_id, key_prefix, prizes = read_game_config(action_input.config)
    except GameConfigError as exc:
        return _error_result(base, f"Invalid game configuration: {exc}")

    total = len(prizes)
    base.update({"game_id": game_id, "prizes_total": total})

    if action_input.config.get("require_clear_intent", True):
        reason = unclear_intent_reason(action_input.message.text)
        if reason:
            return ActionResult(
                ok=True,
                variables={
                    **base,
                    "outcome": "clarification_needed",
                    "intent_check": reason,
                    "entry_recorded": False,
                    "prize_awarded": False,
                },
                llm_context="The message was not a clear request to enter. No entry was recorded.",
                assistant_message_override=MESSAGES["clarification_needed"],
            )

    user = action_input.user
    if user.is_anonymous or not (user.user_id or user.username):
        variables = {
            **base,
            "outcome": "anonymous_rejected",
            "entry_recorded": False,
            "prize_awarded": False,
        }
        return ActionResult(
            ok=True,
            variables=variables,
            llm_context="Anonymous users cannot enter the prize game. No entry was recorded.",
            assistant_message_override=MESSAGES["anonymous_rejected"],
        )

    base["identified_by"] = "user_id" if user.user_id else "username"

    try:
        client = connect()
        outcome, record = enter_game(
            client=client,
            key_prefix=key_prefix,
            game_id=game_id,
            prizes=prizes,
            user_id=user.user_id,
            username=user.username,
        )
    except Exception as exc:  # Redis down, timeout, script error ...
        # The entry may or may not have been stored; we only know that it was
        # not confirmed, so no prize is announced (rules, Article 8).
        return _error_result(base, f"{type(exc).__name__}: {exc}")

    if outcome == "exhausted":
        variables = {
            **base,
            "outcome": "exhausted",
            "entry_recorded": False,
            "prize_awarded": False,
            "prizes_awarded": record["prizes_awarded"],
            "prizes_remaining": 0,
        }
        return ActionResult(
            ok=True,
            variables=variables,
            llm_context="The prize pool is exhausted. No prize was awarded.",
            assistant_message_override=MESSAGES["exhausted"].format(total=total),
        )

    rank = record["rank"]
    name = prize_name(prizes, rank, record["prize_code"])
    variables = {
        **base,
        "outcome": outcome,  # "won" or "already_entered"
        "entry_recorded": outcome == "won",
        "prize_awarded": outcome == "won",
        "rank": rank,
        "prize_code": record["prize_code"],
        "prize_name": name,
        "entry_id": record["entry_id"],
        "entered_at": entry_time_iso(record["entry_id"]),
    }
    message = MESSAGES[outcome].format(rank=rank, total=total, prize=name)
    return ActionResult(
        ok=True,
        variables=variables,
        llm_context=(
            f"Prize game outcome: {outcome}. Entry no. {rank}, prize: {name}."
        ),
        assistant_message_override=message,
    )


def handle_info(action_input: ActionInput) -> ActionResult:
    base: dict[str, Any] = {"mode": "info", "processed_at": _now_iso()}
    info_text = str(action_input.config.get("info_text", "")).strip()

    try:
        game_id, key_prefix, prizes = read_game_config(action_input.config)
        base.update({"game_id": game_id, "prizes_total": len(prizes)})
        awarded = min(prizes_awarded(connect(), key_prefix, game_id), len(prizes))
    except Exception as exc:
        # No override: the route's static_response (rules without live status)
        # is shown instead.
        return ActionResult(
            ok=False,
            variables={**base, "outcome": "error"},
            error=f"{type(exc).__name__}: {exc}",
        )

    total = len(prizes)
    remaining = total - awarded
    if remaining > 0:
        status = (
            f"Current status: {awarded} of {total} prizes have been awarded and "
            f"{remaining} are still available."
        )
    else:
        status = (
            f"Current status: all {total} prizes have been awarded, so the prize "
            "pool is exhausted."
        )

    return ActionResult(
        ok=True,
        variables={
            **base,
            "outcome": "status",
            "prizes_awarded": awarded,
            "prizes_remaining": remaining,
        },
        llm_context=status,
        assistant_message_override=f"{info_text}\n\n{status}" if info_text else status,
    )


def _error_result(base: dict[str, Any], error: str) -> ActionResult:
    return ActionResult(
        ok=False,
        variables={
            **base,
            "outcome": "error",
            "entry_recorded": None,  # unknown: not confirmed by Redis
            "prize_awarded": False,
        },
        llm_context=(
            "The prize game entry could not be processed. Do not promise any prize."
        ),
        assistant_message_override=MESSAGES["error"],
        error=error,
    )


def handle(action_input: ActionInput) -> ActionResult:
    mode = str(action_input.config.get("mode", "enter"))
    if mode == "info":
        return handle_info(action_input)
    return handle_enter(action_input)


if __name__ == "__main__":
    run_action(handle)
