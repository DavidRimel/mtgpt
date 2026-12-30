"""Evolve fitness: a weighted score of goldfish metrics (see
docs/superpowers/specs/2026-12-29-evolve-fitness-design.md)."""

import pytest

from mtgpt import scorecard as sc
from mtgpt.goal import GoalError, life_threshold, load_goal
from mtgpt.goldfish.run import simulate

from simdeck import BEAR, card, deck

OX = card("Ox", "Creature — Ox", "", mana_cost="{2}{G}", power=4.0)
FAST = {"archetype": "custom", "thing": "commander",
        "win": {"opponent_life_lost": 40}, "walled_from_turn": None}


def goal(win):
    return load_goal({"archetype": "custom", "thing": "commander", "win": win}, deck_names=[])


def test_life_threshold_finds_the_smallest_life_condition():
    assert life_threshold(goal({"opponent_life_lost": 120}).win) == 120
    nested = {"any": [{"commander_damage": 63}, {"all": ["commander", {"opponent_life_lost": 90}]},
                      {"opponent_life_lost": 120}]}
    assert life_threshold(goal(nested).win) == 90


def test_a_win_without_a_life_condition_has_no_threshold():
    assert life_threshold(goal({"commander_damage": 21}).win) is None


def test_progress_by_round_rises_to_one():
    report = simulate(deck(*[OX] * 1, BEAR, lands=37), FAST, games=40, seed=1)
    progress = report["win"]["progress_by_round"]
    assert all(0.0 <= p <= 1.0 for p in progress)
    assert progress == sorted(progress)
    assert progress[-1] > progress[2]


def test_a_game_won_early_counts_full_progress():
    oxen = [card(f"Ox {i}", "Creature — Ox", "", mana_cost="{2}{G}", power=4.0) for i in range(30)]
    report = simulate(deck(*oxen, lands=37), FAST, games=40, seed=1)
    wins_by = report["win"]["win_by_round"]
    progress = report["win"]["progress_by_round"]
    for r, won in enumerate(wins_by):
        assert progress[r] >= won


def test_no_threshold_means_no_progress():
    g = dict(FAST, win={"commander_damage": 21})
    assert simulate(deck(BEAR, lands=37), g, games=5, seed=1)["win"]["progress_by_round"] is None
