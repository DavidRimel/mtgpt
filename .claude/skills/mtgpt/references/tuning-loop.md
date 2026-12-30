# Stage 3 — the tuning loop

## The scorecard

    python3 -m mtgpt.cli scorecard --file decks/<slug>/<best>.txt --goal decks/<slug>/goal.json --bracket <N> \
        --roles decks/<slug>/roles.json

reports wins by the target round (primary), win rate, commander on curve,
interaction held while live (`covered`), opponent win attempts answered and
losses to them, protection, mulligan rate and its causes, untapped-land share,
short colors, `weaknesses` (worst first), and `card_impact` per card.

| Target | Level |
|---|---|
| Commander on curve | ≥ 70% |
| Interaction while live (`covered`) | ≥ 50% |
| Mulligan rate | ≤ 25% |
| Untapped lands | ≥ 80%, no short color |

## Judging a swap

    python3 -m mtgpt.cli scorecard --file decks/<slug>/<best>.txt --file decks/<slug>/<new>.txt \
        --goal decks/<slug>/goal.json --bracket <N> --combos decks/<slug>/combos.json \
        --roles decks/<slug>/roles.json

- **rejected** — the floors failed (a new Commander-rules error such as deck size or color identity, a category below its audit minimum, one of the deck's own roles below its minimum, or a new bracket
  error). Nothing was simmed. Pick a different cut.
- **keep** — primary up ≥ 1.5 points, no guard broken. `project best <slug> <new> --primary <value>`.
- **revert** — primary down, or a guard broken (on-curve −3, covered −3, opponent-win
  losses +2, mulligan +3 points, or a color newly short).
- **mixed** — anything else. Decide, and write why in the log: prefer multi-job cards and
  the weakest target.

Close calls (primary moved < 3 points) are re-run at 3000 games automatically;
`games` in the output says which count the verdict used. Bracket warnings (a
second extra-turn card at brackets 1–3) come back under `floors.warnings`: mention them.

## Choosing the cut

`card_impact` is an object keyed by card name. `win_delta` is the win rate in games
that saw the card minus games that did not, so the most negative cards are the worst
(it is negative for most cards in practice, so compare cards against each other, not
against zero). It is null when the card was seen in every game or in none.
`dead_rate` is the share of games the card was seen but never cast.

From the best version's `card_impact`: the lowest `win_delta` / highest
`dead_rate` card that is single-job, `measurable: true`, not a combo piece, and
not a land a short color needs. A card with `measurable: false` is never cut on
its numbers — its value (removal, counters) is invisible to a goldfish.
A swap that takes a category (draw, ramp, removal, wipes, protection, lands) below its
audit minimum, unless the old list was already at or below that count, comes back `rejected` with no
sim: pick the cut from a category with room, or swap within the category. The deck's
own roles (`roles.json`) work the same way: rank adds by which roles are `low` and cuts
from roles that are `high`. The user cuts single-role cards first: take cuts from the top
of `project roles`' `per_card` table (fewest roles) among cards whose `holds` is empty,
using `card_impact` only to break ties, and tag the card coming in (`untagged: <name>` in
`floors.warnings` means it was not) before the next swap. `classify`
the cut and the card coming in before saving; a `rejected` version stays saved, so
log the rejection and number the next try as the next version.

## The loop

1. Baseline: scorecard the best version; name the top weakness. Record it:
   `python3 -m mtgpt.cli project best <slug> <best> --primary <score.primary>`. Whenever
   `goal.json` changes, re-score the baseline and re-record it — numbers from the old goal
   are not comparable. The same holds for engine rule changes: decks scored before
   walled combat (2026-12-03) need a new baseline.
2. Pick a swap: in — a `research.md` candidate for that weakness, multi-job first;
   out — chosen as above.
3. Write the new list, `project save <slug> --file new.txt --note "+In -Out (why)"`.
4. Judge it against the best version; act on the verdict.
5. Log it: `project log <slug> "v12 vs v8: keep +2.1 (on-curve 68→72) — +In -Out"`.
   Every report and checkpoint shows the role table (`project roles <slug>`): each
   role's count against its target.
6. One swap at a time; pairs only when the cards need each other.
7. Once per checkpoint round, test ±1 land the same way.
8. **Every 10 versions, pilot 5 games yourself** (v10, v20, …) with the best version
   (`goldfish-new --seed <s> --game N` + `goldfish-step`, `references/goldfish.md`):
   play the lines a real player would, then report what won, what stalled, which cards
   sat dead and which carried. Don't lean on the sim alone — let these games steer the
   next swaps, and log them with `project log`.
9. **Checkpoint** after 10 swaps tried or 3 non-keeps in a row: show the best
   version's scorecard against the round's starting one, the kept swaps and why,
   the piloted games' takeaways, sim gaps hit; ask continue, change direction, or stop.

## Evolve cycles

The default way to tune. One cycle:

1. **Pool.** Keep `decks/<slug>/pool.json` in step with `research.md`:

       {"candidates": [{"name": "Tempered Steel", "roles": ["anthem"],
                        "goal_like": "Anointed Procession", "note": "why"}],
        "locked": ["Kindred Discovery"]}

   Names are Scryfall-exact. `roles` tag the card for `roles.json` floors. `goal_like` names a
   card **already in `goal.json`** that the candidate plays like; evolve adds the candidate
   wherever that card appears, so the sim casts and tutors it as an engine (without it the
   card plays as filler). Tag `goal_like` yourself and show the user every tag at the
   checkpoint (user's rule). `locked` cards are never cut. Every pool card must pass
   `goldfish-scan` (no `needs_review`): scan `pool` cards with the deck before the run.
2. **Fitness.** Evolve ranks and keeps by `fitness`, a weighted sum of 0–1 metrics
   (user, 2026-12-29): wins by the target round .30, progress (life lost by then ÷ the
   win's life threshold, capped at 1) .25, keeps (1 − mulligan) .10, on curve .10,
   covered .10, removal answered (`stopped_by_protection_rate`) .10, recovery
   (`win_rate_after_event`) .05, lost to opponents −.10. A part with no value gives its
   weight to wins. A goal may re-weight parts: `"fitness": {"wins": 0.4}`. A new short
   color is never kept. The manual `scorecard` verdict still judges win % + guards and
   only displays `fitness`.
3. **Run.** `python3 -m mtgpt.cli evolve --project <slug>` (defaults: population 32,
   20 generations, stop after 5 without a 1.5-point gain, all cores but two). Each
   generation screens new versions at 500 games, races the top third to 2000, keeps the
   best 4, and breeds the rest by swaps and crossover; the top 3 are then judged against
   the start at 3000 games on fresh seeds. Only a `keep` is saved, as the next version
   (log note `evolve <run-id>: +in −out`); make it best with `project best` after the pilot.
   `--role-drift 0.2` keeps each tagged role's count within the larger of 20% or
   `--role-drift-min` (default 4) cards of the start's (user, 2026-12-30); role targets still
   apply on top (a role outside its range may only move toward it).
   `--land-range N` lets swaps trade a land for a spell (or back) while the land count stays
   within N of the start's (default 0: fixed). `--stall` sets how many generations without
   a 1.5-point gain end the run (default 5; raise it when gains come in small steps).
   Results: `decks/<slug>/evolve/<run-id>/run.json`. The next run seeds from its finalists.
   Each run picks its own seed (101, 201, … by run count; the fresh confirmation seed is
   that + 1000), so cycles never re-judge on the same games. A manual `scorecard` re-check
   of a winner must use a `--seed` no run has used (not the default 1). Confirmation runs
   twice per deck and must agree; a disagreement or repeated worker death stops the run
   with nothing saved (rerun with `--workers 1`).
4. **Pilot 5 games** of the run's best list (the saved winner, else the top finalist) with
   `goldfish-new` / `goldfish-step`. Note how it plays and where it fails (`project log`).
5. **Grow the pool.** Research cards that fix those failures (`references/research.md`),
   scan them, record card rules, and add them to `pool.json` and `research.md`.
6. **Checkpoint.** Report the generation curve, each finalist's swaps and its
   `breakdown` table (every metric, start vs finalist, on fresh seeds), the pilot notes,
   and the `goal_like` tags added. Decide the next step from the individual metrics. The user chooses continue, change direction, or stop.

This replaces "pilot every 10 versions": every cycle pilots.

## Finishing

1. Land pass: swap tapped lands for untapped ones of the same colors (and fix
   short colors), each judged by the scorecard.
2. Pilot spot-check: pilot games 0–2 of seed 1 (`goldfish-new --seed 1 --game N`,
   `references/goldfish.md`) and report where your line beat or lost to the
   heuristic on the same deal. A big gap is a likely heuristic blind spot: log it.
3. Final report: best version against `v1`, every kept swap and why, sim gaps,
   and the list in paste-ready form for Moxfield/Archidekt import —
   `python3 -m mtgpt.cli project export <slug>` prints it with each card's tags.
4. `project stage <slug> finish`.

## Noise floor

Calibrated 2026-10-02 on hapatra v8 (bracket 3, target round 5):
- Pairing check (Swamp → Snow-Covered Swamp): primary delta 0.0 — seeds match.
- Primary across 5 seeds (1–5): SD 0.88 points at 1000 games, 0.67 at 3000.
- Paired real swap (final review): hapatra v8 vs v14 (−Chord of Calling +Contagion Clasp),
  seeds 1–8: paired-difference SD 1.09 points at 1000 games, 0.61 at 3000. With close calls
  confirmed at 3000 games, the 1.5-point margin is about 2.5 SD.
Keep margin 1.5 points; close-call band 3.0 points.
