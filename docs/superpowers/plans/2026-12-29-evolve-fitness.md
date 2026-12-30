# Evolve Fitness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** evolve ranks and keeps by a weighted fitness; scorecard shows it.
**Spec:** docs/superpowers/specs/2026-12-29-evolve-fitness-design.md

## Global Constraints
- Weights: wins .30, progress .25, keeps .10, on_curve .10, covered .10, answered_removal .10, recovery .05, opponent_loss −.10.
- Missing metric (None) → its weight goes to wins. KEEP_MARGIN 0.015. Manual scorecard verdict unchanged.
- ponytail review before each commit.

## Review Focus
1. A goal whose win has no life threshold (draw-out) → progress None, weight to wins.
2. Games won before the target round count progress 1.
3. A goal `fitness` block with an unknown key → GoalError.
4. A finalist with a new short color is never kept, whatever its fitness.

### Task 1: life threshold + progress_by_round
Files: mtgpt/goal.py (`life_threshold(cond) -> float | None`: smallest `opponent_life_lost` n in the win tree), mtgpt/goldfish/engine.py (per_turn row gains `life_lost`), mtgpt/goldfish/run.py (`win.progress_by_round`: per round, mean over games of min(1, life lost by then ÷ threshold); a game that won earlier counts 1; None without a threshold). Tests: tests/test_fitness.py.
- [ ] failing tests: threshold from nested any/all; None for a draw-out win; progress_by_round non-decreasing, ≤ 1, 1 for won games; None without threshold.
- [ ] implement; suite green; commit.

### Task 2: fitness in score(), goal `fitness` block
Files: mtgpt/goal.py (allow top-level `fitness`, known keys, numbers), mtgpt/scorecard.py (`FITNESS_WEIGHTS`; `fitness(score, weights) -> float`; `score(..., weights=None)` adds `progress` and `fitness`; score_deck/run_scorecard pass `goal.get("fitness")`).
- [ ] failing tests: exact arithmetic on a hand-made score; None metric → weight to wins; override weights; unknown key GoalError; scorecard output carries fitness.
- [ ] implement; suite green; commit.

### Task 3: evolve uses fitness
Files: mtgpt/evolve.py (`rank_key(base, mine) -> (no new short color, fitness)`; `fitness_verdict(before, after) -> dict`; stall on best fitness; finalists get `breakdown` {metric: [start, finalist]} and the fitness verdict; generation lines report best fitness), tests/test_evolve.py (update the confirmation-equivalence and guard tests).
- [ ] failing tests: rank by fitness; short color vetoes; fitness_verdict keep/mixed/revert; breakdown keys.
- [ ] implement; suite green; docs (tuning-loop.md checkpoint shows breakdown); commit; push.
