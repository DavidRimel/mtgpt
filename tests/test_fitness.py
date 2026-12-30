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


BASE = {"primary": 0.2, "progress": 0.5, "mulligan": 0.3, "on_curve": 0.9, "covered": 0.4,
        "protection_stopped": 0.6, "win_after_event": 0.1, "opponent_loss": 0.2,
        "short_colors": []}


def test_fitness_is_the_weighted_sum():
    expected = (0.30 * 0.2 + 0.25 * 0.5 + 0.10 * 0.7 + 0.10 * 0.9 + 0.10 * 0.4
                + 0.10 * 0.6 + 0.05 * 0.1 - 0.10 * 0.2)
    assert sc.fitness(BASE) == pytest.approx(expected)


def test_a_missing_metric_gives_its_weight_to_wins():
    no_progress = dict(BASE, progress=None)
    expected = sc.fitness(BASE) - 0.25 * 0.5 + 0.25 * 0.2
    assert sc.fitness(no_progress) == pytest.approx(expected)


def test_goal_weights_override_the_defaults():
    only_wins = {k: 0.0 for k in sc.FITNESS_WEIGHTS} | {"wins": 1.0}
    assert sc.fitness(BASE, only_wins) == pytest.approx(0.2)


def test_an_unknown_fitness_key_is_a_goal_error():
    with pytest.raises(GoalError) as err:
        load_goal(dict(FAST, fitness={"winz": 1.0}), deck_names=[])
    assert err.value.field == "fitness"


def test_scorecard_reports_progress_and_fitness():
    out = sc.run_scorecard([deck(OX, BEAR, lands=37)], FAST, bracket=3, games=20)
    assert out["score"]["progress"] is not None
    assert out["score"]["fitness"] == pytest.approx(sc.fitness(out["score"]))
