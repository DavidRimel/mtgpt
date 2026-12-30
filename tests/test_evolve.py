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


# --- search ------------------------------------------------------------------

ROCKS = [card(f"Rock {i}", "Artifact", "", mana_cost="{2}") for i in range(25)]
OXEN = [card(f"Ox {i}", "Creature — Ox", "", mana_cost="{2}{G}", power=4.0) for i in range(25)]
FAST_GOAL = {"archetype": "custom", "thing": "commander",
             "win": {"opponent_life_lost": 40}, "walled_from_turn": None}
SLOW = deck(*OXEN[:8], *ROCKS[8:], lands=37)
ALL = {c.name: c for c in (*ROCKS, *OXEN, forest())}
OX_POOL = tuple(c.name for c in OXEN[8:])
TINY = dict(population=8, generations=3, stall=3, elites=2, finalists=2,
            screen_games=30, race_games=60, confirm_games=200, workers=1)


def run_search(goal=FAST_GOAL, locked=frozenset(), start=SLOW, **over):
    settings = ev.Settings(**(TINY | over))
    gene_pool = OX_POOL + tuple(n for n, _ in ev.genome_of(start))
    return ev.search(start, ALL, goal, bracket=3, gene_pool=gene_pool, locked=locked,
                     roles=None, settings=settings)


def test_search_finds_and_confirms_a_better_card():
    out = run_search(generations=4)
    assert out["winner"] is not None
    win = out["finalists"][out["winner"]]
    assert win["verdict"] == "keep"
    assert any(n.startswith("Ox ") for n in win["swaps"]["in"])
    assert win["fresh_primary"] > out["start_primary"]


def test_search_never_cuts_locked_or_changes_land_count():
    locked = frozenset({"Rock 20", "Ox 0"})
    out = run_search(locked=locked)
    for f in out["finalists"]:
        assert not (set(f["swaps"]["out"]) & locked)
        assert dict(f["genome"])["Forest"] == 37


def test_a_child_that_breaks_the_goal_is_rejected_not_raised():
    goal = FAST_GOAL | {"thing": {"all": ["commander", {"battlefield": ["Rock 9"]}]}}
    out = run_search(goal=goal)
    assert sum(g["rejected"] for g in out["generations"]) > 0
    for f in out["finalists"]:
        assert "Rock 9" not in f["swaps"]["out"]


def test_all_children_rejected_still_finishes():
    everything = frozenset(n for n, _ in ev.genome_of(SLOW) if n != "Forest")
    out = run_search(locked=everything, start=deck(*OXEN[:8], *ROCKS[8:], lands=37))
    assert out["winner"] is None
    assert len(out["generations"]) >= 1


def test_same_seed_same_result():
    short = dict(generations=2, finalists=1, confirm_games=60)
    assert run_search(**short)["finalists"] == run_search(**short)["finalists"]


def test_workers_two_matches_workers_one():
    short = dict(generations=2, finalists=1, confirm_games=60)
    assert run_search(workers=2, **short)["finalists"] == run_search(workers=1, **short)["finalists"]


# --- api.evolve ----------------------------------------------------------------

import json

import pytest

from mtgpt import api, projects
from mtgpt.models import ResolvedDeck
from mtgpt.pool import PoolError
from simdeck import commander

START_TEXT = ("Commander\n1 Test Commander\n\nDeck\n"
              + "".join(f"1 {c.name}\n" for c in (*OXEN[:8], *ROCKS[8:])) + "37 Forest\n")


def fake_resolved(text, client):
    cmdrs, cards, section = [], [], "deck"
    for line in text.splitlines():
        line = line.strip()
        if line.lower() in ("commander", "deck"):
            section = line.lower()
            continue
        if not line:
            continue
        qty, name = line.split(" ", 1)
        if section == "commander":
            cmdrs.append(commander())
        else:
            cards.append((int(qty), ALL[name]))
    return ResolvedDeck(commanders=tuple(cmdrs), cards=tuple(cards))


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "_resolved", fake_resolved)
    monkeypatch.setattr(api, "_client", lambda c: None)
    monkeypatch.setattr("mtgpt.card_rules.scan", lambda deck, goal=None: {"needs_review": []})
    projects.create(tmp_path, "Oxen", START_TEXT, bracket=3)
    folder = tmp_path / "oxen"
    (folder / "goal.json").write_text(json.dumps(FAST_GOAL))
    (folder / "pool.json").write_text(json.dumps(
        {"candidates": [{"name": n} for n in OX_POOL], "locked": []}))
    return tmp_path


def test_api_evolve_refuses_without_pool_json(project):
    (project / "oxen" / "pool.json").unlink()
    with pytest.raises(PoolError, match="pool.json"):
        api.evolve(project, "oxen", settings=ev.Settings(**TINY))


def test_api_evolve_refuses_needs_review_pool_cards(project, monkeypatch):
    monkeypatch.setattr("mtgpt.card_rules.scan",
                        lambda deck, goal=None: {"needs_review": ["Ox 9"]})
    with pytest.raises(PoolError, match="Ox 9"):
        api.evolve(project, "oxen", settings=ev.Settings(**TINY))


def test_api_evolve_writes_run_json_and_saves_only_on_keep(project):
    out = api.evolve(project, "oxen", settings=ev.Settings(**(TINY | {"generations": 4})))
    run = json.loads((project / "oxen" / "evolve" / out["run_id"] / "run.json").read_text())
    assert run["from"] == "v1" and len(run["generations"]) == len(out["generations"])
    assert out["winner"] is not None and out["saved"] == "v2"
    saved = (project / "oxen" / "v2.txt").read_text()
    assert saved.startswith("Commander\n1 Test Commander\n")
    assert "evolve " + out["run_id"] in (project / "oxen" / "log.md").read_text()


def test_api_evolve_saves_nothing_without_a_keep(project):
    (project / "oxen" / "pool.json").write_text(json.dumps({"candidates": []}))
    out = api.evolve(project, "oxen", settings=ev.Settings(**(TINY | {"generations": 1})))
    assert out["saved"] is None
    assert projects.versions(project, "oxen") == ["v1"]


def test_api_evolve_seeds_from_the_last_runs_finalists(project, monkeypatch):
    first = api.evolve(project, "oxen", settings=ev.Settings(**(TINY | {"generations": 2})))
    seen = {}
    real = ev.search
    monkeypatch.setattr(ev, "search", lambda *a, **kw: seen.update(kw) or real(*a, **kw))
    api.evolve(project, "oxen", from_version="v1",
               settings=ev.Settings(**(TINY | {"generations": 1})))
    assert seen["seeds"] == tuple(tuple(map(tuple, f["genome"])) for f in first["finalists"])


def test_api_evolve_refuses_without_goal_json(project):
    (project / "oxen" / "goal.json").unlink()
    with pytest.raises(PoolError, match="goal.json"):
        api.evolve(project, "oxen", settings=ev.Settings(**TINY))


def test_workers_are_spawned_not_forked():
    """Workers start from a clean interpreter, not a fork of a threaded parent."""
    assert ev.MP_CONTEXT.get_start_method() == "spawn"


def test_a_dead_worker_is_replaced_and_its_tasks_rerun(tmp_path):
    from crashy import square_or_die
    flag = str(tmp_path / "died")
    args = [(flag, x) for x in range(6)]
    out = ev.run_tasks(square_or_die, args, workers=2)
    assert out == [x * x for x in range(6)]
    assert (tmp_path / "died").exists()


def test_a_dead_worker_is_reported(tmp_path, capsys):
    from crashy import square_or_die
    ev.run_tasks(square_or_die, [(str(tmp_path / "f"), x) for x in range(4)], workers=2)
    assert "worker died" in capsys.readouterr().err


def test_a_worker_that_keeps_dying_gives_up_with_a_clear_error(tmp_path, monkeypatch):
    from crashy import square_or_die
    monkeypatch.setattr(ev, "POOL_RETRIES", 0)
    with pytest.raises(ev.WorkerCrash, match="1 task"):
        ev.run_tasks(square_or_die, [(str(tmp_path / "f"), 3)], workers=2)


def test_confirmation_matches_a_fresh_scorecard_run():
    from mtgpt import scorecard as sc
    out = run_search(generations=2, finalists=2)
    for f in out["finalists"]:
        d = ev.build_deck(f["genome"], SLOW.commanders, ALL)
        fresh = sc.score_deck(d, FAST_GOAL, games=200, seed=1001, round_=out["target_round"])[0]
        assert f["fresh_fitness"] == fresh["fitness"]
        assert f["fresh_primary"] == fresh["primary"]


def test_a_worker_error_is_retried_like_a_dead_worker(tmp_path):
    from crashy import raise_once
    out = ev.run_tasks(raise_once, [(str(tmp_path / "f"), x) for x in range(4)], workers=2)
    assert out == [0, 1, 4, 9]


def test_an_error_that_repeats_on_a_fresh_pool_is_raised():
    from crashy import always_raises
    with pytest.raises(ValueError, match="real bug"):
        ev.run_tasks(always_raises, [(1,), (2,)], workers=2)


def test_confirmation_runs_twice_and_refuses_disagreeing_results(monkeypatch):
    real = ev._confirm_task
    calls = {"n": 0}

    def flaky(*args):
        calls["n"] += 1
        score, impact = real(*args)
        if calls["n"] == 2:  # the start's second copy comes back wrong
            score = dict(score, primary=(score["primary"] or 0) + 0.5)
        return score, impact

    monkeypatch.setattr(ev, "_confirm_task", flaky)
    with pytest.raises(ev.WorkerCrash, match="disagree"):
        run_search(generations=1, finalists=1, confirm_games=60)


def test_rank_orders_by_fitness():
    base = {"fitness": 0.30, "short_colors": []}
    assert ev.rank_key(base, dict(base, fitness=0.25)) < ev.rank_key(base, base) \
        < ev.rank_key(base, dict(base, fitness=0.31))


def test_a_new_short_color_ranks_below_any_fitness():
    base = {"fitness": 0.30, "short_colors": []}
    short = dict(base, fitness=0.90, short_colors=["U"])
    assert ev.rank_key(base, short) < ev.rank_key(base, dict(base, fitness=0.0))


def test_fitness_verdict_keep_mixed_revert():
    base = {"fitness": 0.30, "short_colors": []}
    assert ev.fitness_verdict(base, dict(base, fitness=0.32))["verdict"] == "keep"
    assert ev.fitness_verdict(base, dict(base, fitness=0.305))["verdict"] == "mixed"
    assert ev.fitness_verdict(base, dict(base, fitness=0.29))["verdict"] == "revert"
    short = dict(base, fitness=0.50, short_colors=["R"])
    assert ev.fitness_verdict(base, short)["verdict"] == "revert"


def test_finalists_carry_a_metric_breakdown():
    out = run_search(generations=2, finalists=1, confirm_games=60)
    b = out["finalists"][0]["breakdown"]
    assert {"fitness", "wins", "progress", "keeps", "on_curve", "covered"} <= set(b)
    assert all(len(v) == 2 for v in b.values())


def test_each_run_gets_its_own_seeds(project):
    a = api.evolve(project, "oxen", settings=ev.Settings(**(TINY | {"generations": 1, "seed": None})))
    b = api.evolve(project, "oxen", from_version="v1",
                   settings=ev.Settings(**(TINY | {"generations": 1, "seed": None})))
    seeds = [json.loads((project / "oxen" / "evolve" / r["run_id"] / "run.json").read_text())
             ["settings"]["seed"] for r in (a, b)]
    assert seeds[0] != seeds[1] and 1 not in seeds


def test_an_unknown_pool_card_is_a_pool_error(project, monkeypatch):
    from mtgpt.errors import UnresolvedCards

    def resolved(text, client):
        if "Mox Nonsense" in text:
            raise UnresolvedCards(["Mox Nonsense"])
        return fake_resolved(text, client)

    monkeypatch.setattr(api, "_resolved", resolved)
    (project / "oxen" / "pool.json").write_text(json.dumps({"candidates": [{"name": "Mox Nonsense"}]}))
    with pytest.raises(PoolError, match="pool.json.*Mox Nonsense"):
        api.evolve(project, "oxen", settings=ev.Settings(**TINY))


def test_a_renamed_pool_card_is_a_pool_error(project, monkeypatch):
    def resolved(text, client):
        return fake_resolved(text.replace("ox 9", "Ox 9"), client)

    monkeypatch.setattr(api, "_resolved", resolved)
    (project / "oxen" / "pool.json").write_text(json.dumps({"candidates": [{"name": "ox 9"}]}))
    with pytest.raises(PoolError, match="exact names: ox 9"):
        api.evolve(project, "oxen", settings=ev.Settings(**TINY))


def test_old_finalists_with_another_land_count_are_not_seeds(project, monkeypatch):
    run = project / "oxen" / "evolve" / "20000101-000000"
    run.mkdir(parents=True)
    other = ev.genome_of(deck(*OXEN[:9], *ROCKS[8:], lands=36))
    run.joinpath("run.json").write_text(json.dumps({"finalists": [{"genome": other}]}))
    seen = {}
    real = ev.search
    monkeypatch.setattr(ev, "search", lambda *a, **kw: seen.update(kw) or real(*a, **kw))
    api.evolve(project, "oxen", settings=ev.Settings(**(TINY | {"generations": 1})))
    assert seen["seeds"] == ()


def test_finalists_carry_the_verdict_details_and_weaknesses():
    out = run_search(generations=2, finalists=1, confirm_games=60)
    f = out["finalists"][0]
    assert {"verdict", "fitness_delta", "new_short_colors"} <= set(f["judged"])
    assert isinstance(f["weaknesses"], list)
    assert out["start_fresh_primary"] is not None


# --- land range -----------------------------------------------------------------

def test_land_range_lets_mutation_move_the_land_count_within_bounds():
    g0 = ev.genome_of(START)
    base = lands(g0)
    seen = set()
    for seed in range(300):
        g = ev.mutate(g0, gene_pool=("Llama", "Ox", "Forest"), locked=frozenset(), cards=CARDS,
                      rng=random.Random(seed), swaps=3, land_bounds=(base - 2, base + 2))
        assert size(g) == size(g0)
        assert base - 2 <= lands(g) <= base + 2
        seen.add(lands(g))
    assert len(seen) > 1


def test_without_land_bounds_the_land_count_is_fixed():
    g0 = ev.genome_of(START)
    for seed in range(100):
        g = ev.mutate(g0, gene_pool=("Llama", "Ox", "Forest"), locked=frozenset(), cards=CARDS,
                      rng=random.Random(seed), swaps=3)
        assert lands(g) == lands(g0)


def test_search_with_land_range_keeps_finalists_in_range():
    out = run_search(land_range=2, generations=3)
    for f in out["finalists"]:
        assert 35 <= dict(f["genome"])["Forest"] <= 39


def test_cli_passes_land_range(monkeypatch, tmp_path):
    from mtgpt import cli
    seen = {}
    monkeypatch.setattr(cli.api, "evolve", lambda root, slug, **kw: seen.update(kw) or {})
    assert cli.main(["evolve", "--project", "x", "--root", str(tmp_path), "--land-range", "2",
                     "--stall", "8"]) == 0
    assert seen["settings"].land_range == 2 and seen["settings"].stall == 8


# --- role drift -----------------------------------------------------------------

def test_role_drift_band_is_the_larger_of_twenty_percent_and_four():
    start = {"small": 5, "big": 30}
    assert ev.within_role_drift(start, {"small": 9, "big": 36}, 0.2, 4)       # +4, +6
    assert not ev.within_role_drift(start, {"small": 10, "big": 30}, 0.2, 4)  # +5 > 4
    assert not ev.within_role_drift(start, {"small": 5, "big": 37}, 0.2, 4)   # +7 > 6
    assert ev.within_role_drift(start, {"small": 1, "big": 24}, 0.2, 4)       # -4, -6
    assert ev.within_role_drift(start, {"small": 99}, 0.0, 4)                 # 0 turns it off


def test_search_keeps_role_counts_within_the_drift():
    roles = {"roles": {"beef": {"target": [0, 40]}},
             "cards": {c.name: ["beef"] for c in OXEN}}
    settings = ev.Settings(**(TINY | {"generations": 4, "role_drift": 0.2, "role_drift_min": 1}))
    gene_pool = OX_POOL + tuple(n for n, _ in ev.genome_of(SLOW))
    out = ev.search(SLOW, ALL, FAST_GOAL, bracket=3, gene_pool=gene_pool, locked=frozenset(),
                    roles=roles, settings=settings)
    for f in out["finalists"]:
        oxen = sum(q for n, q in f["genome"] if n.startswith("Ox "))
        assert 6 <= oxen <= 10  # 8 at the start, +/- max(1, round(1.6)) = 2


def test_max_swaps_lets_children_jump_further(monkeypatch):
    seen = []
    real = ev.mutate

    def spy(*a, **kw):
        seen.append(kw["swaps"])
        return real(*a, **kw)

    monkeypatch.setattr(ev, "mutate", spy)
    run_search(generations=2, max_swaps=6, confirm_games=60, finalists=1)
    assert max(seen) > 3 and min(seen) >= 1 and max(seen) <= 6


def test_cli_passes_max_swaps(monkeypatch, tmp_path):
    from mtgpt import cli
    seen = {}
    monkeypatch.setattr(cli.api, "evolve", lambda root, slug, **kw: seen.update(kw) or {})
    assert cli.main(["evolve", "--project", "x", "--root", str(tmp_path), "--max-swaps", "6"]) == 0
    assert seen["settings"].max_swaps == 6
