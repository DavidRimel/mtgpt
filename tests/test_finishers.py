"""Finishers for a walled table (Bria deck, 2026-12-29).

- `overload: "{6}{U}"`: a held card can instead be cast for its overload cost as
  a finisher; with `clear_blockers` semantics it bounces every blocker this turn
  (Cyclonic Rift). The rule adds a mode, so the parsed effect (held removal) stays.
- `team_pump_once: N` (+N power to each creature you control this turn), with
  `storm: true` copying it once per spell cast before it this turn (Haze of Rage).
- `double_strike_one: true`: your biggest attacker gains double strike this turn
  (Temur Battle Rage).
- `tokens_once: N`: a spell makes N tokens on resolution (Otterball Antics).
"""

from mtgpt.goldfish import engine as eng
from mtgpt.goldfish.engine import apply, legal_actions
from mtgpt.goldfish.policy import choose
from mtgpt.models import ResolvedDeck

from simdeck import NEVER, card, rigged

PASS = {"pass": True}
PRISM = card("Prism Land", "Land", "{T}: Add one mana of any color.", produced_mana="WUBRG",
             identity="", colors="")
CMDR = card("Commander", "Legendary Creature — Otter", "", mana_cost="{2}{U}{R}", power=3.0,
            identity="UR")
BEAR = card("Bear", "Creature — Bear", "", mana_cost="{1}{R}", power=2.0, identity="R")
OX = card("Ox", "Creature — Ox", "", mana_cost="{2}{R}", power=4.0, identity="R")
RIFT = card("Rift", "Instant", "Return target nonland permanent you don't control to its owner's "
            "hand.\nOverload {6}{U}", mana_cost="{1}{U}", identity="U")
HAZE = card("Haze", "Sorcery", "Creatures you control get +1/+0 until end of turn.\nStorm",
            mana_cost="{1}{R}", identity="R")
OPT = card("Opt", "Instant", "Scry 1. Draw a card.", mana_cost="{U}", identity="U")
RAGE = card("Rage", "Instant", "Target creature gains double strike until end of turn.",
            mana_cost="{1}{R}", identity="R")
ANTICS = card("Antics", "Sorcery", "Create a 1/1 Otter creature token with prowess.",
              mana_cost="{1}{U}", identity="U")
SPELLS = (BEAR, OX, RIFT, HAZE, OPT, RAGE, ANTICS)
RULES = {"Rift": {"overload": "{6}{U}"}, "Haze": {"team_pump_once": 1, "storm": True},
         "Rage": {"double_strike_one": True},
         "Antics": {"tokens_once": 1, "token_type": "Otter", "token_prowess": True}}


def game(*, on_board=("Bear", "Ox"), hand=(), lands=7, walled=1, extra_goal=None):
    deck = ResolvedDeck(commanders=(CMDR,), cards=tuple((1, s) for s in SPELLS) + ((92, PRISM),))
    goal = {"archetype": "custom", "thing": "commander", "win": NEVER,
            "walled_from_turn": walled, "engine": RULES} | (extra_goal or {})
    s = rigged(source=deck, land="Prism Land", goal=goal, lands_in_play=lands, hand=hand,
               on_board=on_board)
    for p in s.battlefield:
        p.entered = -1
    for idx in s.command_zone:
        s.tax[idx] = 20
    return s


def test_overload_keeps_the_parsed_held_removal():
    s = game(hand=["Rift"])
    assert "removal" in next(s.cards[i] for i in s.hand).effect.held


def test_overload_is_offered_when_payable_and_clears_the_walls():
    s = game(hand=["Rift"])
    assert {"overload": "Rift"} in legal_actions(s)
    assert {"overload": "Rift"} not in legal_actions(game(hand=["Rift"], lands=6))
    s = apply(s, {"overload": "Rift"})
    assert s.walls_down_turn == s.turn
    assert apply(s, PASS).opponent_life_lost == 2 + 4


def test_the_pilot_overloads_rift_when_the_walls_hold_its_attackers():
    assert choose(game(hand=["Rift"])) == {"overload": "Rift"}
    assert choose(game(hand=["Rift"], walled=None)) == PASS  # nothing to clear


def test_team_pump_with_storm_counts_spells_before_it():
    s = game(hand=["Opt", "Haze"], walled=None)
    s = apply(apply(s, {"cast": "Opt"}), {"cast": "Haze"})
    assert apply(s, PASS).opponent_life_lost == (2 + 2) + (4 + 2)


def test_double_strike_one_doubles_the_biggest_attacker():
    s = apply(game(hand=["Rage"], walled=None), {"cast": "Rage"})
    assert apply(s, PASS).opponent_life_lost == 2 + 4 * 2


def test_tokens_once_makes_tokens_on_resolution():
    s = apply(game(hand=["Antics"]), {"cast": "Antics"})
    tokens = [p for p in s.battlefield if p.card is None and p.is_creature]
    assert len(tokens) == 1 and tokens[0].prowess and tokens[0].token_type == "Otter"


def test_new_state_survives_a_pilot_save():
    import dataclasses
    s = apply(game(hand=["Rage"], walled=None), {"cast": "Rage"})
    back = eng.from_dict(eng.to_dict(s))
    assert back.double_strike_one == s.double_strike_one
