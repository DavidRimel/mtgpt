# Moxfield tag sync and role-based cuts — design (addendum)

Date: 2026-12-03. Size: small. Extends 2026-12-03-roles-and-walled-combat-design.md.

## Why
The user tags every card in Moxfield with one or more deck roles and cuts the
cards that serve only one. The tool should use those tags, not a second set.

## Approach (user chose: sync with Moxfield)
Rejected: local-only tags (duplicates the user's work in Moxfield).

- **Import:** `project tags-import <slug> --file <list>` reads a Moxfield-format
  list whose lines carry `#tag #tag two` after the card, and writes the tags
  into `decks/<slug>/roles.json` `cards` (a card in the file replaces its
  tags; others are kept). Tag names are the user's, spelling included. A new
  tag name becomes a role with `"target": null` — counted, not floored —
  until targets are agreed. Claude builds the list from Moxfield's
  `authorTags` (api2 v3 deck JSON) in Chrome, or the user pastes an export.
- **Per-card table:** `project roles` adds `per_card`: each deck card, its
  roles (hand tags plus automatic standard roles), and the count, fewest
  first; `holds` names any role the card keeps at or below its minimum.
  Cuts come from the fewest-role cards that hold nothing; sim `card_impact`
  breaks ties.
- **Export:** `project export <slug> [--version vN]` prints the list in
  Moxfield format with each card's custom tags (`1 Sol Ring #ramp`), for
  paste-import. The exact Moxfield tag syntax is verified on a private
  throwaway deck, with the user's OK, before relying on it.
- **Walled decisions:** extra-combat pricing and the extra-combat tutor pick
  count the Treasure army only when it gets past the wall (evasion).
