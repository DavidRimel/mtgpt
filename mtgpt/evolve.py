"""Genetic search with races over a deck's researched pool.

A genome is the 99 as sorted (name, copies) pairs; the commander is fixed.
Children come from swaps (mutation) and from mixing two parents (crossover).
Both keep the deck size and the land count, never cut a locked card, and
never add a second copy of a nonbasic card. See
docs/superpowers/specs/2026-12-29-evolve-tuner-design.md.
"""

from __future__ import annotations

import random
from collections import Counter

from .models import Card, ResolvedDeck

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
