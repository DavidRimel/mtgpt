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


# --- Review fixes ---------------------------------------------------------------

SAC_PAYOFF = card("Sac Payoff", "Enchantment", "", mana_cost="{1}{U}", identity="U")
WAVE = card("Big Wave", "Sorcery", "", mana_cost="{3}{U}{U}{U}", identity="U")
STALKER = card("Hidden Stalker", "Creature — Faerie", "", mana_cost="{1}{U}", power=1.0,
               identity="U")
SHADE = card("Shadow Shade", "Creature — Spirit", "", mana_cost="{1}{U}", power=2.0,
             identity="U", keywords=("Shadow",))
WALKER = card("Swamp Walker", "Creature — Zombie", "", mana_cost="{1}{U}", power=2.0,
              identity="U", keywords=("Swampwalk",))


def test_treasures_still_sacrificed_for_lethal_when_everything_is_walled():
    s = game(OGRE, SAC_PAYOFF, turn=5, on_board=["Sea Ogre", "Sac Payoff"],
             engine={"Sac Payoff": {"on": "treasure_sacrificed", "damage": 1}},
             extra={"win": {"opponent_life_lost": 120}})
    s.treasures = 10
    s.opponent_life_lost = 110
    s = _pass(s)
    assert s.checkpoints["win"] is not None


def test_inundate_lowers_the_wall_for_the_turn():
    s = game(WAVE, OGRE, turn=5, hand=["Big Wave"], lands_in_play=6, on_board=["Sea Ogre"],
             engine={"Big Wave": {"clear_blockers": True}})
    from mtgpt.goldfish.engine import apply
    s = apply(s, {"cast": "Big Wave"})
    before = s.opponent_life_lost
    s = _pass(s)
    assert s.opponent_life_lost - before == 3


def test_evasion_keywords_beyond_flying_get_through():
    dealt, _ = swing(game(SHADE, WALKER, turn=5, on_board=["Shadow Shade", "Swamp Walker"]))
    assert dealt == 2 + 2


def test_a_card_rule_can_mark_a_creature_unblockable():
    dealt, _ = swing(game(STALKER, turn=5, on_board=["Hidden Stalker"],
                          engine={"Hidden Stalker": {"unblockable": True}}))
    assert dealt == 1


# --- Decisions respect the wall ---------------------------------------------------

ASSAULT = card("Aggravated Assault", "Enchantment", "", mana_cost="{2}{U}", identity="U")
BIG_FLYER = card("Big Flyer", "Creature — Dragon", "", mana_cost="{4}{U}", power=6.0,
                 identity="U", keywords=("Flying",))
TREASURE_ARMY = {"Treasure Boss": {"animate_treasures": 3},
                 "Aggravated Assault": {"extra_combat": "{5}"}}


def test_walled_treasures_are_priced_as_mana_not_attackers_when_buying_an_extra_combat():
    # Five walled Treasures pay for one more swing of a 6-power flyer: worth
    # it, since they could not attack next turn anyway (5 mana < 6 damage).
    s = game(VIHAAN, ASSAULT, BIG_FLYER, turn=5, engine=TREASURE_ARMY,
             on_board=["Treasure Boss", "Aggravated Assault", "Big Flyer"])
    s.treasures = s.army = 5
    dealt, s = swing(s)
    assert dealt == 6 + 6
    assert s.treasures == 0


def test_the_same_swing_keeps_the_treasures_when_they_could_attack():
    s = game(VIHAAN, ASSAULT, BIG_FLYER, turn=5, engine=TREASURE_ARMY,
             extra={"walled_from_turn": None},
             on_board=["Treasure Boss", "Aggravated Assault", "Big Flyer"])
    s.treasures = s.army = 5
    _, s = swing(s)
    assert s.treasures == 5


def test_no_extra_combat_tutor_for_a_walled_army():
    from mtgpt.goldfish.policy import _multipliers
    walled = game(VIHAAN, ASSAULT, turn=5, engine=TREASURE_ARMY, on_board=["Treasure Boss"])
    walled.treasures = walled.army = 4
    assert _multipliers(walled, {"Aggravated Assault"}) == []
    open_table = game(VIHAAN, ASSAULT, turn=5, engine=TREASURE_ARMY, on_board=["Treasure Boss"],
                      extra={"walled_from_turn": None})
    open_table.treasures = open_table.army = 4
    assert _multipliers(open_table, {"Aggravated Assault"}) == ["Aggravated Assault"]


def test_a_tutor_fetches_team_evasion_for_a_walled_army():
    from mtgpt.goldfish.policy import _evasion_needed
    memorial = card("Flying Memorial", "Artifact", "", mana_cost="{7}", identity="U")
    engine = {"Treasure Boss": {"animate_treasures": 3}, "Flying Memorial": {"team_flying": True}}
    walled = game(VIHAAN, memorial, ASSAULT, turn=5, engine={**engine, **TREASURE_ARMY},
                  on_board=["Treasure Boss"])
    walled.treasures = walled.army = 4
    assert _evasion_needed(walled, {"Flying Memorial", "Aggravated Assault"}) == ["Flying Memorial"]
    early = game(VIHAAN, memorial, turn=2, engine=engine, on_board=["Treasure Boss"])
    early.treasures = early.army = 4
    assert _evasion_needed(early, {"Flying Memorial"}) == []


def test_an_army_dependent_engine_fires_only_with_the_army_out():
    clamp = card("Bone Clamp", "Artifact", "", mana_cost="{1}", identity="U")
    rule = {"Bone Clamp": {"on": "upkeep", "draw": 2, "needs_army": True},
            "Treasure Boss": {"animate_treasures": 3}}
    alone = game(clamp, VIHAAN, turn=3, engine=rule, on_board=["Bone Clamp"])
    hand = len(alone.hand)
    alone = _pass(alone)
    assert len(alone.hand) == hand + 1  # the draw step only

    army = game(clamp, VIHAAN, turn=3, engine=rule, on_board=["Bone Clamp", "Treasure Boss"])
    army.treasures = army.army = 2
    hand = len(army.hand)
    army = _pass(army)
    assert len(army.hand) == hand + 1 + 2
