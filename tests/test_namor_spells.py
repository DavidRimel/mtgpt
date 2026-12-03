"""Spells and statics from the Namor deck the sim used to approximate.

- Flashback: cast again from the graveyard for the flashback cost, then exiled
  (Multiversal Recruitment, Cackling Counterpart).
- A copy that enters with +1/+1 counters (Spark Double).
- Mirror Box: legendary creatures get +1/+1; a nontoken creature gets +1/+1 for
  each other creature you control with its name.
- A one-sided bounce of nonblue creatures clears the opponents' blockers this
  turn, except the blue opponent's (Inundate).
- Control an opponent's next combat: their creatures attack another opponent
  and are tapped on your next turn (Secret of Bloodbending).
- Waterbend: tap creatures and artifacts to pay an extra cost for a bigger mode
  (Spirit Water Revival: shuffle the graveyard in, draw seven).
"""

from mtgpt.goldfish.engine import Permanent, apply, legal_actions

from simdeck import card
from test_blockers import FISH, FISH2, OGRE, PASS, walls
from test_blockers import game as blocker_game
from test_merfolk_namor import game

COPY = card("Copy Again", "Sorcery", "", mana_cost="{3}{U}", identity="U")
DOUBLER = card("Double Ganger", "Creature — Illusion", "", mana_cost="{3}{U}", power=0.0,
               identity="U")
BOX = card("Legend Box", "Artifact", "", mana_cost="{3}", identity="", colors="")
WAVE = card("Big Wave", "Sorcery", "", mana_cost="{3}{U}{U}{U}", identity="U")
BEND = card("Blood Bend", "Sorcery — Lesson", "", mana_cost="{U}{U}{U}{U}", identity="U")
REVIVAL = card("Water Revival", "Sorcery", "", mana_cost="{1}{U}{U}", identity="U")
DOUBLE = card("Double Blue", "Instant", "", mana_cost="{U}{U}", identity="U")


def copies(s):
    return [p for p in s.battlefield if p.copy_of is not None]


def idx_of(s, name):
    return next(i for i, c in enumerate(s.cards) if c.name == name)


# --- Flashback ---------------------------------------------------------------

FLASHBACK = {"Copy Again": {"copy_token": True, "copy_nonlegendary": True,
                            "flashback": "{5}{U}{U}"}}


def test_flashback_casts_the_card_again_from_the_graveyard_then_exiles_it():
    s = game(COPY, hand=["Copy Again"], lands_in_play=11, engine=FLASHBACK)
    s = apply(s, {"cast": "Copy Again"})
    assert idx_of(s, "Copy Again") in s.graveyard
    assert {"flashback": "Copy Again"} in legal_actions(s)
    s = apply(s, {"flashback": "Copy Again"})
    assert len(copies(s)) == 2
    assert idx_of(s, "Copy Again") not in s.graveyard
    assert {"flashback": "Copy Again"} not in legal_actions(s)


def test_flashback_needs_its_own_cost():
    s = game(COPY, hand=["Copy Again"], lands_in_play=10, engine=FLASHBACK)
    s = apply(s, {"cast": "Copy Again"})  # 6 left: flashback costs 7
    assert {"flashback": "Copy Again"} not in legal_actions(s)


def test_no_flashback_without_the_rule():
    s = game(COPY, hand=["Copy Again"], lands_in_play=11,
             engine={"Copy Again": {"copy_token": True, "copy_nonlegendary": True}})
    s = apply(s, {"cast": "Copy Again"})
    assert {"flashback": "Copy Again"} not in legal_actions(s)


# --- Spark Double's counter, Mirror Box --------------------------------------

def test_a_copy_can_enter_with_counters():
    s = game(DOUBLER, hand=["Double Ganger"], lands_in_play=4,
             engine={"Double Ganger": {"copy_self": True, "copy_nonlegendary": True,
                                       "copy_counters": 1}})
    namor = next(p for p in s.battlefield if p.copy_of is None and p.is_creature)
    s = apply(s, {"cast": "Double Ganger"})
    assert copies(s)[0].power == namor.power + 1


def test_mirror_box_pumps_legends_and_creatures_sharing_a_name():
    s = game(BOX, COPY, hand=["Copy Again"], lands_in_play=4, on_board=["Legend Box"],
             engine={"Legend Box": {"legend_rule_off": True, "legend_anthem": 1,
                                    "same_name_anthem": True},
                     "Copy Again": {"copy_token": True, "copy_nonlegendary": True}})
    s = apply(s, {"cast": "Copy Again"})  # 1 Merfolk token, then a nonlegendary token copy
    for p in copies(s):
        p.entered = -1
    s = apply(s, PASS)
    # Merfolk: Namor, the copy, one (sick) token = 3.
    # Namor: 3 + 1 (legendary) + 1 (the copy shares his name) = 5.
    # The copy: a token and not legendary: 3.
    assert s.commander_damage == 5
    assert s.opponent_life_lost == 5 + 3


# --- Inundate ------------------------------------------------------------------

def test_a_nonblue_bounce_clears_every_blocker_but_the_blue_opponents():
    s = blocker_game(WAVE, FISH, FISH2, hand=["Big Wave"], lands_in_play=6,
                     on_board=["Fish Guy", "Fish Two"], blockers=walls(2),
                     engine={"Big Wave": {"clear_blockers": True}})
    s = apply(s, {"cast": "Big Wave"})
    assert s.blocker_rolls[s.turn] == (2, 0, 0)
    s = apply(s, PASS)
    # Two blockers left for two 1/1s: both blocked (or held home): no damage...
    assert s.opponent_life_lost == 0


def test_the_bounce_lets_a_wide_board_through():
    s = blocker_game(WAVE, FISH, FISH2, OGRE, hand=["Big Wave"], lands_in_play=6,
                     on_board=["Fish Guy", "Fish Two", "Sea Ogre"], blockers=walls(1),
                     engine={"Big Wave": {"clear_blockers": True}})
    s = apply(s, {"cast": "Big Wave"})
    s = apply(s, PASS)
    # One blocker left takes the Ogre; the two Fish connect.
    assert s.opponent_life_lost == 2


# --- Secret of Bloodbending ---------------------------------------------------

def test_controlling_an_opponents_combat_taps_their_blockers_for_your_next_turn():
    s = blocker_game(BEND, hand=["Blood Bend"], lands_in_play=4,
                     blockers=[{"from_turn": 1, "count": [1, 3], "power": 2}],
                     engine={"Blood Bend": {"bloodbend": True}})
    s.blocker_rolls[s.turn + 1] = (1, 3, 2)
    s = apply(s, {"cast": "Blood Bend"})
    before = s.opponent_life_lost
    s = apply(s, PASS)  # their combat: the biggest board (3 power-2 creatures) hits another opponent
    assert s.blocker_rolls[s.turn] == (1, 0, 2)
    assert s.opponent_life_lost - before >= 3 * 2


# --- Waterbend ---------------------------------------------------------------

WATERBEND = {"Water Revival": {"draw_once": 2, "waterbend": 6, "waterbend_draw": 7,
                                "exile_self": True}}


def sick_tokens(s, n):
    for _ in range(n):
        s.battlefield.append(Permanent(card=None, name="Token", power=1.0, is_creature=True,
                                       entered=s.turn_index, token_type="Merfolk"))


def test_waterbend_taps_creatures_for_the_big_mode():
    s = game(REVIVAL, hand=["Water Revival"], lands_in_play=3, engine=WATERBEND)
    sick_tokens(s, 4)  # Namor's cast trigger adds 2 more: 6 to tap
    s.graveyard.append(s.library.pop())
    hand_before = len(s.hand)
    s = apply(s, {"cast": "Water Revival"})
    assert len(s.hand) == hand_before - 1 + 7
    assert s.graveyard == []  # graveyard shuffled in; the spell exiles itself
    assert sum(1 for p in s.battlefield if p.is_creature and p.tapped) == 6


def test_without_enough_to_tap_it_is_the_small_mode():
    s = game(REVIVAL, hand=["Water Revival"], lands_in_play=3, engine=WATERBEND)
    hand_before = len(s.hand)
    s = apply(s, {"cast": "Water Revival"})
    assert len(s.hand) == hand_before - 1 + 2


def test_a_mana_rock_pays_waterbend_once_as_mana_not_twice():
    from simdeck import SOL_RING
    s = game(REVIVAL, SOL_RING, hand=["Water Revival"], lands_in_play=3, on_board=["Sol Ring"],
             engine=WATERBEND)
    sick_tokens(s, 2)  # +2 from Namor: 4 creatures to tap, Sol Ring's 2 mana: 6
    hand_before = len(s.hand)
    s = apply(s, {"cast": "Water Revival"})
    assert len(s.hand) == hand_before - 1 + 7
