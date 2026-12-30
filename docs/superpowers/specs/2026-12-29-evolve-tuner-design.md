# Evolve tuner — genetic search with races

Date: 2026-12-29. Status: reviewed (builder check + ponytail review), awaiting approval.

## Why

The tuning loop today tries one swap at a time: each costs a full scorecard
run and a judgment, so a session tests ~10–30 swaps and never finds cards
that only pay off together. The user wants the machine to search many
versions in parallel and hand back the strongest list, while the human-style
checks (piloting games, researching new cards) stay in the loop.

## Goals

- `python3 -m mtgpt.cli evolve` — a parallel genetic search over one deck,
  drawing swaps from the deck's researched candidate pool, never cutting
  locked cards, scored by the existing scorecard primary (wins by target round).
- Deals with sim noise explicitly: cheap screening, more games for survivors,
  and a 3000-game confirmation on fresh shuffles against the starting deck.
- Every candidate obeys the same gates as a manual swap: deck legality,
  bracket legality, role floors, audit-category floors.
- A lineage record: which swaps the winner carries and where they came from.
- The skill's tune stage runs cycles: **evolve run → pilot 5 games → update
  the pool → next run** (user's rule).

## Non-goals

- No automatic pool growth from EDHREC or Scryfall (user chose the
  researched pool only). Pool growth is Claude's job between runs.
- No subagents for simulation — Python processes do it; tokens are spent only
  on piloting and research.
- No change to how a single game is simulated, scored, or judged.

## Anti-goals (failure even if it "works")

- Crowning a lucky deck: a winner that only beat the start on the search
  seeds. The fresh-seed confirmation must gate any "keep".
- Using a card the sim has not been told how to play. Every pool card must
  pass `goldfish-scan` with nothing `needs_review`; evolve refuses otherwise.
- Silently changing the land count or cutting a locked card.
- Overwriting the project's best version without a keep verdict.

## Constraints

- Machine: 32 cores. One 1000-game scorecard of a real deck takes ~25 s on one
  core (measured on vihaan-treasure-attack v60), so ~30 decks a generation fit
  in ~30 s wall time.
- `simulate()` seeds game `i` as `f"{seed}-{i}"`: same seed ⇒ same shuffles
  (common random numbers). Games `0..499` of seed `s` followed by games
  `500..1999` are the same 2000 games as one 2000-game run, so racing can add
  games without re-playing.
- Decks are local save files (`decks/<slug>/`, git-ignored). Only engine code,
  tests, card rules and skill docs are committed.
- Scryfall is rate-limited: resolve every card (deck + pool) once in the parent
  process; workers receive resolved `Card` objects and never touch the network.
- Built on a new branch `evolve-tuner` that merges both unmerged branches
  (`namor-drawout-engine`, `brackets-dec-2026`). *(builder's call)*

## Approaches considered

- **A. Classic GA** — population ~30, children by pool swaps and crossover,
  1000 games each, elites kept. Explores widely, finds pairs, but at 1000
  games the ±~1.5-point noise equals the keep margin, so it chases luck.
- **B. Parallel hill-climb** — ~30 one/two-card changes to the best at once,
  keep a 3000-game-confirmed winner. Trustworthy, but never finds cards that
  only work together.
- **C. GA with races (chosen by the user)** — A's search, with cheap screening
  (500 games), more games for the top third (+1500), and a 3000-game
  fresh-seed confirmation of the final few against the start deck.

## Design

### Inputs (in `decks/<slug>/`)

- the starting list (default: the project's best version),
- `goal.json`, `roles.json` (optional), `combos.json` (optional),
- **`pool.json`** (new, local):

      {"candidates": [{"name": "Tempered Steel", "roles": ["anthem"], "goal": "thing",
                       "note": "5/5 Treasures"}],
       "locked": ["Kindred Discovery"]}

  `roles` are custom-role tags merged into the roles map for floor checks.
  `goal` (optional: `"thing"` or `"win"`) names the goal list the card belongs
  to. The sim's policy casts and tutors by the names in `goal.json`
  (`condition_names` in `goldfish/policy.py` and `engine.py`), so evolve adds
  these names to that goal condition for every genome; without this, a new
  engine card plays as filler and cannot count toward the `covered` guard.
  **The user's decision:** Claude tags `goal` itself when adding a card to the
  pool and shows the tagged cards to the user at each cycle checkpoint.
  `research.md` stays the human-readable notes; `pool.json` is what evolve reads.
  The skill keeps them in step.

### Genome and operators

- A genome is the 99 as a multiset of card names; the commander is fixed.
- **The gene pool** is the researched candidates **plus the start deck's
  unlocked cards**, so a card cut by early bad luck can come back. *(builder's call)*
- **Mutation:** 1–3 swaps. Each swap cuts a non-locked card and adds a gene-pool
  card not already present, keeping the land count: land for land, nonland for
  nonland. Any unlocked land, basic or not, can be swapped for a pool land or a
  basic. *(builder's call)*
- **Crossover:** for parents A and B, keep what both share; fill the rest from
  the cards that differ, drawn randomly from both, so the child has exactly 99
  and the same land count.
- **Repair or reject:** a child that fails a gate is rejected, and a new child
  is drawn (up to a retry cap). Gates are `scorecard.legality`,
  `scorecard.floors` (bracket, audit-category and role floors) against the
  start deck, and the locked set.
- Duplicate genomes are not re-simulated: results are cached by genome hash.

### Generation loop (racing)

1. Generation 0 is the start deck plus mutants of it (population P, default 32).
2. **Screen:** every new genome plays games 0–499 of the search seed.
3. **Race:** the top third by primary play games 500–1999 (2000 games total).
   Their rank uses the 2000-game primary.
4. **Select:** elites are the top E (default 4) of the raced set, carried over
   unchanged and not re-played (cached). Parents are drawn by tournament from
   the raced set.
5. **Breed:** the next generation is the elites, plus crossover children (about
   half), plus mutants (the rest).
6. **Stop:** after G generations (default 20), or after S generations (default 5)
   in which the best 2000-game primary did not rise by at least `KEEP_MARGIN`
   (0.015).

Guard metrics (`scorecard.GUARDS`: on-curve, mulligan, short colors…) rank as
a tiebreak. A genome whose guards break against the start deck by
`verdict()`'s rules is ranked below every genome that doesn't.

### Confirmation

The top F (default 3) distinct finalists are each judged against the start
deck. The judge is `run_scorecard([start, finalist])` logic at 3000 games on a
**fresh seed** (`search_seed + 1000`), giving the usual
keep / mixed / revert verdict. The winner is the finalist with the best
fresh-seed primary that is a `keep`. If none is a keep, the run reports "no
confirmed improvement" and saves nothing. The cycle still pilots the run's best
unconfirmed list (to learn its weaknesses), and the next run's generation 0 is
seeded with this run's finalists, read back from `run.json`. *(builder's call)*

### Parallelism

`concurrent.futures.ProcessPoolExecutor` (default workers = cores − 2). Each
task is (genome's `ResolvedDeck`, goal, game range, seed); it returns the
per-game outcomes needed by `score()`. `simulate()` today always starts at game
0 and its summaries cannot be merged, so the engine gains a `first_game` option
(game `i` stays seeded `f"{seed}-{i}"`) and the parent summarizes the merged
per-game records. A test pins that games 0–499 plus 500–1999 give the same score
as one 2000-game `simulate()`.

### Outputs

- `decks/<slug>/evolve/<run-id>/run.json`: settings, seeds, per-generation
  best/median primary, the finalists' lists, their swaps against the start deck,
  and their verdicts. (No per-swap provenance tracking: the swaps against the
  start, and the generation curve, answer what changed and whether it helped.)
- If a finalist is confirmed: it is saved as the next version (`project save`,
  with the note `evolve <run-id>: +A +B −C −D`). It becomes best only through
  the existing `project best` (the skill does that on a keep).
- CLI JSON: start primary, winner primary (search seed and fresh seed),
  verdict, swap list, the per-card impact of the winner, and weaknesses.

### CLI

    python3 -m mtgpt.cli evolve --project <slug> [--from vN] [--population 32]
        [--generations 20] [--stall 5] [--workers N] [--seed 1] [--no-disruption]

The bracket, goal, roles, combos and pool are read from the project folder.
Progress goes to stderr, one line per generation.

### Skill changes (`references/tuning-loop.md`, SKILL.md stage 3)

The tune stage becomes cycles:

1. Make sure `pool.json` exists (from `research.md`) and every pool card is scanned.
2. `evolve`. Report the generation curve, the finalists' verdicts, and the swaps.
3. **Pilot 5 games** of the run's best list (`goldfish-new` / `goldfish-step`).
   Note how it plays and its weaknesses (`project log`).
4. Research cards that fix those weaknesses; scan them, record their card rules,
   and add them to `pool.json` and `research.md`.
5. Checkpoint with the user: show the result, the pilot notes, and the pool
   cards Claude tagged into the goal (`goal` field) since the last checkpoint.
   The user chooses continue, change direction, or stop; the next cycle starts
   from the new best.

Every engine change for this feature gets a `ponytail:ponytail-review` before
it is committed (SKILL.md rule 7).

The single-swap loop remains for targeted user-requested swaps. The "pilot every
10 versions" rule is satisfied by step 3.

## Left to the builder

- How per-game outcomes are carried back from workers and merged into a report
  (`summarize` currently takes `GameState`s; pickling states vs. returning a
  compact per-game record).
- Exact tournament size and mutation-count distribution.
- Whether `card_impact` is computed only for the winner (likely, for speed).
- Progress line format.
