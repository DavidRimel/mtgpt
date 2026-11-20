"""Opponents' blockers, and the evasion that gets past them.

With a `blockers` rule in the goal, each opponent has a number of untapped
blockers each round, rolled per game from the band the turn falls in. Flying
and unblockable creatures get through; islandwalk gets through against every
opponent while Harbinger of the Seas makes nonbasics Islands, and otherwise
only against the one blue opponent (40 life). Opponents block the biggest
ground attackers; a blocked attacker deals no damage and dies when the
blocker's power is at least its own. Ground creatures that would die to a
block stay home unless the swing wins or the blockers are already used up.
"""

import pytest

from mtgpt.goal import GoalError, load_goal
from mtgpt.goldfish.engine import Permanent, apply, from_dict, new_game, prepare, to_dict
from mtgpt.models import ResolvedDeck

from simdeck import NEVER, card, rigged

PASS = {"pass": True}

BOSS = card("Sea Boss", "Legendary Creature — Merfolk", "", mana_cost="{1}{U}{U}",
            power=2.0, identity="U")
ISLAND = card("Island Land", "Basic Land — Island", "", produced_mana="U", identity="", colors="")
FISH = card("Fish Guy", "Creature — Merfolk Wizard", "", mana_cost="{U}", power=1.0, identity="U")
FISH2 = card("Fish Two", "Creature — Merfolk Wizard", "", mana_cost="{U}", power=1.0, identity="U")
FISH3 = card("Fish Three", "Creature — Merfolk Wizard", "", mana_cost="{U}", power=1.0, identity="U")
OGRE = card("Sea Ogre", "Creature — Merfolk Warrior", "", mana_cost="{3}{U}", power=3.0, identity="U")
OGRE2 = card("Sea Ogre Two", "Creature — Merfolk Warrior", "", mana_cost="{3}{U}", power=3.0,
             identity="U")
BIRD = card("Sky Bird", "Creature — Bird", "", mana_cost="{1}{U}", power=2.0, identity="U",
            keywords=("Flying",))
WALKER = card("Island Walker", "Creature — Merfolk", "", mana_cost="{1}{U}", power=2.0,
              identity="U", keywords=("Islandwalk",))
LEVITATE = card("Float Spell", "Enchantment", "", mana_cost="{2}{U}{U}", identity="U")
TETSUKO = card("Small Sneak", "Legendary Creature — Human Rogue", "", mana_cost="{1}{U}",
               power=1.0, identity="U")
LORD = card("Walk Lord", "Creature — Merfolk", "", mana_cost="{U}{U}", power=1.0, identity="U")
HARBINGER = card("Sea Herald", "Creature — Merfolk Wizard", "", mana_cost="{1}{U}{U}",
                 power=1.0, identity="U")
SOVEREIGN = card("Fish King", "Creature — Merfolk Noble", "", mana_cost="{1}{U}{U}",
                 power=1.0, identity="U")
MENTOR = card("Deep Mentor", "Creature — Merfolk Rogue", "", mana_cost="{5}{U}", power=1.0,
              identity="U")
DRAKE_MAKER = card("Drake Caller", "Enchantment", "", mana_cost="{2}{U}", identity="U")
INSTANT = card("Quick Spell", "Instant", "", mana_cost="{U}", identity="U")


def walls(count, power=2):
    """Every opponent has `count` blockers of `power` all game."""
    return [{"from_turn": 1, "count": [count, count], "power": power}]


def game(*spells, blockers=None, engine=None, win=NEVER, commander_out=False, **kw):
    deck = ResolvedDeck(commanders=(BOSS,),
                        cards=tuple((1, s) for s in spells) + ((99 - len(spells), ISLAND),))
    goal = {"archetype": "custom", "thing": "commander", "win": win, "engine": engine or {}}
    if blockers is not None:
        goal["blockers"] = blockers
    return rigged(source=deck, land=ISLAND.name, goal=goal, commander_out=commander_out, **kw)


def creatures(s):
    return sorted(p.name for p in s.battlefield if p.is_creature)


def test_without_a_blockers_rule_everything_connects():
    s = game(FISH, FISH2, on_board=["Fish Guy", "Fish Two"])
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2


def test_small_ground_creatures_stay_home_into_bigger_blockers():
    s = game(FISH, FISH2, on_board=["Fish Guy", "Fish Two"], blockers=walls(1))
    s = apply(s, PASS)
    assert s.opponent_life_lost == 0
    assert creatures(s) == ["Fish Guy", "Fish Two"]


def test_flying_gets_past_blockers():
    s = game(BIRD, FISH, on_board=["Sky Bird", "Fish Guy"], blockers=walls(2))
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2


def test_big_attackers_are_blocked_but_survive():
    s = game(OGRE, on_board=["Sea Ogre"], blockers=walls(1))
    s = apply(s, PASS)
    assert s.opponent_life_lost == 0
    assert creatures(s) == ["Sea Ogre"]


def test_once_the_blockers_are_used_up_the_small_ones_swing_too():
    # Three blockers (one per opponent) take the three biggest; the 1/1s get through.
    s = game(OGRE, OGRE2, FISH, FISH2, blockers=walls(1),
             on_board=["Sea Ogre", "Sea Ogre Two", "Fish Guy", "Fish Two"])
    s.battlefield.append(Permanent(card=None, name="Token", power=3.0, is_creature=True, entered=0))
    s = apply(s, PASS)
    assert s.opponent_life_lost == 1 + 1


def test_blocked_small_creatures_die_when_the_swing_is_lethal():
    s = game(FISH, FISH2, FISH3, BIRD, on_board=["Fish Guy", "Fish Two", "Fish Three", "Sky Bird"],
             blockers=[{"from_turn": 1, "count": [0, 1], "power": 2}],
             win={"opponent_life_lost": 120})
    s.blocker_rolls = {1: (1, 0, 0)}  # one blocker at the table
    s.opponent_life_lost = 120 - 4  # bird 2 + two unblocked 1/1s
    s = apply(s, PASS)
    assert s.checkpoints["win"] is not None
    assert len([n for n in creatures(s) if n.startswith("Fish")]) == 2


def test_team_flying_lifts_the_whole_army():
    s = game(FISH, FISH2, LEVITATE, on_board=["Fish Guy", "Fish Two", "Float Spell"],
             blockers=walls(3), engine={"Float Spell": {"team_flying": True}})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2


def test_small_creatures_are_unblockable_under_tetsuko():
    s = game(FISH, OGRE, TETSUKO, on_board=["Fish Guy", "Sea Ogre", "Small Sneak"],
             blockers=walls(3), engine={"Small Sneak": {"unblockable_power": 1}})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 1 + 1  # Fish Guy and Tetsuko herself; the Ogre is blocked


def test_team_unblockable():
    s = game(FISH, OGRE, MENTOR, on_board=["Fish Guy", "Sea Ogre", "Deep Mentor"],
             blockers=walls(3), engine={"Deep Mentor": {"team_unblockable": True}})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 1 + 3 + 1


def test_one_creature_of_a_type_made_unblockable_each_turn():
    s = game(OGRE, OGRE2, SOVEREIGN, on_board=["Sea Ogre", "Sea Ogre Two", "Fish King"],
             blockers=walls(3), engine={"Fish King": {"unblockable_one": "Merfolk"}})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 3


def test_islandwalk_gets_through_everyone_with_harbinger_out():
    s = game(FISH, LORD, HARBINGER, OGRE, on_board=["Fish Guy", "Walk Lord", "Sea Herald", "Sea Ogre"],
             blockers=walls(3),
             engine={"Walk Lord": {"grants_islandwalk": "Merfolk"},
                     "Sea Herald": {"islands_everywhere": True}})
    s = apply(s, PASS)
    # Every Merfolk but the lord itself walks: Fish 1 + Herald 1 + Ogre 3.
    assert s.opponent_life_lost == 1 + 1 + 3


def test_islandwalk_without_harbinger_stops_after_the_blue_opponent_takes_40():
    s = game(WALKER, on_board=["Island Walker"], blockers=walls(3))
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2
    s.island_damage = 40
    life = s.opponent_life_lost
    s = apply(s, PASS)
    assert s.opponent_life_lost == life  # the blue opponent is dead; it walks into blockers now


def test_flying_tokens_fly():
    s = game(DRAKE_MAKER, INSTANT, hand=["Quick Spell"], lands_in_play=1,
             on_board=["Drake Caller"], blockers=walls(3),
             engine={"Drake Caller": {"on": "instant_sorcery_cast", "tokens": 1, "token_power": 2,
                                      "token_flying": True}})
    s = apply(s, {"cast": "Quick Spell"})
    s = apply(s, PASS)  # turn 1: the drake is summoning sick
    life = s.opponent_life_lost
    s = apply(s, PASS)
    assert s.opponent_life_lost - life == 2


def test_blocker_counts_are_rolled_per_game_within_their_band():
    deck = ResolvedDeck(commanders=(BOSS,), cards=((99, ISLAND),))
    setup = prepare(deck, {"archetype": "custom", "thing": "commander", "win": NEVER,
                           "blockers": [{"from_turn": 1, "count": [0, 2], "power": 1},
                                        {"from_turn": 4, "count": [2, 5], "power": 2}]})
    s = new_game(setup, seed=7, turn_cap=6)
    assert all(0 <= n <= 2 for t in (1, 2, 3) for n in s.blocker_rolls[t])
    assert all(2 <= n <= 5 for t in (4, 5, 6) for n in s.blocker_rolls[t])
    assert new_game(setup, seed=7, turn_cap=6).blocker_rolls == s.blocker_rolls
    assert from_dict(to_dict(s)).blocker_rolls == s.blocker_rolls


@pytest.mark.parametrize("bad", [
    [{"from_turn": 1, "count": [3, 1], "power": 1}],
    [{"from_turn": 1, "count": [1], "power": 1}],
    [{"from_turn": 0, "count": [1, 2], "power": 1}],
    [{"from_turn": 1, "count": [1, 2]}],
    {"from_turn": 1},
])
def test_bad_blocker_bands_are_rejected(bad):
    with pytest.raises(GoalError):
        load_goal({"archetype": "custom", "thing": "commander", "win": NEVER, "blockers": bad},
                  deck_names=["Sea Boss", "Island Land"])
