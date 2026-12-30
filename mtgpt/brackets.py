"""Check a deck against the WotC Commander bracket it is aiming at.

Rules follow the Commander Brackets Beta update of December 14, 2026
(Exhibition, Battlecruiser, Clash, High-Power, Unlimited).

Layer 1 decides the constraints that card data alone can settle: Game Changer
count, Permanent Fast Mana Game Changers, mass land denial, and extra-turn
density. Tutors are counted and reported but never flagged: the December 2026
brackets carry no tutor guidance.

Two-card infinite combo detection needs Commander Spellbook data, supplied via
the optional `combos` argument to `check`. When it is not supplied, the report
states that gap in `deferred_checks`, because a bracket verdict that silently
skips a rule is worse than no verdict.

The same rule covers a degraded input: when `ResolvedDeck.game_changers_available`
is False the Game Changer allowance was not actually checked, and
`deferred_checks` says so rather than letting zero-found read as compliant.
"""

from __future__ import annotations

from dataclasses import dataclass

from .classify import classify_deck
from .models import Card, Function, ResolvedDeck, Severity, Violation

F = Function

#: The Game Changers in WotC's "Permanent Fast Mana" category (December 14,
#: 2026). Scryfall does not expose the categories, so the list lives here and
#: must be revised with each bracket update. Sol Ring is explicitly not on it.
PERMANENT_FAST_MANA = frozenset({
    "Ancient Tomb", "Chrome Mox", "Gaea's Cradle", "Gemstone Caverns",
    "Grim Monolith", "Lion's Eye Diamond", "Mana Vault", "Mishra's Workshop",
    "Mox Amber", "Mox Diamond", "Mox Opal", "Serra's Sanctum",
})


@dataclass(frozen=True)
class BracketRule:
    """One bracket's constraints. `None` means unrestricted."""

    number: int
    name: str
    game_changers_max: int | None
    #: How many of those Game Changers may be Permanent Fast Mana.
    fast_mana_max: int | None
    allow_mass_land_denial: bool
    #: Extra-turn cards tolerated before a warning ("no intent to take multiple
    #: extra turns": WotC's heuristic is one extra-turn card per deck).
    max_extra_turns: int | None
    #: "banned" (brackets 1-3) or "allowed" (brackets 4-5).
    two_card_combos: str
    #: WotC's "around N turns of setup before losing"; None when unstated.
    setup_turns: int | None


RULES: dict[int, BracketRule] = {
    1: BracketRule(1, "Exhibition", 0, 0, False, 1, "banned", 9),
    2: BracketRule(2, "Battlecruiser", 0, 0, False, 1, "banned", 8),
    3: BracketRule(3, "Clash", 3, 0, False, 1, "banned", 7),
    4: BracketRule(4, "High-Power", 6, 3, False, None, "allowed", 5),
    5: BracketRule(5, "Unlimited", None, None, True, None, "allowed", None),
}

#: Checks Layer 1 cannot perform without combo data.
COMBO_DEFERRED = (
    "Two-card infinite combo detection requires Commander Spellbook (not supplied)."
)
EXTRA_TURN_APPROXIMATION = (
    "Intent to take multiple extra turns is approximated by counting extra-turn "
    "cards, not by detecting repeatability."
)
#: Named when `ResolvedDeck.game_changers_available` is False. Without this the
#: degraded result is a false clean bill of health: a Game Changers outage makes
#: every card report `is_game_changer=False`, so the allowance check finds
#: nothing and `compliant` flips from False to True with no note saying why.
GAME_CHANGERS_DEFERRED = (
    "Scryfall Game Changers list unavailable, so the Game Changer allowance was "
    "not checked."
)


@dataclass(frozen=True)
class BracketReport:
    """Verdict for one target bracket."""

    target: int
    target_name: str
    findings: tuple[Violation, ...]
    game_changers: tuple[str, ...]
    fast_mana: tuple[str, ...]
    tutor_count: int
    mass_land_denial: tuple[str, ...]
    extra_turns: tuple[str, ...]
    deferred_checks: tuple[str, ...]

    @property
    def compliant(self) -> bool:
        """True when nothing rises to an error. Warnings do not block."""
        return not any(f.severity is Severity.ERROR for f in self.findings)


def check(
    deck: ResolvedDeck,
    tags: dict[str, frozenset[Function]] | None = None,
    target: int = 3,
    combos: tuple[dict, ...] | None = None,
) -> BracketReport:
    """Compare the deck against `target` bracket's constraints."""
    if target not in RULES:
        raise ValueError(f"Bracket must be 1-5, got {target}.")
    rule = RULES[target]
    tags = tags if tags is not None else classify_deck(deck)

    # Every scan considers the command zone, not just the 99: a commander that is
    # itself a tutor or a land wipe must count the same as one in the deck.
    scanned: tuple[tuple[int, Card], ...] = tuple(deck.cards) + tuple(
        (1, commander) for commander in deck.commanders
    )

    if tags is not None:
        scanned_names = {card.name for _, card in scanned}
        missing = scanned_names - set(tags)
        if missing:
            raise ValueError(
                f"tags is missing {len(missing)} card(s) present in the deck: "
                f"{', '.join(sorted(missing)[:5])}. Pass classify_deck(deck) or omit tags."
            )

    game_changers = tuple(card.name for _, card in scanned if card.is_game_changer)
    fast_mana = tuple(name for name in game_changers if name in PERMANENT_FAST_MANA)

    mld = tuple(
        card.name
        for _, card in scanned
        if F.MASS_LAND_DENIAL in tags.get(card.name, frozenset())
    )
    extra_turns = tuple(
        card.name
        for _, card in scanned
        if F.EXTRA_TURNS in tags.get(card.name, frozenset())
    )
    tutor_count = sum(
        qty for qty, card in scanned if F.TUTOR in tags.get(card.name, frozenset())
    )

    findings: list[Violation] = []

    if rule.game_changers_max is not None and len(game_changers) > rule.game_changers_max:
        findings.append(
            Violation(
                severity=Severity.ERROR,
                code="game_changers",
                message=(
                    f"{len(game_changers)} Game Changers, but bracket {rule.number} "
                    f"({rule.name}) allows at most {rule.game_changers_max}: "
                    f"{', '.join(game_changers)}."
                ),
            )
        )

    if rule.fast_mana_max is not None and len(fast_mana) > rule.fast_mana_max:
        allowed = "none" if rule.fast_mana_max == 0 else f"at most {rule.fast_mana_max}"
        findings.append(
            Violation(
                severity=Severity.ERROR,
                code="fast_mana",
                message=(
                    f"{len(fast_mana)} Permanent Fast Mana Game Changer(s), but bracket "
                    f"{rule.number} ({rule.name}) allows {allowed}: {', '.join(fast_mana)}."
                ),
            )
        )

    if mld and not rule.allow_mass_land_denial:
        findings.append(
            Violation(
                severity=Severity.ERROR,
                code="mass_land_denial",
                message=(
                    f"Bracket {rule.number} ({rule.name}) excludes mass land denial: "
                    f"{', '.join(mld)}."
                ),
            )
        )

    if rule.max_extra_turns is not None and len(extra_turns) > rule.max_extra_turns:
        findings.append(
            Violation(
                severity=Severity.WARNING,
                code="extra_turns",
                message=(
                    f"{len(extra_turns)} extra-turn cards. Bracket {rule.number} "
                    f"({rule.name}) expects no intent to take more than one extra "
                    f"turn (about one extra-turn card per deck): {', '.join(extra_turns)}."
                ),
            )
        )

    two_card = tuple(c for c in (combos or ()) if c.get("card_count") == 2)
    if combos is not None and two_card:
        names = "; ".join(" + ".join(c["cards"]) for c in two_card[:3])
        if rule.two_card_combos == "banned":
            findings.append(
                Violation(
                    severity=Severity.ERROR,
                    code="two_card_combo",
                    message=(
                        f"{len(two_card)} two-card infinite combo(s) detected, which "
                        f"bracket {rule.number} ({rule.name}) excludes: {names}. "
                        "The rule covers what the deck is built to do; cut one piece "
                        "of each, or don't win with it."
                    ),
                )
            )

    deferred_notes = [EXTRA_TURN_APPROXIMATION]
    if combos is None:
        deferred_notes.insert(0, COMBO_DEFERRED)
    if not deck.game_changers_available:
        deferred_notes.insert(0, GAME_CHANGERS_DEFERRED)
    deferred = tuple(deferred_notes)

    return BracketReport(
        target=rule.number,
        target_name=rule.name,
        findings=tuple(sorted(findings)),
        game_changers=game_changers,
        fast_mana=fast_mana,
        tutor_count=tutor_count,
        mass_land_denial=mld,
        extra_turns=extra_turns,
        deferred_checks=deferred,
    )
