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


# --- Moxfield tag sync ------------------------------------------------------------

from mtgpt.deckparse import parse
from mtgpt.roles import export_list, merge_tags


def test_a_role_without_a_target_is_counted_but_not_floored():
    roles = load_roles({"roles": {"Treasure engines": {"target": None}},
                        "cards": {"Smothering Tithe": ["Treasure engines"],
                                  "Treasure Box": ["Treasure engines"]}})
    row = by_name(count_roles(deck(TITHE, BOX), roles))["Treasure engines"]
    assert row.count == 2 and row.status == "untargeted"
    assert role_floors(deck(TITHE, BOX), deck(BEAR), roles)[0] == []


def test_per_card_lists_roles_fewest_first_and_what_each_holds():
    idol = card("Gold Idol", "Artifact", "Whenever you attack, you gain 1 life.")
    roles = load_roles({"roles": {"Treasure engines": {"target": [2, 4]},
                                  "card advantage": {"target": None}},
                        "cards": {"Smothering Tithe": ["Treasure engines", "card advantage"],
                                  "Gold Idol": ["Treasure engines"], "Bear": []}})
    rows = count_roles(deck(TITHE, idol, BEAR), roles)["per_card"]
    assert [r["card"] for r in rows] == ["Bear", "Gold Idol", "Smothering Tithe"]
    tithe = rows[-1]
    assert tithe["roles"] == ["Treasure engines", "card advantage"] and tithe["count"] == 2
    assert tithe["holds"] == ["Treasure engines"]  # 2 engines, minimum 2: cutting either drops it
    bear = rows[0]
    assert bear["roles"] == ["creatures"] and bear["holds"] == []


def test_merge_tags_adds_new_roles_without_targets_and_replaces_listed_cards():
    data = {"roles": {"ramp": {"target": [10, 12]}},
            "cards": {"Sol Ring": ["ramp"], "Bear": ["old"]}}
    listed = parse("1 Bear #creature pump #treasure engine\n1 Sol Ring\n1 Island\n").entries
    merged = merge_tags(data, listed)
    assert merged["roles"]["creature pump"] == {"target": None}
    assert merged["roles"]["treasure engine"] == {"target": None}
    assert merged["roles"]["ramp"] == {"target": [10, 12]}
    assert merged["cards"]["Bear"] == ["creature pump", "treasure engine"]
    assert merged["cards"]["Sol Ring"] == ["ramp"]  # no tags on its line: kept
    assert "Island" not in merged["cards"]
    load_roles(merged)  # still valid


def test_merge_tags_starts_a_file_from_nothing():
    merged = merge_tags(None, parse("1 Bear #beater\n").entries)
    assert merged == {"roles": {"beater": {"target": None}}, "cards": {"Bear": ["beater"]}}


def test_export_list_writes_each_cards_tags_in_moxfield_form():
    roles = load_roles({"roles": {"treasure engine": {"target": None}},
                        "cards": {"Smothering Tithe": ["treasure engine", "draw"]}})
    text = "Commander\n1 Treasure Boss\n\nDeck\n1 Smothering Tithe\n1 Bear\n30 Forest\n"
    assert export_list(text, roles).splitlines() == [
        "1 Treasure Boss *CMDR*", "1 Smothering Tithe #treasure engine #draw", "1 Bear",
        "30 Forest"]


def test_an_imported_tag_named_like_a_standard_role_counts_only_hand_tags():
    data = merge_tags(None, parse("1 Treasure Box #ramp\n1 Bear\n").entries)
    assert data["roles"]["ramp"] == {"target": None, "standard": False}
    roles = load_roles(data)
    report = count_roles(deck(BOX, BEAR, TITHE), roles)
    assert by_name(report)["ramp"].count == 1
    box = next(r for r in report["per_card"] if r["card"] == "Treasure Box")
    assert box["roles"] == ["ramp"]


def test_a_custom_role_may_not_rise_above_its_maximum():
    from mtgpt.roles import load_roles, role_floors
    from simdeck import card, deck
    a, b, c = (card(n, "Instant", "", mana_cost="{U}") for n in ("A", "B", "C"))
    roles = load_roles({"roles": {"answers": {"target": [0, 1]}},
                        "cards": {"A": ["answers"], "B": ["answers"], "C": ["answers"]}})
    one = deck(a, lands=37)
    two = deck(a, b, lands=36)
    rejected, _ = role_floors(one, two, roles)
    assert rejected and "above the maximum" in rejected[0]
    three = deck(a, b, c, lands=35)
    assert role_floors(two, three, roles)[0]        # already above: rising further is rejected
    assert not role_floors(three, two, roles)[0]    # coming back down is fine
