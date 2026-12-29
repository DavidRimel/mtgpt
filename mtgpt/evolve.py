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
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

from .goal import GoalError
from .goldfish.engine import DEFAULT_TURN_CAP, prepare
from .models import Card, ResolvedDeck
from .roles import load_roles
from .scorecard import (KEEP_MARGIN, floors, legality, run_scorecard, score_deck,
                        target_round, verdict)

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


def mutate(genome: Genome, *, gene_pool: tuple[str, ...], locked: frozenset[str],
           cards: dict[str, Card], rng: random.Random, swaps: int) -> Genome:
    """`swaps` one-for-one swaps: cut a non-locked card, add a gene-pool card of
    the same kind (land for land). A swap with nothing to add is skipped."""
    counts = Counter(dict(genome))
    for _ in range(swaps):
        cuttable = sorted(n for n, q in counts.items() if q > 0 and n not in locked)
        rng.shuffle(cuttable)
        for cut in cuttable:
            land = cards[cut].is_land
            adds = [n for n in gene_pool
                    if n != cut and cards[n].is_land == land and _addable(n, counts, cards)]
            if adds:
                counts[cut] -= 1
                counts[rng.choice(adds)] += 1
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
    seed: int = 1
    turns: int = DEFAULT_TURN_CAP
    disruption: bool = True
    tournament: int = 3


def _score_task(deck, goal, games, seed, round_, turns, disruption) -> dict:
    return score_deck(deck, goal, games=games, seed=seed, round_=round_, turns=turns,
                      disruption=disruption)[0]


def search(start: ResolvedDeck, cards: dict[str, Card], goal: dict, *, bracket: int,
           gene_pool: tuple[str, ...], locked: frozenset[str], roles: dict | None,
           combos=(), settings: Settings, seeds: tuple[Genome, ...] = (),
           progress=None) -> dict:
    """Screen every new genome, race the top third, breed from the raced, and
    confirm the best few against `start` on fresh seeds. `goal` and `roles`
    must already carry the pool (pool.merge_goal / merge_roles)."""
    st = settings
    rng = random.Random(st.seed)
    round_ = target_round(goal, bracket)
    roles_obj = load_roles(roles) if roles is not None else None
    workers = st.workers or max(1, (os.cpu_count() or 2) - 2)
    start_g = genome_of(start)
    cache: dict[tuple[Genome, int], dict] = {}
    gates: dict[Genome, bool] = {}

    def deck_of(g: Genome) -> ResolvedDeck:
        return build_deck(g, start.commanders, cards,
                          game_changers_available=start.game_changers_available)

    def passes(g: Genome) -> bool:
        if g not in gates:
            d = deck_of(g)
            good = not legality(start, d) and floors(start, d, bracket, combos,
                                                     roles=roles_obj)["ok"]
            if good:
                try:
                    prepare(d, goal)
                except GoalError:
                    good = False
            gates[g] = good
        return gates[g]

    def evaluate(genomes, games, executor):
        todo = [g for g in dict.fromkeys(genomes) if (g, games) not in cache]
        args = [(deck_of(g), goal, games, st.seed, round_, st.turns, st.disruption)
                for g in todo]
        if executor is None:
            results = [_score_task(*a) for a in args]
        else:
            results = list(executor.map(_score_task, *zip(*args))) if args else []
        for g, r in zip(todo, results):
            cache[(g, games)] = r

    def rank(g: Genome, games: int):
        mine, base = cache[(g, games)], cache[(start_g, games)]
        return (not verdict(base, mine)["broken_guards"], mine["primary"] or 0.0)

    def tournament(pool):
        if len(pool) == 1:
            return pool[0]
        return max(rng.sample(pool, min(st.tournament, len(pool))),
                   key=lambda g: rank(g, st.race_games))

    executor = (ProcessPoolExecutor(max_workers=workers, mp_context=MP_CONTEXT)
                if workers > 1 else None)
    try:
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
                                      swaps=rng.choice([1, 1, 2, 3]))
                    if cand not in population and passes(cand):
                        child = cand
                        break
                    rejected += 1
                if child is None:
                    break
                population.append(child)

            evaluate(population, st.screen_games, executor)
            screened = sorted(population, key=lambda g: rank(g, st.screen_games), reverse=True)
            racers = list(dict.fromkeys(
                [start_g, *elites, *screened[:math.ceil(len(screened) / 3)]]))
            evaluate(racers, st.race_games, executor)
            raced = sorted(racers, key=lambda g: rank(g, st.race_games), reverse=True)
            top = cache[(raced[0], st.race_games)]["primary"] or 0.0
            history.append({
                "generation": generation, "best": top,
                "median": statistics.median(cache[(g, st.screen_games)]["primary"] or 0.0
                                            for g in population),
                "evaluated": len(population), "rejected": rejected})
            if progress:
                progress(f"generation {generation}: best {top:.3f}, "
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
    finally:
        if executor is not None:
            executor.shutdown()

    everyone = sorted((g for (g, n) in cache if n == st.race_games and g != start_g),
                      key=lambda g: rank(g, st.race_games), reverse=True)
    finalists = []
    for g in everyone[:st.finalists]:
        judged = run_scorecard([start, deck_of(g)], goal, bracket=bracket, combos=combos,
                               games=st.confirm_games, seed=st.seed + 1000,
                               confirm_games=st.confirm_games, roles=roles)
        start_c, mine_c = Counter(dict(start_g)), Counter(dict(g))
        finalists.append({
            "genome": g,
            "swaps": {"in": sorted((mine_c - start_c).elements()),
                      "out": sorted((start_c - mine_c).elements())},
            "search_primary": cache[(g, st.race_games)]["primary"],
            "fresh_primary": judged.get("after", {}).get("primary"),
            "verdict": judged["verdict"]["verdict"],
            "impact": judged.get("card_impact"),
        })
    keeps = [i for i, f in enumerate(finalists) if f["verdict"] == "keep"]
    winner = max(keeps, key=lambda i: finalists[i]["fresh_primary"] or 0.0) if keeps else None
    return {"target_round": round_,
            "start_primary": cache[(start_g, st.race_games)]["primary"],
            "generations": history, "finalists": finalists, "winner": winner}
