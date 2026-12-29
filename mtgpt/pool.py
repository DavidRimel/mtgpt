"""A deck's researched candidate pool, read by `evolve`.

`decks/<slug>/pool.json` (local, never committed):

    {"candidates": [{"name": "Tempered Steel", "roles": ["anthem"],
                     "goal_like": "Smothering Tithe", "note": "5/5 Treasures"}],
     "locked": ["Kindred Discovery"]}

`roles` are custom-role tags for the floor checks. `goal_like` names a card
already in `goal.json` that the candidate plays like: the sim casts and
tutors by the names the goal lists, so the candidate is added as an
alternative wherever that card appears. Without it a new engine plays as
filler.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from .errors import MtgptError


class PoolError(MtgptError):
    """The pool file is malformed or disagrees with the deck. `field` says where."""

    def __init__(self, field: str, message: str):
        self.field = field
        super().__init__(f"pool {field}: {message}")


@dataclass(frozen=True)
class Pool:
    candidates: tuple[str, ...]
    locked: frozenset[str]
    roles: dict[str, tuple[str, ...]]
    goal_like: dict[str, str]


def load_pool(data: dict, deck_names: set[str]) -> Pool:
    if not isinstance(data, dict):
        raise PoolError("file", "must be a JSON object")
    raw = data.get("candidates", [])
    if not isinstance(raw, list):
        raise PoolError("candidates", "must be a list")
    names, roles, like = [], {}, {}
    for i, entry in enumerate(raw):
        name = entry.get("name") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not name:
            raise PoolError(f"candidates[{i}]", "needs a card name")
        if name in names:
            continue
        names.append(name)
        if not isinstance(entry.get("roles", []), list):
            raise PoolError(f"candidates[{i}].roles", "must be a list of role names")
        if entry.get("roles"):
            roles[name] = tuple(entry["roles"])
        if entry.get("goal_like"):
            like[name] = entry["goal_like"]
    locked = data.get("locked", [])
    if not isinstance(locked, list):
        raise PoolError("locked", "must be a list of card names")
    missing = sorted(set(locked) - set(deck_names))
    if missing:
        raise PoolError("locked", f"not in the deck: {', '.join(missing)}")
    return Pool(tuple(names), frozenset(locked), roles, like)


def merge_goal(goal: dict, pool: Pool) -> dict:
    """A copy of `goal` with each `goal_like` candidate added as an alternative."""
    out = copy.deepcopy(goal)
    for new, like in pool.goal_like.items():
        found = False
        for key in ("thing", "win"):
            if key in out:
                out[key], hit = _add(out[key], like, new)
                found = found or hit
        if not found:
            raise PoolError("goal_like", f"{new}: {like!r} is not named in the goal")
    return out


def _add(cond, like: str, new: str):
    """Return (condition, whether `like` was found)."""
    if not isinstance(cond, dict) or len(cond) != 1:
        return cond, False
    ((kind, value),) = cond.items()
    if kind in ("all", "any") and isinstance(value, list):
        hit = False
        children = []
        for child in value:
            child, h = _add(child, like, new)
            children.append(child)
            hit = hit or h
        return {kind: children}, hit
    if kind == "cast" and value == like:
        return {"any": [{"cast": like}, {"cast": new}]}, True
    if kind == "battlefield" and isinstance(value, list):
        hit = False
        slots = []
        for slot in value:
            if slot == like:
                slot, hit = [like, new], True
            elif isinstance(slot, list) and like in slot:
                slot, hit = slot + ([new] if new not in slot else []), True
            slots.append(slot)
        return {kind: slots}, hit
    return cond, False


def merge_roles(roles: dict | None, pool: Pool) -> dict | None:
    """A copy of `roles` with the pool cards' tags; existing tags win."""
    if roles is None:
        return None
    out = copy.deepcopy(roles)
    cards = out.setdefault("cards", {})
    for name, tags in pool.roles.items():
        cards.setdefault(name, list(tags))
    return out
