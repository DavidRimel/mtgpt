"""Deck roles: how many cards fill each job the deck needs.

A deck's `roles.json` (in its local project folder) lists roles with target
ranges. Standard roles — the audit's categories plus `creatures` — are
counted automatically from the classifier. Every other role is the deck's
own (for a Treasure deck: "Treasure engines", "Treasure evasion"), counted
from the hand-tagged `cards` map. A card may fill several roles.

    {"roles": {"draw": {"target": [8, 12]},
               "Treasure engines": {"target": [6, 8], "why": "passive Treasure"}},
     "cards": {"Smothering Tithe": ["Treasure engines", "draw"]}}
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .audit import audit
from .classify import classify_deck
from .errors import MtgptError
from .models import Card, Function, ResolvedDeck
from .targets import CATEGORY_TARGETS

#: Roles counted automatically: the audit's categories plus creatures.
STANDARD_ROLES: frozenset[str] = frozenset(
    {f.value for f in CATEGORY_TARGETS} | {"creatures"})


class RolesError(MtgptError):
    """The roles file is malformed. `field` says where."""

    def __init__(self, field: str, message: str):
        self.field = field
        super().__init__(f"roles file {field}: {message}")


@dataclass(frozen=True)
class Role:
    name: str
    target: tuple[int, int]
    standard: bool
    why: str = ""


@dataclass(frozen=True)
class Roles:
    roles: tuple[Role, ...]
    #: Casefolded card name -> the roles it is hand-tagged with.
    cards: dict[str, tuple[str, ...]]
    #: Casefolded card name -> the name as the roles file spells it.
    spelled: dict[str, str] = field(default_factory=dict)

    @property
    def custom(self) -> tuple[Role, ...]:
        return tuple(r for r in self.roles if not r.standard)


@dataclass(frozen=True)
class RoleCount:
    role: Role
    count: int
    cards: tuple[str, ...]

    @property
    def status(self) -> str:
        low, high = self.role.target
        return "low" if self.count < low else "high" if self.count > high else "ok"


def load_roles(data) -> Roles:
    """Validate a parsed roles file."""
    if not isinstance(data, dict):
        raise RolesError("(root)", "must be a JSON object")
    raw_roles = data.get("roles")
    if not isinstance(raw_roles, dict):
        raise RolesError("roles", "must be an object of role name -> {\"target\": [min, max]}")
    roles = []
    for name, spec in raw_roles.items():
        where = f"roles.{name}"
        if not isinstance(spec, dict):
            raise RolesError(where, "must be an object with a target")
        target = spec.get("target")
        if (not isinstance(target, list) or len(target) != 2
                or not all(isinstance(n, int) and not isinstance(n, bool) and n >= 0
                           for n in target)
                or target[0] > target[1]):
            raise RolesError(f"{where}.target", "must be [min, max], whole numbers, min <= max")
        roles.append(Role(name, (target[0], target[1]), name in STANDARD_ROLES,
                          str(spec.get("why", ""))))
    known = {r.name for r in roles if not r.standard}
    raw_cards = data.get("cards", {})
    if not isinstance(raw_cards, dict):
        raise RolesError("cards", "must be an object of card name -> [roles]")
    cards: dict[str, tuple[str, ...]] = {}
    spelled: dict[str, str] = {}
    for card_name, tags in raw_cards.items():
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise RolesError("cards", f"{card_name}: must be a list of role names")
        unknown = [t for t in tags if t not in known and t not in STANDARD_ROLES]
        if unknown:
            raise RolesError("cards", f"{card_name}: unknown role(s) {', '.join(unknown)}")
        # A hand tag for a standard role adds to what the classifier finds.
        cards[card_name.casefold()] = tuple(tags)
        spelled[card_name.casefold()] = card_name
    return Roles(tuple(roles), cards, spelled)


def _keys(card: Card) -> tuple[str, str]:
    """The full name and the front face's name, casefolded."""
    full = card.name.casefold()
    return full, full.split(" // ")[0]


def _custom_tags(card: Card, roles: Roles) -> tuple[str, ...] | None:
    full, front = _keys(card)
    if full in roles.cards:
        return roles.cards[full]
    return roles.cards.get(front)


def _standard_cards(deck: ResolvedDeck, tags: dict[str, frozenset[Function]],
                    roles: Roles) -> dict[str, list]:
    out: dict[str, list] = {}
    for qty, card in deck.cards:
        names = {f.value for f in tags.get(card.name, frozenset())}
        if "Creature" in card.front_type_line:
            names.add("creatures")
        names.update(t for t in (_custom_tags(card, roles) or ()) if t in STANDARD_ROLES)
        for name in sorted(names):
            out.setdefault(name, []).append((qty, card.name))
    return out


def count_roles(deck: ResolvedDeck, roles: Roles,
                tags: dict[str, frozenset[Function]] | None = None) -> dict:
    """Each role's count against its target, the deck's untagged nonland cards
    (when it has custom roles), and tagged cards no longer in the deck."""
    tags = tags if tags is not None else classify_deck(deck)
    standard = _standard_cards(deck, tags, roles)
    counts = []
    for role in roles.roles:
        if role.standard:
            entries = standard.get(role.name, [])
        else:
            entries = [(qty, card.name) for qty, card in deck.cards
                       if role.name in (_custom_tags(card, roles) or ())]
        counts.append(RoleCount(role, sum(q for q, _ in entries),
                                tuple(n for _, n in entries)))
    untagged = []
    if roles.custom:
        custom = {r.name for r in roles.custom}
        untagged = [card.name for _, card in deck.cards
                    if not card.is_land and not custom & set(_custom_tags(card, roles) or ())]
    present = set()
    for _, card in deck.cards:
        present.update(_keys(card))
    missing = [roles.spelled.get(k, k) for k in roles.cards if k not in present]
    return {"roles": counts, "untagged": untagged, "missing": missing}


def role_floors(before: ResolvedDeck, after: ResolvedDeck, roles: Roles
                ) -> tuple[list[str], list[str]]:
    """(rejected, warnings) for a swap: a custom role may not drop below its
    minimum unless it was already there and does not drop further. A nonland
    card added with no custom tag is a warning."""
    was = {rc.role.name: rc.count for rc in count_roles(before, roles)["roles"]}
    now = count_roles(after, roles)
    rejected = [f"{rc.role.name}: {rc.count} is below the minimum {rc.role.target[0]} "
                f"(was {was[rc.role.name]})"
                for rc in now["roles"]
                if not rc.role.standard and rc.count < rc.role.target[0]
                and rc.count < was[rc.role.name]]
    old_names = {card.name for _, card in before.cards}
    warnings = [f"untagged: {name}" for name in now["untagged"] if name not in old_names]
    return rejected, warnings
