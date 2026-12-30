# Evolve fitness — a weighted score instead of win % alone

Date: 2026-12-29. Status: approved by the user.

## Why
Bria v1 wins 0% by round 7, so every genome ties on win % and evolve has no
signal to climb. The user wants a fitness made of the things that matter.

## Decisions (the user's)
- Evolve's fitness is a weighted sum of 0–1 metrics:
  Wins 0.30 (win by target round), Progress 0.25 (mean life lost by the target
  round ÷ the goal's life threshold, capped at 1), Keeps 0.10 (1 − mulligan),
  On curve 0.10, Board protected 0.10 (`covered`), Removal answered 0.10
  (`stopped_by_protection_rate`), Recovery 0.05 (`win_rate_after_event`),
  Lost to opponents −0.10 (`opponent_loss`).
- Fitness is for evolve only: search ranking AND its fresh-seed keep. The manual
  `scorecard` verdict is unchanged (win % + guards); it shows `fitness` as information.
- Each finalist reports a per-metric before/after breakdown against the start;
  the checkpoint decides next steps from those individual stats.
- Bria's goal gets disruption + opponent_win (done).

## My calls
- A metric with no value (no life threshold: draw-out/assembly wins; no
  disruption events) gives its weight to Wins.
- A goal may override weights: `"fitness": {"wins": 0.4, ...}` (known keys only).
- A new short color is still a hard veto in evolve (structural mana break); the
  other guards become fitness terms.
- Evolve keep: fitness delta ≥ KEEP_MARGIN (0.015) on fresh seeds; revert if
  negative or a new short color; else mixed.
- Default target rounds are unchanged; old evolve numbers aren't comparable.

## Approaches
A field computed in `scorecard.score()` and used by evolve (chosen: one place to
compute, scorecard can display it). A separate evolve-only scorer would duplicate
the metric plumbing.
