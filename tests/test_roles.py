"""Deck roles: the standard roles the audit counts (plus creatures) and the
deck's own roles, tagged card by card in `roles.json`."""

import pytest

from mtgpt.models import Card, ResolvedDeck
from mtgpt.roles import RolesError, count_roles, load_roles, role_floors


def card(name, type_line="Creature — Bear", oracle_text="", cost="{1}{G}", layout="normal"):
    return Card(name=name, mana_value=2.0, type_line=type_line, oracle_text=oracle_text,
                mana_cost=cost, color_identity=frozenset("G"), colors=frozenset("G"),
                legal_commander="legal", produced_mana=frozenset(), layout=layout,
                is_game_changer=False, usd=None, keywords=())


FOREST = card("Forest", "Basic Land — Forest", "({T}: Add {G}.)", cost="")
DRAW = "Draw two cards."
TITHE = card("Smothering Tithe", "Enchantment", "Whenever an opponent draws a card, ...")
BOX = card("Treasure Box", "Artifact", "At the beginning of your upkeep, create a Treasure token.")
SCROLL1 = card("Scroll One", "Sorcery", DRAW)
SCROLL2 = card("Scroll Two", "Instant", DRAW)
BEAR = card("Bear")
ELF = card("Elf", "Creature — Elf")
MDFC = card("Front Face // Back Face", "Creature — Wizard // Land", layout="modal_dfc")

ROLES = {"roles": {"draw": {"target": [8, 12]},
                   "creatures": {"target": [2, 30]},
                   "Treasure engines": {"target": [2, 4], "why": "passive Treasure"}},
         "cards": {"smothering tithe": ["Treasure engines"], "Treasure Box": ["Treasure engines"],
                   "Front Face": ["Treasure engines"]}}


def deck(*cards):
    return ResolvedDeck(commanders=(), cards=tuple((1, c) for c in cards) + ((30, FOREST),))


def by_name(report):
    return {rc.role.name: rc for rc in report["roles"]}


def test_load_roles_standard_and_custom():
    roles = load_roles(ROLES)
    kinds = {r.name: r.standard for r in roles.roles}
    assert kinds == {"draw": True, "creatures": True, "Treasure engines": False}
    assert next(r for r in roles.roles if r.name == "Treasure engines").target == (2, 4)


@pytest.mark.parametrize("data, field", [
    ({"roles": {}, "cards": {"X": ["Nope"]}}, "cards"),
    ({"roles": {"A": {"target": [5, 3]}}}, "roles.A.target"),
    ({"roles": {"A": {"target": 5}}}, "roles.A.target"),
    ({"roles": {"A": {}}}, "roles.A.target"),
    ({"cards": {}}, "roles"),
    ([], "(root)"),
])
def test_load_roles_errors(data, field):
    with pytest.raises(RolesError) as e:
        load_roles(data)
    assert e.value.field == field


def test_count_standard_from_classifier():
    report = by_name(count_roles(deck(SCROLL1, SCROLL2, BEAR, ELF), load_roles(ROLES)))
    assert report["draw"].count == 2
    assert report["creatures"].count == 2
    assert report["draw"].status == "low"


def test_count_custom_from_cards_case_insensitive_and_front_face():
    report = by_name(count_roles(deck(TITHE, BOX, MDFC), load_roles(ROLES)))
    engines = report["Treasure engines"]
    assert engines.count == 3
    assert set(engines.cards) == {"Smothering Tithe", "Treasure Box", "Front Face // Back Face"}
    assert engines.status == "ok"


def test_untagged_lists_nonland_cards_without_any_custom_tag():
    report = count_roles(deck(TITHE, BEAR), load_roles(ROLES))
    assert report["untagged"] == ["Bear"]


def test_missing_lists_tagged_cards_not_in_deck():
    report = count_roles(deck(TITHE), load_roles(ROLES))
    assert sorted(report["missing"]) == ["Front Face", "Treasure Box"]


def test_role_floor_rejects_drop_below_min():
    roles = load_roles({"roles": {"Treasure engines": {"target": [2, 4]}},
                        "cards": {"Smothering Tithe": ["Treasure engines"],
                                  "Treasure Box": ["Treasure engines"]}})
    rejected, _ = role_floors(deck(TITHE, BOX), deck(TITHE, BEAR), roles)
    assert rejected == ["Treasure engines: 1 is below the minimum 2 (was 2)"]


def test_role_floor_allows_already_low_but_not_lower():
    roles = load_roles({"roles": {"Treasure engines": {"target": [3, 4]}},
                        "cards": {"Smothering Tithe": ["Treasure engines"],
                                  "Treasure Box": ["Treasure engines"]}})
    assert role_floors(deck(TITHE, BOX), deck(TITHE, BOX, BEAR), roles)[0] == []
    assert role_floors(deck(TITHE, BOX), deck(TITHE, BEAR), roles)[0] != []


def test_role_floor_warns_on_untagged_add():
    roles = load_roles(ROLES)
    _, warnings = role_floors(deck(TITHE), deck(TITHE, ELF), roles)
    assert warnings == ["untagged: Elf"]


def test_hand_tag_adds_to_a_standard_role_without_double_counting():
    roles = load_roles({"roles": {"draw": {"target": [1, 5]}},
                        "cards": {"Smothering Tithe": ["draw"], "Scroll One": ["draw"]}})
    report = by_name(count_roles(deck(TITHE, SCROLL1), roles))
    assert report["draw"].count == 2  # Tithe by hand; Scroll One by classifier and hand, once


def test_a_card_listed_with_no_custom_role_is_not_untagged():
    roles = load_roles({"roles": {"Treasure engines": {"target": [1, 2]}},
                        "cards": {"Scroll One": [], "Bear": ["creatures"]}})
    assert count_roles(deck(SCROLL1, BEAR, TITHE), roles)["untagged"] == ["Smothering Tithe"]
