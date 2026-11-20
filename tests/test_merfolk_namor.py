"""Noncreature-spell token makers and creature-type power: Namor the Sub-Mariner.

Namor makes a 1/1 Merfolk token for each blue mana symbol in the cost of each
noncreature spell you cast, and his power is the number of Merfolk you control
(himself included). Merfolk lords pump only Merfolk.
"""

import pytest

from mtgpt.goal import GoalError, load_goal
from mtgpt.goldfish.engine import apply, from_dict, to_dict
from mtgpt.models import ResolvedDeck

from simdeck import NEVER, card, rigged

PASS = {"pass": True}

NAMOR = card("Sea Prince", "Legendary Creature — Mutant Merfolk Villain", "",
             mana_cost="{1}{U}{U}", power=0.0, identity="U")
ISLAND = card("Island Land", "Basic Land — Island", "", produced_mana="U", identity="", colors="")
DOUBLE = card("Double Blue", "Instant", "", mana_cost="{U}{U}", identity="U")
TRIPLE = card("Triple Blue", "Sorcery", "", mana_cost="{1}{U}{U}{U}", identity="U")
SINGLE = card("Single Blue", "Artifact", "", mana_cost="{2}{U}", identity="U")
ROCK = card("Plain Rock", "Artifact", "", mana_cost="{3}", identity="", colors="")
FISH = card("Fish Guy", "Creature — Merfolk Wizard", "", mana_cost="{U}{U}", power=1.0, identity="U")
BEAR = card("Blue Bear", "Creature — Bear", "", mana_cost="{1}{U}", power=2.0, identity="U")
LORD = card("Fish Lord", "Creature — Merfolk", "", mana_cost="{U}{U}", power=1.0, identity="U")

NAMOR_ENGINE = {"Sea Prince": {"on": "noncreature_cast", "tokens_per_blue_pip": True,
                               "token_type": "Merfolk", "power_per_type": "Merfolk"}}


def game(*spells, engine=None, commander_out=True, opponent_win=None, **kw):
    deck = ResolvedDeck(commanders=(NAMOR,),
                        cards=tuple((1, s) for s in spells) + ((99 - len(spells), ISLAND),))
    goal = {"archetype": "custom", "thing": "commander", "win": NEVER,
            "engine": {**NAMOR_ENGINE, **(engine or {})}}
    if opponent_win:
        goal["opponent_win"] = opponent_win
    return rigged(source=deck, land=ISLAND.name, goal=goal, commander_out=commander_out, **kw)


def tokens(s):
    return [p for p in s.battlefield if p.card is None and p.is_creature]


def test_a_noncreature_spell_makes_a_token_per_blue_symbol():
    s = game(DOUBLE, hand=["Double Blue"], lands_in_play=2)
    s = apply(s, {"cast": "Double Blue"})
    assert len(tokens(s)) == 2
    assert all(t.token_type == "Merfolk" for t in tokens(s))


def test_generic_mana_does_not_count():
    s = game(TRIPLE, SINGLE, ROCK, hand=["Triple Blue", "Single Blue", "Plain Rock"],
             lands_in_play=10)
    s = apply(s, {"cast": "Triple Blue"})
    assert len(tokens(s)) == 3
    s = apply(s, {"cast": "Single Blue"})
    assert len(tokens(s)) == 4
    s = apply(s, {"cast": "Plain Rock"})
    assert len(tokens(s)) == 4


def test_a_creature_spell_makes_no_tokens():
    s = game(FISH, hand=["Fish Guy"], lands_in_play=2)
    s = apply(s, {"cast": "Fish Guy"})
    assert tokens(s) == []


def test_no_tokens_without_the_trigger_card_out():
    s = game(DOUBLE, hand=["Double Blue"], lands_in_play=2, commander_out=False)
    s = apply(s, {"cast": "Double Blue"})
    assert tokens(s) == []


def test_power_counts_merfolk_you_control_including_itself():
    s = game(DOUBLE, FISH, BEAR, hand=["Double Blue"], lands_in_play=2,
             on_board=["Fish Guy", "Blue Bear"])
    s = apply(s, {"cast": "Double Blue"})  # two Merfolk tokens, summoning sick
    s = apply(s, PASS)
    # Namor: himself + Fish Guy + 2 tokens = 4; Fish Guy 1; Bear 2.
    assert s.commander_damage == 4
    assert s.opponent_life_lost == 4 + 1 + 2


def test_a_typed_anthem_pumps_only_that_type():
    s = game(FISH, BEAR, LORD, lands_in_play=0, commander_out=False,
             on_board=["Fish Guy", "Blue Bear", "Fish Lord"],
             engine={"Fish Lord": {"anthem": 1, "anthem_type": "Merfolk"}})
    s = apply(s, PASS)
    assert s.opponent_life_lost == (1 + 1) + 2 + (1 + 1)


def test_tokens_keep_their_type_through_json():
    s = game(DOUBLE, hand=["Double Blue"], lands_in_play=2)
    s = apply(s, {"cast": "Double Blue"})
    back = from_dict(to_dict(s))
    assert [t.token_type for t in tokens(back)] == ["Merfolk", "Merfolk"]


@pytest.mark.parametrize("field,value", [("token_type", 3), ("power_per_type", True),
                                         ("anthem_type", ["Merfolk"])])
def test_type_fields_must_be_text(field, value):
    with pytest.raises(GoalError):
        load_goal({"archetype": "custom", "thing": "commander", "win": NEVER,
                   "engine": {"Sea Prince": {"on": "noncreature_cast", field: value}}},
                  deck_names=["Sea Prince", "Island Land"])


COUNTER = card("Fish Counter", "Instant", "Counter target spell.", mana_cost="{U}{U}", identity="U")


def test_answering_a_win_attempt_casts_the_answer_and_its_tokens_can_attack():
    s = game(COUNTER, hand=["Fish Counter"], lands_in_play=2,
             opponent_win={"from_turn": 2, "answers": ["counterspell"]})
    s = apply(s, PASS)  # combat, end turn 1; opponents attempt before turn 2
    assert not s.over and s.win_attempts[-1]["by"] == "Fish Counter"
    assert len(tokens(s)) == 2
    life = s.opponent_life_lost
    s = apply(s, PASS)  # turn 2 combat: the tokens made on the opponents' turn attack
    # Namor (himself + 2 tokens) plus two 1/1 tokens.
    assert s.opponent_life_lost - life == 3 + 2
