# Commander brackets

WotC's bracket system describes what a deck is trying to do, so players can
match expectations before shuffling. mtgpt follows the **Commander Brackets
Beta update of December 14, 2026**
(<https://magic.wizards.com/en/news/announcements/commander-brackets-beta-update-december-14-2026>).
The machine-readable rules are in `mtgpt/brackets.py` (`RULES`); this table
mirrors it exactly. Revisit both at each panel check-in (2027: March 8,
June 21, October 4, December 13).

| Bracket | Name | Setup turns | Game Changers max | Of them, Permanent Fast Mana | Mass land denial | Extra turns | Two-card combos |
|---|---|---|---|---|---|---|---|
| 1 | Exhibition | ~9 | 0 | — | excluded | at most 1 card (warned) | excluded |
| 2 | Battlecruiser | ~8 | 0 | — | excluded | at most 1 card (warned) | excluded |
| 3 | Clash | ~7 | 3 | 0 | excluded | at most 1 card (warned) | excluded |
| 4 | High-Power | ~5 | 6 | 3 | excluded | unrestricted | allowed |
| 5 | Unlimited | — | unrestricted | unrestricted | allowed | unrestricted | allowed |

Errors (fail `compliant`): too many Game Changers (`game_changers`), too many
Permanent Fast Mana Game Changers (`fast_mana`), mass land denial where
excluded (`mass_land_denial`), and a two-card infinite combo where excluded
(`two_card_combo`).

Warnings (do not fail `compliant`): more than one extra-turn card at brackets
1–3 (`extra_turns`). WotC's test is "do you intend to take more than one
additional turn?"; a single Time Warp is fine, and its heuristic is one
extra-turn card per deck. Intent can't be read from a list, so it warns.

**Tutors** are counted (`tutor_count`) but never flagged: the December 2026
brackets carry no tutor guidance.

**Two-card combos** cover what a deck is *built to do*. A combo you can only
assemble with an opponent's card is not barred; one that slipped into your
own deck by accident should be cut, or at least not used to win, at
brackets 1–3. The old bracket 3 "late-game / before turn six" allowance is gone.

**Sol Ring:** every Commander deck gets one; it is neither a Game Changer nor
Permanent Fast Mana.

**Default target round** for the scorecard is the bracket's setup turns
(`scorecard.DEFAULT_TARGET_ROUND`: 9, 8, 7, 5, 3; Unlimited states none).

## The Game Changers list

Maintained by WotC and revised over time, so mtgpt fetches it from Scryfall's
`is:gamechanger` rather than hardcoding it. Since December 2026 it has 59
cards in five categories (Disruption, Tutors, Resource Advantage, Permanent
Fast Mana, Combo Pieces). The categories are not on Scryfall, so the
**Permanent Fast Mana** names are hardcoded in `brackets.PERMANENT_FAST_MANA`:

Ancient Tomb, Chrome Mox, Gaea's Cradle, Gemstone Caverns, Grim Monolith,
Lion's Eye Diamond, Mana Vault, Mishra's Workshop, Mox Amber, Mox Diamond,
Mox Opal, Serra's Sanctum.

Update that set whenever WotC revises the category. `suggest` respects both
the Game Changer budget and the fast-mana budget.

## What mtgpt checks, and what it does not

Checked from card data alone (via `mtgpt bracket` / `mtgpt report`):

- Game Changer count (`game_changers`) and fast-mana count (`fast_mana`)
- Mass land denial (`mass_land_denial`), from the `MASS_LAND_DENIAL` function tag
- Extra-turn card count (`extra_turns`) — a count, which approximates
  "intent to take multiple extra turns", not a detection of it
- Tutor count (`tutor_count`, reported only), with land fetches excluded

Not checked unless `report --combos` is passed:

- **Two-card infinite combos.** This needs Commander Spellbook data. Without
  `--combos`, every `bracket`/`report` call lists
  `"Two-card infinite combo detection requires Commander Spellbook (not
  supplied)."` in `deferred_checks`. A deck that passes at brackets 1–3
  without `--combos` may still be running an infinite combo, which is an
  error there.
- **Repeatable extra turns.** Counting extra-turn cards is always a proxy;
  `deferred_checks` names this gap (`EXTRA_TURN_APPROXIMATION`) in every report.

Say so when reporting a verdict. A bracket claim that hides a skipped rule is
worse than no claim.
