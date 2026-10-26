"""Blitz and reanimation: Henzie "Toolbox" Torre and the graveyard around it.

A blitz enabler on the battlefield (Henzie) lets creature spells of a mana value
or more be cast for their blitz cost: the creature has haste, is sacrificed at
the beginning of the end step, and draws a card when it dies. Henzie's blitz
costs {1} less per cast of the commander from the command zone.

Reanimation returns creature cards from your graveyard to the battlefield:
one-shot spells (Reanimate, Victimize, Living Death) and triggers on a
creature's own entering or dying (Junji, Bringer of the Last Gift), or on
sacrificing a creature (Riveteers Ascendancy).
"""

import pytest

from mtgpt.goal import GoalError, load_goal
from mtgpt.goldfish import policy
from mtgpt.goldfish.engine import Permanent, apply, find_card, from_dict, legal_actions, to_dict
from mtgpt.models import ResolvedDeck

from simdeck import NEVER, card, rigged

PASS = {"pass": True}

HENZIE = card("Blitz Boss", "Legendary Creature — Devil Rogue", "", mana_cost="{B}{R}{G}",
              power=2.0, identity="BRG")
PRISM = card("Prism Land", "Land", "{T}: Add one mana of any color.", produced_mana="WUBRG",
             identity="", colors="")
FORESTLAND = card("Forest Dual", "Land — Forest Swamp", "", produced_mana="BG", identity="", colors="")
OGRE = card("Big Ogre", "Creature — Ogre", "", mana_cost="{3}{R}", power=4.0, identity="R")
TITAN = card("Big Titan", "Creature — Giant", "", mana_cost="{4}{B}{B}", power=6.0, identity="B")
DRAKE = card("Big Drake", "Creature — Drake", "", mana_cost="{4}{R}", power=5.0, identity="R")
BEAR = card("Small Bear", "Creature — Bear", "", mana_cost="{2}{G}", power=3.0, identity="G")
REANIMATE = card("Reanimate Spell", "Sorcery", "", mana_cost="{B}", identity="B")
VICTIMIZE = card("Victimize Spell", "Sorcery", "", mana_cost="{2}{B}", identity="B")
LIVING_DEATH = card("Living Death Spell", "Sorcery", "", mana_cost="{3}{B}{B}", identity="B")
BRINGER = card("Bringer Beast", "Creature — Demon", "", mana_cost="{6}{B}{B}", power=6.0,
               identity="B")
ASCENDANCY = card("Sac Ascendancy", "Enchantment", "", mana_cost="{B}{R}{G}", identity="BRG")
CHAINER = card("Chainer Minion", "Legendary Creature — Human Minion", "", mana_cost="{2}{B}{R}",
               power=3.0, identity="BR")
ANGER = card("Anger Spirit", "Creature — Incarnation", "", mana_cost="{3}{R}", power=2.0,
             identity="R")
WITNESS = card("Witness Shaman", "Creature — Human Shaman", "", mana_cost="{2}{G}{G}", power=2.0,
               identity="G")
ASH = card("Ash Treefolk", "Creature — Treefolk Druid", "", mana_cost="{4}{G}", power=5.0,
           identity="G")
OPPORTUNIST = card("Opportunist", "Creature — Human Rogue", "", mana_cost="{2}{B}", power=2.0,
                   identity="B")

BLITZ = {"Blitz Boss": {"blitz_min_mv": 4, "blitz_discount": True}}


def jund(*spells, land=PRISM):
    lands = 99 - len(spells)
    return ResolvedDeck(commanders=(HENZIE,),
                        cards=tuple((1, s) for s in spells) + ((lands, land),))


def game(*spells, engine=None, win=NEVER, commander_out=True, land=PRISM, **kw):
    goal = {"archetype": "custom", "thing": "commander", "win": win,
            "engine": {**BLITZ, **(engine or {})}}
    return rigged(source=jund(*spells, land=land), land=land.name, goal=goal,
                  commander_out=commander_out, **kw)


def to_graveyard(s, *names):
    for name in names:
        idx = find_card(s, name, s.library)
        s.library.remove(idx)
        s.graveyard.append(idx)
    return s


def names(s, zone):
    return sorted(s.cards[i].name for i in zone)


def board(s):
    return sorted(p.name for p in s.battlefield if not p.is_land)


# --- Blitz -----------------------------------------------------------------------


def test_blitz_is_offered_for_a_big_creature_with_the_enabler_out():
    s = game(OGRE, BEAR, hand=["Big Ogre", "Small Bear"], lands_in_play=4)
    legal = legal_actions(s)
    assert {"blitz": "Big Ogre"} in legal
    assert {"blitz": "Small Bear"} not in legal  # mana value 3


def test_no_blitz_without_the_enabler_on_the_battlefield():
    s = game(OGRE, hand=["Big Ogre"], lands_in_play=4, commander_out=False)
    assert {"blitz": "Big Ogre"} not in legal_actions(s)


def test_blitzed_creature_attacks_the_turn_it_is_cast_then_dies_and_draws():
    s = game(OGRE, hand=["Big Ogre"], lands_in_play=4)
    s = apply(s, {"blitz": "Big Ogre"})
    assert "Big Ogre" in board(s)
    hand = len(s.hand)
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2 + 4  # commander and the hasty Ogre
    assert "Big Ogre" not in board(s)
    assert "Big Ogre" in names(s, s.graveyard)
    assert len(s.hand) == hand + 1 + 1  # the blitz draw, then next turn's draw


def test_blitz_costs_one_less_per_commander_cast():
    s = game(TITAN, hand=["Big Titan"], lands_in_play=4)
    assert {"blitz": "Big Titan"} not in legal_actions(s)  # six mana, four lands
    s.commander_casts = 2
    assert {"blitz": "Big Titan"} in legal_actions(s)


def test_casting_the_commander_from_the_command_zone_counts():
    s = game(hand=[], lands_in_play=3, commander_out=False)
    s = apply(s, {"cast": "Blitz Boss"})
    assert s.commander_casts == 1


def test_a_hard_cast_creature_stays():
    s = game(OGRE, hand=["Big Ogre"], lands_in_play=4)
    s = apply(s, {"cast": "Big Ogre"})
    s = apply(s, PASS)
    assert "Big Ogre" in board(s)


def test_a_blitzed_creature_killed_another_way_still_draws():
    s = game(OGRE, hand=["Big Ogre"], lands_in_play=4,
             engine={"Big Ogre": {"sac_outlet": True}})
    s = apply(s, {"blitz": "Big Ogre"})
    hand = len(s.hand)
    s = apply(s, {"sacrifice": "Big Ogre"})
    assert len(s.hand) == hand + 1


def test_blitz_round_trips_through_json():
    s = game(OGRE, hand=["Big Ogre"], lands_in_play=4)
    s.commander_casts = 2
    s = apply(s, {"blitz": "Big Ogre"})
    back = from_dict(to_dict(s))
    assert back.commander_casts == 2
    ogre = next(p for p in back.battlefield if p.name == "Big Ogre")
    assert ogre.blitzed and ogre.haste


# --- Self triggers -----------------------------------------------------------------


def test_self_dies_trigger_fetches_lands_tapped():
    s = game(ASH, FORESTLAND, FORESTLAND, FORESTLAND, hand=["Ash Treefolk"],
             lands_in_play=5, engine={"Ash Treefolk": {"on": "self_dies", "lands": 3,
                                                       "land_types": "forest"}})
    s = apply(s, {"blitz": "Ash Treefolk"})
    lands = sum(1 for p in s.battlefield if p.is_land)
    s = apply(s, PASS)
    assert sum(1 for p in s.battlefield if p.is_land) == lands + 3


def test_self_dies_does_not_fire_for_other_creatures():
    s = game(OGRE, OPPORTUNIST, hand=["Big Ogre"], lands_in_play=4,
             on_board=["Opportunist"], engine={"Opportunist": {"on": "self_dies", "draw": 2}})
    s = apply(s, {"blitz": "Big Ogre"})
    hand = len(s.hand)
    s = apply(s, PASS)
    assert len(s.hand) == hand + 1 + 1  # the blitz draw and the turn's draw only


def test_self_etb_makes_tokens_when_it_enters():
    s = game(TITAN, hand=["Big Titan"], lands_in_play=6,
             engine={"Big Titan": {"on": "self_etb", "tokens": 2, "token_power": 2}})
    s = apply(s, {"cast": "Big Titan"})
    assert sum(1 for p in s.battlefield if p.name == "Token") == 2


def test_once_per_turn_trigger_fires_once():
    s = game(OGRE, DRAKE, OPPORTUNIST, hand=["Big Ogre", "Big Drake"], lands_in_play=10,
             on_board=["Opportunist"],
             engine={"Opportunist": {"on": "creature_dies", "draw": 1, "once_per_turn": True}})
    s = apply(s, {"blitz": "Big Ogre"})
    s = apply(s, {"blitz": "Big Drake"})
    hand = len(s.hand)
    s = apply(s, PASS)
    assert len(s.hand) == hand + 2 + 1 + 1  # two blitz draws, one Opportunist, the turn's draw


# --- Reanimation -------------------------------------------------------------------


def test_reanimate_returns_the_biggest_creature_from_the_graveyard():
    s = game(REANIMATE, OGRE, TITAN, hand=["Reanimate Spell"], lands_in_play=1,
             engine={"Reanimate Spell": {"reanimate": 1}})
    to_graveyard(s, "Big Ogre", "Big Titan")
    s = apply(s, {"cast": "Reanimate Spell"})
    assert "Big Titan" in board(s)
    assert "Big Ogre" in names(s, s.graveyard)


def test_reanimate_is_not_offered_with_no_creature_in_the_graveyard():
    s = game(REANIMATE, hand=["Reanimate Spell"], lands_in_play=1,
             engine={"Reanimate Spell": {"reanimate": 1}})
    assert {"cast": "Reanimate Spell"} not in legal_actions(s)


def test_a_reanimated_creature_fires_its_own_etb():
    s = game(REANIMATE, TITAN, hand=["Reanimate Spell"], lands_in_play=1,
             engine={"Reanimate Spell": {"reanimate": 1},
                     "Big Titan": {"on": "self_etb", "tokens": 2, "token_power": 2}})
    to_graveyard(s, "Big Titan")
    s = apply(s, {"cast": "Reanimate Spell"})
    assert sum(1 for p in s.battlefield if p.name == "Token") == 2


def test_a_reanimated_creature_has_summoning_sickness():
    s = game(REANIMATE, TITAN, hand=["Reanimate Spell"], lands_in_play=1,
             engine={"Reanimate Spell": {"reanimate": 1}})
    to_graveyard(s, "Big Titan")
    s = apply(s, {"cast": "Reanimate Spell"})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2


def test_victimize_sacrifices_a_creature_and_returns_two():
    s = game(VICTIMIZE, OGRE, TITAN, BEAR, hand=["Victimize Spell"], lands_in_play=3,
             on_board=["Small Bear"], engine={"Victimize Spell": {"reanimate": 2, "sac_cost": 1}})
    to_graveyard(s, "Big Ogre", "Big Titan")
    s = apply(s, {"cast": "Victimize Spell"})
    assert board(s) == ["Big Ogre", "Big Titan", "Blitz Boss"]
    assert "Small Bear" in names(s, s.graveyard)


def test_victimize_needs_a_creature_other_than_the_commander_to_sacrifice():
    s = game(VICTIMIZE, OGRE, hand=["Victimize Spell"], lands_in_play=3,
             engine={"Victimize Spell": {"reanimate": 2, "sac_cost": 1}})
    to_graveyard(s, "Big Ogre")
    assert {"cast": "Victimize Spell"} not in legal_actions(s)


def test_ascendancy_returns_a_lesser_creature_when_a_blitzed_one_is_sacrificed():
    s = game(ASCENDANCY, TITAN, OGRE, DRAKE, hand=["Big Titan"], lands_in_play=6,
             on_board=["Sac Ascendancy"],
             engine={"Sac Ascendancy": {"on": "creature_sacrificed", "reanimate": 1,
                                        "reanimate_lesser": True, "once_per_turn": True}})
    to_graveyard(s, "Big Ogre", "Big Drake")
    s = apply(s, {"blitz": "Big Titan"})
    s = apply(s, PASS)
    assert "Big Drake" in board(s)  # the biggest with mana value below the Titan's six
    assert "Big Ogre" in names(s, s.graveyard)


def test_ascendancy_does_not_return_an_equal_or_bigger_creature():
    s = game(ASCENDANCY, TITAN, OGRE, hand=["Big Ogre"], lands_in_play=6,
             on_board=["Sac Ascendancy"],
             engine={"Sac Ascendancy": {"on": "creature_sacrificed", "reanimate": 1,
                                        "reanimate_lesser": True, "once_per_turn": True}})
    to_graveyard(s, "Big Titan")
    s = apply(s, {"blitz": "Big Ogre"})
    s = apply(s, PASS)
    assert "Big Titan" not in board(s)


def test_living_death_returns_the_graveyard_and_buries_the_board():
    s = game(LIVING_DEATH, TITAN, DRAKE, BEAR, hand=["Living Death Spell"], lands_in_play=5,
             on_board=["Small Bear"], engine={"Living Death Spell": {"mass_reanimate": "living_death"}})
    to_graveyard(s, "Big Titan", "Big Drake")
    s = apply(s, {"cast": "Living Death Spell"})
    assert board(s) == ["Big Drake", "Big Titan"]
    assert "Small Bear" in names(s, s.graveyard)
    assert "Blitz Boss" in names(s, s.command_zone)


def test_bringer_buries_the_others_and_returns_what_was_already_there():
    s = game(BRINGER, TITAN, BEAR, hand=["Bringer Beast"], lands_in_play=8,
             on_board=["Small Bear"],
             engine={"Bringer Beast": {"on": "self_etb", "mass_reanimate": "bringer"}})
    to_graveyard(s, "Big Titan")
    s = apply(s, {"cast": "Bringer Beast"})
    assert board(s) == ["Big Titan", "Bringer Beast"]
    assert "Small Bear" in names(s, s.graveyard)
    assert "Blitz Boss" in names(s, s.command_zone)


def test_min_power_limits_an_enters_trigger_to_big_creatures():
    s = game(OPPORTUNIST, OGRE, BEAR, hand=["Big Ogre", "Small Bear"], lands_in_play=10,
             on_board=["Opportunist"],
             engine={"Opportunist": {"on": "creature_etb", "draw": 1, "min_power": 4}})
    hand = len(s.hand)
    s = apply(s, {"cast": "Small Bear"})
    assert len(s.hand) == hand - 1
    s = apply(s, {"cast": "Big Ogre"})
    assert len(s.hand) == hand - 2 + 1


def test_a_once_per_turn_extra_combat_is_taken_once():
    s = game(OGRE, hand=["Big Ogre"], lands_in_play=4,
             engine={"Big Ogre": {"extra_combat": "{0}", "once_per_turn": True}})
    s = apply(s, {"blitz": "Big Ogre"})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2 * (2 + 4)


def test_reanimated_creatures_have_haste_with_chainer_out():
    s = game(REANIMATE, TITAN, CHAINER, hand=["Reanimate Spell"], lands_in_play=1,
             on_board=["Chainer Minion"],
             engine={"Reanimate Spell": {"reanimate": 1}, "Chainer Minion": {"reanimated_haste": True}})
    to_graveyard(s, "Big Titan")
    s = apply(s, {"cast": "Reanimate Spell"})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2 + 3 + 6


def test_anger_in_the_graveyard_gives_haste():
    s = game(BEAR, ANGER, hand=["Small Bear"], lands_in_play=3,
             engine={"Anger Spirit": {"graveyard_haste": True}})
    to_graveyard(s, "Anger Spirit")
    s = apply(s, {"cast": "Small Bear"})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2 + 3


def test_chainer_casts_a_creature_from_the_graveyard_once_a_turn():
    s = game(CHAINER, OGRE, DRAKE, BEAR, hand=["Small Bear"], lands_in_play=10,
             on_board=["Chainer Minion"], engine={"Chainer Minion": {"graveyard_cast": True}})
    to_graveyard(s, "Big Ogre", "Big Drake")
    assert {"graveyard_cast": "Big Ogre"} in legal_actions(s)
    s = apply(s, {"graveyard_cast": "Big Ogre"})
    assert "Big Ogre" in board(s)
    assert "Small Bear" in names(s, s.graveyard)  # the discard
    assert not any("graveyard_cast" in a for a in legal_actions(s))


def test_chainer_needs_a_card_to_discard():
    s = game(CHAINER, OGRE, hand=[], lands_in_play=10,
             on_board=["Chainer Minion"], engine={"Chainer Minion": {"graveyard_cast": True}})
    to_graveyard(s, "Big Ogre")
    assert not any("graveyard_cast" in a for a in legal_actions(s))


def test_a_creature_cast_from_the_graveyard_is_blitzed_when_it_can_be():
    s = game(CHAINER, OGRE, BEAR, hand=["Small Bear"], lands_in_play=10,
             on_board=["Chainer Minion"], engine={"Chainer Minion": {"graveyard_cast": True}})
    to_graveyard(s, "Big Ogre")
    s = apply(s, {"graveyard_cast": "Big Ogre"})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2 + 3 + 4
    assert "Big Ogre" in names(s, s.graveyard)


def test_regrow_returns_the_best_card_to_hand():
    s = game(WITNESS, TITAN, BEAR, hand=["Witness Shaman"], lands_in_play=4,
             engine={"Witness Shaman": {"on": "self_etb", "regrow": 1}})
    to_graveyard(s, "Big Titan", "Small Bear")
    s = apply(s, {"cast": "Witness Shaman"})
    assert "Big Titan" in names(s, s.hand)


# --- Policy ------------------------------------------------------------------------


def test_the_pilot_blitzes_a_big_creature():
    s = game(OGRE, hand=["Big Ogre"], lands_in_play=4)
    assert policy.choose(s) == {"blitz": "Big Ogre"}


def test_the_pilot_hard_casts_a_creature_marked_keep():
    s = game(OGRE, hand=["Big Ogre"], lands_in_play=4, engine={"Big Ogre": {"keep": True}})
    assert policy.choose(s) == {"cast": "Big Ogre"}


def test_the_pilot_skips_living_death_that_would_lose_more_than_it_returns():
    s = game(LIVING_DEATH, TITAN, BEAR, hand=["Living Death Spell"], lands_in_play=5,
             on_board=["Big Titan"], engine={"Living Death Spell": {"mass_reanimate": "living_death"}})
    to_graveyard(s, "Small Bear")
    assert policy.choose(s) == PASS


# --- Goal validation ---------------------------------------------------------------


def test_mass_reanimate_must_be_a_known_kind():
    with pytest.raises(GoalError, match="mass_reanimate"):
        load_goal({"archetype": "custom", "thing": "commander", "win": NEVER,
                   "engine": {"Living Death Spell": {"mass_reanimate": "everything"}}},
                  deck_names=["Living Death Spell"])


def test_self_events_are_valid_trigger_events():
    goal = load_goal({"archetype": "custom", "thing": "commander", "win": NEVER,
                      "engine": {"Ash Treefolk": {"on": "self_dies", "lands": 3,
                                                  "land_types": "forest"},
                                 "Big Titan": {"on": "self_etb", "tokens": 2},
                                 "Sac Ascendancy": {"on": "creature_sacrificed", "reanimate": 1}}},
                     deck_names=["Ash Treefolk", "Big Titan", "Sac Ascendancy"])
    assert goal.engine_for("Ash Treefolk").lands == 3


def test_a_dies_reanimation_does_not_return_the_creature_itself():
    s = game(TITAN, OGRE, hand=["Big Titan"], lands_in_play=6,
             engine={"Big Titan": {"on": "self_dies", "reanimate": 1}})
    to_graveyard(s, "Big Ogre")
    s = apply(s, {"blitz": "Big Titan"})
    s = apply(s, PASS)
    assert "Big Ogre" in board(s)
    assert "Big Titan" in names(s, s.graveyard)


def test_a_sacrifice_cost_on_a_creature_takes_another_creature():
    s = game(DRAKE, BEAR, hand=["Big Drake"], lands_in_play=5, on_board=["Small Bear"],
             engine={"Big Drake": {"on": "self_etb", "sac_cost": 1, "draw": 3}})
    s = apply(s, {"blitz": "Big Drake"})
    assert "Big Drake" in board(s)
    assert "Small Bear" in names(s, s.graveyard)


def test_a_reanimation_whose_first_target_moves_the_graveyard_still_resolves():
    s = game(VICTIMIZE, TITAN, DRAKE, OGRE, BEAR, hand=["Victimize Spell"], lands_in_play=3,
             on_board=["Small Bear"],
             engine={"Victimize Spell": {"reanimate": 2, "sac_cost": 1},
                     "Big Titan": {"on": "self_etb", "reanimate": 1}})
    to_graveyard(s, "Big Titan", "Big Drake", "Big Ogre")
    s = apply(s, {"cast": "Victimize Spell"})  # the Titan's trigger takes the Drake first
    assert {"Big Titan", "Big Drake", "Big Ogre"} <= set(board(s))


def test_bringer_does_nothing_when_it_is_not_cast():
    s = game(REANIMATE, BRINGER, BEAR, hand=["Reanimate Spell"], lands_in_play=1,
             on_board=["Small Bear"],
             engine={"Reanimate Spell": {"reanimate": 1},
                     "Bringer Beast": {"on": "self_etb", "mass_reanimate": "bringer"}})
    to_graveyard(s, "Bringer Beast")
    s = apply(s, {"cast": "Reanimate Spell"})
    assert board(s) == ["Blitz Boss", "Bringer Beast", "Small Bear"]


def test_etb_haste_lets_a_hard_cast_creature_attack_at_once():
    s = game(OGRE, ANGER, hand=["Big Ogre"], lands_in_play=4, on_board=["Anger Spirit"],
             engine={"Anger Spirit": {"etb_haste": True}})
    s = apply(s, {"cast": "Big Ogre"})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2 + 2 + 4
    assert "Big Ogre" in board(s)  # cast, not blitzed: it stays


def test_a_reanimation_that_mills_first_is_offered_with_an_empty_graveyard():
    s = game(REANIMATE, hand=["Reanimate Spell"], lands_in_play=1,
             engine={"Reanimate Spell": {"mill": 5, "reanimate": 1}})
    assert {"cast": "Reanimate Spell"} in legal_actions(s)


def test_mill_then_reanimate_returns_a_milled_creature():
    s = game(REANIMATE, TITAN, hand=["Reanimate Spell"], lands_in_play=1,
             engine={"Reanimate Spell": {"mill": 5, "reanimate": 1}})
    titan = find_card(s, "Big Titan", s.library)
    s.library.remove(titan)
    s.library.insert(0, titan)
    s = apply(s, {"cast": "Reanimate Spell"})
    assert "Big Titan" in board(s)
    assert len(s.graveyard) == 4 + 1  # four milled lands and the spell
