"""Treasure armies: Vihaan, Goldwaker and the cards that feed and pay off on it.

A Treasure held when the turn's main phase begins attacks as a creature if an
animator is out (vigilance: it can still pay for spells after combat), and a
Treasure spent after attacking dies as a creature. Any Treasure spent is an
artifact sacrifice. Treasures made during the turn arrive after combat began,
so they do not attack.
"""

import pytest

from mtgpt.goal import GoalError, load_goal
from mtgpt.goldfish.engine import apply, available_mana, evaluate, from_dict, to_dict
from mtgpt.models import ResolvedDeck

from simdeck import NEVER, card, rigged

PASS = {"pass": True}

VIHAAN = card("Vihaan, Goldwaker", "Legendary Creature — Dwarf Warlock",
              "Other outlaws you control have vigilance and haste. (Assassins, Mercenaries, "
              "Pirates, Rogues, and Warlocks are outlaws.)\nAt the beginning of combat on your "
              "turn, you may have Treasures you control become 3/3 Construct Assassin artifact "
              "creatures in addition to their other types until end of turn.",
              mana_cost="{R}{W}{B}", power=2.0, identity="RWB", colors="RWB")
PRISM = card("Prism Land", "Land", "{T}: Add one mana of any color.", produced_mana="WUBRG",
             identity="", colors="")
PAYOFF = card("Death Payoff", "Creature — Human Cleric", "", mana_cost="{2}{B}", power=0.0,
              identity="B")
SAC_PAYOFF = card("Sac Payoff", "Enchantment", "", mana_cost="{1}{R}", identity="R")
ROCK = card("Two Rock", "Artifact", "", mana_cost="{2}", identity="", colors="")
TREASURE_SPELL = card("Treasure Spell", "Sorcery", "Create a Treasure token.", mana_cost="{R}",
                      identity="R")
XORN = card("Xorn", "Creature — Elemental", "", mana_cost="{2}{R}", power=3.0, identity="R")
PROCESSION = card("Anointed Procession", "Enchantment", "", mana_cost="{3}{W}", identity="W")
ROGUE = card("Hasty Rogue", "Creature — Human Rogue", "", mana_cost="{1}", power=3.0, identity="B")
BEAR = card("Plain Bear", "Creature — Bear", "", mana_cost="{1}", power=2.0, identity="R")
STEEL = card("Tempered Steel", "Enchantment", "", mana_cost="{1}{W}{W}", identity="W")
ANIMOSITY = card("Shared Animosity", "Enchantment", "", mana_cost="{2}{R}", identity="R")

ANIMATE = {"Vihaan, Goldwaker": {"animate_treasures": 3, "haste_outlaws": True}}


def mardu(*spells):
    lands = 99 - len(spells)
    return ResolvedDeck(commanders=(VIHAAN,),
                        cards=tuple((1, s) for s in spells) + ((lands, PRISM),))


def game(*spells, engine=None, win=NEVER, thing="commander", **kw):
    goal = {"archetype": "custom", "thing": thing, "win": win, "engine": engine or {}}
    return rigged(source=mardu(*spells), land="Prism Land", goal=goal, commander_out=True, **kw)


def at_main_start(s, treasures):
    """Treasures held when the main phase began: they will attack."""
    s.treasures = treasures
    s.army = treasures
    return s


# --- Animation -------------------------------------------------------------------


def test_treasures_held_at_main_start_attack_for_the_animated_power():
    s = at_main_start(game(engine=ANIMATE), 3)
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2 + 3 * 3


def test_treasures_made_during_the_turn_do_not_attack():
    s = game(engine=ANIMATE)
    s.treasures = 3  # made this turn: not held at main start
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2


def test_held_treasures_attack_on_the_next_turn():
    s = game(engine=ANIMATE)
    s.treasures = 3
    s = apply(s, PASS)   # turn 1: Vihaan alone
    s = apply(s, PASS)   # turn 2: Vihaan and three 3/3s
    assert s.opponent_life_lost == 2 + (2 + 9)


def test_without_an_animator_treasures_never_attack():
    s = at_main_start(game(), 3)
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2


def test_treasure_anthem_and_shared_animosity_pump_animated_treasures():
    engine = {**ANIMATE, "Tempered Steel": {"treasure_anthem": 2},
              "Shared Animosity": {"shared_animosity": True}}
    s = at_main_start(game(STEEL, ANIMOSITY, engine=engine,
                           on_board=["Tempered Steel", "Shared Animosity"]), 3)
    s = apply(s, PASS)
    # Each Treasure: 3 base + 2 Tempered Steel + 2 for the two other Assassins attacking.
    assert s.opponent_life_lost == 2 + 3 * (3 + 2 + 2)


# --- Treasure deaths -------------------------------------------------------------


def test_a_treasure_spent_after_attacking_dies_as_a_creature():
    engine = {**ANIMATE, "Death Payoff": {"on": "creature_dies", "drain": 1}}
    s = at_main_start(game(PAYOFF, ROCK, engine=engine, on_board=["Death Payoff"],
                           hand=["Two Rock"]), 2)
    s = apply(s, {"cast": "Two Rock"})
    assert s.opponent_life_lost == 2 * 3  # two deaths, each drains three opponents
    s = apply(s, PASS)
    # Both still attacked first: vigilance, then spent in the second main phase.
    assert s.opponent_life_lost == 6 + 2 + 2 * 3


def test_a_treasure_made_this_turn_is_not_a_creature_when_spent():
    engine = {**ANIMATE, "Death Payoff": {"on": "creature_dies", "drain": 1}}
    s = game(PAYOFF, ROCK, engine=engine, on_board=["Death Payoff"], hand=["Two Rock"])
    s.treasures = 2
    s = apply(s, {"cast": "Two Rock"})
    assert s.opponent_life_lost == 0


def test_any_treasure_spent_fires_treasure_sacrificed():
    engine = {"Sac Payoff": {"on": "treasure_sacrificed", "damage": 1}}
    s = game(SAC_PAYOFF, ROCK, engine=engine, on_board=["Sac Payoff"], hand=["Two Rock"])
    s.treasures = 2
    s = apply(s, {"cast": "Two Rock"})
    assert s.opponent_life_lost == 2  # damage hits one target, not each opponent


def test_treasures_born_from_a_treasure_death_do_not_attack():
    engine = {**ANIMATE, "Death Payoff": {"on": "creature_dies", "treasure": 1}}
    s = at_main_start(game(PAYOFF, ROCK, engine=engine, on_board=["Death Payoff"],
                           hand=["Two Rock"]), 2)
    s = apply(s, {"cast": "Two Rock"})
    assert s.treasures == 2  # Pitiless Plunderer replaced both
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2 + 2 * 3  # the replacements came after combat


# --- Sacrifice for lethal --------------------------------------------------------


def test_treasures_are_sacrificed_after_combat_when_that_is_lethal():
    engine = {**ANIMATE, "Death Payoff": {"on": "creature_dies", "drain": 1}}
    s = at_main_start(game(PAYOFF, engine=engine, on_board=["Death Payoff"],
                           win={"opponent_life_lost": 120}), 4)
    s.opponent_life_lost = 100
    s = apply(s, PASS)
    # 100 + 2 + 12 = 114 from combat; four sacrificed 3/3s drain 12 more.
    assert s.win_by is not None
    assert s.treasures == 0


def test_treasures_are_kept_when_sacrificing_them_is_not_lethal():
    engine = {**ANIMATE, "Death Payoff": {"on": "creature_dies", "drain": 1}}
    s = at_main_start(game(PAYOFF, engine=engine, on_board=["Death Payoff"],
                           win={"opponent_life_lost": 120}), 4)
    s = apply(s, PASS)
    assert s.win_by is None
    assert s.treasures == 4


# --- Doublers ----------------------------------------------------------------------


def test_treasure_extra_then_token_doubling():
    engine = {"Xorn": {"treasure_extra": 1}, "Anointed Procession": {"token_double": True}}
    s = game(XORN, PROCESSION, TREASURE_SPELL, engine=engine,
             on_board=["Xorn", "Anointed Procession"], hand=["Treasure Spell"], lands_in_play=1)
    s = apply(s, {"cast": "Treasure Spell"})
    assert s.treasures == (1 + 1) * 2


# --- Haste ---------------------------------------------------------------------------


def test_outlaws_attack_the_turn_they_enter_with_a_haste_granter():
    s = game(ROGUE, BEAR, engine=ANIMATE, hand=["Hasty Rogue", "Plain Bear"], lands_in_play=2)
    s = apply(s, {"cast": "Hasty Rogue"})
    s = apply(s, {"cast": "Plain Bear"})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2 + 3  # the Rogue swings, the Bear is summoning sick


# --- Goal and state ------------------------------------------------------------------


def test_treasures_condition_counts_treasures_held():
    s = game(engine=ANIMATE, thing={"all": ["commander", {"treasures": 4}]})
    s.treasures = 3
    assert not evaluate(s, s.goal.thing)
    s.treasures = 4
    assert evaluate(s, s.goal.thing)


def test_treasure_sacrificed_is_a_trigger_event_and_damage_needs_one():
    names = ["Sac Payoff", "Vihaan, Goldwaker"]
    goal = load_goal({"archetype": "go_wide",
                      "engine": {"Sac Payoff": {"on": "treasure_sacrificed", "damage": 1}}},
                     deck_names=names)
    assert goal.engine_for("Sac Payoff").damage == 1
    with pytest.raises(GoalError):
        load_goal({"archetype": "go_wide", "engine": {"Sac Payoff": {"damage": 1}}},
                  deck_names=names)


def test_army_survives_a_save_and_load():
    s = at_main_start(game(engine=ANIMATE), 3)
    s.army_spent = 1
    back = from_dict(to_dict(s))
    assert (back.army, back.army_spent) == (3, 1)


# --- Artifacts entering and Treasure per land ---------------------------------------

FIREWEAVER = card("Reckless Fireweaver", "Creature — Human Artificer", "", mana_cost="{1}{R}",
                  power=1.0, identity="R")
BOUNTY = card("Brass's Bounty", "Sorcery", "For each land you control, create a Treasure token. "
              "(It's an artifact with \"{T}, Sacrifice this token: Add one mana of any color.\")",
              mana_cost="{6}{R}", identity="R")


def test_artifact_etb_fires_per_treasure_and_per_artifact_cast():
    engine = {"Reckless Fireweaver": {"on": "artifact_etb", "drain": 1}}
    s = game(FIREWEAVER, TREASURE_SPELL, ROCK, engine=engine, on_board=["Reckless Fireweaver"],
             hand=["Treasure Spell", "Two Rock"], lands_in_play=3)
    s = apply(s, {"cast": "Treasure Spell"})
    assert s.opponent_life_lost == 3
    s = apply(s, {"cast": "Two Rock"})
    assert s.opponent_life_lost == 6


def test_brass_bounty_makes_a_treasure_per_land():
    s = game(BOUNTY, hand=["Brass's Bounty"], lands_in_play=7)
    s = apply(s, {"cast": "Brass's Bounty"})
    assert s.treasures == 7


# --- Haste, extra combats, double strike, two-mana Treasures ------------------------

DRAGON = card("Haste Dragon", "Creature — Dragon", "Flying, haste", mana_cost="{1}", power=4.0,
              identity="R", keywords=("Flying", "Haste"))
ASSAULT = card("Aggravated Assault", "Enchantment", "{3}{R}{R}: Untap all creatures you control. "
               "After this main phase, there is an additional combat phase followed by an "
               "additional main phase. Activate only as a sorcery.", mana_cost="{2}{R}", identity="R")
DOUBLE = card("Akroma's Will", "Instant", "Choose one. If you control a commander as you cast this "
              "spell, you may choose both instead.\n• Creatures you control gain flying, vigilance, "
              "and double strike until end of turn.\n• Creatures you control gain lifelink, "
              "indestructible, and protection from each color until end of turn.",
              mana_cost="{3}{W}", identity="W")
GOLDSPAN = card("Goldspan Dragon", "Creature — Dragon", "", mana_cost="{3}{R}{R}", power=4.0,
                identity="R")
EXTRA = {"Aggravated Assault": {"extra_combat": "{3}{R}{R}"}}


def test_a_haste_keyword_creature_attacks_the_turn_it_enters():
    s = game(DRAGON, hand=["Haste Dragon"], lands_in_play=1)
    s = apply(s, {"cast": "Haste Dragon"})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2 + 4


def test_haste_survives_an_engine_override():
    s = game(DRAGON, engine={"Haste Dragon": {"on": "attack", "treasure": 1}},
             hand=["Haste Dragon"], lands_in_play=1)
    s = apply(s, {"cast": "Haste Dragon"})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2 + 4


def test_unspent_land_mana_buys_an_extra_combat():
    s = game(ASSAULT, engine=EXTRA, on_board=["Aggravated Assault"], lands_in_play=5)
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2 * 2  # Vihaan swings twice


def test_an_extra_combat_reanimates_every_treasure_held():
    engine = {**ANIMATE, **EXTRA, "Death Payoff": {"on": "creature_dies", "treasure": 1}}
    s = at_main_start(game(ASSAULT, PAYOFF, engine=engine,
                           on_board=["Aggravated Assault", "Death Payoff"]), 5)
    s = apply(s, PASS)
    # Combat 1: 2 + 15. Five animated Treasures pay for Assault, die, and are
    # replaced; combat 2 animates the five replacements: 2 + 15 again, and so on.
    assert s.opponent_life_lost >= 2 * (2 + 15)


def test_treasures_are_not_spent_on_an_extra_combat_worth_less_than_them():
    s = at_main_start(game(ASSAULT, engine={**ANIMATE, **EXTRA},
                           on_board=["Aggravated Assault"]), 5)
    s = apply(s, PASS)
    # Spending five 3/3s for one more swing of Vihaan alone loses damage.
    assert s.treasures == 5
    assert s.opponent_life_lost == 2 + 15


def test_double_strike_is_cast_when_it_wins_and_doubles_combat():
    s = at_main_start(game(DOUBLE, engine=ANIMATE, hand=["Akroma's Will"], lands_in_play=4,
                           win={"opponent_life_lost": 120}), 6)
    s.opponent_life_lost = 90
    from mtgpt.goldfish.policy import choose
    assert choose(s) == {"cast": "Akroma's Will"}
    s = apply(s, {"cast": "Akroma's Will"})
    s = apply(s, PASS)
    assert s.opponent_life_lost == 90 + 2 * (2 + 18)


def test_double_strike_is_held_when_it_does_not_win():
    s = at_main_start(game(DOUBLE, engine=ANIMATE, hand=["Akroma's Will"], lands_in_play=4,
                           win={"opponent_life_lost": 120}), 1)
    from mtgpt.goldfish.policy import choose
    assert choose(s) == PASS


def test_treasures_tap_for_two_with_treasure_mana():
    s = game(GOLDSPAN, ROCK, engine={"Goldspan Dragon": {"treasure_mana": 2}},
             on_board=["Goldspan Dragon"], hand=["Two Rock"])
    s.treasures = 1
    s = apply(s, {"cast": "Two Rock"})
    assert s.treasures == 0
    assert "Two Rock" in [p.name for p in s.battlefield]


def test_extra_state_survives_a_save_and_load():
    s = game(engine=ANIMATE)
    s.double_strike = True
    assert from_dict(to_dict(s)).double_strike


# --- A sacrifice outlet that deals damage (Goblin Bombardment) ----------------------

BOMBARDMENT = card("Goblin Bombardment", "Enchantment", "Sacrifice a creature: Goblin Bombardment "
                   "deals 1 damage to any target.", mana_cost="{1}{R}", identity="R")
OUTLET = {"Goblin Bombardment": {"sac_outlet": True, "sac_damage": 1}}


def test_bombardment_flings_animated_treasures_a_replacer_gives_back():
    engine = {**ANIMATE, **OUTLET, "Death Payoff": {"on": "creature_dies", "treasure": 1}}
    s = at_main_start(game(BOMBARDMENT, PAYOFF, engine=engine,
                           on_board=["Goblin Bombardment", "Death Payoff"]), 3)
    s = apply(s, PASS)
    assert s.opponent_life_lost == 2 + 9 + 3
    assert s.treasures == 3  # each one flung came back as a fresh Treasure


def test_bombardment_keeps_treasures_without_a_replacer():
    s = at_main_start(game(BOMBARDMENT, engine={**ANIMATE, **OUTLET},
                           on_board=["Goblin Bombardment"]), 3)
    s = apply(s, PASS)
    assert s.treasures == 3
    assert s.opponent_life_lost == 2 + 9


def test_bombardment_damage_counts_toward_a_lethal_sacrifice():
    s = at_main_start(game(BOMBARDMENT, engine={**ANIMATE, **OUTLET},
                           on_board=["Goblin Bombardment"], win={"opponent_life_lost": 120}), 4)
    s.opponent_life_lost = 105
    s = apply(s, PASS)  # combat to 119, then four 3/3s flung for 4
    assert s.win_by is not None


# --- Token triggers, one-shot combat spells, army-sized Treasure, spell overrides ----

BATS = card("Mirkwood Bats", "Creature — Bat", "", mana_cost="{3}{B}", power=2.0, identity="B")
KAMBAL = card("Kambal, Profiteering Mayor", "Legendary Creature — Human Advisor", "",
              mana_cost="{1}{W}{B}", power=2.0, identity="WB")
HEIST = card("Great Train Heist", "Instant", "", mana_cost="{R}", identity="R")
ORCRIST = card("Orcrist, Goblin-cleaver", "Legendary Artifact — Equipment", "", mana_cost="{3}",
               identity="", colors="")
SPOTLIGHT = card("Seize the Spotlight", "Sorcery", "", mana_cost="{2}{R}", identity="R")
TWO_TREASURES = card("Two Treasures", "Sorcery", "Create two Treasure tokens.", mana_cost="{R}",
                     identity="R")


def test_bats_drain_on_each_token_made_and_each_sacrificed():
    engine = {"Mirkwood Bats": {"on": "token_created", "also_on": "treasure_sacrificed", "drain": 1}}
    s = game(BATS, TWO_TREASURES, ROCK, engine=engine, on_board=["Mirkwood Bats"],
             hand=["Two Treasures", "Two Rock"], lands_in_play=1)
    s = apply(s, {"cast": "Two Treasures"})
    assert s.opponent_life_lost == 2 * 3
    s = apply(s, {"cast": "Two Rock"})  # paid with both Treasures
    assert s.opponent_life_lost == 4 * 3


def test_kambal_drains_once_per_batch_of_tokens():
    engine = {"Kambal, Profiteering Mayor": {"on": "tokens_created", "drain": 1}}
    s = game(KAMBAL, TWO_TREASURES, engine=engine, on_board=["Kambal, Profiteering Mayor"],
             hand=["Two Treasures"], lands_in_play=1)
    s = apply(s, {"cast": "Two Treasures"})
    assert s.opponent_life_lost == 3


def test_a_combat_instant_in_hand_buys_one_extra_combat_with_treasures_per_hit():
    engine = {**ANIMATE, "Great Train Heist": {"extra_combat": "{2}{R}{R}{R}",
                                                "combat_treasures": True}}
    s = at_main_start(game(HEIST, engine=engine, hand=["Great Train Heist"], lands_in_play=5), 3)
    s = apply(s, PASS)
    # Combat 1: 2 + 9. Heist from unspent lands: combat 2 is 2 + 9 again, and
    # each of the four attackers that connects makes a tapped Treasure.
    assert s.opponent_life_lost == 2 * (2 + 9)
    assert s.treasures == 3 + 4
    assert "Great Train Heist" in [s.cards[i].name for i in s.graveyard]


def test_orcrist_makes_a_treasure_per_animated_treasure_attacking():
    engine = {**ANIMATE, "Orcrist, Goblin-cleaver": {"on": "attack", "treasure_per_army": True}}
    s = at_main_start(game(ORCRIST, engine=engine, on_board=["Orcrist, Goblin-cleaver"]), 4)
    s = apply(s, PASS)
    assert s.treasures == 4 + 4


def test_a_spell_override_sets_its_one_shot_draw_and_treasure():
    engine = {"Seize the Spotlight": {"draw_once": 2, "treasure_once": 2}}
    s = game(SPOTLIGHT, engine=engine, hand=["Seize the Spotlight"], lands_in_play=3)
    hand = len(s.hand)
    s = apply(s, {"cast": "Seize the Spotlight"})
    assert s.treasures == 2
    assert len(s.hand) == hand - 1 + 2


# --- The pilot holds mana for an extra combat ----------------------------------------

VANILLA = card("Big Vanilla", "Creature — Ox", "", mana_cost="{4}{R}", power=1.0, identity="R")


def test_pilot_holds_mana_for_an_extra_combat_that_out_damages_casting():
    from mtgpt.goldfish.policy import choose
    s = at_main_start(game(ASSAULT, VANILLA, engine={**ANIMATE, **EXTRA},
                           on_board=["Aggravated Assault"], hand=["Big Vanilla"],
                           lands_in_play=5), 5)
    assert choose(s) == PASS  # swinging twice with five 3/3s beats a 1/1


def test_pilot_casts_normally_without_an_extra_combat_on_offer():
    from mtgpt.goldfish.policy import choose
    s = at_main_start(game(VANILLA, engine=ANIMATE, hand=["Big Vanilla"], lands_in_play=5), 5)
    assert choose(s) == {"cast": "Big Vanilla"}


def test_pilot_holds_a_combat_instant_in_hand_too():
    from mtgpt.goldfish.policy import choose
    engine = {**ANIMATE, "Great Train Heist": {"extra_combat": "{2}{R}{R}{R}",
                                                "combat_treasures": True}}
    s = at_main_start(game(HEIST, VANILLA, engine=engine, hand=["Great Train Heist", "Big Vanilla"],
                           lands_in_play=5), 5)
    assert choose(s) == PASS


def test_an_equip_cost_is_paid_on_cast():
    s = game(ORCRIST, engine={"Orcrist, Goblin-cleaver": {"on": "attack", "treasure_per_army": True,
                                                           "equip": 3}},
             hand=["Orcrist, Goblin-cleaver"], lands_in_play=5)
    from mtgpt.goldfish.engine import legal_actions
    assert {"cast": "Orcrist, Goblin-cleaver"} not in legal_actions(s)
    s = game(ORCRIST, engine={"Orcrist, Goblin-cleaver": {"on": "attack", "treasure_per_army": True,
                                                           "equip": 3}},
             hand=["Orcrist, Goblin-cleaver"], lands_in_play=6)
    s = apply(s, {"cast": "Orcrist, Goblin-cleaver"})
    assert available_mana(s) == 0
