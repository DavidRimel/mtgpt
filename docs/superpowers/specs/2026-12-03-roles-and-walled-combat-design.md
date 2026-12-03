# Deck roles and walled combat — design

Date: 2026-12-03. Size: mid (two independent parts, one branch).

## Why

The user builds decks by counting cards per role — the standard ones (draw,
removal, protection, creatures…) and roles of their own that follow from what
the deck is trying to do (for Vihaan: passive Treasure engines like Smothering
Tithe, Treasure evasion, army protection). Tuning should see and protect those
counts.

When the user goldfishes by hand, they assume that from turn 4 on the table
has blockers that kill any creature without evasion. The sim's random blocker
bands are softer than that, so it over-credits ground attackers and their
attack/damage triggers. The sim should play by the user's rule.

## Part 1 — deck roles

**Approach chosen (A):** a per-deck `roles.json` + a CLI command + a tuning
floor. Rejected: notes in the log only (unenforced, drifts); regex auto-tagging
(can't judge deck-specific roles).

- `decks/<slug>/roles.json` (local, never committed — see decks-are-local):
  ```json
  {"roles": {
     "creatures":            {"target": [20, 30], "standard": true},
     "Treasure engines":     {"target": [6, 8], "why": "passive Treasure every turn"},
     "Treasure evasion":     {"target": [4, 6]}
   },
   "cards": {"Smothering Tithe": ["Treasure engines", "draw"], "...": []}}
  ```
  Standard roles are the audit's own functions (land, ramp, draw,
  spot_removal, sweeper, protection) plus a new `creatures` count; their
  counts come from the classifier automatically. Custom roles are tagged by
  hand, per card. A card may carry several roles (multi-job cards are
  preferred).
- `mtgpt roles <slug> [version]`: prints every role's count against its
  target, the cards in each custom role, cards the deck has that `cards` does
  not mention (untagged), and tagged cards no longer in the deck.
- `audit` gains a `creatures` count (reported, no default band).
- Tuning floor: `floors()` also rejects a swap that drops a custom role below
  its minimum, unless it was already there — same rule as audit categories.
  A swap that adds an untagged card is a warning, not a rejection (I tag it
  before the next swap).
- Skill workflow: at project start (new or import), Claude proposes the
  deck's custom roles with target ranges from its strategy, the user
  approves, Claude tags the 99. Every tuning report shows the role table. When
  picking cuts/adds, Claude ranks by which roles are short or over.
  Documented in SKILL.md, tuning-loop.md, deckbuilding-hygiene.md.

## Part 2 — walled combat

**Approach chosen (A):** engine default for every deck, overridable per goal.
Rejected: opt-in per goal (easy to forget; old decks silently keep the soft
rule).

- New goal fields with defaults: `walled_from_turn: 4`,
  `menace_evasive_until_turn: 6`. `walled_from_turn: null` turns it off.
- From `walled_from_turn` on, a creature (or animated Treasure) without
  evasion does not attack: it deals no damage, and its `combat_damage` /
  `combat_connect` / own attack triggers don't fire. It stays home.
- Evasion = flying, unblockable, islandwalk (when the deck's evasion check
  says it applies), any granted/team flying or unblockable, and menace only
  through `menace_evasive_until_turn`. Trample, deathtouch, first/double
  strike are not evasion (user's harsher rule; my call on trample).
- Before `walled_from_turn`, the goal's `blockers` bands apply as today.
  Evasive attackers after it also still face the bands where the bands apply
  to evasion today (flying gets through; nothing changes there).
- The `attack` event (fires once per combat) still fires when at least one
  evasive creature attacks.
- Scorecards, goldfish runs and piloted games all use it.

## Re-baselining

Vihaan (v60) and Namor (v17) get re-scored under the new rule; the results go
in their logs as new baselines. Old numbers stay in the logs, marked as the
old rule.

## Left to the builder

Where exactly the walled check lives in `_strikers`/`_declare_attacks`;
how piloted-game JSON exposes walled creatures; test layout (new
`tests/test_walled_combat.py`, `tests/test_roles.py`).
