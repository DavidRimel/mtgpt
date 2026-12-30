"""Genetic search with races over a deck's researched pool.

A genome is the 99 as sorted (name, copies) pairs; the commander is fixed.
Children come from swaps (mutation) and from mixing two parents (crossover).
Both keep the deck size and the land count, never cut a locked card, and
never add a second copy of a nonbasic card. See
docs/superpowers/specs/2026-12-29-evolve-tuner-design.md.
"""

from __future__ import annotations

import math
import multiprocessing
import os
import random
import statistics
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, replace

from .errors import MtgptError
from .goal import GoalError
from .goldfish.engine import DEFAULT_TURN_CAP, prepare
from .models import Card, ResolvedDeck
from .roles import count_roles, load_roles
from .scorecard import (KEEP_MARGIN, floors, legality, score_deck,
                        target_round, weaknesses)

Genome = tuple[tuple[str, int], ...]


def genome_of(deck: ResolvedDeck) -> Genome:
    counts: Counter[str] = Counter()
    for qty, card in deck.cards:
        counts[card.name] += qty
    return _pack(counts)


def build_deck(genome: Genome, commanders, cards: dict[str, Card], *,
               game_changers_available: bool = True) -> ResolvedDeck:
    return ResolvedDeck(commanders=tuple(commanders),
                        cards=tuple((qty, cards[name]) for name, qty in genome),
                        game_changers_available=game_changers_available)


def genome_text(commanders, genome: Genome) -> str:
    """The genome as a decklist a project version can hold."""
    lines = ["Commander", *(f"1 {c.name}" for c in commanders), "", "Deck",
             *(f"{qty} {name}" for name, qty in genome)]
    return "\n".join(lines) + "\n"


#: With land bounds, the share of swaps that trade a land for a spell or back.
CROSS_SWAP = 0.3


def mutate(genome: Genome, *, gene_pool: tuple[str, ...], locked: frozenset[str],
           cards: dict[str, Card], rng: random.Random, swaps: int,
           land_bounds: tuple[int, int] | None = None) -> Genome:
    """`swaps` one-for-one swaps: cut a non-locked card, add a gene-pool card of
    the same kind (land for land). With `land_bounds` (min, max lands), some swaps
    trade across kinds while the land count stays in bounds. A swap with nothing
    to add is skipped."""
    counts = Counter(dict(genome))
    lands = sum(q for n, q in counts.items() if cards[n].is_land)
    for _ in range(swaps):
        cuttable = sorted(n for n, q in counts.items() if q > 0 and n not in locked)
        rng.shuffle(cuttable)
        for cut in cuttable:
            land = cards[cut].is_land
            want = land
            if land_bounds is not None and rng.random() < CROSS_SWAP:
                after = lands + (-1 if land else 1)
                if land_bounds[0] <= after <= land_bounds[1]:
                    want = not land
            adds = [n for n in gene_pool
                    if n != cut and cards[n].is_land == want and _addable(n, counts, cards)]
            if adds:
                counts[cut] -= 1
                counts[rng.choice(adds)] += 1
                lands += want - land
                break
    return _pack(counts)


def crossover(a: Genome, b: Genome, *, cards: dict[str, Card], rng: random.Random) -> Genome:
    """Keep what both parents share; fill the rest from their differences, to
    parent `a`'s size and land count."""
    ca, cb = Counter(dict(a)), Counter(dict(b))
    child = ca & cb
    extras = list((ca - child).elements()) + list((cb - child).elements())
    rng.shuffle(extras)
    size = sum(ca.values())
    land_target = sum(q for n, q in ca.items() if cards[n].is_land)
    lands = sum(q for n, q in child.items() if cards[n].is_land)
    spells = sum(child.values()) - lands
    for name in extras:
        land = cards[name].is_land
        if land and lands >= land_target or not land and spells >= size - land_target:
            continue
        if not _addable(name, child, cards):
            continue
        child[name] += 1
        lands, spells = lands + land, spells + (not land)
    return _pack(child)


def _addable(name: str, counts: Counter, cards: dict[str, Card]) -> bool:
    return counts.get(name, 0) == 0 or "Basic" in cards[name].type_line


def _pack(counts: Counter) -> Genome:
    return tuple(sorted((n, q) for n, q in counts.items() if q > 0))


# --- search ------------------------------------------------------------------

#: Workers start from a clean interpreter rather than a fork of the parent,
#: whose pool threads are running when children start.
MP_CONTEXT = multiprocessing.get_context("spawn")

#: Fresh pools tried after a worker dies before the run gives up.
POOL_RETRIES = 3


class WorkerCrash(MtgptError):
    """Worker processes kept dying; the run stopped rather than lose results."""


def run_tasks(fn, args: list[tuple], workers: int) -> list:
    """`fn(*a)` for every `a`, in order, on `workers` processes (inline for 1).

    A worker can die mid-task: seen as segfaults under heavy parallel load,
    never in one process, and never reproducible from the dead task's input.
    The sim is deterministic, so the dead pool's unfinished tasks are rerun on
    a fresh pool; finished results are kept."""
    if workers <= 1:
        return [fn(*a) for a in args]
    results: dict[int, object] = {}
    errors: dict[int, Exception] = {}
    todo = list(range(len(args)))
    for _ in range(POOL_RETRIES + 1):
        with ProcessPoolExecutor(max_workers=min(workers, len(todo)) or 1,
                                 mp_context=MP_CONTEXT) as pool:
            futures = {i: pool.submit(fn, *args[i]) for i in todo}
            for i, future in futures.items():
                try:
                    results[i] = future.result()
                except BrokenProcessPool:
                    pass
                except Exception as exc:  # a corrupted object, or a real bug
                    if i in errors:
                        raise  # the same task failed again on a fresh pool: a real bug
                    errors[i] = exc
        todo = [i for i in range(len(args)) if i not in results]
        if not todo:
            return [results[i] for i in range(len(args))]
        print(f"evolve: a worker died; rerunning {len(todo)} unfinished task(s) on a fresh pool",
              file=sys.stderr)
    raise WorkerCrash(f"workers kept dying; {len(todo)} task(s) unfinished after "
                      f"{POOL_RETRIES + 1} pools. Rerun with --workers 1.")


#: Draws per child slot before the slot is given up (all failed the gates).
CHILD_TRIES = 20


@dataclass
class Settings:
    population: int = 32
    generations: int = 20
    stall: int = 5
    elites: int = 4
    finalists: int = 3
    screen_games: int = 500
    race_games: int = 2000
    confirm_games: int = 3000
    workers: int | None = None
    #: None: api.evolve picks one no earlier run used (search uses 1).
    seed: int | None = None
    turns: int = DEFAULT_TURN_CAP
    disruption: bool = True
    tournament: int = 3
    #: Mutation may move the land count up to this many from the start's (0: fixed).
    land_range: int = 0
    #: Each custom role's count may drift at most this share of the start's count,
    #: or `role_drift_min` cards when that is more; 0 turns the check off
    #: (user, 2026-12-30: 20%, at least 4).
    role_drift: float = 0.0
    role_drift_min: int = 4
    #: The most swaps one mutation makes; small jumps stay twice as likely as 2.
    max_swaps: int = 3


def _new_short_colors(base: dict, mine: dict) -> list[str]:
    return sorted(set(mine.get("short_colors") or ()) - set(base.get("short_colors") or ()))


def within_role_drift(start: dict[str, int], counts: dict[str, int], drift: float,
                      minimum: int = 4) -> bool:
    """Every role stays within max(minimum, drift x its starting count) of that count."""
    if not drift:
        return True
    return all(abs(counts.get(role, 0) - n) <= max(minimum, round(n * drift))
               for role, n in start.items())


def _custom_counts(deck: ResolvedDeck, roles) -> dict[str, int]:
    return {rc.role.name: rc.count for rc in count_roles(deck, roles)["roles"]
            if not rc.role.standard}


def rank_key(base: dict, mine: dict) -> tuple[bool, float]:
    """Sort key against the start's score at the same game count: fitness, with a
    new short color (a structural mana break) below every fitness."""
    return (not _new_short_colors(base, mine), mine["fitness"])


def fitness_verdict(before: dict, after: dict) -> dict:
    """keep when fitness rises by KEEP_MARGIN; revert when it falls or a color goes
    short; otherwise mixed. Evolve's keep rule (the manual scorecard keeps its own)."""
    delta = round(after["fitness"] - before["fitness"], 6)
    short = _new_short_colors(before, after)
    result = "revert" if delta < 0 or short else "keep" if delta >= KEEP_MARGIN else "mixed"
    return {"verdict": result, "fitness_delta": delta, "new_short_colors": short}


#: The metrics a finalist's breakdown reports, start against finalist.
BREAKDOWN = (("fitness", "fitness"), ("wins", "primary"), ("progress", "progress"),
             ("win_rate", "win_rate"), ("keeps", "mulligan"), ("on_curve", "on_curve"),
             ("covered", "covered"), ("answered_removal", "protection_stopped"),
             ("recovery", "win_after_event"), ("opponent_loss", "opponent_loss"))


def _breakdown(before: dict, after: dict) -> dict:
    def value(sc, key, field):
        v = sc.get(field)
        return None if v is None else (1.0 - v if key == "keeps" else v)
    return {key: [value(before, key, f), value(after, key, f)] for key, f in BREAKDOWN}


def _score_task(deck, goal, games, seed, round_, turns, disruption) -> dict:
    return score_deck(deck, goal, games=games, seed=seed, round_=round_, turns=turns,
                      disruption=disruption)[0]


def _confirm_task(deck, goal, games, seed, round_, turns, disruption):
    return score_deck(deck, goal, games=games, seed=seed, round_=round_, turns=turns,
                      disruption=disruption, impact=True)


def _confirm(start_g, tops, deck_of, goal, round_, st, workers):
    """Every confirmation runs twice, on separate tasks. The sim is deterministic,
    so the two must agree; a disagreement means a worker went wrong."""
    genomes = [start_g, *tops]
    args = [(deck_of(g), goal, st.confirm_games, st.seed + 1000, round_, st.turns,
             st.disruption) for g in genomes for _ in (0, 1)]
    out = run_tasks(_confirm_task, args, workers)
    pairs = list(zip(out[0::2], out[1::2]))
    bad = [i for i, (a, b) in enumerate(pairs) if a[0] != b[0]
           or not 0.0 <= (a[0]["primary"] or 0.0) <= 1.0]
    if bad:
        raise WorkerCrash(f"confirmation runs disagree for {len(bad)} deck(s); "
                          "nothing was saved. Rerun with --workers 1.")
    return [a for a, _ in pairs]


def search(start: ResolvedDeck, cards: dict[str, Card], goal: dict, *, bracket: int,
           gene_pool: tuple[str, ...], locked: frozenset[str], roles: dict | None,
           combos=(), settings: Settings, seeds: tuple[Genome, ...] = (),
           progress=None) -> dict:
    """Screen every new genome, race the top third, breed from the raced, and
    confirm the best few against `start` on fresh seeds. `goal` and `roles`
    must already carry the pool (pool.merge_goal / merge_roles)."""
    st = settings if settings.seed is not None else replace(settings, seed=1)
    rng = random.Random(st.seed)
    round_ = target_round(goal, bracket)
    roles_obj = load_roles(roles) if roles is not None else None
    workers = st.workers or max(1, (os.cpu_count() or 2) - 2)
    start_g = genome_of(start)
    start_lands = sum(q for n, q in start_g if cards[n].is_land)
    land_bounds = ((start_lands - st.land_range, start_lands + st.land_range)
                   if st.land_range else None)
    cache: dict[tuple[Genome, int], dict] = {}
    gates: dict[Genome, bool] = {}

    def deck_of(g: Genome) -> ResolvedDeck:
        return build_deck(g, start.commanders, cards,
                          game_changers_available=start.game_changers_available)

    start_roles = (_custom_counts(start, roles_obj)
                   if roles_obj is not None and st.role_drift else {})

    def passes(g: Genome) -> bool:
        if g not in gates:
            d = deck_of(g)
            good = not legality(start, d) and floors(start, d, bracket, combos,
                                                     roles=roles_obj)["ok"]
            if good and start_roles:
                good = within_role_drift(start_roles, _custom_counts(d, roles_obj),
                                         st.role_drift, st.role_drift_min)
            if good:
                try:
                    prepare(d, goal)
                except GoalError:
                    good = False
            gates[g] = good
        return gates[g]

    def evaluate(genomes, games):
        todo = [g for g in dict.fromkeys(genomes) if (g, games) not in cache]
        args = [(deck_of(g), goal, games, st.seed, round_, st.turns, st.disruption)
                for g in todo]
        for g, r in zip(todo, run_tasks(_score_task, args, workers)):
            cache[(g, games)] = r

    def rank(g: Genome, games: int):
        return rank_key(cache[(start_g, games)], cache[(g, games)])

    def tournament(pool):
        if len(pool) == 1:
            return pool[0]
        return max(rng.sample(pool, min(st.tournament, len(pool))),
                   key=lambda g: rank(g, st.race_games))

    population = list(dict.fromkeys([start_g, *(g for g in seeds if passes(g))]))
    elites: list[Genome] = []
    history, best, stalled = [], None, 0
    rejected = 0
    breeders = [start_g]
    for generation in range(st.generations):
        while len(population) < st.population:
            child = None
            for _ in range(CHILD_TRIES):
                if generation and rng.random() < 0.5 and len(breeders) > 1:
                    cand = crossover(tournament(breeders), tournament(breeders),
                                     cards=cards, rng=rng)
                else:
                    cand = mutate(tournament(breeders), gene_pool=gene_pool,
                                  locked=locked, cards=cards, rng=rng,
                                  swaps=rng.choice([1, 1, *range(2, st.max_swaps + 1)]),
                                  land_bounds=land_bounds)
                if cand not in population and passes(cand):
                    child = cand
                    break
                rejected += 1
            if child is None:
                break
            population.append(child)

        evaluate(population, st.screen_games)
        screened = sorted(population, key=lambda g: rank(g, st.screen_games), reverse=True)
        racers = list(dict.fromkeys(
            [start_g, *elites, *screened[:math.ceil(len(screened) / 3)]]))
        evaluate(racers, st.race_games)
        raced = sorted(racers, key=lambda g: rank(g, st.race_games), reverse=True)
        top = cache[(raced[0], st.race_games)]["fitness"]
        history.append({
            "generation": generation, "best": top,
            "median": statistics.median(cache[(g, st.screen_games)]["fitness"]
                                        for g in population),
            "evaluated": len(population), "rejected": rejected})
        if progress:
            progress(f"generation {generation}: best fitness {top:.3f}, "
                     f"{len(population)} decks, {rejected} rejected")
        rejected = 0
        if best is None or top >= best + KEEP_MARGIN:
            best, stalled = top, 0
        else:
            stalled += 1
            if stalled >= st.stall:
                break
        elites = raced[:st.elites]
        breeders = raced
        population = list(elites)

    everyone = sorted((g for (g, n) in cache if n == st.race_games and g != start_g),
                      key=lambda g: rank(g, st.race_games), reverse=True)
    tops = everyone[:st.finalists]
    fresh = _confirm(start_g, tops, deck_of, goal, round_, st, workers) if tops else []
    start_fresh = fresh[0][0] if fresh else None
    finalists = []
    for g, (mine, impact) in zip(tops, fresh[1:]):
        start_c, mine_c = Counter(dict(start_g)), Counter(dict(g))
        finalists.append({
            "genome": g,
            "swaps": {"in": sorted((mine_c - start_c).elements()),
                      "out": sorted((start_c - mine_c).elements())},
            "search_fitness": cache[(g, st.race_games)]["fitness"],
            "fresh_fitness": mine["fitness"],
            "fresh_primary": mine["primary"],
            "verdict": (judged := fitness_verdict(start_fresh, mine))["verdict"],
            "judged": judged,
            "breakdown": _breakdown(start_fresh, mine),
            "weaknesses": weaknesses(mine),
            "impact": impact,
        })
    keeps = [i for i, f in enumerate(finalists) if f["verdict"] == "keep"]
    winner = max(keeps, key=lambda i: finalists[i]["fresh_fitness"]) if keeps else None
    return {"target_round": round_,
            "start_primary": cache[(start_g, st.race_games)]["primary"],
            "start_fresh_primary": start_fresh["primary"] if start_fresh else None,
            "start_fitness": cache[(start_g, st.race_games)]["fitness"],
            "start_fresh_fitness": start_fresh["fitness"] if start_fresh else None,
            "generations": history, "finalists": finalists, "winner": winner}
