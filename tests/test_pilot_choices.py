"""Pilot choices found in Vihaan pilot games (2026-12-02).

- The commander (or a Treasure animator) is never sent into a block that kills
  it unless the swing wins: losing Vihaan mid-turn switches the army off.
- A tutor takes a token doubler when a Treasure engine is out, and an extra
  combat when an army is out without one, before the thing's other names.
- A held answer stops an opponent's win attempt only if the mana left untapped
  at the end of your turn can cast it; from the round before attempts begin,
  the pilot keeps that much open unless a cast wins now.
"""

from mtgpt.goldfish.engine import apply, legal_actions
from mtgpt.goldfish.policy import choose
from mtgpt.models import ResolvedDeck

from simdeck import NEVER, card, rigged

PASS = {"pass": True}

VIHAAN = card("Vihaan, Goldwaker", "Legendary Creature — Dwarf Warlock", "",
              mana_cost="{R}{W}{B}", power=2.0, identity="RWB", colors="RWB")
PRISM = card("Prism Land", "Land", "{T}: Add one mana of any color.", produced_mana="WUBRG",
             identity="", colors="")
LORD = card("Grant Lord", "Enchantment", "", mana_cost="{2}{B}", identity="B")
ENGINE = card("Engine Thing", "Enchantment", "", mana_cost="{3}{B}", identity="B")
TITHE = card("Tithe Thing", "Enchantment", "", mana_cost="{1}{W}", identity="W")
DOUBLER = card("Doubler Thing", "Enchantment", "", mana_cost="{3}{W}", identity="W")
TUTOR = card("Find Enchantment", "Sorcery",
             "Search your library for an enchantment card, reveal it, put it into your hand, "
             "then shuffle.", mana_cost="{2}{W}", identity="W")
ANSWER = card("Exile Bolt", "Instant", "Exile target creature.", mana_cost="{1}{W}", identity="W")
BIG = card("Big Thing", "Creature — Ogre", "", mana_cost="{3}{B}", power=4.0, identity="B")

ANIMATE = {"Vihaan, Goldwaker": {"animate_treasures": 3, "haste_outlaws": True}}


def game(*spells, engine=None, thing="commander", hand=(), on_board=(), lands=0, **goal_extra):
    deck = ResolvedDeck(commanders=(VIHAAN,),
                        cards=tuple((1, s) for s in spells) + ((99 - len(spells), PRISM),))
    goal = {"archetype": "custom", "thing": thing, "win": NEVER,
            "engine": {**ANIMATE, **(engine or {})}, **goal_extra}
    return rigged(source=deck, land="Prism Land", goal=goal, commander_out=True, hand=hand,
                  on_board=on_board, lands_in_play=lands)


def test_the_commander_stays_home_rather_than_die_to_a_block():
    # Menacing Treasures stop at 1.5 damage per blocker, so a lone 3-power blocker
    # would take Vihaan (2) first. The Treasures still go; Vihaan does not.
    s = game(LORD, on_board=["Grant Lord"], engine={"Grant Lord": {"grants_menace": "artifact"}},
             blockers=[{"from_turn": 1, "count": [0, 0], "power": 3}])
    s.blocker_rolls = {1: (3, 0, 0)}
    s.treasures = s.army = 4
    s = apply(s, PASS)
    assert any(p.name == "Vihaan, Goldwaker" for p in s.battlefield)
    assert s.opponent_life_lost == 3 * 3


def test_a_tutor_takes_the_doubler_when_a_treasure_engine_is_out():
    s = game(ENGINE, TITHE, DOUBLER, TUTOR, hand=["Find Enchantment"], on_board=["Engine Thing"],
             lands=3,
             thing={"all": ["commander", {"battlefield": [["Tithe Thing", "Engine Thing"]]}]},
             engine={"Engine Thing": {"on": "upkeep", "treasure": 3},
                     "Tithe Thing": {"on": "upkeep", "treasure": 1},
                     "Doubler Thing": {"token_double": True}})
    s = apply(s, {"cast": "Find Enchantment"})
    assert choose(s) == {"tutor": "Doubler Thing"}


def test_a_held_answer_needs_untapped_mana_when_the_attempt_comes():
    s = game(ANSWER, hand=["Exile Bolt"], lands=0,
             opponent_win={"from_turn": 2, "every": [1, 1], "answers": ["removal"]})
    s.attempt_rounds = [2]
    s = apply(s, PASS)  # no lands, no Treasures: nothing to cast the answer with
    assert s.over and s.checkpoints["loss"] == 2


def test_an_answer_with_mana_up_stops_the_attempt():
    s = game(ANSWER, hand=["Exile Bolt"], lands=2,
             opponent_win={"from_turn": 2, "every": [1, 1], "answers": ["removal"]})
    s.attempt_rounds = [2]
    s = apply(s, PASS)
    assert not s.over
    assert "Exile Bolt" not in [s.cards[i].name for i in s.hand]


def test_the_pilot_keeps_mana_up_for_its_answer_before_an_attempt():
    s = game(ANSWER, BIG, hand=["Exile Bolt", "Big Thing"], lands=4,
             opponent_win={"from_turn": 2, "every": [1, 1], "answers": ["removal"]})
    s.attempt_rounds = [2]
    assert choose(s) == PASS  # casting the 4-drop would leave no mana for the answer
