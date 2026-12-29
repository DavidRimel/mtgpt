import copy

import pytest

from mtgpt.pool import Pool, PoolError, load_pool, merge_goal, merge_roles

DECK = {"Smothering Tithe", "Grizzly Bears", "Kindred Discovery"}


def pool(**over):
    data = {"candidates": [{"name": "N", "roles": ["anthem"], "goal_like": "A"}],
            "locked": ["Kindred Discovery"]}
    data.update(over)
    return load_pool(data, DECK)


def test_load_pool_reads_candidates_locked_roles_goal_like():
    p = load_pool({"candidates": [
        {"name": "Tempered Steel", "roles": ["anthem"], "goal_like": "Smothering Tithe"},
        {"name": "Big Score"}, {"name": "Big Score"}],
        "locked": ["Kindred Discovery"]}, DECK)
    assert p.candidates == ("Tempered Steel", "Big Score")
    assert p.locked == frozenset({"Kindred Discovery"})
    assert p.roles == {"Tempered Steel": ("anthem",)}
    assert p.goal_like == {"Tempered Steel": "Smothering Tithe"}


def test_locked_card_not_in_deck_is_an_error():
    with pytest.raises(PoolError, match="Sol Ring"):
        load_pool({"candidates": [], "locked": ["Sol Ring"]}, DECK)


def test_a_candidate_without_a_name_is_an_error():
    with pytest.raises(PoolError):
        load_pool({"candidates": [{"roles": ["x"]}]}, DECK)


def test_merge_goal_adds_alternative_to_list_slot():
    goal = {"thing": {"all": ["commander", {"battlefield": [["A", "B"]]}]}}
    out = merge_goal(goal, pool())
    assert out["thing"]["all"][1] == {"battlefield": [["A", "B", "N"]]}


def test_merge_goal_turns_string_slot_into_alternatives():
    goal = {"win": {"any": [{"battlefield": ["A", ["Y"]]}]}}
    out = merge_goal(goal, pool())
    assert out["win"]["any"][0] == {"battlefield": [["A", "N"], ["Y"]]}


def test_merge_goal_cast():
    out = merge_goal({"thing": {"cast": "A"}}, pool())
    assert out["thing"] == {"any": [{"cast": "A"}, {"cast": "N"}]}


def test_merge_goal_unknown_like_is_an_error():
    with pytest.raises(PoolError, match="goal_like"):
        merge_goal({"thing": {"battlefield": [["Q"]]}}, pool())


def test_merge_goal_does_not_mutate_input():
    goal = {"thing": {"battlefield": [["A"]]}}
    before = copy.deepcopy(goal)
    merge_goal(goal, pool())
    assert goal == before


def test_merge_roles_adds_without_overwriting():
    roles = {"roles": {"anthem": {"target": [1, 2]}}, "cards": {"N": ["kept"]}}
    p = Pool(candidates=("N", "M"), locked=frozenset(),
             roles={"N": ("anthem",), "M": ("anthem",)}, goal_like={})
    out = merge_roles(roles, p)
    assert out["cards"] == {"N": ["kept"], "M": ["anthem"]}
    assert roles["cards"] == {"N": ["kept"]}
    assert merge_roles(None, p) is None


def test_roles_and_locked_must_be_lists():
    with pytest.raises(PoolError, match="roles"):
        load_pool({"candidates": [{"name": "N", "roles": "anthem"}]}, DECK)
    with pytest.raises(PoolError, match="locked"):
        load_pool({"candidates": [], "locked": "Kindred Discovery"}, DECK)
