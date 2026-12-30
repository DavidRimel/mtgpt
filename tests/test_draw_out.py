"""Drawing out the library, and triggers that fire an additional time.

- A draw from an empty library wins instead of losing while a permanent with
  `empty_draw_wins` is out (Laboratory Maniac, Jace, Wielder of Mysteries).
- With one out, optional draws no longer stop short of the library's end.
- `trigger_double` names a creature type, or "commander": a triggered ability
  of another creature you control of that type (or of your commander) triggers
  an additional time (Roaming Throne naming Merfolk, Wizard's Staff).
"""

from mtgpt.goldfish.engine import apply, win_label

from simdeck import card
from test_merfolk_namor import DOUBLE, FISH, game, tokens

MANIAC = card("Lab Fish", "Creature — Human Wizard", "", mana_cost="{2}{U}", power=2.0,
              identity="U")
DRAWER = card("Big Draw", "Sorcery", "", mana_cost="{U}", identity="U")
THRONE = card("Fish Throne", "Artifact Creature — Golem", "", mana_cost="{3}", power=4.0,
              identity="", colors="")
STAFF = card("Fish Staff", "Artifact — Equipment", "", mana_cost="{2}", identity="", colors="")
MUSE = card("Token Muse", "Creature — Human", "", mana_cost="{3}{U}", power=1.0, identity="U")

WIN_ON_EMPTY = {"Lab Fish": {"empty_draw_wins": True}}


def empty_library(s, keep=0):
    s.graveyard += s.library[keep:]
    s.library = s.library[:keep]
    return s


def test_drawing_from_an_empty_library_wins_with_a_maniac_out():
    s = game(MANIAC, DRAWER, hand=["Big Draw"], lands_in_play=1, on_board=["Lab Fish"],
             engine={**WIN_ON_EMPTY, "Big Draw": {"draw_once": 3}})
    s = empty_library(s, keep=1)
    s = apply(s, {"cast": "Big Draw"})
    assert s.loss_by is None
    assert s.alt_win == "Lab Fish"
    assert win_label(s) == "won:Lab Fish"


def test_drawing_from_an_empty_library_still_loses_without_one():
    s = game(MANIAC, DRAWER, hand=["Big Draw"], lands_in_play=1,
             engine={**WIN_ON_EMPTY, "Big Draw": {"draw_once": 3}})
    s = empty_library(s, keep=1)
    s = apply(s, {"cast": "Big Draw"})
    assert s.loss_by == "decked"
    assert s.alt_win is None


def test_the_maniac_is_not_a_draw_spell_once_overridden():
    s = game(MANIAC, hand=["Lab Fish"], lands_in_play=3, engine=WIN_ON_EMPTY)
    hand = len(s.hand)
    s = apply(s, {"cast": "Lab Fish"})
    assert len(s.hand) == hand - 1


def test_optional_draws_run_the_library_out_with_a_maniac_out():
    may = {"Token Muse": {"on": "tokens_created", "draw": 1, "may": True}}
    s = game(MANIAC, MUSE, DOUBLE, hand=["Double Blue"], lands_in_play=2,
             on_board=["Lab Fish", "Token Muse"], engine={**WIN_ON_EMPTY, **may})
    s = empty_library(s)
    s = apply(s, {"cast": "Double Blue"})
    assert s.alt_win == "Lab Fish"


def test_optional_draws_still_stop_short_without_one():
    may = {"Token Muse": {"on": "tokens_created", "draw": 1, "may": True}}
    s = game(MUSE, DOUBLE, hand=["Double Blue"], lands_in_play=2, on_board=["Token Muse"],
             engine=may)
    s = empty_library(s, keep=3)
    s = apply(s, {"cast": "Double Blue"})
    assert s.loss_by is None
    assert len(s.library) == 3


def test_a_typed_doubler_makes_the_commander_trigger_twice():
    s = game(THRONE, DOUBLE, hand=["Double Blue"], lands_in_play=2, on_board=["Fish Throne"],
             engine={"Fish Throne": {"trigger_double": "Merfolk"}})
    s = apply(s, {"cast": "Double Blue"})
    assert len(tokens(s)) == 4


def test_doublers_stack():
    s = game(THRONE, STAFF, DOUBLE, hand=["Double Blue"], lands_in_play=2,
             on_board=["Fish Throne", "Fish Staff"],
             engine={"Fish Throne": {"trigger_double": "Merfolk"},
                     "Fish Staff": {"trigger_double": "commander"}})
    s = apply(s, {"cast": "Double Blue"})
    assert len(tokens(s)) == 6


def test_a_doubler_ignores_creatures_of_other_types():
    may = {"Token Muse": {"on": "tokens_created", "draw": 1}}
    s = game(THRONE, MUSE, DOUBLE, hand=["Double Blue"], lands_in_play=2,
             on_board=["Fish Throne", "Token Muse"],
             engine={"Fish Throne": {"trigger_double": "Merfolk"}, **may})
    hand = len(s.hand)
    s = apply(s, {"cast": "Double Blue"})
    # Namor (a Merfolk) triggers twice: two batches of tokens, the Human draws once per batch.
    assert len(tokens(s)) == 4
    assert len(s.hand) == hand - 1 + 2


def test_a_doubler_does_not_double_noncreature_triggers():
    disc = {"Fish Discovery": {"on": "creature_etb", "subject_type": "Merfolk", "draw": 1}}
    from test_merfolk_namor import DISCOVERY
    s = game(THRONE, DISCOVERY, FISH, hand=["Fish Guy"], lands_in_play=2, commander_out=False,
             on_board=["Fish Throne", "Fish Discovery"],
             engine={"Fish Throne": {"trigger_double": "Merfolk"}, **disc})
    hand = len(s.hand)
    s = apply(s, {"cast": "Fish Guy"})
    assert len(s.hand) == hand - 1 + 1


# --- Transmute, and tutors that find the missing win card --------------------

from mtgpt.goldfish.engine import legal_actions  # noqa: E402
from mtgpt.goldfish.policy import choose  # noqa: E402

MUDDLE = card("Mud Mix", "Instant", "", mana_cost="{U}{U}", identity="U")
TWO_DROP = card("Two Drop", "Artifact", "", mana_cost="{2}", identity="", colors="")
THREE_DROP = card("Three Drop", "Artifact", "", mana_cost="{3}", identity="", colors="")
TUTOR = card("Any Tutor", "Instant", "Search your library for a card, put it into your hand, then shuffle.", mana_cost="{2}{U}", identity="U")
ENGINE = card("Draw Engine", "Enchantment", "", mana_cost="{3}{U}{U}", identity="U")

TRANSMUTE = {"Mud Mix": {"transmute": "{1}{U}{U}"}}


def test_transmute_discards_the_card_and_finds_one_of_the_same_mana_value():
    s = game(MUDDLE, TWO_DROP, THREE_DROP, hand=["Mud Mix"], lands_in_play=3, engine=TRANSMUTE)
    assert {"transmute": "Mud Mix"} in legal_actions(s)
    s = apply(s, {"transmute": "Mud Mix"})
    assert any(s.cards[i].name == "Mud Mix" for i in s.graveyard)
    assert {"tutor": "Two Drop"} in legal_actions(s)
    assert {"tutor": "Three Drop"} not in legal_actions(s)
    s = apply(s, {"tutor": "Two Drop"})
    assert any(s.cards[i].name == "Two Drop" for i in s.hand)


def test_transmute_needs_its_cost():
    s = game(MUDDLE, TWO_DROP, hand=["Mud Mix"], lands_in_play=2, engine=TRANSMUTE)
    assert {"transmute": "Mud Mix"} not in legal_actions(s)


def test_the_pilot_transmutes_for_a_missing_maniac():
    # Lab Fish costs 3: a three-mana transmuter finds it.
    drift = card("Drift Wall", "Creature — Spirit", "", mana_cost="{2}{U}", power=0.0, identity="U")
    s = game(MANIAC, drift, hand=["Drift Wall"], lands_in_play=3,
             engine={**WIN_ON_EMPTY, "Drift Wall": {"transmute": "{1}{U}{U}"}})
    assert choose(s) == {"transmute": "Drift Wall"}
    s = apply(s, {"transmute": "Drift Wall"})
    assert choose(s) == {"tutor": "Lab Fish"}


def test_the_pilot_does_not_transmute_with_a_maniac_in_hand():
    drift = card("Drift Wall", "Creature — Spirit", "", mana_cost="{2}{U}", power=0.0, identity="U")
    s = game(MANIAC, drift, hand=["Drift Wall", "Lab Fish"], lands_in_play=3,
             engine={**WIN_ON_EMPTY, "Drift Wall": {"transmute": "{1}{U}{U}"}})
    assert choose(s) != {"transmute": "Drift Wall"}


def test_a_tutor_finds_the_missing_maniac_first():
    s = game(MANIAC, TUTOR, ENGINE, hand=["Any Tutor"], lands_in_play=3,
             engine={**WIN_ON_EMPTY, "Draw Engine": {"on": "creature_etb", "draw": 1}})
    s = apply(s, {"cast": "Any Tutor"})
    assert choose(s) == {"tutor": "Lab Fish"}


def test_a_transmute_only_rule_keeps_the_cards_parsed_effect():
    from mtgpt.goldfish.engine import held_counts
    counter = card("Mud Counter", "Instant", "Counter target spell.", mana_cost="{U}{U}",
                   identity="U")
    s = game(counter, hand=["Mud Counter"], lands_in_play=3,
             engine={"Mud Counter": {"transmute": "{1}{U}{U}"}})
    assert held_counts(s)["counterspell"] == 1
    assert {"transmute": "Mud Counter"} not in legal_actions(s)  # nothing else costs 2


def test_the_pilot_casts_the_commander_before_transmuting():
    drift = card("Drift Wall", "Creature — Spirit", "", mana_cost="{2}{U}", power=0.0, identity="U")
    s = game(MANIAC, drift, hand=["Drift Wall"], lands_in_play=3, commander_out=False,
             engine={**WIN_ON_EMPTY, "Drift Wall": {"transmute": "{1}{U}{U}"}})
    s.turn = 3
    assert choose(s) != {"transmute": "Drift Wall"}


# --- A typed dig: look at the top N, take one of a type (Arcanist's Owl) -----

OWL = card("Owl Digger", "Artifact Creature — Bird", "", mana_cost="{U}{U}{U}{U}", power=3.0,
           identity="U")
OWL_RULE = {"Owl Digger": {"dig_look": 4, "dig_take": 1, "dig_type": "artifact|enchantment"}}


def _stack_top(s, names):
    for name in reversed(names):
        idx = next(i for i in s.library if s.cards[i].name == name)
        s.library.remove(idx)
        s.library.insert(0, idx)


def test_a_typed_dig_takes_a_card_of_that_type():
    s = game(OWL, ENGINE, hand=["Owl Digger"], lands_in_play=4, engine=OWL_RULE)
    _stack_top(s, ["Island Land", "Draw Engine", "Island Land"])
    s = apply(s, {"cast": "Owl Digger"})
    assert [s.cards[i].name for i in s.hand] == ["Draw Engine"]


def test_a_typed_dig_takes_nothing_when_no_card_matches():
    s = game(OWL, DRAWER, hand=["Owl Digger"], lands_in_play=4, engine=OWL_RULE)
    _stack_top(s, ["Big Draw", "Island Land", "Island Land", "Island Land"])
    size = len(s.library)
    s = apply(s, {"cast": "Owl Digger"})
    assert s.hand == []
    assert len(s.library) == size
    assert s.cards[s.library[0]].name != "Big Draw"  # the looked-at cards went to the bottom


# --- The pilot casts the card that completes the thing first ----------------

RAMP_ROCK = card("Blue Rock", "Artifact", "{T}: Add {U}.", mana_cost="{2}", produced_mana="U",
                 identity="U")
HELD = card("Fish Counter", "Instant", "Counter target spell.", mana_cost="{U}{U}", identity="U")
ENGINE_THING = {"all": ["commander", {"battlefield": ["Draw Engine"]}]}


def _thing_game(*cards, hand, lands, **kw):
    from simdeck import rigged
    from mtgpt.models import ResolvedDeck
    from test_merfolk_namor import ISLAND, NAMOR, NAMOR_ENGINE
    deck = ResolvedDeck(commanders=(NAMOR,),
                        cards=tuple((1, c) for c in cards) + ((99 - len(cards), ISLAND),))
    goal = {"archetype": "custom", "thing": ENGINE_THING, "win": {"opponent_life_lost": 999},
            "engine": {**NAMOR_ENGINE, "Draw Engine": {"on": "creature_etb", "draw": 1}}, **kw}
    return rigged(source=deck, land=ISLAND.name, goal=goal, commander_out=True,
                  hand=hand, lands_in_play=lands)


def test_the_card_that_completes_the_thing_is_cast_before_ramp():
    s = _thing_game(ENGINE, RAMP_ROCK, hand=["Draw Engine", "Blue Rock"], lands=5)
    assert choose(s) == {"cast": "Draw Engine"}


def test_the_card_that_completes_the_thing_ignores_the_answer_reserve():
    s = _thing_game(ENGINE, HELD, hand=["Draw Engine", "Fish Counter"], lands=5,
                    opponent_win={"from_turn": 2, "every": [1, 1]})
    s.turn = 5
    assert choose(s) == {"cast": "Draw Engine"}
