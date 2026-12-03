# Deck Roles and Walled Combat Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The goldfish sim walls ground creatures from turn 4 by default, and every deck project carries a `roles.json` whose role counts are reported and protected by the tuning floor.

**Architecture:** Walled combat is two new `Goal` fields read by one filter in `_combat_once` (engine), applied after `_strikers` and Merfolk Sovereign's pick, before blockers are assigned. Roles are a new `mtgpt/roles.py` (load, count, floor) fed by the existing classifier for standard roles and by hand-tagged `cards` for custom roles; `floors()` gains an optional `roles` argument, and the CLI gains `scorecard --roles` and `project roles`.

**Tech Stack:** Python 3, pytest, argparse CLI (`python3 -m mtgpt.cli`).

**Spec:** `docs/superpowers/specs/2026-12-03-roles-and-walled-combat-design.md`

## Global Constraints

- Defaults: `walled_from_turn: 4`, `menace_evasive_until_turn: 6`; `walled_from_turn: null` turns walling off.
- Evasion = flying, unblockable, islandwalk (as `_evasion` already decides it), granted/team flying or unblockable, Merfolk Sovereign's `unblockable_one` pick, and menace only while `turn <= menace_evasive_until_turn`. Trample, deathtouch, first/double strike are **not** evasion.
- A walled creature does not attack: no damage, no `combat_damage`/`combat_connect`, not counted in the `attack` event. Animated Treasures follow the same rule.
- Before `walled_from_turn`, the goal's `blockers` bands apply unchanged.
- `decks/` files (including `roles.json`) are never committed.
- Standard role keys = `Function` values used by the audit (`land`, `ramp`, `draw`, `spot_removal`, `sweeper`, `protection`) plus `creatures`; they are counted automatically. Every other key is a custom role, counted from `cards`.
- Custom-role floor: reject only if the count drops below `target[0]` **and** is lower than before. An untagged added card is a warning.

## Review Focus

1. A deck whose only evasive attacker is menace, at turn 6 vs turn 7 — attacks on 6, stays home on 7. (Task 2 test.)
2. Goal with `blockers` empty but walling on — evasion must still be computed (today `_evasion` only runs when `goal.blockers`). (Task 2 test.)
3. `roles.json` with a role in `cards` that is not in `roles`, or a target like `[5, 3]` — clear `RolesError`, not a crash. (Task 3 test.)
4. Card names in `cards` differing in case or using only the front face of an MDFC — still match. (Task 3 test.)
5. Piloted game state saved before this change (no new fields in its goal JSON) loads and walls by default. (Task 2 test.)

---

### Task 1: Goal fields for walled combat

**Files:**
- Modify: `mtgpt/goal.py` (`_GOAL_FIELDS`, `Goal`, `load_goal`)
- Test: `tests/test_goal.py`

**Interfaces:**
- Produces: `Goal.walled_from_turn: int | None = 4`, `Goal.menace_evasive_until_turn: int = 6`.

- [ ] **Step 1: Write failing tests**

```python
def test_walled_defaults():
    g = load_goal({"archetype": "go_wide"}, deck_names=[])
    assert g.walled_from_turn == 4 and g.menace_evasive_until_turn == 6

def test_walled_off_and_override():
    g = load_goal({"archetype": "go_wide", "walled_from_turn": None,
                   "menace_evasive_until_turn": 5}, deck_names=[])
    assert g.walled_from_turn is None and g.menace_evasive_until_turn == 5

@pytest.mark.parametrize("field,value", [("walled_from_turn", 0), ("walled_from_turn", "4"),
                                         ("menace_evasive_until_turn", True)])
def test_walled_rejects_bad_values(field, value):
    with pytest.raises(GoalError) as e:
        load_goal({"archetype": "go_wide", field: value}, deck_names=[])
    assert e.value.field == field
```

- [ ] **Step 2: Run** `python3 -m pytest tests/test_goal.py -k walled -v` — FAIL (unknown field / attribute).
- [ ] **Step 3: Implement.** Add both names to `_GOAL_FIELDS`; add the two dataclass fields with the defaults above; validate as whole numbers ≥ 1 (bool rejected), `walled_from_turn` may be `None`. Use `data.get(key, default)` so absence means default and explicit `null` means off.
- [ ] **Step 4: Run** `python3 -m pytest tests/test_goal.py -v` — PASS.
- [ ] **Step 5: Commit** `feat(goal): walled_from_turn and menace_evasive_until_turn (defaults 4 and 6)`.

### Task 2: Engine walls non-evasive attackers

**Files:**
- Modify: `mtgpt/goldfish/engine.py` (`_strikers`, `_declare_attacks`, `_combat_once`)
- Create: `tests/test_walled_combat.py`
- Modify (only goal builders): existing tests that fail because they assume ground combat after T4 — add `"walled_from_turn": None` to their goal dicts (prefer the shared builder in each file, e.g. `game()` in `tests/test_blockers.py`), never weaken assertions.
- Modify: `.claude/skills/mtgpt/references/goldfish.md` (a "Walled combat" section: the rule, defaults, how to override)

**Interfaces:**
- Consumes: `Goal.walled_from_turn`, `Goal.menace_evasive_until_turn` (Task 1).
- Produces: `_walled(s: GameState) -> bool` (walling active this turn); `_gets_through(s: GameState, u: _Striker) -> bool`.

- [ ] **Step 1: Write failing tests** in `tests/test_walled_combat.py`, using `simdeck.card` and a `game()` builder like `tests/test_blockers.py` (no `blockers` in the goal unless stated). Advance with passes to the stated turn, with the creature already on the battlefield and able to attack.

```python
def test_ground_creature_attacks_before_turn_4():        # T3: opponent_life_lost += power
def test_ground_creature_stays_home_from_turn_4():       # T4: no damage, no "attack" log line
def test_flyer_attacks_from_turn_4():                    # Flying keyword: damage dealt T4+
def test_menace_attacks_through_turn_6_not_7():          # menace_evasive_until_turn=6
def test_trample_and_double_strike_are_walled():
def test_walled_creature_damage_trigger_does_not_fire(): # engine {"combat_damage": draw 1} on a ground creature: hand size unchanged at T5
def test_animated_treasures_walled_unless_granted_flying():
def test_walled_off_restores_old_behaviour():            # "walled_from_turn": None -> ground damage at T5
def test_walling_needs_no_blockers_rule():               # Review Focus 2
def test_old_saved_state_walls_by_default():             # to_dict/from_dict round-trip of a goal without the fields
```

- [ ] **Step 2: Run** `python3 -m pytest tests/test_walled_combat.py -v` — FAIL.
- [ ] **Step 3: Implement.** In `_strikers`, compute `_evasion` when `s.goal.blockers or _walled(s)`. Move the Merfolk Sovereign `unblockable_one` pick out of `_declare_attacks` into a helper called in `_combat_once` right after `_strikers`. Then, when `_walled(s)`, keep only units where `_gets_through` is true: `u.evasive or u.walking or (u.menace and s.turn <= s.goal.menace_evasive_until_turn)`. Filter before blocker assignment and before the `attack` event fires; if nothing is left, return `None` as today.
- [ ] **Step 4: Run** `python3 -m pytest tests/test_walled_combat.py -v` — PASS.
- [ ] **Step 5: Run the full suite** `python3 -m pytest -q`; fix each failure by turning walling off in that file's goal builder (see Files). Expected: all pass.
- [ ] **Step 6: Write the goldfish.md section; commit** `feat(goldfish): wall non-evasive attackers from turn 4 (menace counts through 6)`.

### Task 3: Roles module and creature count

**Files:**
- Create: `mtgpt/roles.py`
- Modify: `mtgpt/audit.py` (`AuditReport.creature_count`), `mtgpt/api.py` (`_audit_dict` includes it)
- Test: `tests/test_roles.py`, `tests/test_audit.py`

**Interfaces:**
- Produces:
  - `class RolesError(ValueError)` with `.field: str`
  - `@dataclass(frozen=True) class Role: name: str; target: tuple[int, int]; standard: bool; why: str = ""`
  - `@dataclass(frozen=True) class Roles: roles: tuple[Role, ...]; cards: dict[str, tuple[str, ...]]` (keys casefolded)
  - `load_roles(data: dict) -> Roles`
  - `STANDARD_ROLES: frozenset[str]` = audit Function values above + `"creatures"`
  - `@dataclass(frozen=True) class RoleCount: role: Role; count: int; cards: tuple[str, ...]` with `.status -> "low" | "ok" | "high"`
  - `count_roles(deck: ResolvedDeck, roles: Roles, tags: dict[str, frozenset[Function]] | None = None) -> dict` returning `{"roles": [RoleCount...], "untagged": [names], "missing": [names]}`
  - `role_floors(before: ResolvedDeck, after: ResolvedDeck, roles: Roles) -> tuple[list[str], list[str]]` (rejected, warnings)
  - `AuditReport.creature_count: int`

- [ ] **Step 1: Write failing tests**

```python
def test_load_roles_standard_and_custom():   # "draw" -> standard=True; "Treasure engines" -> standard=False
def test_load_roles_errors():                # cards role not in roles -> field "cards"; target [5,3] -> field "roles.X.target"; non-list target
def test_count_standard_from_classifier():   # a deck with 2 draw cards and 3 creatures -> draw 2, creatures 3 (qty-weighted)
def test_count_custom_from_cards():          # tagged names, case-insensitive; MDFC matched by front face name
def test_untagged_lists_nonland_cards_without_any_custom_tag():  # lands never listed as untagged
def test_missing_lists_tagged_cards_not_in_deck():
def test_role_floor_rejects_drop_below_min():      # 6->5 with target [6,8]: rejected message "Treasure engines: 5 is below the minimum 6 (was 6)"
def test_role_floor_allows_already_low_not_lower():  # 4->4 ok; 4->3 rejected
def test_role_floor_warns_on_untagged_add():       # warning "untagged: <name>"
def test_audit_counts_creatures():                 # in tests/test_audit.py
```

- [ ] **Step 2: Run** `python3 -m pytest tests/test_roles.py tests/test_audit.py -v` — FAIL.
- [ ] **Step 3: Implement** `mtgpt/roles.py` per Interfaces. Standard counts reuse `classify_deck` / `audit`; `creatures` = qty of cards with `is_creature` (front face). Custom counts sum qty of deck cards whose casefolded name (or front-face name before ` // `) is in `cards` with that role. Rejection message format mirrors `floors()`: `f"{role}: {count} is below the minimum {min} (was {was})"`.
- [ ] **Step 4: Run** the tests — PASS; then `python3 -m pytest -q` — all pass.
- [ ] **Step 5: Commit** `feat(roles): roles.json loading, role counts, role floor; audit counts creatures`.

### Task 4: Wire roles into scorecard and CLI

**Files:**
- Modify: `mtgpt/scorecard.py` (`floors(..., roles: Roles | None = None)`, `run_scorecard(..., roles: dict | None = None)`), `mtgpt/api.py` (`scorecard(..., roles: dict | None = None)`, new `project_roles(root: Path, slug: str, version: str | None, *, client=None) -> dict`), `mtgpt/cli.py` (`scorecard --roles PATH`; `project roles SLUG [--version vN]`)
- Test: `tests/test_scorecard.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: `load_roles`, `count_roles`, `role_floors` (Task 3).
- Produces: `project roles` output `{"slug", "version", "roles": [{"role","target","count","status","standard","cards"}], "untagged", "missing"}`. Version default: the project's `best`, else the latest version.

- [ ] **Step 1: Write failing tests**

```python
def test_floors_rejects_custom_role_drop():      # scorecard.floors(before, after, 3, roles=load_roles(...)) -> ok False, message from role_floors
def test_floors_without_roles_unchanged():       # roles=None -> same result as today
def test_cli_scorecard_accepts_roles(tmp_path):  # bad roles file -> exit user error with field
def test_cli_project_roles(tmp_path):            # project with roles.json -> JSON envelope with roles list; no roles.json -> MissingInput naming the path
```

- [ ] **Step 2: Run** `python3 -m pytest tests/test_scorecard.py tests/test_cli.py -k roles -v` — FAIL.
- [ ] **Step 3: Implement.** `floors` appends `role_floors` results to its `rejected`/`warnings`. `RolesError` is reported like `GoalError` (user error with `field`). `project roles` reads `decks/<slug>/roles.json` and the version file, resolves via Scryfall like other deck commands.
- [ ] **Step 4: Run** `python3 -m pytest -q` — all pass.
- [ ] **Step 5: Commit** `feat(cli): scorecard --roles and project roles`.

### Task 5: Skill workflow docs

**Files:**
- Modify: `.claude/skills/mtgpt/SKILL.md` (new/import step: propose custom roles + targets, user approves, tag the 99 into `roles.json`; tune step: pass `--roles`), `.claude/skills/mtgpt/references/tuning-loop.md` (role table in every report; rank adds/cuts by short/over roles; tag any new card before the next swap; re-baseline note for the walled rule), `.claude/skills/mtgpt/references/deckbuilding-hygiene.md` (roles section: standard + custom, `roles.json` shape, creature count has no default band), `.claude/skills/mtgpt/references/toolkit.md` (`project roles`, `scorecard --roles`)
- Test: `tests/test_skill_docs.py` (existing)

- [ ] **Step 1: Edit the docs**, showing commands as `python3 -m mtgpt.cli <command>`; keep SKILL.md ≤ 200 lines.
- [ ] **Step 2: Run** `python3 -m pytest tests/test_skill_docs.py -v` — PASS.
- [ ] **Step 3: Commit** `docs(skill): deck roles workflow and walled combat`.

### Task 6: Re-baseline Vihaan and Namor (local only, nothing committed)

- [ ] **Step 1:** Score `decks/vihaan-treasure-attack/v60.txt` and Namor's v17 with their goal files (bracket 3, `--combos` from their `combos.json` if present) under the new default.
- [ ] **Step 2:** Log each result in the project's `log.md` via `project log`, headed "Re-baseline under walled combat (2026-12-03)", with old numbers marked "old rule".
- [ ] **Step 3:** Report the before/after numbers to the user and offer to draft Vihaan's `roles.json` for approval.
