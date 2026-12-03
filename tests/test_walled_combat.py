"""Walled combat: from `walled_from_turn` (default 4) on, the table has
blockers that kill anything without evasion, so a creature without evasion
stays home — no damage, no attack or damage triggers. Flying, unblockable,
islandwalk and granted evasion get through; menace counts only through
`menace_evasive_until_turn` (default 6). Trample, deathtouch and double strike
are not evasion.
"""

from mtgpt.goldfish.engine import from_dict, to_dict
from mtgpt.models import ResolvedDeck

from simdeck import NEVER, card, rigged

PASS = {"pass": True}

BOSS = card("Sea Boss", "Legendary Creature — Merfolk", "", mana_cost="{1}{U}{U}",
            power=2.0, identity="U")
ISLAND = card("Island Land", "Basic Land — Island", "", produced_mana="U", identity="", colors="")
OGRE = card("Sea Ogre", "Creature — Merfolk Warrior", "", mana_cost="{3}{U}", power=3.0, identity="U")
BIRD = card("Sky Bird", "Creature — Bird", "", mana_cost="{1}{U}", power=2.0, identity="U",
            keywords=("Flying",))
BRUTE = card("Menace Brute", "Creature — Ogre", "", mana_cost="{2}{U}", power=2.0, identity="U",
             keywords=("Menace",))
STOMPER = card("Trample Stomper", "Creature — Beast", "", mana_cost="{2}{U}", power=4.0,
               identity="U", keywords=("Trample",))
DUELIST = card("Double Duelist", "Creature — Human", "", mana_cost="{2}{U}", power=2.0,
               identity="U", keywords=("Double strike",))
SCOUT = card("Card Scout", "Creature — Merfolk", "", mana_cost="{1}{U}", power=1.0, identity="U")
VIHAAN = card("Treasure Boss", "Creature — Human", "", mana_cost="{2}{U}", power=1.0, identity="U")
WINGS = card("Treasure Wings", "Enchantment", "", mana_cost="{2}{U}", identity="U")


def game(*spells, turn, engine=None, extra=None, **kw):
    deck = ResolvedDeck(commanders=(BOSS,),
                        cards=tuple((1, s) for s in spells) + ((99 - len(spells), ISLAND),))
    goal = {"archetype": "custom", "thing": "commander", "win": NEVER, "engine": engine or {}}
    goal.update(extra or {})
    s = rigged(source=deck, land=ISLAND.name, goal=goal, **kw)
    s.turn = turn
    return s


def swing(s):
    before = s.opponent_life_lost
    s = from_dict(to_dict(s))
    after = _pass(s)
    return after.opponent_life_lost - before, after


def _pass(s):
    from mtgpt.goldfish.engine import apply
    return apply(s, PASS)


def test_ground_creature_attacks_before_turn_4():
    dealt, _ = swing(game(OGRE, turn=3, on_board=["Sea Ogre"]))
    assert dealt == 3


def test_ground_creature_stays_home_from_turn_4():
    dealt, s = swing(game(OGRE, turn=4, on_board=["Sea Ogre"]))
    assert dealt == 0
    assert not any("attack for" in line for line in s.log)


def test_flyer_attacks_from_turn_4():
    dealt, _ = swing(game(BIRD, OGRE, turn=5, on_board=["Sky Bird", "Sea Ogre"]))
    assert dealt == 2


def test_menace_attacks_through_turn_6_not_7():
    assert swing(game(BRUTE, turn=6, on_board=["Menace Brute"]))[0] == 2
    assert swing(game(BRUTE, turn=7, on_board=["Menace Brute"]))[0] == 0


def test_menace_cutoff_follows_the_goal():
    dealt, _ = swing(game(BRUTE, turn=6, on_board=["Menace Brute"],
                          extra={"menace_evasive_until_turn": 5}))
    assert dealt == 0


def test_trample_and_double_strike_are_walled():
    dealt, _ = swing(game(STOMPER, DUELIST, turn=4,
                          on_board=["Trample Stomper", "Double Duelist"]))
    assert dealt == 0


def test_walled_creature_damage_trigger_does_not_fire():
    engine = {"Card Scout": {"on": "combat_damage", "draw": 1}}
    early = game(SCOUT, turn=3, on_board=["Card Scout"], engine=engine)
    late = game(SCOUT, turn=5, on_board=["Card Scout"], engine=engine)
    hand_early = len(early.hand)
    hand_late = len(late.hand)
    _, early = swing(early)
    _, late = swing(late)
    assert len(early.hand) == hand_early + 1 + 1  # the trigger, then next turn's draw
    assert len(late.hand) == hand_late + 1         # only next turn's draw


def test_animated_treasures_walled_unless_granted_flying():
    engine = {"Treasure Boss": {"animate_treasures": 1}}
    ground = game(VIHAAN, turn=5, on_board=["Treasure Boss"], engine=engine)
    ground.treasures = ground.army = 3
    flying = game(VIHAAN, WINGS, turn=5, on_board=["Treasure Boss", "Treasure Wings"],
                  engine={**engine, "Treasure Wings": {"grants_flying": "artifact"}})
    flying.treasures = flying.army = 3
    assert swing(ground)[0] == 0
    assert swing(flying)[0] > 0


def test_walled_off_restores_ground_attacks():
    dealt, _ = swing(game(OGRE, turn=5, on_board=["Sea Ogre"],
                          extra={"walled_from_turn": None}))
    assert dealt == 3


def test_walling_needs_no_blockers_rule():
    s = game(OGRE, turn=4, on_board=["Sea Ogre"])
    assert not s.goal.blockers
    assert swing(s)[0] == 0


def test_saved_state_without_the_fields_walls_by_default():
    s = game(OGRE, turn=4, on_board=["Sea Ogre"])
    data = to_dict(s)
    assert "walled_from_turn" not in data["goal"]  # saved before the rule existed
    assert _pass(from_dict(data)).opponent_life_lost == s.opponent_life_lost
