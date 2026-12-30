# tests/test_cli.py
import io
import json
import pathlib

import pytest

from mtgpt import cli

FIXTURES = pathlib.Path(__file__).parent / "fixtures"


def test_every_subcommand_is_registered():
    parser = cli.build_parser()
    actions = [a for a in parser._actions if a.dest == "command"]
    assert actions, "expected a subcommand dest named 'command'"
    assert set(actions[0].choices) == {
        "card", "search", "find", "cross-check", "classify", "import", "read",
        "validate", "audit", "bracket", "report", "compare", "synergy", "themes",
        "combos", "card-combos", "suggest",
        "goldfish", "goldfish-compare", "goldfish-new", "goldfish-step", "scorecard",
        "goldfish-scan", "card-rule", "card-rule-merge", "project", "evolve",
    }


def test_card_emits_a_success_envelope(monkeypatch, capsys):
    monkeypatch.setattr(cli.api, "lookup_card",
                        lambda name, client=None: {"name": name, "functions": ["ramp"]})
    assert cli.main(["card", "Sol Ring"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["command"] == "card"
    assert payload["data"]["name"] == "Sol Ring"


def test_unresolved_card_emits_a_machine_readable_error(monkeypatch, capsys):
    from mtgpt.errors import UnresolvedCards

    def boom(name, client=None):
        raise UnresolvedCards(["Blatantly Fake Card"])

    monkeypatch.setattr(cli.api, "lookup_card", boom)
    code = cli.main(["card", "Blatantly Fake Card"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 2
    assert payload["ok"] is False
    assert payload["error"]["type"] == "UnresolvedCards"
    # The offending names are data, so the agent can act on them.
    assert payload["error"]["names"] == ["Blatantly Fake Card"]


def test_search_passes_limit_through(monkeypatch):
    seen = {}

    def fake(query, limit=25, client=None):
        seen["query"], seen["limit"] = query, limit
        return {"query": query, "count": 0, "cards": []}

    monkeypatch.setattr(cli.api, "search_cards", fake)
    assert cli.main(["search", "c:g t:sorcery", "--limit", "5"]) == 0
    assert seen == {"query": "c:g t:sorcery", "limit": 5}


def test_classify_accepts_several_names(monkeypatch, capsys):
    monkeypatch.setattr(cli.api, "classify_cards",
                        lambda names, client=None: {n: ["ramp"] for n in names})
    assert cli.main(["classify", "Sol Ring", "Arcane Signet"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload["data"]) == {"Sol Ring", "Arcane Signet"}


def test_read_needs_no_network(capsys):
    assert cli.main(["read", "--file", str(FIXTURES / "sample_deck.txt")]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["data"]["total_cards"] == 41


def test_deck_subcommands_accept_stdin(monkeypatch, capsys):
    monkeypatch.setattr(cli.api, "audit_deck", lambda text, client=None: {"land_count": 36})
    monkeypatch.setattr("sys.stdin", io.StringIO("1 Sol Ring\n36 Forest\n"))
    assert cli.main(["audit", "--stdin"]) == 0
    assert json.loads(capsys.readouterr().out)["data"]["land_count"] == 36


def test_bracket_passes_target_through(monkeypatch):
    seen = {}

    def fake(text, target=3, client=None):
        seen["target"] = target
        return {"target": target, "target_name": "Battlecruiser"}

    monkeypatch.setattr(cli.api, "bracket_check", fake)
    cli.main(["bracket", "--file", str(FIXTURES / "sample_deck.txt"), "--target", "2"])
    assert seen["target"] == 2


def test_report_text_mode_renders_instead_of_json(monkeypatch, capsys):
    monkeypatch.setattr(cli.api, "full_report",
                        lambda text, target=3, client=None, combos=False: {"stub": True})
    monkeypatch.setattr(cli.api, "render_report", lambda report: "RENDERED REPORT")
    assert cli.main(["report", "--file", str(FIXTURES / "sample_deck.txt"), "--text"]) == 0
    out = capsys.readouterr().out
    assert "RENDERED REPORT" in out
    assert "{" not in out


def test_missing_deck_input_is_a_user_error(capsys):
    assert cli.main(["audit"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert "Export" in payload["error"]["message"]


def test_unparseable_deck_is_reported_as_data(capsys, tmp_path):
    path = tmp_path / "deck.txt"
    path.write_text("not a decklist\n")
    assert cli.main(["read", "--file", str(path)]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["type"] == "DeckStructureError"


# --- Non-UTF-8 decklists stay inside the JSON envelope (Important 4) ---------


def test_a_cp1252_decklist_is_a_user_error_not_a_traceback(capsys, tmp_path):
    """A Windows editor's "ANSI" encoding turns Urza's curly apostrophe into a
    byte that is not valid UTF-8. `UnicodeDecodeError` is a `ValueError`, so the
    old `except OSError` let it escape as a raw traceback with exit 1 — outside
    the envelope every other failure respects. Card names are full of apostrophes.
    """
    path = tmp_path / "deck.txt"
    path.write_bytes("Deck\n1 Urza’s Tower\n".encode("cp1252"))
    assert cli.main(["read", "--file", str(path)]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["error"]["type"] == "UnicodeDecodeError"
    # The message has to tell the user what to do about it.
    assert "UTF-8" in payload["error"]["message"]


def test_a_utf16_decklist_is_a_user_error_not_a_traceback(capsys, tmp_path):
    """UTF-16 is what Windows PowerShell 5 produces from `... > deck.txt`."""
    path = tmp_path / "deck.txt"
    path.write_bytes("Deck\n1 Sol Ring\n".encode("utf-16"))
    assert cli.main(["read", "--file", str(path)]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["error"]["type"] == "UnicodeDecodeError"


# --- Project command tests ---


LIST_TEXT = "Commander\n1 Hapatra, Vizier of Poisons\n\nDeck\n1 Sol Ring\n98 Swamp\n"


def run_project(capsys, *argv):
    code = cli.main(["project", *argv])
    return code, json.loads(capsys.readouterr().out)


def test_project_lifecycle(tmp_path, capsys):
    deck_file = tmp_path / "list.txt"
    deck_file.write_text(LIST_TEXT)
    root = str(tmp_path / "decks")
    code, out = run_project(capsys, "new", "--root", root, "--name", "Hapatra",
                            "--bracket", "3", "--file", str(deck_file))
    assert code == 0 and out["data"]["slug"] == "hapatra"
    code, out = run_project(capsys, "save", "hapatra", "--root", root,
                            "--file", str(deck_file), "--note", "+X -Y")
    assert out["data"]["version"] == "v2"
    code, out = run_project(capsys, "best", "hapatra", "v2", "--root", root, "--primary", "0.3")
    assert out["data"]["best"] == "v2"
    code, out = run_project(capsys, "stage", "hapatra", "tune", "--root", root)
    assert out["data"]["stage"] == "tune"
    code, out = run_project(capsys, "note", "hapatra", "flooded", "--root", root)
    assert out["data"] == {"slug": "hapatra", "logged": True}
    code, out = run_project(capsys, "list", "--root", root)
    assert [p["slug"] for p in out["data"]] == ["hapatra"]
    code, out = run_project(capsys, "status", "hapatra", "--root", root)
    assert out["data"]["versions"] == ["v1", "v2"]


def test_project_errors_are_envelopes(tmp_path, capsys):
    code, out = run_project(capsys, "status", "nope", "--root", str(tmp_path))
    assert code == 2 and out["ok"] is False
    assert out["error"]["type"] == "ProjectError"


def test_a_utf8_bom_decklist_still_parses(capsys, tmp_path):
    """A UTF-8 BOM is valid UTF-8, so it must not be caught by the above:
    deckparse already strips it."""
    path = tmp_path / "deck.txt"
    path.write_bytes("﻿Deck\n1 Sol Ring\n36 Forest\n".encode("utf-8"))
    assert cli.main(["read", "--file", str(path)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["data"]["total_cards"] == 37


# --- Goldfish ----------------------------------------------------------------


def goal_file(tmp_path, data=None):
    path = tmp_path / "deck.goal.json"
    path.write_text(json.dumps(data or {"archetype": "go_wide"}))
    return str(path)


def test_goldfish_passes_options_through(monkeypatch, capsys, tmp_path):
    seen = {}

    def fake(text, goal, **options):
        seen.update(goal=goal, **options)
        return {"games": options["games"]}

    monkeypatch.setattr(cli.api, "goldfish", fake)
    code = cli.main(["goldfish", "--file", str(FIXTURES / "sample_deck.txt"),
                     "--goal", goal_file(tmp_path), "--games", "50", "--turns", "8",
                     "--seed", "3", "--no-disruption"])
    assert code == 0
    assert seen == {"goal": {"archetype": "go_wide"}, "games": 50, "turns": 8,
                    "seed": 3, "disruption": False, "client": None}


def test_goldfish_rejects_a_malformed_goal_file(capsys, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    code = cli.main(["goldfish", "--file", str(FIXTURES / "sample_deck.txt"), "--goal", str(bad)])
    payload = json.loads(capsys.readouterr().out)
    assert code == 2
    assert payload["error"]["type"] == "JSONDecodeError"


def test_goldfish_compare_needs_two_files(capsys, tmp_path):
    deck = str(FIXTURES / "sample_deck.txt")
    code = cli.main(["goldfish-compare", "--file", deck, "--goal", goal_file(tmp_path)])
    assert code == 2
    assert json.loads(capsys.readouterr().out)["error"]["type"] == "MissingInput"


def test_pilot_new_writes_state_and_step_rewrites_it(monkeypatch, capsys, tmp_path):
    import pytest
    out = tmp_path / "game.json"

    # Track that goldfish_new is called with the right arguments
    def mock_goldfish_new(text, goal, **o):
        return {"state": {"turn": 1}, "view": {"turn": 1}}

    monkeypatch.setattr(cli.api, "goldfish_new", mock_goldfish_new)

    # Test default game=0
    called = []
    def mock1(text, goal, **o):
        called.append(o["game"])
        return {"state": {"turn": 1}, "view": {"turn": 1}}
    monkeypatch.setattr(cli.api, "goldfish_new", mock1)

    assert cli.main(["goldfish-new", "--file", str(FIXTURES / "sample_deck.txt"),
                     "--goal", goal_file(tmp_path), "--out", str(out)]) == 0
    assert called[-1] == 0
    assert json.loads(out.read_text()) == {"turn": 1}
    assert json.loads(capsys.readouterr().out)["data"] == {"turn": 1}

    # Test --game 2
    assert cli.main(["goldfish-new", "--file", str(FIXTURES / "sample_deck.txt"),
                     "--goal", goal_file(tmp_path), "--game", "2", "--out", str(out)]) == 0
    assert called[-1] == 2

    def step(state, action):
        assert (state, action) == ({"turn": 1}, {"pass": True})
        return {"state": {"turn": 2}, "view": {"turn": 2}}

    monkeypatch.setattr(cli.api, "goldfish_step", step)
    assert cli.main(["goldfish-step", "--state", str(out), "--action", '{"pass": true}']) == 0
    assert json.loads(out.read_text()) == {"turn": 2}


def test_pilot_new_rejects_negative_game(tmp_path):
    import pytest
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["goldfish-new", "--file", str(FIXTURES / "sample_deck.txt"),
                  "--goal", goal_file(tmp_path), "--game", "-1", "--out", str(tmp_path / "game.json")])
    assert exc_info.value.code == 2


def test_pilot_illegal_action_is_a_user_error(monkeypatch, capsys, tmp_path):
    from mtgpt.goldfish.engine import IllegalAction

    state = tmp_path / "game.json"
    state.write_text("{}")

    def step(state, action):
        raise IllegalAction(action, [{"pass": True}])

    monkeypatch.setattr(cli.api, "goldfish_step", step)
    code = cli.main(["goldfish-step", "--state", str(state), "--action", '{"cast": "X"}'])
    payload = json.loads(capsys.readouterr().out)
    assert code == 2
    assert payload["error"]["legal_actions"] == [{"pass": True}]
    assert json.loads(state.read_text()) == {}, "a refused action must not touch the game"


def _envelope_error(capsys):
    return json.loads(capsys.readouterr().out)["error"]


def test_goldfish_goal_file_must_be_an_object(capsys, tmp_path):
    code = cli.main(["goldfish", "--file", str(FIXTURES / "sample_deck.txt"),
                     "--goal", _raw(tmp_path, "null")])
    assert code == 2
    assert _envelope_error(capsys)["type"] == "JSONDecodeError"


def _raw(tmp_path, text, name="raw.json"):
    path = tmp_path / name
    path.write_text(text)
    return str(path)


def test_goldfish_step_state_file_must_be_an_object(capsys, tmp_path):
    state = _raw(tmp_path, "null", "state.json")
    assert cli.main(["goldfish-step", "--state", state, "--action", "{}"]) == 2
    assert _envelope_error(capsys)["type"] == "JSONDecodeError"


def test_goldfish_step_action_must_be_an_object(capsys, tmp_path):
    state = _raw(tmp_path, "{}", "state.json")
    for bad in ("null", "[1]"):
        assert cli.main(["goldfish-step", "--state", state, "--action", bad]) == 2
        err = _envelope_error(capsys)
        assert (err["type"], err["field"]) == ("JSONDecodeError", "--action")


def test_goldfish_step_malformed_state_leaves_file_untouched(capsys, tmp_path):
    state = _raw(tmp_path, "{not json", "state.json")
    assert cli.main(["goldfish-step", "--state", state, "--action", "{}"]) == 2
    assert _envelope_error(capsys)["type"] == "JSONDecodeError"
    assert open(state).read() == "{not json"


def test_write_json_failure_keeps_the_old_file(monkeypatch, capsys, tmp_path):
    target = tmp_path / "game.json"
    target.write_text('{"old": 1}')

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(cli.json, "dump", boom)
    assert cli._write_json(str(target), {"new": 2}, "goldfish-new") is False
    assert target.read_text() == '{"old": 1}'
    assert not (tmp_path / "game.json.tmp").exists()
    assert _envelope_error(capsys)["type"] == "OSError"


def test_card_rule_records_through_the_api(monkeypatch, capsys):
    seen = {}

    def fake(name, *, status, rule, note, client=None):
        seen.update(name=name, status=status, rule=rule, note=note)
        return {"name": name, "entry": {"status": status}}

    monkeypatch.setattr(cli.api, "card_rule_set", fake)
    code = cli.main(["card-rule", "Blood Artist", "--status", "override",
                     "--rule", '{"on": "creature_dies", "drain": 1}', "--note", "drains"])
    assert code == 0
    assert seen == {"name": "Blood Artist", "status": "override",
                    "rule": {"on": "creature_dies", "drain": 1}, "note": "drains"}


def test_card_rule_without_status_shows_the_entry(monkeypatch, capsys):
    monkeypatch.setattr(cli.api, "card_rule_show", lambda name: {"name": name, "entry": None})
    assert cli.main(["card-rule", "Sol Ring"]) == 0
    assert json.loads(capsys.readouterr().out)["data"] == {"name": "Sol Ring", "entry": None}


def test_goldfish_scan_passes_the_goal(monkeypatch, capsys, tmp_path):
    seen = {}
    monkeypatch.setattr(cli.api, "goldfish_scan",
                        lambda text, goal, client=None: seen.update(goal=goal) or {"cards": []})
    assert cli.main(["goldfish-scan", "--file", str(FIXTURES / "sample_deck.txt"),
                     "--goal", goal_file(tmp_path)]) == 0
    assert seen["goal"] == {"archetype": "go_wide"}


def test_goldfish_scan_with_a_bad_goal_file_is_a_user_error(capsys, tmp_path):
    bad = tmp_path / "goal.json"
    bad.write_text("{not json")
    assert cli.main(["goldfish-scan", "--file", str(FIXTURES / "sample_deck.txt"),
                     "--goal", str(bad)]) == 2
    assert json.loads(capsys.readouterr().out)["ok"] is False


# --- find -------------------------------------------------------------------


def test_find_passes_every_option_through(monkeypatch):
    seen = {}

    def fake(function, identity=None, limit=25, extra_query=None,
             cross_check=True, client=None):
        seen.update(function=function, identity=identity, limit=limit,
                    extra_query=extra_query, cross_check=cross_check)
        return {"function": function, "count": 0, "cards": []}

    monkeypatch.setattr(cli.api, "find_cards", fake)
    assert cli.main(["find", "ramp", "--identity", "wubg", "--limit", "10",
                     "--query", "cmc<=2"]) == 0
    assert seen == {"function": "ramp", "identity": "wubg", "limit": 10,
                    "extra_query": "cmc<=2", "cross_check": True}


def test_find_cross_check_is_on_by_default_and_can_be_turned_off(monkeypatch):
    seen = {}

    def fake(function, identity=None, limit=25, extra_query=None,
             cross_check=True, client=None):
        seen["cross_check"] = cross_check
        return {"function": function, "count": 0, "cards": []}

    monkeypatch.setattr(cli.api, "find_cards", fake)
    cli.main(["find", "ramp"])
    assert seen["cross_check"] is True
    cli.main(["find", "ramp", "--no-cross-check"])
    assert seen["cross_check"] is False


def test_find_rejects_an_unverified_tag_at_the_parser(capsys):
    # argparse lists the valid choices, so a typo is answered with the
    # vocabulary rather than an empty result from Scryfall.
    import pytest

    with pytest.raises(SystemExit):
        cli.main(["find", "stax"])
    assert "ramp" in capsys.readouterr().err


def test_a_bad_colour_identity_lands_in_the_error_envelope(monkeypatch, capsys):
    def boom(function, **kwargs):
        raise ValueError("Unknown colour identity letter(s) 'z'")

    monkeypatch.setattr(cli.api, "find_cards", boom)
    assert cli.main(["find", "ramp", "--identity", "wubz"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["error"]["type"] == "ValueError"


# --- import -----------------------------------------------------------------


def test_import_emits_a_success_envelope(monkeypatch, capsys):
    monkeypatch.setattr(
        cli.api, "import_deck",
        lambda url, client=None: {"source": "archidekt", "deck_id": "2000000",
                                  "decklist": "Deck\n1 Sol Ring\n"},
    )
    assert cli.main(["import", "https://archidekt.com/decks/2000000/"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["command"] == "import"
    assert payload["data"]["deck_id"] == "2000000"


def test_an_archidekt_outage_emits_the_error_envelope(monkeypatch, capsys):
    from mtgpt.errors import SourceUnavailable

    def boom(url, client=None):
        raise SourceUnavailable("Archidekt", "connection refused")

    monkeypatch.setattr(cli.api, "import_deck", boom)
    assert cli.main(["import", "2000000"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["error"]["type"] == "SourceUnavailable"
    assert payload["error"]["source"] == "Archidekt"


# --- --url on the deck operations -------------------------------------------


def test_every_deck_operation_accepts_a_url():
    parser = cli.build_parser()
    subparsers = [a for a in parser._actions if a.dest == "command"][0].choices
    for command in ("read", "validate", "audit", "bracket", "report", "compare",
                    "suggest", "combos"):
        options = {s for action in subparsers[command]._actions for s in action.option_strings}
        assert "--url" in options, command


def test_url_is_mutually_exclusive_with_file():
    import pytest

    with pytest.raises(SystemExit):
        cli.main(["audit", "--file", "deck.txt", "--url", "2000000"])


def test_url_fetches_the_list_then_proceeds_exactly_as_file_does(monkeypatch):
    seen = {}
    monkeypatch.setattr(
        cli.api, "import_deck",
        lambda url, client=None: {"decklist": "Deck\n1 Sol Ring\n"},
    )
    monkeypatch.setattr(cli.api, "audit_deck",
                        lambda text, client=None: seen.setdefault("text", text) and {})
    assert cli.main(["audit", "--url", "https://archidekt.com/decks/2000000/"]) == 0
    assert seen["text"] == "Deck\n1 Sol Ring\n"


def test_the_missing_input_message_mentions_url(capsys):
    assert cli.main(["audit"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["type"] == "MissingInput"
    assert "--url" in payload["error"]["message"]


# --- compare ----------------------------------------------------------------


def test_compare_reads_the_deck_and_emits_an_envelope(monkeypatch, capsys, tmp_path):
    path = tmp_path / "deck.txt"
    path.write_text("Deck\n1 Sol Ring\n", encoding="utf-8")
    monkeypatch.setattr(
        cli.api, "compare_to_average",
        lambda text, client=None: {"commander": "Atraxa", "overlap_pct": 42.0},
    )
    assert cli.main(["compare", "--file", str(path)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["command"] == "compare"
    assert payload["data"]["overlap_pct"] == 42.0


def test_an_edhrec_outage_during_compare_emits_the_error_envelope(
    monkeypatch, capsys, tmp_path
):
    from mtgpt.errors import SourceUnavailable

    path = tmp_path / "deck.txt"
    path.write_text("Deck\n1 Sol Ring\n", encoding="utf-8")

    def boom(text, client=None):
        raise SourceUnavailable("EDHREC", "connection refused")

    monkeypatch.setattr(cli.api, "compare_to_average", boom)
    assert cli.main(["compare", "--file", str(path)]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["source"] == "EDHREC"


def test_cross_check_defaults_to_both_directions(monkeypatch):
    seen = {}
    monkeypatch.setattr(cli.api, "cross_check_function",
                        lambda f, **kw: seen.setdefault("called", "both") and {})
    assert cli.main(["cross-check", "recursion"]) == 0
    assert seen["called"] == "both"


def test_cross_check_can_ask_for_one_direction(monkeypatch):
    calls = []
    monkeypatch.setattr(cli.api, "find_cards", lambda f, **kw: calls.append("recall") or {})
    monkeypatch.setattr(cli.api, "check_classifier",
                        lambda f, **kw: calls.append("precision") or {})
    cli.main(["cross-check", "recursion", "--direction", "recall"])
    cli.main(["cross-check", "recursion", "--direction", "precision"])
    assert calls == ["recall", "precision"]


def test_scorecard_passes_files_goal_and_bracket(monkeypatch, capsys, tmp_path):
    a, b, goal = tmp_path / "a.txt", tmp_path / "b.txt", tmp_path / "g.json"
    a.write_text("1 Sol Ring\n"); b.write_text("1 Mind Stone\n")
    goal.write_text('{"archetype": "go_wide"}')
    seen = {}

    def fake(texts, goal_raw, **kw):
        seen.update(texts=texts, goal=goal_raw, **kw)
        return {"verdict": {"verdict": "keep"}}

    monkeypatch.setattr(cli.api, "scorecard", fake)
    assert cli.main(["scorecard", "--file", str(a), "--file", str(b), "--goal", str(goal),
                     "--bracket", "4", "--games", "50"]) == 0
    assert seen["texts"] == ["1 Sol Ring\n", "1 Mind Stone\n"]
    assert seen["bracket"] == 4 and seen["games"] == 50 and seen["combos"] is None
    assert json.loads(capsys.readouterr().out)["data"]["verdict"]["verdict"] == "keep"


def test_scorecard_reads_a_saved_card_combos_envelope(monkeypatch, capsys, tmp_path):
    a, goal, combos = tmp_path / "a.txt", tmp_path / "g.json", tmp_path / "combos.json"
    a.write_text("1 Sol Ring\n"); goal.write_text('{"archetype": "go_wide"}')
    combos.write_text(json.dumps({"ok": True, "command": "card-combos", "data": {
        "card": "X", "count": 1, "combos": [{"cards": ["X", "Y"], "card_count": 2}]}}))
    seen = {}
    monkeypatch.setattr(cli.api, "scorecard", lambda texts, g, **kw: seen.update(kw) or {})
    assert cli.main(["scorecard", "--file", str(a), "--goal", str(goal), "--bracket", "3",
                     "--combos", str(combos)]) == 0
    assert seen["combos"] == [{"cards": ["X", "Y"], "card_count": 2}]


@pytest.mark.parametrize("content", ['{"data": []}', '{"ok": true}', '{"data": {"combos": 3}}',
                                     '{"combos": [1]}'])
def test_scorecard_rejects_a_combos_file_of_the_wrong_shape(monkeypatch, capsys, tmp_path, content):
    a, goal, combos = tmp_path / "a.txt", tmp_path / "g.json", tmp_path / "combos.json"
    a.write_text("1 Sol Ring\n"); goal.write_text('{"archetype": "go_wide"}')
    combos.write_text(content)
    monkeypatch.setattr(cli.api, "scorecard", lambda *a, **k: pytest.fail("should not run"))
    assert cli.main(["scorecard", "--file", str(a), "--goal", str(goal), "--bracket", "3",
                     "--combos", str(combos)]) == 2
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False and out["error"]["field"] == "--combos"


def test_card_rule_merge_passes_the_path(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cli.api, "card_rule_merge",
                        lambda path: {"added": [path], "unchanged": 0, "conflicts": []})
    assert cli.main(["card-rule-merge", str(tmp_path / "theirs.json")]) == 0
    assert json.loads(capsys.readouterr().out)["data"]["added"] == [str(tmp_path / "theirs.json")]


def test_scorecard_rejects_a_bad_roles_file_before_simming(tmp_path, capsys):
    deck_file = tmp_path / "list.txt"
    deck_file.write_text(LIST_TEXT)
    roles = tmp_path / "roles.json"
    roles.write_text(json.dumps({"roles": {"A": {"target": [5, 3]}}}))
    code = cli.main(["scorecard", "--file", str(deck_file), "--goal", goal_file(tmp_path),
                     "--bracket", "3", "--roles", str(roles)])
    out = json.loads(capsys.readouterr().out)
    assert code == 2 and out["error"]["field"] == "roles.A.target"


def test_scorecard_passes_roles_through(monkeypatch, tmp_path, capsys):
    seen = {}
    monkeypatch.setattr(cli.api, "scorecard", lambda texts, goal, **kw: seen.update(kw) or {})
    deck_file = tmp_path / "list.txt"
    deck_file.write_text(LIST_TEXT)
    roles = tmp_path / "roles.json"
    roles.write_text(json.dumps({"roles": {"A": {"target": [1, 3]}}}))
    assert cli.main(["scorecard", "--file", str(deck_file), "--goal", goal_file(tmp_path),
                     "--bracket", "3", "--roles", str(roles)]) == 0
    assert seen["roles"] == {"roles": {"A": {"target": [1, 3]}}}


def test_project_roles_command(monkeypatch, tmp_path, capsys):
    seen = {}

    def fake(root, slug, version, client=None):
        seen.update(root=str(root), slug=slug, version=version)
        return {"slug": slug}

    monkeypatch.setattr(cli.api, "project_roles", fake)
    code, out = run_project(capsys, "roles", "vihaan", "--version", "v60",
                            "--root", str(tmp_path))
    assert code == 0 and out["data"] == {"slug": "vihaan"}
    assert seen == {"root": str(tmp_path), "slug": "vihaan", "version": "v60"}


def test_project_tags_import_and_export_commands(tmp_path, capsys):
    deck_file = tmp_path / "list.txt"
    deck_file.write_text(LIST_TEXT)
    root = str(tmp_path / "decks")
    run_project(capsys, "new", "--root", root, "--name", "Hapatra", "--bracket", "3",
                "--file", str(deck_file))
    tagged = tmp_path / "tagged.txt"
    tagged.write_text("1 Sol Ring #ramp\n")
    code, out = run_project(capsys, "tags-import", "hapatra", "--root", root,
                            "--file", str(tagged))
    assert code == 0 and out["data"]["new_roles"] == ["ramp"]
    code, out = run_project(capsys, "export", "hapatra", "--root", root)
    assert code == 0 and "1 Sol Ring #ramp" in out["data"]["text"]


def test_cli_evolve_parses_and_calls_api(monkeypatch, capsys, tmp_path):
    seen = {}

    def fake(root, slug, **kw):
        seen.update(root=root, slug=slug, **kw)
        return {"winner": None, "saved": None}

    monkeypatch.setattr(cli.api, "evolve", fake)
    assert cli.main(["evolve", "--project", "oxen", "--root", str(tmp_path),
                     "--population", "10", "--generations", "3", "--workers", "2",
                     "--from", "v4"]) == 0
    assert seen["slug"] == "oxen" and seen["from_version"] == "v4"
    s = seen["settings"]
    assert (s.population, s.generations, s.workers, s.stall) == (10, 3, 2, 5)
    assert json.loads(capsys.readouterr().out)["data"]["saved"] is None
