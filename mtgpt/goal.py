# mtgpt/goal.py
"""The per-deck goal file: what the commander's "thing" is, and what winning means.

Code cannot infer a commander's plan and Claude must not guess it, so the skill
asks the user and writes this file. An archetype supplies a default `thing` and
`win`; the file overrides either, and names the deck's engine cards with the
exact behavior the sim should give them.

Everything is validated against the deck before a game starts. A card name the
deck does not contain is a hard stop, never a silently inert override.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, fields
from functools import cached_property

from .errors import MtgptError
from .models import Function

ARCHETYPES = ("voltron", "go_wide", "aristocrats", "spellslinger", "combo", "big_mana", "custom")
TRIGGER_EVENTS = (
    "creature_dies", "creature_etb", "spell_cast", "instant_sorcery_cast", "upkeep", "attack",
    "treasure_sacrificed", "artifact_etb", "token_created", "tokens_created",
    "self_etb", "self_dies", "creature_sacrificed", "noncreature_cast",
    "combat_damage", "combat_connect", "opponent_draw", "second_spell_cast",
)
ENGINE_TAGS = ("sac_outlet", "drain", "payoff", "finisher")
COUNT_TAGS = ENGINE_TAGS + ("creature", "equipment_aura") + tuple(f.value for f in Function)
NUMERIC_CONDITIONS = (
    "mana_available", "board_power", "cards_in_hand", "opponent_life_lost", "commander_damage",
    "treasures",
)
PRIORITIES = ("engine", "hold")
#: Opponents in a Commander pod: 40 life each is 120 to win by damage or drain.
OPPONENTS = 3

#: (thing, win) per archetype. None means the goal file must supply it.
_DEFAULTS: dict[str, tuple[object, object]] = {
    "voltron": ({"all": ["commander", {"count": "equipment_aura", "min": 2}]},
                {"commander_damage": 21 * OPPONENTS}),
    "go_wide": ({"count": "creature", "min": 5}, {"opponent_life_lost": 40 * OPPONENTS}),
    "aristocrats": ({"all": ["commander", {"count": "sac_outlet", "min": 1},
                             {"count": "drain", "min": 1}]},
                    {"opponent_life_lost": 40 * OPPONENTS}),
    "spellslinger": ({"all": ["commander", {"count": "payoff", "min": 1}]},
                     {"opponent_life_lost": 40 * OPPONENTS}),
    "combo": (None, None),
    "big_mana": ({"mana_available": 10}, None),
    "custom": (None, None),
}
_GOAL_FIELDS = ("archetype", "commander_turn", "engine", "thing", "win", "disruption",
                "opponent_win", "target_round", "blockers", "walled_from_turn",
                "menace_evasive_until_turn", "fitness")
#: The parts of evolve's fitness a goal may re-weight (scorecard.FITNESS_WEIGHTS).
FITNESS_KEYS = ("wins", "progress", "keeps", "on_curve", "covered", "answered_removal",
                "recovery", "opponent_loss")
#: What can stop an opponent's win attempt.
ANSWER_KINDS = ("removal", "counterspell", "stax")
_INT_SPEC_FIELDS = ("drain", "draw", "treasure", "tokens", "anthem", "mana", "damage", "grow_on_cast",
                     "team_pump_once", "tokens_once",
                    "animate_treasures", "treasure_anthem", "treasure_extra", "treasure_mana",
                    "sac_damage", "draw_once", "treasure_once", "mana_once",
                    "equip", "blitz_min_mv", "reanimate", "sac_cost", "lands", "regrow",
                    "min_power", "mill", "unblockable_power", "island_mana",
                    "copy_counters", "legend_anthem", "waterbend", "waterbend_draw",
                    "wheel_treasure", "wheel_draw", "dig_look", "dig_take", "team_pump_on_cast")
#: A mana cost written in symbols: {3}, {W}, {C}, {X}, hybrid {W/U}, {2/W}, Phyrexian {B/P}.
_MANA_COST = re.compile(r"(?:\{(?:\d+|[WUBRGCXS]|[WUBRG2]/[WUBRGP])\})+")
_MANA_COLORS = frozenset("WUBRGC")
_BOOL_SPEC_FIELDS = ("sac_outlet", "payoff", "finisher", "stax", "removal_engine",
                     "haste_outlaws", "shared_animosity", "token_double", "combat_treasures",
                     "treasure_per_army", "blitz_discount", "reanimate_lesser", "once_per_turn",
                     "reanimated_haste", "graveyard_haste", "graveyard_cast", "keep", "etb_haste",
                     "tokens_per_blue_pip", "coat_of_arms", "may", "team_flying",
                     "team_unblockable", "unblockable", "needs_army", "islands_everywhere", "token_flying",
                     "copy_token", "copy_self", "copy_nonlegendary", "legend_rule_off",
                     "rebound", "paradigm", "same_name_anthem", "clear_blockers", "bloodbend",
                     "exile_self", "wheel", "self_combat", "attack_treasure_damage",
                     "extra_combat_hit", "extra_combat_sac", "empty_draw_wins",
                     "team_prowess", "unblockable_on_cast", "token_prowess", "storm",
                     "double_strike_one")
#: Fields naming a creature type, e.g. "Merfolk".
_TYPE_SPEC_FIELDS = ("token_type", "power_per_type", "anthem_type", "cast_type", "subject_type",
                     "trigger_double",
                     "grants_islandwalk", "unblockable_one",
                     "grants_flying", "grants_menace", "grants_trample", "grants_deathtouch",
                     "grants_double_strike", "shields_attackers")
#: What a mass reanimation does: Living Death returns the graveyard's creatures
#: and buries the board; Bringer of the Last Gift does the same, sparing itself.
#: Neither returns the creatures it buries.
MASS_REANIMATE = ("living_death", "bringer")


class GoalError(MtgptError):
    """The goal file is malformed. `field` says where; `values` echoes what."""

    def __init__(self, field: str, message: str, values: Iterable = ()):
        self.field = field
        self.values = tuple(values)
        super().__init__(f"goal file {field}: {message}")


@dataclass(frozen=True)
class Condition:
    """One node of a `thing` or `win` condition tree."""

    kind: str
    children: tuple[Condition, ...] = ()
    #: The tag a `count` condition counts.
    key: str | None = None
    #: The threshold of a `count` or numeric condition.
    n: float = 0.0
    #: The cards a `cast`, `assembled` or `battlefield` condition names.
    names: tuple[str, ...] = ()
    #: A `battlefield` condition's slots: each needs one of its cards out.
    slots: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class EngineSpec:
    """Exact sim behavior for one engine card. Replaces its parsed effect."""

    on: str | None = None
    drain: int = 0
    draw: int = 0
    treasure: int = 0
    tokens: int = 0
    token_power: float = 1.0
    sac_outlet: bool = False
    payoff: bool = False
    finisher: bool = False
    #: A static hoser on the battlefield stops opponents' win attempts.
    stax: bool = False
    #: A repeatable removal engine (Yawgmoth, a -1/-1 counter machine): on the
    #: battlefield it answers every win attempt that removal can, and stays.
    removal_engine: bool = False
    anthem: int = 0
    priority: str | None = None
    #: While this permanent is on the battlefield, any spell may be cast for
    #: this cost instead of its own (Jodah, Fist of Suns). Commander tax still
    #: applies on top.
    alt_cost: str | None = None
    #: Mana this permanent taps for each turn, and its colors (Bloom Tender).
    mana: int = 0
    mana_colors: frozenset[str] = frozenset()
    #: Life lost by one opponent per trigger (Mayhem Devil's ping), where
    #: `drain` hits each opponent.
    damage: int = 0
    #: Treasures held at main start attack as creatures of this power, then die
    #: as creatures when spent after combat (Vihaan, Goldwaker).
    animate_treasures: int = 0
    #: Other outlaws you control can attack the turn they enter.
    haste_outlaws: bool = False
    #: +N power to each animated Treasure (Tempered Steel).
    treasure_anthem: int = 0
    #: Each animated Treasure gets +1 for each other one attacking (Shared Animosity).
    shared_animosity: bool = False
    #: Each Treasure creation makes this many more (Xorn); then doubling applies.
    treasure_extra: int = 0
    #: Token creation makes twice as many (Anointed Procession).
    token_double: bool = False
    #: Damage dealt per creature sacrificed to this outlet (Goblin Bombardment).
    sac_damage: int = 0
    #: Each Treasure makes this much mana when sacrificed (Goldspan Dragon: 2).
    treasure_mana: int = 0
    #: Mana cost of an extra combat after this one, untapping your creatures
    #: (Aggravated Assault). A creature must be attacking to offer it
    #: (Hellkite Charger).
    extra_combat: str | None = None
    #: In the extra combat this buys, each creature that connects makes a
    #: Treasure (Great Train Heist's third mode).
    combat_treasures: bool = False
    #: A second trigger event, for a card with two (Mirkwood Bats).
    also_on: str | None = None
    #: The trigger makes a Treasure per animated Treasure attacking (Orcrist,
    #: naming Assassin).
    treasure_per_army: bool = False
    #: Equip cost, paid with the casting cost: the sim equips on arrival.
    equip: int = 0
    #: A spell's one-shot effects on resolution, when its text parses wrong.
    draw_once: int = 0
    treasure_once: int = 0
    mana_once: int = 0
    #: Creature spells of this mana value or more may be cast for their blitz
    #: cost while this permanent is out (Henzie "Toolbox" Torre: 4).
    blitz_min_mv: int = 0
    #: Blitz costs {1} less per cast of your commander from the command zone.
    blitz_discount: bool = False
    #: Return this many creature cards from your graveyard to the battlefield,
    #: the biggest first: on the trigger, or on resolution with no `on`.
    reanimate: int = 0
    #: Only creature cards of lesser mana value than the one sacrificed
    #: (Riveteers Ascendancy).
    reanimate_lesser: bool = False
    #: Sacrifice this many of your other creatures first (Victimize).
    sac_cost: int = 0
    #: "living_death" or "bringer" (see MASS_REANIMATE).
    mass_reanimate: str | None = None
    #: Put this many lands from your library onto the battlefield tapped, of
    #: `land_types` ("forest"; "" for basics) (Seedguide Ash).
    lands: int = 0
    land_types: str = ""
    #: Return this many cards from your graveyard to your hand (Timeless Witness).
    regrow: int = 0
    #: The trigger resolves only once each turn (Morbid Opportunist); an
    #: `extra_combat` is bought only once each turn (Karlach).
    once_per_turn: bool = False
    #: A creature_etb trigger fires only for creatures of this power or more
    #: (Garruk's Uprising: 4).
    min_power: int = 0
    #: Creatures that enter without being cast from hand have haste (Chainer).
    reanimated_haste: bool = False
    #: Other creatures that enter have haste (Enduring Courage, Surrak and Goreclaw).
    etb_haste: bool = False
    #: Mill this many cards first, before any reanimation (Incarnation Technique).
    mill: int = 0
    #: In your graveyard, your creatures have haste (Anger).
    graveyard_haste: bool = False
    #: Once each turn, discard a card to cast a creature from your graveyard (Chainer).
    graveyard_cast: bool = False
    #: The pilot hard-casts this creature rather than blitz it: it is worth keeping.
    keep: bool = False
    #: The trigger makes a token per blue mana symbol in the cast spell's cost
    #: (Namor the Sub-Mariner, on `noncreature_cast`).
    tokens_per_blue_pip: bool = False
    #: The creature type of the tokens this card makes ("Merfolk").
    token_type: str = ""
    #: This creature's power is the number of creatures you control of this
    #: type, itself included (Namor: "Merfolk").
    power_per_type: str = ""
    #: `anthem` pumps only creatures of this type (Lord of Atlantis: "Merfolk").
    anthem_type: str = ""
    #: A cast trigger fires only for spells of this type (Deeproot Waters: "Merfolk").
    cast_type: str = ""
    #: A creature trigger (creature_etb, combat_damage, ...) fires only for
    #: creatures of this type (Kindred Discovery: "Merfolk").
    subject_type: str = ""
    #: Each creature gets +1 for each other creature on the battlefield that
    #: shares a creature type with it (Coat of Arms).
    coat_of_arms: bool = False
    #: The trigger's draw is optional ("you may draw"): it stops before the
    #: library falls below the floor a real player would keep (Bident of Thassa).
    may: bool = False
    #: Evasion against a `blockers` rule. Creatures you control have flying
    #: (Levitation); can't be blocked (Deepchannel Mentor); can't be blocked
    #: at this power or less (Tetsuko Umezawa: 1).
    team_flying: bool = False
    team_unblockable: bool = False
    #: This creature can't be blocked (Invisible Stalker, Slither Blade).
    unblockable: bool = False
    #: Its trigger needs the Treasure army: a permanent that animates Treasures
    #: out and 2 or more Treasures (Skullclamp, Species Specialist, Rent Is Due).
    needs_army: bool = False
    unblockable_power: int = 0
    #: Other creatures of this type you control have islandwalk (Lord of Atlantis).
    grants_islandwalk: str = ""
    #: Nonbasic lands are Islands, so islandwalk works against every opponent
    #: (Harbinger of the Seas).
    islands_everywhere: bool = False
    #: One creature of this type can't be blocked each turn (Merfolk Sovereign).
    unblockable_one: str = ""
    #: Other creatures you control have prowess (Bria, Riptide Rogue).
    team_prowess: bool = False
    #: Each noncreature spell you cast makes one creature you control
    #: unblockable this turn (Bria); the sim picks the biggest at combat.
    unblockable_on_cast: bool = False
    #: Each noncreature spell gives your creatures +N/+N until end of turn
    #: (Soulblade Djinn).
    team_pump_on_cast: int = 0
    #: A permanent +N/+N counter on this creature per noncreature spell (Sprite Dragon).
    grow_on_cast: int = 0
    #: The tokens this trigger makes have prowess (Cori-Steel Cutter's Monks).
    token_prowess: bool = False
    #: Combat keywords this permanent grants, naming who gets them: "creature"
    #: (all your creatures), "artifact" (artifact creatures, animated Treasures
    #: included) or a creature type ("Assassin"). Skorpekh Lord: menace for
    #: "artifact"; Primary Unimatrix Adjunct: double strike for "artifact".
    grants_flying: str = ""
    grants_menace: str = ""
    grants_trample: str = ""
    grants_deathtouch: str = ""
    grants_double_strike: str = ""
    #: The tokens this card makes have flying (Talrand's Drakes).
    token_flying: bool = False
    #: On resolution, create a token copy of your best creature (Cackling
    #: Counterpart); this creature enters as a copy of it (Spark Double).
    copy_token: bool = False
    copy_self: bool = False
    #: The copy isn't legendary (Irenicus's Vile Duplication, Spark Double).
    #: A legendary copy stays only while the legend rule is off.
    copy_nonlegendary: bool = False
    #: A copy enters with this many +1/+1 counters (Spark Double: 1).
    copy_counters: int = 0
    #: Legendary creatures you control get +N (Mirror Box: 1).
    legend_anthem: int = 0
    #: A nontoken creature gets +1 for each other creature you control with
    #: its name (Mirror Box).
    same_name_anthem: bool = False
    #: Cast again from the graveyard for this cost, then exiled (Multiversal
    #: Recruitment: "{5}{U}{U}").
    flashback: str | None = None
    #: An alternate, bigger mode cast as a finisher: pay this to bounce every
    #: blocker this turn (Cyclonic Rift). The card keeps its parsed effect.
    overload: str | None = None
    #: A spell's one-shot pump: +N power to each creature you control this turn
    #: (Haze of Rage), once per copy when `storm`.
    team_pump_once: int = 0
    storm: bool = False
    #: Your biggest attacker gains double strike this turn (Temur Battle Rage).
    double_strike_one: bool = False
    #: A spell makes N tokens on resolution (Otterball Antics); token_* fields apply.
    tokens_once: int = 0
    #: Transmute: pay this and discard the card from hand, sorcery speed, to
    #: search for a card with the same mana value (Muddle the Mixture: "{1}{U}{U}").
    transmute: str | None = None
    #: Look at the top `dig_look`, take up to `dig_take` of the card types in
    #: `dig_type` ("artifact|enchantment"; empty: any), the rest to the bottom
    #: (Arcanist's Owl: 4, 1, "artifact|enchantment").
    dig_look: int = 0
    dig_take: int = 0
    dig_type: str = ""
    #: Every nonblue creature returns to hand: the opponents' blockers are gone
    #: this turn, except the blue opponent's (Inundate).
    clear_blockers: bool = False
    #: You control an opponent's next combat: the opponent with the most
    #: creatures attacks another opponent with them, and they are still tapped
    #: on your next turn (Secret of Bloodbending).
    bloodbend: bool = False
    #: An optional extra cost payable by tapping your creatures and artifacts
    #: (summoning sickness doesn't matter) or with mana; when paid, the
    #: graveyard is shuffled into the library and the spell draws
    #: `waterbend_draw` instead (Spirit Water Revival: 6, 7).
    waterbend: int = 0
    waterbend_draw: int = 0
    #: The spell exiles itself instead of going to the graveyard.
    exile_self: bool = False
    #: Each player discards their hand and draws seven (Wheel of Fortune): fires
    #: `opponent_draw` once per card the opponents draw (21).
    wheel: bool = False
    #: On each wheel, Treasures and cards this permanent gives (Smuggler's
    #: Share: 3 and 3, one per opponent who drew two or more).
    wheel_treasure: int = 0
    wheel_draw: int = 0
    #: A `combat_damage` trigger only for this creature's own damage (Ragavan).
    self_combat: bool = False
    #: When this creature attacks, it deals damage equal to your Treasures (Smaug).
    attack_treasure_damage: bool = False
    #: An `extra_combat` offered only after something connected this combat, and
    #: paid by sacrificing an animated Treasure (Breath of Fury).
    extra_combat_hit: bool = False
    extra_combat_sac: bool = False
    #: Prevent combat damage to your attacking creatures of this scope ("artifact":
    #: Losheel), so blocks never kill them.
    shields_attackers: str = ""
    #: Each Island you control taps for this much more blue (Extraplanar Lens
    #: imprinting an Island).
    island_mana: int = 0
    #: The legend rule doesn't apply to your permanents (Mirror Box).
    legend_rule_off: bool = False
    #: Cast from hand, the spell is exiled and cast free at your next upkeep
    #: (Quantum Misalignment).
    rebound: bool = False
    #: After it first resolves, the spell is exiled and you cast a free copy of
    #: it at the start of each of your turns (Echocasting Symposium).
    paradigm: bool = False
    #: While this is out, drawing from an empty library wins instead of losing
    #: (Laboratory Maniac, Jace, Wielder of Mysteries).
    empty_draw_wins: bool = False
    #: A triggered ability of another creature you control of this type, or of
    #: your commander when "commander", triggers an additional time (Roaming
    #: Throne naming Merfolk; Wizard's Staff carried by the commander).
    trigger_double: str = ""

    def has_tag(self, tag: str) -> bool:
        if tag == "drain":
            return self.drain > 0 or self.damage > 0
        return tag in ENGINE_TAGS and bool(getattr(self, tag))


@dataclass(frozen=True)
class Disruption:
    """Per-turn chances, from `from_turn` on, of each disruption event."""

    commander_removal: float = 0.0
    board_wipe: float = 0.0
    from_turn: int = 4


@dataclass(frozen=True)
class BlockerBand:
    """From `from_turn` on (until the next band), each opponent has between
    `count` blockers, rolled per game and round, each of `power`."""

    from_turn: int
    count: tuple[int, int]
    power: int


@dataclass(frozen=True)
class OpponentWin:
    """A fast table: from `from_turn` on, each round an opponent tries to win,
    and you lose unless you hold (or have out) one of `answers`."""

    from_turn: int = 5
    answers: tuple[str, ...] = ANSWER_KINDS
    #: (fewest, most) rounds between attempts after the first; None is every round.
    every: tuple[int, int] | None = None


@dataclass(frozen=True)
class Goal:
    archetype: str
    commander_turn: int
    thing: Condition
    win: Condition
    engine: tuple[tuple[str, EngineSpec], ...] = ()
    disruption: Disruption | None = None
    opponent_win: OpponentWin | None = None
    #: Wins by this round are the tuning scorecard's primary metric; None means
    #: the bracket default (see scorecard.DEFAULT_TARGET_ROUND).
    target_round: int | None = None
    #: Opponents' blockers by turn band, earliest first; empty means none.
    blockers: tuple[BlockerBand, ...] = ()
    #: From this turn on, creatures without evasion are walled: they don't
    #: attack (no damage, no attack or damage triggers). None turns it off.
    walled_from_turn: int | None = 4
    #: Menace counts as evasion against walling through this turn.
    menace_evasive_until_turn: int = 6

    @cached_property
    def _engine_map(self) -> dict[str, EngineSpec]:
        return dict(self.engine)

    def engine_for(self, name: str) -> EngineSpec | None:
        return self._engine_map.get(name)


def load_goal(data, *, deck_names: Iterable[str], commander_mv: float = 0.0) -> Goal:
    """Validate a goal file's parsed JSON against the deck it is for.

    `commander_mv` sets the default `commander_turn`: a 4-drop commander is on
    curve on turn 4.
    """
    if not isinstance(data, dict):
        raise GoalError("(root)", "must be a JSON object")
    unknown = sorted(set(data) - set(_GOAL_FIELDS))
    if unknown:
        raise GoalError("(root)", f"unknown field(s): {', '.join(unknown)}", unknown)
    weights = data.get("fitness")
    if weights is not None:
        if not isinstance(weights, dict) or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool) for v in weights.values()):
            raise GoalError("fitness", "must map fitness parts to numbers", [weights])
        bad = sorted(set(weights) - set(FITNESS_KEYS))
        if bad:
            raise GoalError("fitness", f"unknown part(s): {', '.join(bad)}; "
                            f"known: {', '.join(FITNESS_KEYS)}", bad)

    archetype = data.get("archetype")
    if archetype not in ARCHETYPES:
        raise GoalError(
            "archetype", f"{archetype!r} is not one of {', '.join(ARCHETYPES)}", [archetype]
        )
    canon = _canonicalizer(deck_names)
    default_thing, default_win = _DEFAULTS[archetype]
    thing_raw = data.get("thing", default_thing)
    win_raw = data.get("win", default_win)
    if thing_raw is None:
        raise GoalError("thing", f"archetype {archetype!r} has no default; say what the commander's thing is")
    if win_raw is None:
        raise GoalError("win", f"archetype {archetype!r} has no default; say what winning looks like")

    turn = data.get("commander_turn", max(1, int(commander_mv)))
    if not isinstance(turn, int) or isinstance(turn, bool) or turn < 1:
        raise GoalError("commander_turn", "must be a whole number of turns, 1 or more", [turn])

    target_round = data.get("target_round")
    if target_round is not None and (
            not isinstance(target_round, int) or isinstance(target_round, bool) or target_round < 1):
        raise GoalError("target_round", "must be a whole number of rounds, 1 or more", [target_round])

    walled = data.get("walled_from_turn", 4)
    if walled is not None and not _turn_number(walled):
        raise GoalError("walled_from_turn", "must be a whole turn number, 1 or more, or null",
                        [walled])
    menace_until = data.get("menace_evasive_until_turn", 6)
    if not _turn_number(menace_until):
        raise GoalError("menace_evasive_until_turn", "must be a whole turn number, 1 or more",
                        [menace_until])

    return Goal(
        archetype=archetype,
        commander_turn=turn,
        thing=_condition(thing_raw, "thing", canon),
        win=_condition(win_raw, "win", canon),
        engine=_engine(data.get("engine", {}), canon),
        disruption=_disruption(data["disruption"]) if "disruption" in data else None,
        opponent_win=_opponent_win(data["opponent_win"]) if "opponent_win" in data else None,
        target_round=target_round,
        blockers=_blockers(data["blockers"]) if "blockers" in data else (),
        walled_from_turn=walled,
        menace_evasive_until_turn=menace_until,
    )


def _turn_number(value) -> bool:
    return _whole(value) and value >= 1


def life_threshold(cond: Condition) -> float | None:
    """The smallest `opponent_life_lost` a win condition asks for, or None
    when no branch of it is won by life loss (draw-out, commander damage)."""
    found = [cond.n] if cond.kind == "opponent_life_lost" else []
    found += [t for child in cond.children if (t := life_threshold(child)) is not None]
    return min(found) if found else None


def condition_names(cond: Condition) -> tuple[str, ...]:
    """Every card a condition names, in order, without repeats."""
    out: list[str] = []
    for name in cond.names:
        if name not in out:
            out.append(name)
    for child in cond.children:
        for name in condition_names(child):
            if name not in out:
                out.append(name)
    return tuple(out)


def describe(cond: Condition) -> str:
    """A short stable label, used to report which win condition fired."""
    if cond.kind == "commander":
        return "commander"
    if cond.kind == "count":
        return f"count:{cond.key}>={cond.n:g}"
    if cond.kind in NUMERIC_CONDITIONS:
        return f"{cond.kind}>={cond.n:g}"
    if cond.kind == "cast":
        return f"cast:{cond.names[0]}"
    if cond.kind == "assembled":
        return "assembled:" + "+".join(cond.names)
    if cond.kind == "battlefield":
        return "battlefield:" + "+".join("|".join(slot) for slot in cond.slots)
    return f"{cond.kind}(" + ", ".join(describe(c) for c in cond.children) + ")"


def _canonicalizer(deck_names: Iterable[str]):
    """Match names case-insensitively, and an MDFC by its front face."""
    index: dict[str, str] = {}
    for name in deck_names:
        index.setdefault(name.casefold(), name)
        index.setdefault(name.partition("//")[0].strip().casefold(), name)

    def canon(names, field: str) -> tuple[str, ...]:
        missing = [n for n in names if not isinstance(n, str) or n.casefold() not in index]
        if missing:
            raise GoalError(field, f"not in the deck: {', '.join(map(str, missing))}", missing)
        return tuple(index[n.casefold()] for n in names)

    return canon


def _condition(raw, field: str, canon) -> Condition:
    if raw == "commander":
        return Condition("commander")
    if not isinstance(raw, dict) or not raw:
        raise GoalError(field, f"{raw!r} is not a condition", [raw])
    if "count" in raw:
        extra = sorted(set(raw) - {"count", "min"})
        if extra:
            raise GoalError(field, f"unknown field(s) in count: {', '.join(extra)}", extra)
        tag = raw["count"]
        if tag not in COUNT_TAGS:
            raise GoalError(f"{field}.count", f"{tag!r} is not one of {', '.join(COUNT_TAGS)}", [tag])
        return Condition("count", key=tag, n=_number(raw.get("min", 1), f"{field}.min"))
    if len(raw) != 1:
        raise GoalError(field, f"a condition has exactly one key, got {sorted(raw)}", sorted(raw))

    ((kind, value),) = raw.items()
    where = f"{field}.{kind}"
    if kind in ("all", "any"):
        if not isinstance(value, list) or not value:
            raise GoalError(where, "must be a non-empty list")
        return Condition(kind, children=tuple(
            _condition(child, f"{where}[{i}]", canon) for i, child in enumerate(value)
        ))
    if kind in NUMERIC_CONDITIONS:
        return Condition(kind, n=_number(value, where))
    if kind == "cast":
        if not isinstance(value, str):
            raise GoalError(where, "must be one card name", [value])
        return Condition("cast", names=canon([value], where))
    if kind == "assembled":
        if not isinstance(value, list) or not value:
            raise GoalError(where, "must be a non-empty list of card names")
        return Condition("assembled", names=canon(value, where))
    if kind == "battlefield":
        # Each entry is a card, or a list of cards any one of which fills it.
        if not isinstance(value, list) or not value or not all(
                isinstance(v, str) or (isinstance(v, list) and v) for v in value):
            raise GoalError(where, "must be a non-empty list of card names or lists of alternatives")
        slots = tuple(canon([v], where) if isinstance(v, str) else _alternatives(v, where, canon)
                      for v in value)
        names = tuple(dict.fromkeys(n for slot in slots for n in slot))
        return Condition("battlefield", names=names, slots=slots)
    raise GoalError(field, f"unknown condition {kind!r}", [kind])


def _alternatives(names: list, where: str, canon) -> tuple[str, ...]:
    """An any-of slot keeps the cards the deck has, so one goal file can judge
    a version that cut some of them. A slot with none of them is an error."""
    kept = []
    for name in names:
        try:
            kept.extend(canon([name], where))
        except GoalError:
            continue
    if not kept:
        return canon(names, where)  # raises, naming every missing card
    return tuple(kept)


def _engine(raw, canon) -> tuple[tuple[str, EngineSpec], ...]:
    if not isinstance(raw, dict):
        raise GoalError("engine", "must be an object keyed by card name")
    allowed = {f.name for f in fields(EngineSpec)}
    out = []
    for name, spec in raw.items():
        (card,) = canon([name], "engine")
        where = f"engine.{card}"
        if not isinstance(spec, dict):
            raise GoalError(where, "must be an object")
        unknown = sorted(set(spec) - allowed)
        if unknown:
            raise GoalError(where, f"unknown field(s): {', '.join(unknown)}", unknown)
        on = spec.get("on")
        if on is not None and on not in TRIGGER_EVENTS:
            raise GoalError(f"{where}.on", f"{on!r} is not one of {', '.join(TRIGGER_EVENTS)}", [on])
        also_on = spec.get("also_on")
        if also_on is not None and also_on not in TRIGGER_EVENTS:
            raise GoalError(f"{where}.also_on", f"{also_on!r} is not one of {', '.join(TRIGGER_EVENTS)}",
                            [also_on])
        priority = spec.get("priority")
        if priority is not None and priority not in PRIORITIES:
            raise GoalError(f"{where}.priority", f"{priority!r} is not one of {', '.join(PRIORITIES)}", [priority])
        ints = {}
        for key in _INT_SPEC_FIELDS:
            value = spec.get(key, 0)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise GoalError(f"{where}.{key}", "must be a whole number, 0 or more", [value])
            ints[key] = value
        bools = {}
        for key in _BOOL_SPEC_FIELDS:
            value = spec.get(key, False)
            if not isinstance(value, bool):
                raise GoalError(f"{where}.{key}", "must be true or false", [value])
            bools[key] = value
        if on is None and (any(ints[k] for k in ("drain", "draw", "treasure", "tokens", "damage"))
                           or bools["tokens_per_blue_pip"]):
            raise GoalError(f"{where}.on", "a trigger effect needs an `on` event")
        extra_combat = spec.get("extra_combat")
        if extra_combat is not None and not (isinstance(extra_combat, str)
                                             and _MANA_COST.fullmatch(extra_combat)):
            raise GoalError(f"{where}.extra_combat", "must be a mana cost in symbols, e.g. \"{3}{R}{R}\"",
                            [extra_combat])
        alt_cost = spec.get("alt_cost")
        if alt_cost is not None and not (isinstance(alt_cost, str) and _MANA_COST.fullmatch(alt_cost)):
            raise GoalError(f"{where}.alt_cost", "must be a mana cost in symbols, e.g. \"{W}{U}{B}{R}{G}\"",
                            [alt_cost])
        flashback = spec.get("flashback")
        if flashback is not None and not (isinstance(flashback, str) and _MANA_COST.fullmatch(flashback)):
            raise GoalError(f"{where}.flashback", "must be a mana cost in symbols, e.g. \"{5}{U}{U}\"",
                            [flashback])
        overload = spec.get("overload")
        if overload is not None and not (isinstance(overload, str) and _MANA_COST.fullmatch(overload)):
            raise GoalError(f"{where}.overload", "must be a mana cost in symbols, e.g. \"{6}{U}\"",
                            [overload])
        transmute = spec.get("transmute")
        if transmute is not None and not (isinstance(transmute, str) and _MANA_COST.fullmatch(transmute)):
            raise GoalError(f"{where}.transmute", "must be a mana cost in symbols, e.g. \"{1}{U}{U}\"",
                            [transmute])
        mass_reanimate = spec.get("mass_reanimate")
        if mass_reanimate is not None and mass_reanimate not in MASS_REANIMATE:
            raise GoalError(f"{where}.mass_reanimate",
                            f"{mass_reanimate!r} is not one of {', '.join(MASS_REANIMATE)}", [mass_reanimate])
        land_types = spec.get("land_types", "")
        if not isinstance(land_types, str):
            raise GoalError(f"{where}.land_types", "must be land types, e.g. \"forest\"", [land_types])
        dig_type = spec.get("dig_type", "")
        if not isinstance(dig_type, str):
            raise GoalError(f"{where}.dig_type", "must be card types, e.g. \"artifact|enchantment\"", [dig_type])
        types = {}
        for key in _TYPE_SPEC_FIELDS:
            value = spec.get(key, "")
            if not isinstance(value, str):
                raise GoalError(f"{where}.{key}", "must be a creature type, e.g. \"Merfolk\"", [value])
            types[key] = value
        mana_colors = _mana_colors(spec.get("mana_colors", ""), f"{where}.mana_colors")
        if ints["mana"] and not mana_colors:
            raise GoalError(f"{where}.mana_colors", "`mana` needs the colors it makes, e.g. \"WUBRG\"")
        out.append((card, EngineSpec(
            on=on, priority=priority, alt_cost=alt_cost, mana_colors=mana_colors,
            extra_combat=extra_combat, also_on=also_on, mass_reanimate=mass_reanimate,
            flashback=flashback, transmute=transmute, overload=overload, dig_type=dig_type.lower(),
            land_types=land_types.lower(),
            token_power=_number(spec.get("token_power", 1), f"{where}.token_power"),
            **ints, **bools, **types,
        )))
    return tuple(out)


def _blockers(raw) -> tuple[BlockerBand, ...]:
    if not isinstance(raw, list) or not raw:
        raise GoalError("blockers", "must be a non-empty list of turn bands")
    bands = []
    for i, band in enumerate(raw):
        where = f"blockers[{i}]"
        if not isinstance(band, dict) or set(band) != {"from_turn", "count", "power"}:
            raise GoalError(where, "must be an object with from_turn, count [fewest, most], and power")
        from_turn, count, power = band["from_turn"], band["count"], band["power"]
        if not _whole(from_turn) or from_turn < 1:
            raise GoalError(f"{where}.from_turn", "must be a whole number, 1 or more", [from_turn])
        if not (isinstance(count, list) and len(count) == 2 and all(_whole(n) and n >= 0 for n in count)
                and count[0] <= count[1]):
            raise GoalError(f"{where}.count", "must be [fewest, most], whole numbers, fewest first", [count])
        if not _whole(power) or power < 0:
            raise GoalError(f"{where}.power", "must be a whole number, 0 or more", [power])
        bands.append(BlockerBand(from_turn, (count[0], count[1]), power))
    return tuple(sorted(bands, key=lambda b: b.from_turn))


def _whole(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _mana_colors(value, field: str) -> frozenset[str]:
    if not isinstance(value, str) or not set(value.upper()) <= _MANA_COLORS:
        raise GoalError(field, "must be a string of mana symbols from WUBRGC, e.g. \"WUBRG\"", [value])
    return frozenset(value.upper())


def _opponent_win(raw) -> OpponentWin:
    if not isinstance(raw, dict):
        raise GoalError("opponent_win", "must be an object")
    unknown = sorted(set(raw) - {"from_turn", "answers", "every"})
    if unknown:
        raise GoalError("opponent_win", f"unknown field(s): {', '.join(unknown)}", unknown)
    from_turn = raw.get("from_turn", 5)
    if not isinstance(from_turn, int) or isinstance(from_turn, bool) or from_turn < 1:
        raise GoalError("opponent_win.from_turn", "must be a whole number of turns, 1 or more",
                        [from_turn])
    answers = raw.get("answers", list(ANSWER_KINDS))
    bad = [a for a in answers if a not in ANSWER_KINDS] if isinstance(answers, list) else [answers]
    if bad or not answers:
        raise GoalError("opponent_win.answers", f"must be a list drawn from {', '.join(ANSWER_KINDS)}",
                        bad)
    every = raw.get("every")
    if every is not None:
        if isinstance(every, int) and not isinstance(every, bool):
            every = [every, every]
        ok = (isinstance(every, list) and len(every) == 2
              and all(isinstance(n, int) and not isinstance(n, bool) and n >= 1 for n in every)
              and every[0] <= every[1])
        if not ok:
            raise GoalError("opponent_win.every", "must be a number of rounds, or [fewest, most]", [every])
        every = (every[0], every[1])
    return OpponentWin(from_turn=from_turn, answers=tuple(answers), every=every)


def _disruption(raw) -> Disruption:
    if not isinstance(raw, dict):
        raise GoalError("disruption", "must be an object")
    unknown = sorted(set(raw) - {"commander_removal", "board_wipe", "from_turn"})
    if unknown:
        raise GoalError("disruption", f"unknown field(s): {', '.join(unknown)}", unknown)
    chances = {}
    for key in ("commander_removal", "board_wipe"):
        value = _number(raw.get(key, 0), f"disruption.{key}")
        if value > 1:
            raise GoalError(f"disruption.{key}", "is a chance per turn, between 0 and 1", [value])
        chances[key] = value
    from_turn = raw.get("from_turn", 4)
    if not isinstance(from_turn, int) or isinstance(from_turn, bool) or from_turn < 1:
        raise GoalError("disruption.from_turn", "must be a whole number of turns, 1 or more", [from_turn])
    return Disruption(from_turn=from_turn, **chances)


def _number(value, field: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
        raise GoalError(field, "must be a number, 0 or more", [value])
    return float(value)
