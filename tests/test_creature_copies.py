"""Copies of creatures: token copies (Irenicus's Vile Duplication, Cackling
Counterpart), a creature entering as a copy (Spark Double), and the legend rule
(Mirror Box).

A copy has the copied creature's abilities: a copy of Namor makes Merfolk on
every noncreature spell too, and its power counts your Merfolk. A copy is never
your commander, so its damage is not commander damage. A legendary copy only
stays while the legend rule is off for you.
"""

from mtgpt.goldfish.engine import apply, from_dict, legal_actions, to_dict

from simdeck import card
from test_merfolk_namor import DOUBLE, FISH, PASS, game as namor_game

COPY = "Copy Spell"
COPY_SPELL = card(COPY, "Sorcery", "", mana_cost="{3}{U}", identity="U")
LEGENDARY_COPY = card("Legend Copy", "Instant", "", mana_cost="{1}{U}{U}",
                                            identity="U")
DOUBLER = card("Double Ganger", "Creature — Illusion", "",
                                     mana_cost="{3}{U}", power=0.0, identity="U")
BOX = card("Legend Box", "Artifact", "", mana_cost="{3}", identity="",
                                 colors="")

COPY_ENGINE = {
    COPY: {"copy_token": True, "copy_nonlegendary": True},
    "Legend Copy": {"copy_token": True},
    "Double Ganger": {"copy_self": True, "copy_nonlegendary": True},
    "Legend Box": {"legend_rule_off": True},
}


def game(*spells, engine=None, **kw):
    """Namor's game, with the copy rules of the copy cards in it."""
    names = {c.name for c in spells}
    rules = {k: v for k, v in COPY_ENGINE.items() if k in names}
    return namor_game(*spells, engine={**rules, **(engine or {})}, **kw)


def merfolk_tokens(s):
    return [p for p in s.battlefield if p.card is None and p.copy_of is None and p.is_creature]


def copies(s):
    return [p for p in s.battlefield if p.copy_of is not None]


def test_a_nonlegendary_token_copy_of_namor_also_makes_merfolk():
    s = game(COPY_SPELL, DOUBLE, hand=[COPY, "Double Blue"], lands_in_play=6)
    s = apply(s, {"cast": COPY})  # one blue pip: Namor makes 1 Merfolk, then the copy enters
    assert len(copies(s)) == 1 and len(merfolk_tokens(s)) == 1
    s = apply(s, {"cast": "Double Blue"})  # two pips, two Namors: 4 more
    assert len(merfolk_tokens(s)) == 1 + 4


def test_a_legendary_copy_does_not_stay_with_the_legend_rule_on():
    s = game(LEGENDARY_COPY, hand=["Legend Copy"], lands_in_play=3)
    s = apply(s, {"cast": "Legend Copy"})
    assert copies(s) == []
    assert len(merfolk_tokens(s)) == 2  # the spell itself still makes Namor's tokens


def test_a_legendary_copy_stays_with_the_legend_rule_off():
    s = game(LEGENDARY_COPY, BOX, hand=["Legend Copy"], lands_in_play=3,
             on_board=["Legend Box"])
    s = apply(s, {"cast": "Legend Copy"})
    assert len(copies(s)) == 1


def test_a_creature_can_enter_as_a_copy_of_namor():
    s = game(DOUBLER, DOUBLE, hand=["Double Ganger", "Double Blue"], lands_in_play=6)
    s = apply(s, {"cast": "Double Ganger"})  # a creature spell: no Namor tokens
    assert len(copies(s)) == 1 and copies(s)[0].card is not None
    s = apply(s, {"cast": "Double Blue"})
    assert len(merfolk_tokens(s)) == 4


def test_a_copy_attacks_for_the_merfolk_count_but_is_not_commander_damage():
    s = game(COPY_SPELL, FISH, hand=[COPY], lands_in_play=4, on_board=["Fish Guy"])
    s = apply(s, {"cast": COPY})
    for p in copies(s):
        p.entered = -1  # let the copy attack this turn
    s = apply(s, PASS)
    # Merfolk: Namor, the copy, Fish Guy, one token (sick) = 4.
    assert s.commander_damage == 4
    assert s.opponent_life_lost == 4 + 4 + 1


def test_a_copy_spell_is_not_cast_with_nothing_to_copy():
    s = game(COPY_SPELL, hand=[COPY], lands_in_play=4, commander_out=False)
    assert {"cast": COPY} not in legal_actions(s)


def test_a_copy_survives_json():
    s = game(COPY_SPELL, hand=[COPY], lands_in_play=4)
    s = apply(s, {"cast": COPY})
    back = from_dict(to_dict(s))
    assert [p.copy_of for p in copies(back)] == [p.copy_of for p in copies(s)]


REBOUND = card("Rebound Copy", "Sorcery", "", mana_cost="{4}{U}", identity="U")
PARADIGM = card("Paradigm Copy", "Sorcery — Lesson", "", mana_cost="{4}{U}{U}", identity="U")
COPY_ENGINE["Rebound Copy"] = {"copy_token": True, "copy_nonlegendary": True, "rebound": True}
COPY_ENGINE["Paradigm Copy"] = {"copy_token": True, "paradigm": True}


def test_rebound_casts_the_spell_again_next_turn_then_it_goes_to_the_graveyard():
    s = game(REBOUND, hand=["Rebound Copy"], lands_in_play=5)
    s = apply(s, {"cast": "Rebound Copy"})
    assert len(copies(s)) == 1 and len(merfolk_tokens(s)) == 1
    idx = next(i for i, c in enumerate(s.cards) if c.name == "Rebound Copy")
    assert idx not in s.graveyard  # exiled, waiting
    s = apply(s, PASS)  # next turn's upkeep: cast free from exile
    assert len(copies(s)) == 2
    assert len(merfolk_tokens(s)) == 1 + 2  # one pip, two Namors
    assert idx in s.graveyard
    s = apply(s, PASS)
    assert len(copies(s)) == 2


def test_paradigm_casts_a_free_copy_every_turn():
    s = game(PARADIGM, hand=["Paradigm Copy"], lands_in_play=6)
    s = apply(s, {"cast": "Paradigm Copy"})
    assert len(merfolk_tokens(s)) == 2  # legendary copy of Namor does not stay
    s = apply(s, PASS)
    assert len(merfolk_tokens(s)) == 4
    s = apply(s, PASS)
    assert len(merfolk_tokens(s)) == 6


def test_rebound_and_paradigm_survive_json():
    s = game(REBOUND, PARADIGM, hand=["Rebound Copy", "Paradigm Copy"], lands_in_play=11)
    s = apply(s, {"cast": "Rebound Copy"})
    s = apply(s, {"cast": "Paradigm Copy"})
    back = from_dict(to_dict(s))
    assert back.rebounds == s.rebounds and back.paradigms == s.paradigms
