# Evolve Tuner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `python3 -m mtgpt.cli evolve --project <slug>`: a parallel genetic search with races over a deck's researched pool that hands back a confirmed-better list.

**Architecture:** `mtgpt/pool.py` reads `pool.json` and merges it into the goal and roles. `mtgpt/evolve.py` holds the genome operators and the search, which runs on a `ProcessPoolExecutor`, scores with a function extracted from `run_scorecard`, gates with `scorecard.floors`/`legality`, and confirms with `run_scorecard`. `api.evolve` loads the project folder, resolves cards once, and saves a confirmed winner. `cli.py` exposes the command.

**Tech Stack:** Python 3.12 stdlib (`concurrent.futures`, `random`, `hashlib`), pytest.

**Spec:** `docs/superpowers/specs/2026-12-29-evolve-tuner-design.md`

## Global Constraints

- Defaults: population 32, generations 20, stall 5, elites 4, finalists 3, workers `os.cpu_count() - 2` (min 1), seed 1.
- Screen 500 games; race the top third (ceil) to 2000 games; confirm at 3000 games on seed `seed + 1000`.
- Stall: a generation counts as stalled unless the best 2000-game primary rose by at least `scorecard.KEEP_MARGIN` (0.015) over the best so far.
- Game `i` stays seeded `f"{seed}-{i}"` (existing `simulate`).
- The land count and the 99 size never change; locked cards and the commander are never cut.
- Only a `keep` verdict saves a version; evolve never calls `project best`.
- No network in workers: the parent resolves every card once.
- Decks are local: nothing under `decks/` is committed.
- Every engine change gets `ponytail:ponytail-review` before its commit (SKILL.md rule 7).

**Builder decisions that refine the spec** (report them to the user at hand-off):
- The pool entry's goal tag is `"goal_like": "<a card already named in goal.json>"`. It is not `"goal": "thing"`, because a goal holds many slots and "thing" does not say which one. Evolve adds the new card as an alternative wherever `goal_like` appears.
- Racing replays games 0–1999 for raced genomes instead of adding a `first_game` option and merging. Same seeds give identical results. It costs about 17% more games and needs no merge code. Measured: 20 ms per game and 11 KB per pickled `GameState`, so shipping states back to merge would cost more than replaying.

## Review Focus

1. A child that cuts a card a goal names as a single-card slot makes `prepare` raise `GoalError`. That child is rejected as a gate failure, not a crash. Test in Task 4.
2. Every child in a generation fails the gates (tight floors). The generation is the elites only, the run still finishes, and the stall counter advances. Test in Task 4.
3. A `pool.json` names a card Scryfall does not know, or a locked card not in the deck. Each gives a `PoolError` naming the card. Test in Task 2 (locked) and Task 5 (unknown).
4. A pool card the scan marks `needs_review`. Evolve refuses before simulating and names the cards. Test in Task 5.
5. A pool candidate that is already in the start deck. It is not added twice (no second copy of a nonbasic). Test in Task 3.

---

### Task 1: Extract `score_deck` from `run_scorecard`

**Files:**
- Modify: `mtgpt/scorecard.py` (`run_scorecard`'s inner `run`)
- Test: `tests/test_scorecard.py`

**Interfaces:**
- Produces: `score_deck(deck: ResolvedDeck, goal: dict, *, games: int, seed: int, round_: int, turns: int = DEFAULT_TURN_CAP, disruption: bool = True, impact: bool = False) -> tuple[dict, dict | None]`. It returns `(score dict, card_impact or None)`. `run_scorecard` calls it.

- [ ] **Step 1: Write the failing test** `test_score_deck_matches_run_scorecard`: for `deck(SOL_RING, BEAR, lands=37)` with `NEVER_GOAL`, bracket 3, 10 games, `sc.score_deck(d, NEVER_GOAL, games=10, seed=1, round_=7)[0] == sc.run_scorecard([d], NEVER_GOAL, bracket=3, games=10)["score"]`, and the impact is `None` unless `impact=True`.
- [ ] **Step 2: Run** `python3 -m pytest tests/test_scorecard.py -q`. Expected: FAIL, `score_deck` missing.
- [ ] **Step 3: Implement** `score_deck`. Move the body of `run` into it; `run` becomes a call.
- [ ] **Step 4: Run** `python3 -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `refactor(scorecard): score_deck for reuse by evolve`.

### Task 2: `pool.py`: load the pool, merge it into goal and roles

**Files:**
- Create: `mtgpt/pool.py`
- Test: `tests/test_pool.py`

**Interfaces:**
- Produces:
  - `class PoolError(MtgptError)` with `.field`.
  - `@dataclass(frozen=True) class Pool: candidates: tuple[str, ...]; locked: frozenset[str]; roles: dict[str, tuple[str, ...]]; goal_like: dict[str, str]`
  - `load_pool(data: dict, deck_names: set[str]) -> Pool`. It raises `PoolError` for a malformed file, a candidate without a name, or a locked card not in `deck_names`. Duplicate candidates are dropped.
  - `merge_goal(goal: dict, pool: Pool) -> dict`. It returns a deep copy. For each `new, like` in `goal_like`:
    - In a `battlefield` list, a list slot that contains `like` gets `new` appended, and a string slot equal to `like` becomes `[like, new]`.
    - `{"cast": like}` becomes `{"any": [{"cast": like}, {"cast": new}]}`.
    - A `like` named in no condition raises `PoolError("goal_like", ...)`.
  - `merge_roles(roles: dict | None, pool: Pool) -> dict | None`. It adds each pool card's roles to `roles["cards"]` without overwriting existing entries. `None` stays `None`.

- [ ] **Step 1: Write failing tests:**
  - `test_load_pool_reads_candidates_locked_roles_goal_like`
  - `test_locked_card_not_in_deck_is_an_error`: `PoolError`, with the card name in the message.
  - `test_merge_goal_adds_alternative_to_list_slot`: the vihaan-style `{"battlefield": [["A", "B"]]}` with `goal_like {"N": "A"}` gives `[["A", "B", "N"]]`.
  - `test_merge_goal_turns_string_slot_into_alternatives`: the hapatra-style `["X", ["Y"]]` with `like X` gives `[["X", "N"], ["Y"]]`.
  - `test_merge_goal_cast`
  - `test_merge_goal_unknown_like_is_an_error`
  - `test_merge_goal_does_not_mutate_input`
  - `test_merge_roles_adds_without_overwriting`
- [ ] **Step 2: Run** `python3 -m pytest tests/test_pool.py -q`. Expected: FAIL, import error.
- [ ] **Step 3: Implement** `mtgpt/pool.py`. Use a recursive walk over the raw goal JSON (`all`/`any` lists, `battlefield`, `cast`).
- [ ] **Step 4: Run** `python3 -m pytest tests/test_pool.py -q`. Expected: PASS.
- [ ] **Step 5: ponytail review of Tasks 1–2, fix must-fix, commit** `feat(pool): pool.json with locked cards, goal_like and roles`.

### Task 3: Genome operators

**Files:**
- Create: `mtgpt/evolve.py` (operators section)
- Test: `tests/test_evolve.py`

**Interfaces:**
- Produces:
  - `Genome = tuple[tuple[str, int], ...]`: the 99 as sorted `(name, qty)`.
  - `genome_of(deck: ResolvedDeck) -> Genome`
  - `build_deck(genome: Genome, commanders, cards: dict[str, Card], *, game_changers_available: bool = True) -> ResolvedDeck`
  - `mutate(genome, *, gene_pool: tuple[str, ...], locked: frozenset[str], cards: dict[str, Card], rng: random.Random, swaps: int) -> Genome`
  - `crossover(a: Genome, b: Genome, *, cards: dict[str, Card], rng: random.Random) -> Genome`
- Rules:
  - A swap cuts one copy of a non-locked card and adds a gene-pool card of the same kind (`card.is_land` matches).
  - A nonbasic can't be added if it is already present. Basic lands (`"Basic" in type_line`) can stack.
  - Crossover keeps the shared multiset, then fills from the union of the differences: lands to the parents' land count, nonlands to 99.

- [ ] **Step 1: Write failing tests** with `simdeck` cards:
  - `test_mutate_keeps_99_and_land_count`: over 200 rng seeds.
  - `test_mutate_never_cuts_locked`
  - `test_mutate_does_not_add_a_second_copy_of_a_present_nonbasic`
  - `test_a_cut_start_card_can_return`: the gene pool includes start cards; mutating a genome missing card X eventually re-adds X.
  - `test_crossover_keeps_shared_cards_size_and_land_count`
  - `test_build_deck_round_trips_genome_of`
- [ ] **Step 2: Run** `python3 -m pytest tests/test_evolve.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the operators. `swaps` is chosen by the caller.
- [ ] **Step 4: Run** `python3 -m pytest tests/test_evolve.py -q`. Expected: PASS.
- [ ] **Step 5: ponytail review, commit** `feat(evolve): genome mutation and crossover`.

### Task 4: The search: gates, parallel races, confirmation

**Files:**
- Modify: `mtgpt/evolve.py` (search section)
- Test: `tests/test_evolve.py`

**Interfaces:**
- Consumes: `score_deck` (Task 1); `floors`, `legality`, `verdict`, `run_scorecard`, `target_round`, `KEEP_MARGIN` (`scorecard.py`); the operators (Task 3).
- Produces:
  - `@dataclass class Settings: population=32; generations=20; stall=5; elites=4; finalists=3; screen_games=500; race_games=2000; confirm_games=3000; workers: int | None = None; seed=1; turns=DEFAULT_TURN_CAP; disruption=True; tournament=3`
  - `search(start: ResolvedDeck, cards: dict[str, Card], goal: dict, *, bracket: int, gene_pool: tuple[str, ...], locked: frozenset[str], roles: dict | None, combos=(), settings: Settings, seeds: tuple[Genome, ...] = (), progress=None) -> dict`
  - Returned keys:
    - `target_round`
    - `start_primary`: the 2000-game primary of the start deck.
    - `generations`: a list of `{"generation", "best", "median", "evaluated", "rejected"}`.
    - `finalists`: a list of `{"swaps": {"in": [...], "out": [...]}, "search_primary", "fresh_primary", "verdict", "genome"}`.
    - `winner`: the index into `finalists`, or `None`.
    - `winner_impact`
- Algorithm:
  1. Generation 0 is the start, plus any `seeds`, plus mutants up to `population`.
  2. Gate each genome: `legality` and `floors(start, genome, bracket, combos, roles)` must be ok, and `prepare` must not raise `GoalError`. Retry a rejected child up to 20 draws, then give up on that slot.
  3. Screen the new genomes at `screen_games` on `seed`.
  4. Race the top `ceil(n/3)` of the screened genomes, plus the start, at `race_games`.
  5. Rank by key `(no broken guards vs start at the same game count, primary)`.
  6. Carry the top `elites` raced genomes. Parents come from a tournament of `tournament` among the raced genomes. Fill half the slots with crossover children and the rest with mutants (`swaps = rng.choice([1, 1, 2, 3])`).
  7. Cache scores by `(genome, games)`.
  8. Workers: `ProcessPoolExecutor(max_workers)`. A task is a module-level function `_score_task(deck, goal, games, seed, round_, turns, disruption) -> dict`. When `workers == 1`, call it inline with no pool.
  9. Stop on `generations` or `stall`.
  10. Confirm the top `finalists` distinct raced genomes, excluding the start: `run_scorecard([start, finalist], goal, bracket=..., combos=..., games=confirm_games, seed=seed + 1000, roles=roles)`. The winner is the best `fresh_primary` among `keep` verdicts.
- `progress(line: str)` is called once per generation.

- [ ] **Step 1: Write failing tests.** Use tiny decks where a pool card clearly speeds the win. The start has Bears, and the pool has a commander-speed card: reuse `simdeck` cards the sim already rewards, e.g. a goal `{"opponent_life_lost": N}` with a pool of bigger creatures. Settings: `screen_games=20, race_games=40, confirm_games=60, population=6, generations=3, workers=1`.
  - `test_search_finds_and_confirms_a_better_card`: the winner is not `None`, and its `swaps["in"]` contains the strong pool card.
  - `test_search_never_cuts_locked_or_changes_land_count`: across all finalists.
  - `test_a_child_that_breaks_the_goal_is_rejected_not_raised`: the goal names a single-card slot of a non-locked card; `search` completes, and `generations[*]["rejected"] > 0`.
  - `test_all_children_rejected_still_finishes`: floors so tight no swap passes; returns `winner is None`, with `len(generations) >= 1`.
  - `test_same_seed_same_result`: two runs give identical `finalists`.
  - `test_workers_two_matches_workers_one`: one small run.
- [ ] **Step 2: Run** `python3 -m pytest tests/test_evolve.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `search`, `Settings`, and `_score_task`.
- [ ] **Step 4: Run** `python3 -m pytest -q`. Expected: all pass.
- [ ] **Step 5: ponytail review, fix must-fix, commit** `feat(evolve): genetic search with races and fresh-seed confirmation`.

### Task 5: `api.evolve` and the CLI command

**Files:**
- Modify: `mtgpt/api.py`, `mtgpt/cli.py`
- Test: `tests/test_evolve.py` (api section), `tests/test_cli.py`

**Interfaces:**
- Consumes: `projects.load/versions/save`, `pool.load_pool/merge_goal/merge_roles`, `card_rules.scan`, `evolve.search`.
- Produces:
  - `api.evolve(root: Path, slug: str, *, from_version: str | None = None, settings: Settings, client=None, progress=None) -> dict`. It reads `decks/<slug>/{best or from}.txt`, `goal.json`, and `pool.json` (required), plus `roles.json` and `combos.json` (optional).
  - It resolves the start and the pool cards once (`_resolved` on a text holding the pool names under `Deck`). An unknown card raises the resolver's error, which names it.
  - It runs `card_rules.scan` over the start plus the pool with the merged goal. Any `needs_review` raises `PoolError("pool", "scan first: ...")` naming the cards.
  - Seeds come from the previous run's finalists (`evolve/*/run.json`, newest).
  - It writes `decks/<slug>/evolve/<run-id>/run.json`, with `run-id = YYYYMMDD-HHMMSS`.
  - When a winner exists, it calls `projects.save(..., note="evolve <run-id>: +A +B −C −D")`.
  - It returns the search result plus `run_dir` and `saved` (the version or `None`).
- CLI: `evolve --project SLUG [--root] [--from vN] [--population] [--generations] [--stall] [--workers] [--seed] [--no-disruption]`. Progress goes to stderr; JSON is emitted as usual.

- [ ] **Step 1: Write failing tests** (monkeypatch `api._resolved` to return simdeck decks):
  - `test_api_evolve_refuses_without_pool_json`
  - `test_api_evolve_refuses_needs_review_pool_cards`: monkeypatch `card_rules.scan`.
  - `test_api_evolve_writes_run_json_and_saves_only_on_keep`
  - CLI: `test_cli_evolve_parses_and_calls_api`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** `api.evolve` and the CLI wiring, following the `_scorecard` handler pattern in `cli.py`.
- [ ] **Step 4: Run** `python3 -m pytest -q`. Expected: all pass.
- [ ] **Step 5: ponytail review, commit** `feat(evolve): evolve command over a project folder`.

### Task 6: Skill docs and a real-deck smoke run

**Files:**
- Modify: `.claude/skills/mtgpt/SKILL.md` (stage 3), `.claude/skills/mtgpt/references/tuning-loop.md` (evolve cycle), `.claude/skills/mtgpt/references/goldfish.md` (the `pool.json` format with `goal_like`), `.claude/skills/mtgpt/references/toolkit.md` (command list)

- [ ] **Step 1: Write the cycle** into `tuning-loop.md`, exactly as the spec's "Skill changes": pool and scan, evolve, pilot 5 games, research, then a checkpoint that shows the `goal_like` tags Claude added. Stage 3 in SKILL.md points to it. The single-swap loop stays for targeted swaps.
- [ ] **Step 2: Smoke run** on a scratch copy of `decks/vihaan-treasure-attack`, using `--root` set to a scratchpad folder and a hand-written `pool.json` from its `research.md`: `--generations 2 --population 16`. Expected: it finishes, and `run.json` holds 2 generations. Record the wall time.
- [ ] **Step 3: Run** `python3 -m pytest -q`. Expected: all pass.
- [ ] **Step 4: ponytail review of the whole branch, commit** `docs(skill): evolve cycle in the tune stage`, then push.
