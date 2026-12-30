"""Prowess and spell-triggered combat (Bria, Riptide Rogue).

- A creature with the Prowess keyword gets +1/+1 until end of turn for each
  noncreature spell you cast while it is on the battlefield.
- `team_prowess` (Bria): other creatures you control have prowess. Instances
  stack: a Prowess creature under Bria gets +2 per spell.
- `unblockable_on_cast` (Bria): each noncreature spell makes one creature you
  control unblockable this turn; the sim picks the biggest ones at combat.
- `team_pump_on_cast: N` (Soulblade Djinn): each noncreature spell gives your
  creatures +N/+N until end of turn.
"""

from mtgpt.effects import is_unmodeled
from mtgpt.goldfish.engine import apply
from mtgpt.models import ResolvedDeck

from simdeck import NEVER, card, rigged

PASS = {"pass": True}
PRISM = card("Prism Land", "Land", "{T}: Add one mana of any color.", produced_mana="WUBRG",
             identity="", colors="")
BRIA = card("Bria, Riptide Rogue", "Legendary Creature — Otter Rogue",
            "Prowess\nOther creatures you control have prowess.", mana_cost="{2}{U}{R}",
            power=3.0, identity="UR", keywords=("Prowess",))
SWIFT = card("Swiftspear", "Creature — Human Monk",
             "Haste\nProwess (Whenever you cast a noncreature spell, this creature gets +1/+1 "
             "until end of turn.)", mana_cost="{R}",
             power=1.0, identity="R", keywords=("Haste", "Prowess"))
BEAR = card("Bear", "Creature — Bear", "", mana_cost="{1}{G}", power=2.0, identity="G")
OX = card("Ox", "Creature — Ox", "", mana_cost="{2}{G}", power=4.0, identity="G")
DJINN = card("Djinn", "Creature — Djinn", "", mana_cost="{3}{U}{U}", power=4.0, identity="U")
OPT = card("Opt", "Instant", "Scry 1. Draw a card.", mana_cost="{U}", identity="U")
OPT2 = card("Opt Two", "Instant", "Scry 1. Draw a card.", mana_cost="{U}", identity="U")
CUB = card("Cub", "Creature — Bear", "", mana_cost="{R}", power=1.0, identity="R")

BRIA_RULE = {"team_prowess": True, "unblockable_on_cast": True}


def game(*, on_board, hand, engine=None, walled=None, lands=4):
    spells = (SWIFT, BEAR, OX, DJINN, OPT, OPT2, CUB)
    deck = ResolvedDeck(commanders=(BRIA,),
                        cards=tuple((1, s) for s in spells) + ((99 - len(spells), PRISM),))
    goal = {"archetype": "custom", "thing": "commander", "win": NEVER,
            "walled_from_turn": walled, "engine": engine or {}}
    commander_out = "Bria, Riptide Rogue" in on_board
    s = rigged(source=deck, land="Prism Land", goal=goal, lands_in_play=lands,
               commander_out=commander_out, hand=hand,
               on_board=[n for n in on_board if n != "Bria, Riptide Rogue"])
    for perm in s.battlefield:
        perm.entered = -1
    return s


def attack_after(s, *casts):
    for name in casts:
        s = apply(s, {"cast": name})
    return apply(s, PASS).opponent_life_lost


def test_prowess_keyword_is_parsed_and_modeled():
    from mtgpt.effects import effect_of
    effect = effect_of(SWIFT, frozenset("R"))
    assert effect.prowess is True
    assert not is_unmodeled(SWIFT, effect)


def test_each_noncreature_spell_pumps_a_prowess_creature():
    s = game(on_board=["Swiftspear"], hand=["Opt", "Opt Two"])
    assert attack_after(s, "Opt", "Opt Two") == 1 + 2


def test_without_spells_prowess_adds_nothing():
    assert attack_after(game(on_board=["Swiftspear"], hand=[])) == 1


def test_a_creature_spell_does_not_trigger_prowess():
    s = game(on_board=["Swiftspear"], hand=["Cub"])
    assert attack_after(s, "Cub") == 1  # the Cub is summoning sick


def test_bria_gives_other_creatures_prowess_and_it_stacks():
    s = game(on_board=["Bria, Riptide Rogue", "Bear", "Swiftspear"], hand=["Opt"],
             engine={"Bria, Riptide Rogue": BRIA_RULE})
    # Bria 3+1 (own), Bear 2+1 (granted), Swiftspear 1+2 (own + granted)
    assert attack_after(s, "Opt") == 4 + 3 + 3


def test_prowess_ends_with_the_turn():
    s = game(on_board=["Swiftspear"], hand=["Opt"])
    s = apply(apply(s, {"cast": "Opt"}), PASS)
    before = s.opponent_life_lost
    s = apply(s, PASS)
    assert s.opponent_life_lost - before == 1


def test_bria_makes_the_biggest_creature_unblockable_per_spell_against_walls():
    board = ["Bria, Riptide Rogue", "Bear", "Ox"]
    engine = {"Bria, Riptide Rogue": BRIA_RULE}
    assert attack_after(game(on_board=board, hand=[], engine=engine, walled=1)) == 0
    one = game(on_board=board, hand=["Opt"], engine=engine, walled=1)
    assert attack_after(one, "Opt") == 4 + 1  # the Ox, pumped by granted prowess
    two = game(on_board=board, hand=["Opt", "Opt Two"], engine=engine, walled=1)
    assert attack_after(two, "Opt", "Opt Two") == (4 + 2) + (3 + 2)  # Ox and Bria


def test_team_pump_on_cast_pumps_every_creature():
    s = game(on_board=["Djinn", "Bear"], hand=["Opt"],
             engine={"Djinn": {"team_pump_on_cast": 1}})
    assert attack_after(s, "Opt") == (4 + 1) + (2 + 1)


# --- Spell timing: hold cheap spells until something can attack --------------

from mtgpt.goldfish.policy import choose

ICONO = card("Iconoclast", "Creature — Human Monk", "", mana_cost="{U}{R}", power=2.0,
             identity="UR")


def timing_game(*, on_board, hand, lands=3, engine=None, sick=(), deck_extra=()):
    spells = (SWIFT, BEAR, OPT, OPT2, ICONO, *deck_extra)
    deck = ResolvedDeck(commanders=(BRIA,),
                        cards=tuple((1, s) for s in spells) + ((99 - len(spells), PRISM),))
    goal = {"archetype": "custom", "thing": "commander", "win": NEVER, "engine": engine or {}}
    s = rigged(source=deck, land="Prism Land", goal=goal, lands_in_play=lands,
               hand=hand, on_board=on_board)
    for perm in s.battlefield:
        perm.entered = s.turn_index if perm.name in sick else -1
    return s


def test_a_prowess_deck_holds_a_cantrip_when_nothing_can_attack():
    assert choose(timing_game(on_board=[], hand=["Opt"])) == {"pass": True}


def test_it_casts_the_cantrip_once_a_creature_can_attack():
    assert choose(timing_game(on_board=["Swiftspear"], hand=["Opt"])) == {"cast": "Opt"}


def test_a_summoning_sick_creature_does_not_count():
    s = timing_game(on_board=["Bear"], hand=["Opt"], sick=("Bear",))
    assert choose(s) == {"pass": True}


def test_short_on_lands_it_casts_the_cantrip_to_dig():
    assert choose(timing_game(on_board=[], hand=["Opt"], lands=2)) == {"cast": "Opt"}


def test_a_spell_triggered_token_maker_makes_the_spell_worth_casting():
    s = timing_game(on_board=["Iconoclast"], hand=["Opt"], sick=("Iconoclast",),
                    engine={"Iconoclast": {"on": "noncreature_cast", "tokens": 1}})
    assert choose(s) == {"cast": "Opt"}


def test_a_deck_without_spell_engines_casts_as_before():
    plain = card("Plain Swift", "Creature — Human", "", mana_cost="{R}", power=1.0, identity="R")
    deck = ResolvedDeck(commanders=(card("Plain Commander", "Legendary Creature — Human", "",
                                         mana_cost="{2}{U}{R}", power=3.0, identity="UR"),),
                        cards=((1, plain), (1, OPT), (97, PRISM)))
    goal = {"archetype": "custom", "thing": "commander", "win": NEVER}
    s = rigged(source=deck, land="Prism Land", goal=goal, lands_in_play=3, hand=["Opt"])
    assert choose(s) == {"cast": "Opt"}


def test_every_game_state_field_survives_a_pilot_save():
    """Pilot mode saves the state to JSON between actions; a field left out of
    to_dict/from_dict is silently reset (Bria's unblockable grants were)."""
    import dataclasses
    from mtgpt.goldfish.engine import GameState, from_dict, to_dict
    s = game(on_board=["Bria, Riptide Rogue", "Swiftspear"], hand=["Opt"],
             engine={"Bria, Riptide Rogue": BRIA_RULE})
    s = apply(s, {"cast": "Opt"})
    assert s.unblockable_grants == 1 and s.spell_engine
    back = from_dict(to_dict(s))
    skip = {"cards", "goal", "rng", "dice", "lookahead_cache", "log"}
    for f in dataclasses.fields(GameState):
        if f.name not in skip:
            assert getattr(back, f.name) == getattr(s, f.name), f.name


# --- Spell fuel: removal and MDFC spell faces on your own turn ----------------

BOLT = card("Bolt", "Instant", "Bolt deals 3 damage to any target.", mana_cost="{R}", identity="R")
BOLT2 = card("Bolt Two", "Instant", "Bolt Two deals 3 damage to any target.", mana_cost="{R}",
             identity="R")
SMASH = card("Smash // Pass", "Sorcery // Land",
             "Smash deals X damage divided as you choose among up to two target creatures.",
             mana_cost="{X}{R}{R}", identity="R")


def fuel_game(*, on_board, hand, lands=3, threat=False, land_played=False):
    s = timing_game(on_board=on_board, hand=hand, lands=lands, deck_extra=(BOLT, BOLT2, SMASH))
    import dataclasses
    if threat:
        s.goal = dataclasses.replace(s.goal, opponent_win=_threat_rule())
    if land_played:
        s.lands_played = 1
    for idx in s.command_zone:  # keep Bria uncastable: these tests are about the spells
        s.tax[idx] = 20
    return s


def _threat_rule():
    from mtgpt.goal import load_goal
    return load_goal({"archetype": "custom", "thing": "commander", "win": NEVER,
                      "opponent_win": {"from_turn": 1, "every": [1, 1], "answers": ["removal"]}},
                     deck_names=[]).opponent_win


def test_removal_is_cast_as_fuel_when_an_attacker_is_ready():
    s = fuel_game(on_board=["Swiftspear"], hand=["Bolt", "Bolt Two"])
    assert choose(s) in ({"cast": "Bolt"}, {"cast": "Bolt Two"})


def test_removal_is_held_when_nothing_can_attack():
    assert choose(fuel_game(on_board=[], hand=["Bolt", "Bolt Two"])) == {"pass": True}


def test_the_last_answer_is_held_when_win_attempts_are_near():
    s = fuel_game(on_board=["Swiftspear"], hand=["Bolt"], threat=True)
    assert choose(s) == {"pass": True}
    two = fuel_game(on_board=["Swiftspear"], hand=["Bolt", "Bolt Two"], threat=True)
    assert choose(two) in ({"cast": "Bolt"}, {"cast": "Bolt Two"})


def test_an_mdfc_spell_face_is_fuel_once_the_land_count_is_met():
    s = fuel_game(on_board=["Swiftspear"], hand=["Smash // Pass"], lands=5, land_played=True)
    assert choose(s) == {"cast": "Smash // Pass"}
    low = fuel_game(on_board=["Swiftspear"], hand=["Smash // Pass"], lands=3, land_played=True)
    assert choose(low) == {"pass": True}


# --- Keep an answer castable (colors included) when win attempts are near -----

RED_LAND = card("Red Land", "Land", "{T}: Add {R}.", produced_mana="R", identity="")
OFFER = card("Offer", "Instant", "Counter target noncreature spell.", mana_cost="{U}", identity="U")
BIG = card("Big Guy", "Creature — Giant", "", mana_cost="{2}{R}", power=4.0, identity="R")


def answer_game(*, hand, red, blue, bria_out=False):
    spells = (SWIFT, OFFER, BIG, OPT)
    deck = ResolvedDeck(commanders=(BRIA,), cards=tuple((1, s) for s in spells)
                        + ((50, RED_LAND), (45, PRISM)))
    goal = {"archetype": "custom", "thing": {"all": ["commander", {"count": "creature", "min": 2}]},
            "win": NEVER, "opponent_win": {"from_turn": 1, "every": [1, 1], "answers": ["counterspell"]}}
    s = rigged(source=deck, land="Red Land", goal=goal, lands_in_play=red, hand=hand,
               commander_out=bria_out)
    from mtgpt.goldfish.engine import Permanent
    for _ in range(blue):
        idx = next(i for i in s.library if s.cards[i].name == "Prism Land")
        s.library.remove(idx)
        s.battlefield.append(Permanent(card=idx, name="Prism Land", power=0.0, is_creature=False,
                                       entered=0, is_land=True))
    for idx in s.command_zone:
        s.tax[idx] = 20
    return s


def survives_attempt(s):
    from mtgpt.goldfish import engine as eng
    s.attempt_rounds = [s.turn]
    eng._opponent_win_attempt(s)
    return not s.over


def test_a_cast_leaves_the_answer_payable_in_its_color():
    s = answer_game(hand=["Big Guy", "Offer"], red=3, blue=1)
    action = choose(s)
    if action != {"pass": True}:
        s = apply(s, action)
    assert survives_attempt(s)


def test_completing_the_thing_does_not_tap_below_the_answer():
    s = answer_game(hand=["Big Guy", "Offer"], red=2, blue=1, bria_out=True)
    action = choose(s)
    if action != {"pass": True}:
        s = apply(s, action)
    assert survives_attempt(s)


RIFT = card("Rift", "Instant", "Return target nonland permanent you don't control to its owner's "
            "hand.\nOverload {6}{U}", mana_cost="{1}{U}", identity="U")


def test_one_sided_mass_removal_is_fuel():
    from mtgpt.effects import effect_of
    assert effect_of(RIFT).spares_you
    s = timing_game(on_board=["Swiftspear"], hand=["Rift", "Opt"], deck_extra=(RIFT,))
    for idx in s.command_zone:
        s.tax[idx] = 20
    s.hand = [i for i in s.hand if s.cards[i].name == "Rift"]
    assert choose(s) == {"cast": "Rift"}


ASSAULT = card("Assault", "Sorcery", "Untap all creatures that attacked this turn. After this main "
               "phase, there is an additional combat phase.", mana_cost="{2}{R}{R}", identity="R")


def test_an_extra_combat_is_not_bought_with_the_answers_color():
    from mtgpt.goldfish import engine as eng
    spells = (SWIFT, OFFER, ASSAULT, OPT)
    deck = ResolvedDeck(commanders=(BRIA,), cards=tuple((1, s) for s in spells)
                        + ((50, RED_LAND), (45, PRISM)))
    goal = {"archetype": "custom", "thing": "commander", "win": NEVER,
            "engine": {"Assault": {"extra_combat": "{2}{R}{R}"}},
            "opponent_win": {"from_turn": 1, "every": [1, 1], "answers": ["counterspell"]}}

    def board(red):
        s = rigged(source=deck, land="Red Land", goal=goal, lands_in_play=red,
                   hand=["Offer", "Assault"], on_board=["Swiftspear"])
        idx = next(i for i in s.library if s.cards[i].name == "Prism Land")
        s.library.remove(idx)
        s.battlefield.append(eng.Permanent(card=idx, name="Prism Land", power=0.0,
                                           is_creature=False, entered=0, is_land=True))
        for p in s.battlefield:
            p.entered = -1
        return s, next(i for i in s.hand if s.cards[i].name == "Assault")

    tight, idx = board(red=3)  # {2}{R}{R} from 3 red + blue: the blue goes
    assert not eng._extra_combat_worth_it(tight, ("{2}{R}{R}", idx, None))
    roomy, idx = board(red=4)  # 4 red pay it, the blue stays for Offer
    assert eng._extra_combat_worth_it(roomy, ("{2}{R}{R}", idx, None))
