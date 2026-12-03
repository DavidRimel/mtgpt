"""Combat keywords against opponents' blockers, for creatures and Treasure armies.

With a `blockers` rule, animated Treasures (3/3 Construct Assassin artifact
creatures under Vihaan) are blocked like any other attacker. Opponents spend
their blockers where each one stops the most damage. The pilot sends every
attacker when that wins, or when the extra damage is at least the power it
loses to blocks; otherwise only attackers that survive a block go.

Keywords come from the card (Menace, Trample, Deathtouch, Double strike, First
strike) or from grants on a permanent: `grants_flying`, `grants_menace`,
`grants_trample`, `grants_deathtouch`, `grants_double_strike`, each naming who
gets it: "creature" (all your creatures), "artifact" (artifact creatures,
animated Treasures included) or a creature type ("Assassin").

- Menace: blocked only by two or more blockers.
- Trample: a blocked attacker deals the excess over its blockers' toughness
  (taken as their power) to the player; with deathtouch it needs only 1 each.
- Double strike: deals its damage twice; its first-strike hit kills blockers
  it can, so it survives them.
- `on: "combat_connect"` fires once per combat in which anything deals combat
  damage to a player ("whenever one or more creatures you control deal combat
  damage to a player").
"""

import pytest

from mtgpt.goal import GoalError, load_goal
from mtgpt.goldfish.engine import apply
from mtgpt.models import ResolvedDeck

from simdeck import NEVER, card, rigged

PASS = {"pass": True}

VIHAAN = card("Vihaan, Goldwaker", "Legendary Creature — Dwarf Warlock", "",
              mana_cost="{R}{W}{B}", power=2.0, identity="RWB", colors="RWB")
PRISM = card("Prism Land", "Land", "{T}: Add one mana of any color.", produced_mana="WUBRG",
             identity="", colors="")
LORD = card("Grant Lord", "Enchantment", "", mana_cost="{2}{B}", identity="B")
LORD2 = card("Grant Lord Two", "Enchantment", "", mana_cost="{2}{B}", identity="B")
PLUNDERER = card("Plunderer", "Creature — Human Pirate", "", mana_cost="{3}{B}", power=0.0,
                 identity="B")
FACE = card("Face Breaker", "Enchantment", "", mana_cost="{2}{R}", identity="R")
MENACER = card("Menace Guy", "Creature — Human Warrior", "", mana_cost="{2}{R}", power=3.0,
               identity="R", keywords=("Menace",))
TRAMPLER = card("Trample Guy", "Creature — Beast", "", mana_cost="{2}{R}", power=5.0,
                identity="R", keywords=("Trample",))

ANIMATE = {"Vihaan, Goldwaker": {"animate_treasures": 3, "haste_outlaws": True}}


def walls(count, power=2):
    """Every opponent has `count` blockers of `power` all game: 3 * count at the table."""
    return [{"from_turn": 1, "count": [count, count], "power": power}]


def game(*spells, treasures=0, blockers=None, engine=None, on_board=(), win=NEVER):
    deck = ResolvedDeck(commanders=(VIHAAN,),
                        cards=tuple((1, s) for s in spells) + ((99 - len(spells), PRISM),))
    goal = {"archetype": "custom", "thing": "commander", "win": win,
            "engine": {**ANIMATE, **(engine or {})}}
    if blockers is not None:
        goal["blockers"] = blockers
    s = rigged(source=deck, land="Prism Land", goal=goal, commander_out=True,
               on_board=on_board)
    s.treasures = treasures
    s.army = treasures
    return s


# --- The Treasure army meets blockers ------------------------------------------


def test_without_a_blockers_rule_the_army_connects():
    s = apply(game(treasures=3), PASS)
    assert s.opponent_life_lost == 2 + 3 * 3


def test_blockers_stop_animated_treasures():
    # Three 2-power blockers take the three 3/3 Treasures (each stops 3); Vihaan's 2 gets in.
    s = apply(game(treasures=3, blockers=walls(1)), PASS)
    assert s.opponent_life_lost == 2
    assert s.treasures == 3  # 3/3s survive 2-power blockers


def test_treasures_beyond_the_blockers_get_through():
    s = apply(game(treasures=5, blockers=walls(1)), PASS)
    assert s.opponent_life_lost == 2 * 3 + 2


def test_a_small_army_stays_home_into_blockers_that_kill_it():
    s = apply(game(treasures=3, blockers=walls(1, power=3)), PASS)
    assert s.opponent_life_lost == 0
    assert s.treasures == 3


def test_a_big_army_trades_when_the_damage_is_worth_the_losses():
    # 8 Treasures into three 3-power blockers: 3 die, 5 connect for 15, Vihaan 2.
    s = apply(game(treasures=8, blockers=walls(1, power=3)), PASS)
    assert s.opponent_life_lost == 5 * 3 + 2
    assert s.treasures == 5


def test_treasures_killed_in_combat_die_as_creatures():
    s = apply(game(PLUNDERER, treasures=8, blockers=walls(1, power=3), on_board=["Plunderer"],
                   engine={"Plunderer": {"on": "creature_dies", "treasure": 1}}), PASS)
    assert s.treasures == 5 + 3


# --- Keywords ----------------------------------------------------------------


def test_menace_needs_two_blockers():
    # Three blockers can stop only one menacing Treasure; two connect.
    s = apply(game(LORD, treasures=3, blockers=walls(1), on_board=["Grant Lord"],
                   engine={"Grant Lord": {"grants_menace": "artifact"}}), PASS)
    assert s.opponent_life_lost == 2 * 3


def test_trample_carries_the_excess_over_the_blocker():
    s = apply(game(LORD, treasures=3, blockers=walls(1), on_board=["Grant Lord"],
                   engine={"Grant Lord": {"grants_trample": "creature"}}), PASS)
    assert s.opponent_life_lost == 3 * (3 - 2) + 2


def test_deathtouch_with_trample_needs_only_one_damage_per_blocker():
    s = apply(game(LORD, LORD2, treasures=3, blockers=walls(1), on_board=["Grant Lord", "Grant Lord Two"],
                   engine={"Grant Lord": {"grants_trample": "creature"},
                           "Grant Lord Two": {"grants_deathtouch": "creature"}}), PASS)
    assert s.opponent_life_lost == 3 * (3 - 1) + 2


def test_double_strike_for_artifact_creatures_doubles_the_army_only():
    s = apply(game(LORD, treasures=3, on_board=["Grant Lord"],
                   engine={"Grant Lord": {"grants_double_strike": "artifact"}}), PASS)
    assert s.opponent_life_lost == 2 * 3 * 3 + 2


def test_double_strike_kills_blockers_first_and_survives():
    # 3/3 double strikers into 3-power blockers: blocked, but nothing dies, so they all swing.
    s = apply(game(LORD, treasures=3, blockers=walls(1, power=3), on_board=["Grant Lord"],
                   engine={"Grant Lord": {"grants_double_strike": "artifact"}}), PASS)
    assert s.opponent_life_lost == 2
    assert s.treasures == 3


def test_flying_granted_to_a_type_lifts_animated_treasures():
    s = apply(game(LORD, treasures=3, blockers=walls(3), on_board=["Grant Lord"],
                   engine={"Grant Lord": {"grants_flying": "Assassin"}}), PASS)
    assert s.opponent_life_lost == 3 * 3


def test_a_grant_to_another_type_misses_the_treasures():
    s = apply(game(LORD, treasures=3, blockers=walls(3), on_board=["Grant Lord"],
                   engine={"Grant Lord": {"grants_flying": "Merfolk"}}), PASS)
    assert s.opponent_life_lost == 0


def test_menace_keyword_on_a_creature():
    # A lone blocker cannot block the menacer; Vihaan stays home (it would die to the block).
    s = game(MENACER, on_board=["Menace Guy"], blockers=[{"from_turn": 1, "count": [0, 0], "power": 2}])
    s.blocker_rolls = {1: (1, 0, 0)}  # one blocker: it cannot block the menacer
    s = apply(s, PASS)
    assert s.opponent_life_lost == 3


def test_trample_keyword_on_a_creature():
    s = game(TRAMPLER, on_board=["Trample Guy"], blockers=[{"from_turn": 1, "count": [0, 0], "power": 2}])
    s.blocker_rolls = {1: (1, 0, 0)}  # one blocker takes the 5/5 trampler: 3 tramples over
    s = apply(s, PASS)
    assert s.opponent_life_lost == 3 + 2


# --- Connect triggers ------------------------------------------------------------


def test_combat_connect_fires_once_when_anything_connects():
    s = apply(game(FACE, treasures=5, blockers=walls(1), on_board=["Face Breaker"],
                   engine={"Face Breaker": {"on": "combat_connect", "treasure": 1}}), PASS)
    assert s.treasures == 5 + 1


def test_combat_connect_does_not_fire_when_everything_is_blocked():
    s = apply(game(FACE, treasures=3, blockers=walls(1, power=3), on_board=["Face Breaker"],
                   engine={"Face Breaker": {"on": "combat_connect", "treasure": 1}}), PASS)
    assert s.treasures == 3


# --- Goal validation -----------------------------------------------------------


@pytest.mark.parametrize("field", ["grants_menace", "grants_trample", "grants_deathtouch",
                                   "grants_double_strike", "grants_flying"])
def test_grants_must_name_who_gets_them(field):
    with pytest.raises(GoalError):
        load_goal({"archetype": "custom", "thing": "commander", "win": NEVER,
                   "engine": {"Grant Lord": {field: True}}},
                  deck_names=["Vihaan, Goldwaker", "Grant Lord"])


# --- Sim gaps closed: Losheel, Smaug, Ragavan --------------------------------

SHIELD = card("Shield Elephant", "Enchantment", "", mana_cost="{2}{W}", identity="W")
DRAGON = card("Hoard Dragon", "Legendary Creature — Dragon", "", mana_cost="{2}{R}{R}", power=4.0,
              identity="R", keywords=("Flying", "Haste"))
MONKEY = card("Pilfer Monkey", "Legendary Creature — Monkey Pirate", "", mana_cost="{R}",
              power=2.0, identity="R")


def test_attackers_shielded_from_combat_damage_survive_any_block():
    # Losheel: 3/3 Treasures into 3-power blockers would die, so they would stay home;
    # shielded, they all swing and all survive.
    s = apply(game(SHIELD, treasures=5, blockers=walls(1, power=3), on_board=["Shield Elephant"],
                   engine={"Shield Elephant": {"shields_attackers": "artifact"}}), PASS)
    assert s.opponent_life_lost == 2 * 3 + 2
    assert s.treasures == 5


def test_smaug_deals_damage_equal_to_treasures_when_it_attacks():
    s = apply(game(DRAGON, treasures=4, on_board=["Hoard Dragon"],
                   engine={"Hoard Dragon": {"attack_treasure_damage": True}}), PASS)
    # Treasures 4 x 3 + Vihaan 2 + Dragon 4 + 4 Treasures held as it attacks.
    assert s.opponent_life_lost == 4 * 3 + 2 + 4 + 4


def test_a_self_combat_trigger_needs_that_creature_to_connect():
    # One 1-power blocker takes the bigger monkey (3 power); Vihaan connects, the monkey does not.
    big = card("Big Monkey", "Legendary Creature — Monkey Pirate", "", mana_cost="{R}",
               power=3.0, identity="R")
    s = game(big, on_board=["Big Monkey"],
             blockers=[{"from_turn": 1, "count": [0, 0], "power": 1}],
             engine={"Big Monkey": {"on": "combat_damage", "treasure": 1, "self_combat": True}})
    s.blocker_rolls = {1: (1, 0, 0)}
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2
    assert s.treasures == 0


def test_a_self_combat_trigger_fires_when_it_connects():
    s = apply(game(MONKEY, treasures=0, on_board=["Pilfer Monkey"],
                   engine={"Pilfer Monkey": {"on": "combat_damage", "treasure": 1,
                                             "self_combat": True}}), PASS)
    assert s.treasures == 1


# --- Breath of Fury: a free extra combat per connect, sacrificing the enchanted creature ---

BREATH = card("Fury Aura", "Enchantment — Aura", "", mana_cost="{2}{R}{R}", identity="R")
BREATH_RULE = {"extra_combat": "{0}", "extra_combat_hit": True, "extra_combat_sac": True}


def test_breath_with_a_treasure_replacer_loops_combats():
    s = apply(game(BREATH, PLUNDERER, treasures=3, on_board=["Fury Aura", "Plunderer"],
                   engine={"Fury Aura": BREATH_RULE,
                           "Plunderer": {"on": "creature_dies", "treasure": 1}}), PASS)
    assert s.opponent_life_lost >= 5 * (3 * 3 + 2)  # many combats of 3 Treasures + Vihaan
    assert s.treasures == 3  # every sacrificed Treasure came back


def test_breath_needs_something_to_connect():
    # Six 2-power blockers stop all three Treasures; Vihaan would die, so it stays home.
    s = apply(game(BREATH, PLUNDERER, treasures=3, blockers=walls(2), on_board=["Fury Aura", "Plunderer"],
                   engine={"Fury Aura": BREATH_RULE,
                           "Plunderer": {"on": "creature_dies", "treasure": 1}}), PASS)
    assert s.opponent_life_lost == 0
    assert s.treasures == 3


def test_breath_without_a_replacer_spends_a_treasure_per_combat():
    s = apply(game(BREATH, treasures=3, on_board=["Fury Aura"],
                   engine={"Fury Aura": BREATH_RULE}), PASS)
    assert s.treasures < 3
    assert s.opponent_life_lost > 3 * 3 + 2


def test_breath_needs_an_animated_treasure_to_connect_not_just_any_creature():
    # A flier connects but every Treasure is walled: the Treasure Breath would
    # sacrifice dealt no combat damage, so there is no extra combat.
    flier = card("Sky Dragon", "Creature — Dragon", "", mana_cost="{3}{R}", power=5.0,
                 identity="R", keywords=("Flying",))
    s = apply(game(BREATH, flier, treasures=3, blockers=walls(2),
                   on_board=["Fury Aura", "Sky Dragon"], engine={"Fury Aura": BREATH_RULE}), PASS)
    assert s.opponent_life_lost == 5
    assert s.treasures == 3
