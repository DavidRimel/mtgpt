import random

from mtgpt import evolve as ev

from simdeck import BEAR, SOL_RING, SWORDS, card, deck, forest

LLAMA = card("Llama", "Creature — Llama", "", mana_cost="{1}{G}", power=3.0)
OX = card("Ox", "Creature — Ox", "", mana_cost="{2}{G}", power=4.0)
GROVE = card("Grove", "Land", "{T}: Add {G}.", produced_mana="G", identity="")
START = deck(BEAR, SOL_RING, SWORDS, lands=37)
CARDS = {c.name: c for c in (BEAR, SOL_RING, SWORDS, LLAMA, OX, GROVE, forest())}


def size(genome):
    return sum(q for _, q in genome)


def lands(genome):
    return sum(q for n, q in genome if CARDS[n].is_land)


def test_mutate_keeps_99_and_land_count():
    g0 = ev.genome_of(START)
    for seed in range(200):
        g = ev.mutate(g0, gene_pool=("Llama", "Ox", "Grove"), locked=frozenset(),
                      cards=CARDS, rng=random.Random(seed), swaps=3)
        assert size(g) == size(g0) and lands(g) == lands(g0)


def test_mutate_never_cuts_locked():
    g0 = ev.genome_of(START)
    for seed in range(200):
        g = dict(ev.mutate(g0, gene_pool=("Llama", "Ox"), locked=frozenset({"Sol Ring"}),
                           cards=CARDS, rng=random.Random(seed), swaps=3))
        assert g.get("Sol Ring") == 1


def test_mutate_does_not_add_a_second_copy_of_a_present_nonbasic():
    g0 = ev.genome_of(START)
    for seed in range(200):
        g = dict(ev.mutate(g0, gene_pool=("Grizzly Bears", "Grove"), locked=frozenset(),
                           cards=CARDS, rng=random.Random(seed), swaps=3))
        assert g.get("Grizzly Bears", 0) <= 1 and g.get("Grove", 0) <= 1


def test_a_cut_start_card_can_return():
    without = ev.genome_of(deck(LLAMA, SOL_RING, SWORDS, lands=37))
    pool = ("Grizzly Bears", "Llama", "Sol Ring", "Swords to Plowshares")
    back = any("Grizzly Bears" in dict(ev.mutate(without, gene_pool=pool, locked=frozenset(),
                                                 cards=CARDS, rng=random.Random(s), swaps=1))
               for s in range(50))
    assert back


def test_crossover_keeps_shared_cards_size_and_land_count():
    a = ev.genome_of(deck(BEAR, SOL_RING, SWORDS, lands=37))
    b = ev.genome_of(deck(LLAMA, OX, SWORDS, GROVE, lands=36))
    for seed in range(100):
        child = dict(ev.crossover(a, b, cards=CARDS, rng=random.Random(seed)))
        assert size(child.items()) == size(a)
        assert lands(child.items()) == lands(a)
        assert child["Swords to Plowshares"] == 1


def test_build_deck_round_trips_genome_of():
    g = ev.genome_of(START)
    built = ev.build_deck(g, START.commanders, CARDS)
    assert ev.genome_of(built) == g
    assert built.commanders == START.commanders
