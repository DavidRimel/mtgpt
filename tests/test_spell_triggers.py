"""Spell-trigger engines and free answers (Bria deck gaps, 2026-12-29).

- `grow_on_cast: N`: a permanent +N/+N per noncreature spell (Sprite Dragon).
- `on: "second_spell_cast"`: fires on your second spell each turn (Jori En, Cori-Steel Cutter).
- `token_prowess`: the tokens a trigger makes have prowess (Cori-Steel's Monks, Ral's Otters).
- Alternate costs on held answers, parsed from text, used when there is no mana:
  free with a commander on the battlefield (Fierce Guardianship, Deflecting Swat),
  exile N other blue cards from hand (Force of Negation, Force of Will, Commandeer),
  return an Island you control (Daze).
"""

from mtgpt.effects import effect_of
from mtgpt.goldfish import engine as eng
from mtgpt.goldfish.engine import apply
from mtgpt.models import ResolvedDeck

from simdeck import NEVER, card, rigged

PASS = {"pass": True}
PRISM = card("Prism Land", "Land", "{T}: Add one mana of any color.", produced_mana="WUBRG",
             identity="", colors="")
ISLAND = card("Island", "Basic Land — Island", "({T}: Add {U}.)", produced_mana="U", identity="")
CMDR = card("Bria Stand-in", "Legendary Creature — Otter Rogue", "", mana_cost="{2}{U}{R}",
            power=3.0, identity="UR")
DRAGON = card("Dragon", "Creature — Faerie Dragon", "", mana_cost="{U}{R}", power=1.0,
              identity="UR", keywords=("Flying", "Haste"))
JORI = card("Jori", "Legendary Creature — Merfolk Wizard", "", mana_cost="{1}{U}{R}", power=3.0,
            identity="UR")
OPT = card("Opt", "Instant", "Scry 1. Draw a card.", mana_cost="{U}", identity="U")
OPT2 = card("Opt Two", "Instant", "Scry 1. Draw a card.", mana_cost="{U}", identity="U")
OPT3 = card("Opt Three", "Instant", "Scry 1. Draw a card.", mana_cost="{U}", identity="U")
FON = card("Force of Negation", "Instant",
           "If it's not your turn, you may exile a blue card from your hand rather than pay this "
           "spell's mana cost.\nCounter target noncreature spell.", mana_cost="{1}{U}{U}", identity="U")
FIERCE = card("Fierce Guardianship", "Instant",
              "If you control a commander, you may cast this spell without paying its mana cost.\n"
              "Counter target noncreature spell.", mana_cost="{2}{U}", identity="U")
DAZE = card("Daze", "Instant", "You may return an Island you control to its owner's hand rather "
            "than pay this spell's mana cost.\nCounter target spell unless its controller pays {1}.",
            mana_cost="{1}{U}", identity="U")
COMMANDEER = card("Commandeer", "Instant",
                  "You may exile two blue cards from your hand rather than pay this spell's mana "
                  "cost.\nGain control of target noncreature spell.", mana_cost="{5}{U}{U}", identity="U")
SPELLS = (DRAGON, JORI, OPT, OPT2, OPT3, FON, FIERCE, DAZE, COMMANDEER)


def game(*, on_board=(), hand=(), engine=None, lands=3, land="Prism Land", commander_out=False,
         attempts=False):
    deck = ResolvedDeck(commanders=(CMDR,), cards=tuple((1, s) for s in SPELLS)
                        + ((45, PRISM), (45, ISLAND)))
    goal = {"archetype": "custom", "thing": "commander", "win": NEVER, "engine": engine or {}}
    if attempts:
        goal["opponent_win"] = {"from_turn": 1, "every": [1, 1], "answers": ["counterspell"]}
    s = rigged(source=deck, land=land, goal=goal, lands_in_play=lands, hand=hand,
               on_board=on_board, commander_out=commander_out)
    for p in s.battlefield:
        p.entered = -1
    return s


def test_grow_on_cast_is_permanent():
    s = game(on_board=["Dragon"], hand=["Opt"], engine={"Dragon": {"grow_on_cast": 1}})
    s = apply(s, {"cast": "Opt"})
    dragon = next(p for p in s.battlefield if p.name == "Dragon")
    assert dragon.power == 2.0
    s = apply(s, PASS)
    assert next(p for p in s.battlefield if p.name == "Dragon").power == 2.0


def test_second_spell_trigger_fires_once_on_the_second_spell():
    s = game(on_board=["Jori"], hand=["Opt", "Opt Two", "Opt Three"],
             engine={"Jori": {"on": "second_spell_cast", "tokens": 1}})
    tokens = lambda st: sum(1 for p in st.battlefield if p.card is None and p.is_creature)
    s = apply(s, {"cast": "Opt"})
    assert tokens(s) == 0
    s = apply(s, {"cast": "Opt Two"})
    assert tokens(s) == 1
    s = apply(s, {"cast": "Opt Three"})
    assert tokens(s) == 1


def test_tokens_with_prowess_grow_with_spells():
    s = game(on_board=["Jori"], hand=["Opt", "Opt Two"],
             engine={"Jori": {"on": "noncreature_cast", "tokens": 1, "token_prowess": True}})
    s = apply(apply(s, {"cast": "Opt"}), {"cast": "Opt Two"})
    first = next(p for p in s.battlefield if p.card is None and p.is_creature)
    assert first.temp_power == 1.0  # made by Opt, pumped by Opt Two


def test_alternate_costs_are_parsed():
    assert effect_of(FIERCE).alt_cost_kind == "commander"
    assert effect_of(FON).alt_cost_kind == "pitch:1"
    assert effect_of(COMMANDEER).alt_cost_kind == "pitch:2"
    assert effect_of(DAZE).alt_cost_kind == "island"
    assert effect_of(OPT).alt_cost_kind == ""


def tapped_out(s):
    for p in s.battlefield:
        if p.is_land:
            p.tapped = True
    return s


def attempt(s):
    s.attempt_rounds = [s.turn]
    eng._opponent_win_attempt(s)
    return s


def test_fierce_guardianship_is_free_with_a_commander_out():
    s = attempt(tapped_out(game(hand=["Fierce Guardianship"], commander_out=True, attempts=True)))
    assert not s.over and s.win_attempts[-1]["by"] == "Fierce Guardianship"


def test_fierce_guardianship_without_a_commander_needs_mana():
    s = attempt(tapped_out(game(hand=["Fierce Guardianship"], attempts=True)))
    assert s.over


def test_force_of_negation_pitches_another_blue_card():
    s = attempt(tapped_out(game(hand=["Force of Negation", "Opt"], attempts=True)))
    assert not s.over
    assert [s.cards[i].name for i in s.hand] == []


def test_force_of_negation_alone_cannot_pitch():
    assert attempt(tapped_out(game(hand=["Force of Negation"], attempts=True))).over


def test_commandeer_needs_two_other_blue_cards():
    assert attempt(tapped_out(game(hand=["Commandeer", "Opt"], attempts=True))).over
    s = attempt(tapped_out(game(hand=["Commandeer", "Opt", "Opt Two"], attempts=True)))
    assert not s.over and s.hand == []


def test_daze_returns_an_island():
    s = attempt(tapped_out(game(hand=["Daze"], land="Island", attempts=True)))
    assert not s.over
    assert [s.cards[i].name for i in s.hand] == ["Island"]
    assert sum(1 for p in s.battlefield if p.is_land) == 2


def test_no_mana_is_held_back_for_a_free_answer():
    free = game(hand=["Fierce Guardianship"], commander_out=True, attempts=True)
    assert eng.answer_reserve(free) == 0
    costed = game(hand=["Fierce Guardianship"], attempts=True)
    assert eng.answer_reserve(costed) == 3


PACT = card("Pact", "Instant", "Counter target spell.\nAt the beginning of your next upkeep, pay "
            "{3}{U}{U}. If you don't, you lose the game.", mana_cost="{0}", identity="U")


def test_a_pact_it_cannot_pay_for_is_not_spent_on_removal():
    deck = ResolvedDeck(commanders=(CMDR,), cards=((1, PACT), (1, OPT), (97, PRISM)))
    goal = {"archetype": "custom", "thing": "commander", "win": NEVER}

    def board(lands):
        s = rigged(source=deck, land="Prism Land", goal=goal, lands_in_play=lands,
                   hand=["Pact"], commander_out=True)
        eng._event(s, "commander_removal")
        return s

    assert board(lands=4).events[-1]["stopped"] is False     # {3}{U}{U} unpayable: Bria dies
    assert board(lands=5).events[-1]["stopped"] is True      # payable: the pact is spent
