# Goldfishing a deck

### Goldfish a deck

Goldfishing plays the deck against no opponents and measures four things:
the turns before the commander go to ramp and engines (`setup`), the
commander lands on or before curve (`commander`), the deck does its thing
while holding interaction (`thing`), and how fast it wins (`win`), plus how
it recovers from disruption (`disruption`).

0. **Scan the deck before every goldfish. This is not optional.** A goldfish
   is only as good as the sim's model of each card, and a card the sim gets
   wrong silently skews every number.

   ```bash
   python3 -m mtgpt.cli goldfish-scan --file deck.txt [--goal deck.goal.json]
   ```

   For each card the scan shows its oracle text, what the sim does with it
   (`model`, and whether that comes from its `text`, the `library`, or the
   `goal`), and its entry in the card rules library. Review every name in
   `needs_review` — the cards no earlier deck has reviewed — and record a
   verdict for each:

   ```bash
   python3 -m mtgpt.cli card-rule "Smothering Tithe" --status parsed --note "Treasure per opponent draw, 1/round"
   python3 -m mtgpt.cli card-rule "Blood Artist" --status override --rule '{"on": "creature_dies", "drain": 1}' --note "drain 1 each opponent on any death"
   python3 -m mtgpt.cli card-rule "Swords to Plowshares" --status ignored --note "removal; no target in a goldfish"
   ```

   - `parsed` — the model matches what the card does in a goldfish.
   - `override` — the parser misses it but an engine-override rule
     captures it (the fields under **engine** below). The rule then applies to
     every future deck with that card.
   - `ignored` — it only affects opponents (removal, counters, theft); say so.

   If a card matters and neither the parser nor an override can express it,
   the engine needs a new mechanic: tell the user, propose it, and build it
   test-first (as cascade, Approach, and the land searches were) before
   trusting the numbers. Never run a goldfish over unreviewed cards without
   saying which ones were skipped. The library (`mtgpt/data/card_rules.json`)
   accumulates across decks: a card reviewed once stays reviewed. A goal
   file's own `engine` entry overrides the library for that deck.

1. **Ask the user what a winning state is for this deck, and what the
   commander's "thing" is. Never infer either.** Map the answer onto an
   archetype — `voltron`, `go_wide`, `aristocrats`, `spellslinger`,
   `combo`, `big_mana`, or `custom` — and write `<deck>.goal.json` next to
   the decklist (in a project, the goal lives at `decks/<slug>/goal.json`):

   ```json
   {
     "archetype": "aristocrats",
     "commander_turn": 3,
     "engine": {
       "Blood Artist":  {"on": "creature_dies", "drain": 1},
       "Viscera Seer":  {"sac_outlet": true}
     },
     "win": {"any": [{"opponent_life_lost": 120}, {"cast": "Craterhoof Behemoth"}]},
     "disruption": {"commander_removal": 0.15, "board_wipe": 0.05, "from_turn": 4},
     "opponent_win": {"from_turn": 5, "every": [2, 3], "answers": ["removal", "counterspell", "stax"]}
   }
   ```

   The archetype supplies a default `thing` and `win`; override either.
   `combo` and `custom` have no defaults, and `big_mana` needs its finisher
   named. Show the user the file and confirm it before running. The sim only
   models value — mana, draw, tutors, power — so name the deck's engine
   cards under `engine` with what they do (`on` one of `creature_dies`,
   `creature_etb`, `spell_cast`, `instant_sorcery_cast`, `upkeep`, `attack`;
   effects `drain`, `draw`, `treasure`, `tokens`/`token_power`, `anthem` (number: +N
   power to each creature you control); tags `sac_outlet`, `payoff`, `finisher`;
   `priority` `engine` or `hold`; `alt_cost`, a mana cost such as
   `"{W}{U}{B}{R}{G}"` that any spell may be cast for while this permanent is
   out — Jodah, Fist of Suns — with commander tax still added; `mana` (number)
   with `mana_colors` (e.g. `"WUBRG"`) for a permanent that taps for more than
   its text parses — Bloom Tender, Faeburrow Elder, or Lotus Cobra's landfall as
   a per-turn estimate).
   **Treasure armies** (Vihaan, Goldwaker): `animate_treasures` (power) makes
   Treasures held at main start attack each combat and die as creatures when
   spent after it (firing `creature_dies`); Treasures made during the turn do
   not attack. Every Treasure spent fires `on: "treasure_sacrificed"`; every
   Treasure made and artifact cast fires `on: "artifact_etb"` (Reckless Fireweaver).
   `damage` is life lost by one opponent per trigger (Mayhem Devil), where
   `drain` hits each. `haste_outlaws` lets other outlaws attack the turn they
   enter; `treasure_anthem` (+N to animated Treasures), `shared_animosity`,
   `treasure_extra` (Xorn: +N per creation) and `token_double` (Anointed
   Procession) shape the army. With a death or sacrifice payoff out, the pilot
   sacrifices every Treasure after combat when that wins. The condition
   `{"treasures": N}` counts Treasures held. `extra_combat` (a mana cost)
   buys another combat after this one, untapping your creatures; a creature
   offers it only while attacking (Hellkite Charger). The pilot buys it when a
   trial says it wins or out-damages the Treasures it spends, and Vihaan
   re-animates every Treasure for it, so Pitiless Plunderer loops play out (at
   most 10 extra combats a turn). `treasure_mana: 2` makes Treasures tap for two
   (Goldspan Dragon). Haste is read from the card's keywords and survives an
   override; a team double-strike spell (Akroma's Will) is held as protection
   unless casting it wins the round. `sac_damage` on a `sac_outlet` (Goblin
   Bombardment: 1) is damage per creature sacrificed: it adds reach to the
   lethal sacrifice, and with a Treasure replacer out (Pitiless Plunderer)
   every animated Treasure is flung after the last combat. Events
   `token_created` (per token) and `tokens_created` (once per batch: Kambal)
   fire on Treasure and token creation; `also_on` gives a card a second event
   (Mirkwood Bats). An instant in hand with `extra_combat` is bought in combat,
   never cast in main (Great Train Heist); `combat_treasures` makes a Treasure
   per creature that connects for the rest of that turn. `treasure_per_army`
   on a trigger makes a Treasure per animated Treasure attacking (Orcrist,
   naming Assassin). `draw_once`, `treasure_once`, `mana_once` set a spell's
   one-shot effects when its text parses wrong (Seize the Spotlight). With an
   extra combat on offer, the auto pilot plays the turn out both ways and holds
   its mana when that wins the round or deals 10+ more damage that turn.
   `equip` (a number) adds an Equipment's equip cost to its casting cost, since
   the sim treats it as equipped on arrival (Orcrist, The Reaver Cleaver).
   **Blitz and reanimation** (Henzie "Toolbox" Torre): `blitz_min_mv` (4) on
   a permanent offers `{"blitz": "<name>"}` for creature spells of that mana
   value or more while it is out: haste, sacrificed at the end step, a card
   when it dies (any death). `blitz_discount` takes {1} off per commander cast
   from the command zone. The pilot blitzes unless the creature is `keep`.
   Events `self_etb` and `self_dies` fire only for the card itself (Grave
   Titan's tokens, Seedguide Ash's `lands: 3, land_types: "forest"`);
   `creature_sacrificed` fires per creature sacrificed (blitz end step, sac
   outlets). `reanimate: N` returns your graveyard's biggest creatures — on the
   trigger, or on resolution with no `on` (Reanimate); `reanimate_lesser`
   limits it below the sacrificed creature's mana value (Riveteers Ascendancy);
   `sac_cost` sacrifices your least valuable other creatures first (Victimize).
   `mass_reanimate` is `"living_death"` (the graveyard's creatures back, the
   board buried) or `"bringer"` (the same, sparing itself); either is cast
   only when the graveyard holds more power than the board. `regrow: N`
   returns cards to hand (Timeless Witness). `once_per_turn` limits a trigger
   (Morbid Opportunist) or an `extra_combat` (Karlach: `"{0}"`) to once a
   turn. `min_power` limits a `creature_etb` trigger to creatures of that
   power or more (Garruk's Uprising: 4).
   **Creature types** (Namor the Sub-Mariner): `on: "noncreature_cast"` fires
   for each noncreature spell cast; `tokens_per_blue_pip` makes a token per
   blue symbol in that spell's cost (hybrid counts, {X} and generic do not).
   `token_type` ("Merfolk") types the tokens a card makes; `power_per_type`
   sets a creature's power to the number of creatures you control of that
   type, itself included; `anthem_type` limits `anthem` to that type (Lord of
   Atlantis). Types are read from type lines, so changelings do not count.
   `cast_type` limits a cast trigger to spells of that type (Deeproot
   Waters: "Merfolk"); `subject_type` limits a creature trigger to creatures
   of that type (Kindred Discovery). `on: "combat_damage"` fires once per
   creature that connects (Bident of Thassa). `coat_of_arms` gives each
   creature +1 per other creature sharing a creature type with it.
   `may` makes a trigger's draw optional: it stops at a library of 15
   (Bident of Thassa, Rhystic Study). Combat-damage triggers do not resolve
   on a swing that already won. Within a priority tier the pilot casts
   cheapest first, unless the tier cannot all be paid for this turn: then it
   casts the most expensive card first and fills in with the rest.
   With an `opponent_win` rule, from the round before `from_turn` the last
   answer to a win attempt in hand is not spent on disruption (commander
   removal, a wipe): losing the commander beats losing the game. An answer to
   a win attempt is cast on the opponents' turn from the lands and Treasures
   you left untapped; from that same round the pilot keeps the cheapest held
   answer's mana open (and buys no extra combat that would spend it) unless a
   cast wins now. Short of lethal, the commander or a Treasure animator is
   never sent into a block that kills it. With a Treasure engine out a tutor
   takes a token doubler first; with an army out and no extra-combat source,
   an extra-combat card.
   **Walled combat** (on for every deck): from goal field `walled_from_turn`
   (default 4) on, the table is assumed to have blockers that kill anything
   without evasion, so a creature or animated Treasure without evasion does
   not attack — no damage, no `attack`, `combat_damage` or `combat_connect`
   triggers from it. Evasion is flying, shadow, fear, intimidate, skulk,
   horsemanship, landwalk (islandwalk as below), `unblockable: true` on the
   card's own rule (Invisible Stalker), any granted or team flying/unblockable,
   Merfolk Sovereign's pick, and
   menace only through `menace_evasive_until_turn` (default 6). Trample,
   deathtouch and double strike are not evasion. Before `walled_from_turn`
   the `blockers` bands below apply, and on a turn `clear_blockers` (Inundate)
   resolves the wall is down too. `"walled_from_turn": null` turns it off
   (the user's own goldfish rule is walled, so leave it on unless they ask).
   **Blockers** (goal field `blockers`: a list of bands
   `{"from_turn": 4, "count": [2, 5], "power": 2}`): each round every
   opponent has a rolled number of blockers of that power. Flying and
   unblockable creatures get through; islandwalk gets through everyone with
   `islands_everywhere` (Harbinger of the Seas) out, otherwise only the blue
   opponent until it has taken 40. Opponents block the biggest ground
   attackers: a blocked attacker deals no damage and dies if the blocker's
   power is at least its own. Ground creatures that would die stay home unless
   the swing is lethal or survivors use up the blockers. Evasion fields:
   `team_flying` (Levitation), `team_unblockable` (Deepchannel Mentor),
   `unblockable_power` (Tetsuko: 1), `grants_islandwalk` (a type; Lord of
   Atlantis), `unblockable_one` (a type; Merfolk Sovereign), `token_flying`
   (Talrand). Flying and islandwalk keywords are read from the card.
   Animated Treasures are blocked like any attacker (3/3 Construct Assassin
   artifact creatures). Opponents spend each blocker where it stops the most
   damage; the pilot sends everything when that wins or when the extra damage
   is at least the power lost to blocks, otherwise only what survives a block.
   Menace, Trample, Deathtouch, First strike and Double strike keywords are read
   from the card; `grants_flying`, `grants_menace`, `grants_trample`,
   `grants_deathtouch`, `grants_double_strike` grant them, naming who gets them:
   `"creature"`, `"artifact"` (animated Treasures included) or a creature type
   (`"Assassin"` reaches Treasures). Menace needs two blockers; trample carries
   the excess over blockers' toughness (their power; 1 each with deathtouch);
   double strike hits twice and its first-strike hit kills blockers it can.
   `on: "combat_connect"` fires once per combat in which anything connects
   ("whenever one or more creatures you control deal combat damage to a player").
   `wheel: true` (Wheel of Fortune) discards your hand, draws seven, and fires
   `opponent_draw` 21 times; Smothering Tithe listens with `also_on:
   "opponent_draw"` (no one pays during a wheel). A wheel is cast only with an
   `opponent_draw` payoff out or two or fewer other cards in hand.
   `wheel_treasure`/`wheel_draw` pay on each wheel (Smuggler's Share: 3 and 3).
   `self_combat` limits a `combat_damage` trigger to the creature's own damage
   (Ragavan). `attack_treasure_damage` deals damage equal to your Treasures when
   that creature attacks (Smaug). `shields_attackers` (a scope, as for grants)
   prevents combat damage to those attackers, so blocks never kill them (Losheel).
   `extra_combat_hit` offers an `extra_combat` only after something connected (with `extra_combat_sac`, an animated Treasure),
   and `extra_combat_sac` pays it by sacrificing an animated Treasure (Breath of
   Fury, which loops with a Treasure replacer like Pitiless Plunderer).
   A held answer spent on an opponent's win attempt counts as cast then: its
   cast triggers resolve, and the tokens they make can attack on your turn.
   `reanimated_haste` (Chainer) gives haste to creatures that enter not cast
   from hand; `etb_haste` (Enduring Courage) to every other creature that
   enters; `mill: N` mills before reanimating (Incarnation Technique); `graveyard_haste` (Anger) gives your creatures haste from the
   graveyard; `graveyard_cast` (Chainer) offers `{"graveyard_cast": "<name>"}`
   once a turn, discarding a card (the biggest creature first), blitzed when
   it can be. A reanimation spell is offered only with a target. In a `battlefield` condition, a
   list of alternatives keeps only the cards the deck has (so a swap may cut
   one); a bare card name, or a list with none in the deck, is an error. Engine names must be in the deck: a `GoalError`
   names the field and value at fault. An override replaces the card's parsed
   effect, so restate anything from its text you still want (a Phyrexian Arena
   override with only a `drain` no longer draws).
2. **Ask which mode to run, every time; never pick for the user:**
   - **Auto** — 1000 heuristic games; the statistics that drive tuning.

     ```bash
     python3 -m mtgpt.cli goldfish --file deck.txt --goal deck.goal.json
     ```

   - **Pilot** — you play N games (default 3) — `--game 0`, `--game 1`, `--game 2`
     of the same `--seed`, each with its own `--out` file — turn by turn and
     narrate each turn's choices:

     ```bash
     python3 -m mtgpt.cli goldfish-new  --file deck.txt --goal deck.goal.json --seed 1 --game 0 --out game0.json
     python3 -m mtgpt.cli goldfish-step --state game0.json --action '{"play_land": "Forest"}'
     python3 -m mtgpt.cli goldfish-step --state game0.json --action '{"cast": "Sol Ring"}'
     python3 -m mtgpt.cli goldfish-step --state game0.json --action '{"pass": true}'
     ```

     Choose only from the view's `legal_actions`; a tutor waits for
     `{"tutor": "<name>"}`, and Enter the Infinite for `{"put_back": "<name>"}`
     (the card put on top of your library). The view's `mana_available` is mana you can spend
     right now, while the `{"mana_available": N}` condition counts the board's
     per-turn production plus Treasures. **Never open the state file** — it holds the
     library order, which a player would not know. Read the view.
   - **Both** — auto first, then pilot games `--game 0..N-1` of the same
     `--seed`: pilot game I is dealt exactly as auto game I (same shuffle and
     disruption dice), so report each pilot game's checkpoint turns next to the
     auto distribution and say where your line beat or lost to the heuristic's on
     the same deal.
3. Name the weakest block — setup, commander, thing, or win — and say what
   it means for how the deck plays. Surface `notes.unmodeled`: those cards'
   text did nothing in the sim, so offer an `engine` override for any that
   matter. Check `notes.goal_warnings`: each names a `count` in the goal no
   card in the deck can meet, so fix the goal before reading the numbers.
4. Find candidates with `suggest`, `search`, and `classify` — never from
   memory — and swap them into a copy of the list.
5. Re-run in the same mode. For auto, compare on matched seeds:

   ```bash
   python3 -m mtgpt.cli goldfish-compare --file deck.txt --file deck-v2.txt --goal deck.goal.json
   ```

   For pilot, replay the same `--seed` and `--game` numbers against the new list.
6. Report the differences and keep or revert the swap. Later iterations
   reuse the user's mode unless they ask to change it.

For a fast table (bracket 4 High-Power and up) add `opponent_win`: from that round on an
opponent tries to win each round, and you lose unless you hold removal or a
counterspell (spent) or have a stax piece out. Read `opponent_win` and
`win.win_by_round` in the report.

Drawing from an empty library loses: the report's `loss` block gives the loss
rate, the rounds, and the reason (`decked`). Enter the Infinite draws the whole
library; the auto pilot casts it only when its look-ahead — playing out the rest
of the round, extra turns included, with the mana left — ends in a win, and puts
back a Nexus of Fate if it holds one. Give Omniscience `"alt_cost": "{0}"` so its
free casting is modeled.

Extra turns are full turns (untap, draw, land drop, main, combat) that keep the
table-turn number: every turn count in the report is a full round of the table,
so a win on an extra turn is credited to the round its spell was cast in. No
disruption is rolled on an extra turn. In pilot mode the view's `extra_turn` says
when you are in one.

Goldfish numbers are optimistic by construction: no opponent, no blockers,
no interaction but the disruption dice. Say so, and use them to compare
versions of a deck, not to predict real games. Instant and sorcery
interaction is held, never cast, by the auto pilot; `thing.interaction_while_online`
and `covered_rate` are how much of it you are holding while the plan is live.
Interaction permanents (Equipment, Lightning Greaves, Mother of Runes) are cast,
and on the battlefield they protect the commander from removal.

## Target round

A goal may set `"target_round"` (a whole number of rounds). The scorecard's
primary metric is wins by that round; without it the bracket default applies:
WotC's "around N turns of setup" (December 2026): bracket 1 → 9, 2 → 8,
3 → 7, 4 → 5, 5 → 3 (Unlimited states none). These changed on 2026-12-29 (they were
7/7/5/4/3): a project whose goal relies on the default must re-baseline its scorecard
(`project best ... --primary`) before comparing to older numbers.
