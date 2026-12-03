"""Wheels: each player discards their hand and draws seven (Wheel of Fortune).

`wheel: true` on a spell discards your hand, draws seven, and fires
`opponent_draw` once per card each opponent draws (3 x 7 = 21). Smothering Tithe
listens with `also_on: "opponent_draw"`: no one pays during a wheel. The pilot
casts a wheel only with an `opponent_draw` payoff out or two or fewer other
cards in hand.
"""

from mtgpt.goldfish.engine import apply, legal_actions
from mtgpt.models import ResolvedDeck

from simdeck import NEVER, card, rigged

PRISM = card("Prism Land", "Land", "{T}: Add one mana of any color.", produced_mana="WUBRG",
             identity="", colors="")
BOSS = card("Boss", "Legendary Creature — Dwarf", "", mana_cost="{R}{W}{B}", power=2.0,
            identity="RWB")
WHEEL = card("Spin Wheel", "Sorcery", "", mana_cost="{2}{R}", identity="R")
TITHE = card("Tithe Thing", "Enchantment", "", mana_cost="{1}{W}", identity="W")
FILLER = [card(f"Filler {i}", "Sorcery", "", mana_cost="{9}", identity="R") for i in range(4)]

ENGINE = {"Spin Wheel": {"wheel": True},
          "Tithe Thing": {"on": "upkeep", "treasure": 1, "also_on": "opponent_draw"}}


def game(hand, on_board=()):
    spells = [WHEEL, TITHE, *FILLER]
    deck = ResolvedDeck(commanders=(BOSS,),
                        cards=tuple((1, s) for s in spells) + ((99 - len(spells), PRISM),))
    goal = {"archetype": "custom", "thing": "commander", "win": NEVER, "engine": ENGINE}
    return rigged(source=deck, land="Prism Land", goal=goal, hand=hand, lands_in_play=3,
                  on_board=on_board)


def test_a_wheel_discards_the_hand_and_draws_seven():
    s = game(["Spin Wheel", "Filler 0"], on_board=["Tithe Thing"])
    s = apply(s, {"cast": "Spin Wheel"})
    assert len(s.hand) == 7
    assert any(s.cards[i].name == "Filler 0" for i in s.graveyard)


def test_tithe_makes_a_treasure_per_opponent_draw_on_a_wheel():
    s = game(["Spin Wheel"], on_board=["Tithe Thing"])
    s = apply(s, {"cast": "Spin Wheel"})
    assert s.treasures == 21


def test_the_wheel_waits_without_a_payoff_while_the_hand_is_full():
    s = game(["Spin Wheel", "Filler 0", "Filler 1", "Filler 2"])
    assert {"cast": "Spin Wheel"} not in legal_actions(s)


def test_the_wheel_refills_a_small_hand_without_a_payoff():
    s = game(["Spin Wheel", "Filler 0"])
    assert {"cast": "Spin Wheel"} in legal_actions(s)


SHARE = card("Share Thing", "Enchantment", "", mana_cost="{2}{W}", identity="W")


def test_wheel_payoffs_pay_once_per_opponent():
    # Smuggler's Share: a card and a Treasure for each opponent who drew two or more.
    spells = [WHEEL, SHARE, *FILLER]
    deck = ResolvedDeck(commanders=(BOSS,),
                        cards=tuple((1, s) for s in spells) + ((99 - len(spells), PRISM),))
    goal = {"archetype": "custom", "thing": "commander", "win": NEVER,
            "engine": {"Spin Wheel": {"wheel": True},
                       "Share Thing": {"on": "upkeep", "treasure": 1, "draw": 1,
                                       "wheel_treasure": 3, "wheel_draw": 3}}}
    s = rigged(source=deck, land="Prism Land", goal=goal, hand=["Spin Wheel"], lands_in_play=3,
               on_board=["Share Thing"])
    s = apply(s, {"cast": "Spin Wheel"})
    assert s.treasures == 3
    assert len(s.hand) == 7 + 3
