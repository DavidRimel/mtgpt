"""Noncreature-spell token makers and creature-type power: Namor the Sub-Mariner.

Namor makes a 1/1 Merfolk token for each blue mana symbol in the cost of each
noncreature spell you cast, and his power is the number of Merfolk you control
(himself included). Merfolk lords pump only Merfolk.
"""

import pytest

from mtgpt.goal import GoalError, load_goal
from mtgpt.goldfish.engine import apply, from_dict, legal_actions, to_dict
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


def game(*spells, engine=None, commander_out=True, opponent_win=None, win=NEVER,
         disruption=None, **kw):
    deck = ResolvedDeck(commanders=(NAMOR,),
                        cards=tuple((1, s) for s in spells) + ((99 - len(spells), ISLAND),))
    goal = {"archetype": "custom", "thing": "commander", "win": win,
            "engine": {**NAMOR_ENGINE, **(engine or {})}}
    if opponent_win:
        goal["opponent_win"] = opponent_win
    if disruption:
        goal["disruption"] = disruption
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


# --- Merfolk spells, combat damage, Coat of Arms ----------------------------------

WATERS = card("Fish Waters", "Enchantment", "", mana_cost="{2}{U}", identity="U")
BIDENT = card("Fish Bident", "Artifact", "", mana_cost="{2}{U}{U}", identity="U")
DISCOVERY = card("Fish Discovery", "Enchantment", "", mana_cost="{3}{U}{U}", identity="U")
COAT = card("Fish Coat", "Artifact", "", mana_cost="{5}", identity="", colors="")


def test_a_cast_type_trigger_fires_only_for_spells_of_that_type():
    s = game(WATERS, FISH, BEAR, hand=["Fish Guy", "Blue Bear"], lands_in_play=4,
             commander_out=False, on_board=["Fish Waters"],
             engine={"Fish Waters": {"on": "spell_cast", "cast_type": "Merfolk", "tokens": 1,
                                     "token_type": "Merfolk"}})
    s = apply(s, {"cast": "Blue Bear"})
    assert tokens(s) == []
    s = apply(s, {"cast": "Fish Guy"})
    assert [t.token_type for t in tokens(s)] == ["Merfolk"]


def test_combat_damage_fires_once_per_creature_that_connects():
    s = game(BIDENT, FISH, BEAR, lands_in_play=0, commander_out=False,
             on_board=["Fish Bident", "Fish Guy", "Blue Bear"],
             engine={"Fish Bident": {"on": "combat_damage", "draw": 1}})
    hand = len(s.hand)
    s = apply(s, PASS)
    assert len(s.hand) == hand + 2 + 1  # two creatures connected, then next turn's draw


def test_a_subject_type_trigger_ignores_other_creatures():
    s = game(DISCOVERY, FISH, BEAR, lands_in_play=0, commander_out=False,
             on_board=["Fish Discovery", "Fish Guy", "Blue Bear"],
             engine={"Fish Discovery": {"on": "creature_etb", "also_on": "combat_damage",
                                        "subject_type": "Merfolk", "draw": 1}})
    hand = len(s.hand)
    s = apply(s, PASS)
    assert len(s.hand) == hand + 1 + 1  # only Fish Guy's hit draws


def test_coat_of_arms_counts_others_sharing_a_creature_type():
    s = game(COAT, FISH, LORD, BEAR, lands_in_play=0, commander_out=False,
             on_board=["Fish Coat", "Fish Guy", "Fish Lord", "Blue Bear"],
             engine={"Fish Coat": {"coat_of_arms": True}})
    s = apply(s, PASS)
    # The two Merfolk get +1 each; the Bear shares a type with nothing.
    assert s.opponent_life_lost == (1 + 1) + (1 + 1) + 2


def test_namor_shares_a_type_with_merfolk_tokens_under_coat_of_arms():
    s = game(COAT, DOUBLE, hand=["Double Blue"], lands_in_play=2, on_board=["Fish Coat"],
             engine={"Fish Coat": {"coat_of_arms": True}})
    s = apply(s, {"cast": "Double Blue"})
    s = apply(s, PASS)
    # Namor: 3 Merfolk, +2 from the two tokens sharing Merfolk.
    assert s.commander_damage == 3 + 2


def test_combat_damage_triggers_do_not_resolve_once_the_damage_has_won():
    # Opponents at 0 lose before the draw triggers resolve: no decking on the winning swing.
    s = game(BIDENT, FISH, BEAR, lands_in_play=0, commander_out=False,
             on_board=["Fish Bident", "Fish Guy", "Blue Bear"],
             engine={"Fish Bident": {"on": "combat_damage", "draw": 1}},
             win={"opponent_life_lost": 120})
    del s.library[1:]  # one card left: two draws would deck
    s.opponent_life_lost = 120 - 3
    s = apply(s, PASS)
    assert s.loss_by is None and s.checkpoints["win"] is not None


def test_an_optional_draw_stops_before_the_library_runs_low():
    s = game(BIDENT, FISH, BEAR, LORD, lands_in_play=0, commander_out=False,
             on_board=["Fish Bident", "Fish Guy", "Blue Bear", "Fish Lord"],
             engine={"Fish Bident": {"on": "combat_damage", "draw": 1, "may": True}})
    del s.library[16:]
    s = apply(s, PASS)
    assert len(s.library) == 15 - 1  # one optional draw down to the floor, then next turn's draw


COUNTER_TWO = card("Fish Counter Two", "Instant", "Counter target spell.", mana_cost="{U}{U}",
                   identity="U")
ALWAYS_REMOVAL = {"commander_removal": 1.0, "board_wipe": 0.0, "from_turn": 2}


def test_the_last_answer_is_kept_for_the_win_threat_rather_than_spent_on_removal():
    s = game(COUNTER, hand=["Fish Counter"], lands_in_play=2, disruption=ALWAYS_REMOVAL,
             opponent_win={"from_turn": 3, "answers": ["counterspell"]})
    s = apply(s, PASS)  # turn 2: removal comes for Namor
    assert "Fish Counter" in [s.cards[i].name for i in s.hand]
    assert not any(p.card is not None and s.cards[p.card].is_commander for p in s.battlefield)


def test_a_spare_answer_still_protects_the_commander():
    s = game(COUNTER, COUNTER_TWO, hand=["Fish Counter", "Fish Counter Two"], lands_in_play=2,
             disruption=ALWAYS_REMOVAL, opponent_win={"from_turn": 3, "answers": ["counterspell"]})
    s = apply(s, PASS)
    assert len([i for i in s.hand if "Counter" in s.cards[i].name]) == 1
    assert any(p.card is not None and s.cards[p.card].is_commander for p in s.battlefield)


def test_without_a_fast_table_the_only_counter_protects_the_commander():
    s = game(COUNTER, hand=["Fish Counter"], lands_in_play=2, disruption=ALWAYS_REMOVAL)
    s = apply(s, PASS)
    assert any(p.card is not None and s.cards[p.card].is_commander for p in s.battlefield)


LENS = card("Island Lens", "Artifact", "", mana_cost="{3}", identity="", colors="")


def test_an_island_mana_static_makes_each_island_tap_for_one_more():
    s = game(LENS, TRIPLE, hand=["Triple Blue"], lands_in_play=2, on_board=["Island Lens"],
             engine={"Island Lens": {"island_mana": 1}})
    s = apply(s, {"cast": "Triple Blue"})  # four mana from two Islands
    assert len(tokens(s)) == 3


def test_without_the_static_two_islands_cannot_pay_four():
    s = game(LENS, TRIPLE, hand=["Triple Blue"], lands_in_play=2, on_board=["Island Lens"])
    assert {"cast": "Triple Blue"} not in legal_actions(s)
