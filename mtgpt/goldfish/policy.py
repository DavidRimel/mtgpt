# mtgpt/goldfish/policy.py
"""The heuristic pilot: a fixed priority order, so runs are repeatable.

The order is the user's: ramp, then the commander, then the commander's thing,
then card flow, then everything else — except that from the commander's curve
turn on, the commander comes before ramp. Instant and sorcery interaction is never
cast; it is held and counted, and disruption spends protection when it lands.
Interaction permanents (Equipment, Lightning Greaves, Mother of Runes) are cast,
and protect the commander from the battlefield. An MDFC whose spell face the
sim cannot model is kept as a land drop unless the goal names it. With an
extra combat on offer (Aggravated Assault, Great Train Heist), the pilot plays
the turn out both ways and holds its mana when that wins or deals clearly more. Because the order is
fixed, two versions of a deck played on the same seeds differ only by their
cards, which is what makes a before/after comparison mean something.
"""

from __future__ import annotations

from ..goal import condition_names
from .engine import (GameState, Permanent, _alt_costs, _units, adds_modes_only, alt_cost_payable, answer_reserve, evaluate, army_gets_through, apply, available_mana, can_attack, devotion_to_blue, find_card,
                     legal_actions, production, removal_engines, spell_builds_board, win_label)
from .mana import parse_cost, plan_payment

RAMP, COMMANDER, ENGINE, VALUE, OTHER = range(5)
#: Ranks below every tier: a `hold` card cast because it wins this turn.
_WINS_NOW = -1
#: Damage holding mana for an extra combat must add over casting, this turn,
#: before the pilot holds: what casting builds pays off on later turns.
HOLD_MARGIN = 10
#: From its curve turn on, the commander outranks ramp: ramp exists to cast the
#: commander sooner, so spending the curve turn on ramp instead defeats it.
_COMMANDER_ON_CURVE = -0.5
#: The permanent that completes the thing outranks everything but a win, and
#: is cast even into the mana kept up for a held answer: the engine is the plan.
_COMPLETES_THING = -0.75


def choose(state: GameState) -> dict:
    """The action the heuristic takes in this state."""
    legal = legal_actions(state)
    if state.pending_put_back:
        return _put_back_choice(state)
    if state.pending_tutor is not None:
        return _tutor_choice(state, legal)
    lands = [a for a in legal if "play_land" in a]
    if lands:
        return _pick_land(state, lands)

    # Thassa's Oracle wins on the spot when devotion covers the library — a
    # direct check, so it also works inside a look-ahead.
    for action in legal:
        if "cast" in action:
            idx = _castable_index(state, action["cast"])
            card = state.cards[idx]
            if card.effect.thoracle and (devotion_to_blue(state) + sum(
                    1 for pip in parse_cost(card.mana_cost)[1] if "U" in pip)) >= len(state.library):
                return action

    # Transmute for a missing draw-out win card (Lab Maniac, Thassa's Oracle).
    # Not while the commander can be cast instead.
    commander_castable = any("cast" in a and state.cards[_castable_index(state, a["cast"])].is_commander
                             for a in legal)
    if not state.looking_ahead and not commander_castable:
        missing = _draw_out_missing(state)
        for action in legal:
            if "transmute" in action:
                mv = state.cards[find_card(state, action["transmute"], state.hand)].mana_value
                if any(state.cards[find_card(state, n, state.library)].mana_value == mv for n in missing):
                    return action

    # Win now if a card the win condition names would do it: no ramp first.
    if not state.looking_ahead:
        win_names = set(condition_names(state.goal.win))
        for action in legal:
            if "cast" in action and action["cast"] in win_names and _wins_if_cast(state, action):
                return action

    if not state.looking_ahead and _hold_for_extra_combat(state, legal):
        return {"pass": True}

    # Overload a finisher (Cyclonic Rift) when the walls hold back attackers.
    if not state.looking_ahead:
        for action in legal:
            if "overload" in action and _overload_worth_it(state, action["overload"]):
                return action

    # Double strike for the team (Akroma's Will) is held as protection unless
    # casting it wins this round.
    if not state.looking_ahead:
        for action in legal:
            if "cast" in action and state.cards[_castable_index(state, action["cast"])].effect.double_strike \
                    and _wins_if_cast(state, action):
                return action

    # A creature that can be blitzed is blitzed — haste, a swing, a card when it
    # dies — unless the goal marks it worth keeping.
    blitzable = {a["blitz"] for a in legal if "blitz" in a}
    reserve = 0 if state.looking_ahead else answer_reserve(state)
    options = []
    for action in legal:
        kind = next((k for k in _CASTS if k in action), None)
        if kind is None:
            continue
        name = action[kind]
        idx = (find_card(state, name, state.graveyard) if kind in ("graveyard_cast", "flashback")
               else _castable_index(state, name))
        keep = _keep(state, idx)
        if (kind == "cast" and name in blitzable and not keep) or (kind == "blitz" and keep):
            continue
        if state.cards[idx].is_commander and _hold_commander_for_kill(state, idx):
            continue
        if not _mass_reanimate_worth_it(state, idx):
            continue
        rank = tier(state, idx)
        if rank is None and kind == "cast" and _fuel(state, idx):
            rank = OTHER
        if (state.spell_engine and reserve and rank not in (None, "hold")
                and not _answer_survives(state, action)):
            continue  # a prowess deck never taps below its answer, colors included
        if rank not in (None, "hold", RAMP) and _hold_for_attackers(state, idx):
            continue
        if rank not in (None, "hold") and kind == "cast" and _completes_thing(state, idx):
            options.append((_COMPLETES_THING, state.cards[idx].mana_value, name, kind, action))
            continue
        if (rank not in (None, "hold") and reserve
                and _cost(state, idx) > available_mana(state) - reserve):
            continue  # keep mana up for the held answer
        if rank == "hold":
            # A look-ahead never nests another: inside one, held cards stay held.
            if not state.looking_ahead and _wins_if_cast(state, action):
                options.append((_WINS_NOW, 0.0, name, kind, action))
            continue
        if rank is not None:
            options.append((rank, state.cards[idx].mana_value, name, kind, action))
    if options:
        best = min(options)
        tier_options = [o for o in options if o[0] == best[0]]
        # When the tier cannot all be paid for this turn, cheapest-first strands
        # its big card: spend on the biggest first, then fill with the rest.
        if best[0] != _WINS_NOW and sum(o[1] for o in tier_options) > available_mana(state):
            return min(tier_options, key=lambda o: (-o[1], o[2]))[-1]
        return best[-1]
    return {"pass": True}


#: Below this many lands on the battlefield, a cantrip is cast to dig for more.
_DIG_BELOW_LANDS = 3


def _hold_for_attackers(state: GameState, idx: int) -> bool:
    """In a prowess deck, keep a noncreature spell for a turn when it pumps or
    frees an attacker: hold it while nothing can attack, unless a spell-triggered
    token or Treasure maker is out, or the deck is short on lands and it digs."""
    card = state.cards[idx]
    if not state.spell_engine or card.is_creature or card.is_commander or card.is_land:
        return False
    if any(can_attack(state, p) for p in state.battlefield) or spell_builds_board(state):
        return False
    lands = sum(1 for p in state.battlefield if p.is_land)
    digs = bool(card.effect.draw_once or card.effect.tutor)
    return not (digs and lands < _DIG_BELOW_LANDS)


#: Lands on the battlefield before an MDFC's spell face is worth more than its land.
_MDFC_SPELL_AT_LANDS = 5


def _answer_survives(state: GameState, action: dict) -> bool:
    """After this action, could a held answer to a win attempt still be cast,
    from untapped mana (colors counted) or its alternate cost?"""
    after = apply(state, action)
    after.looking_ahead = True
    rule = after.goal.opponent_win
    kinds = ({"removal", "sweeper"} if "removal" in rule.answers else set()) | (
        {"counterspell"} if "counterspell" in rule.answers else set())
    units = _units(after)
    return any(alt_cost_payable(after, i)
               or plan_payment(units, *parse_cost(after.cards[i].mana_cost)) is not None
               for i in after.hand if after.cards[i].effect.held & kinds)


#: Ground attackers the walls must be holding back before an overload is worth it.
_OVERLOAD_MIN_ATTACKERS = 2


def _overload_worth_it(state: GameState, name: str) -> bool:
    """Bounce the blockers when the table is walled, at least two ground
    attackers are ready, and an answer to a near win attempt stays in hand."""
    from .engine import _walled
    if not _walled(state):
        return False
    ready = [p for p in state.battlefield if can_attack(state, p)
             and not (p.flying or (p.card is not None and state.cards[p.card].effect.flying))]
    if len(ready) < _OVERLOAD_MIN_ATTACKERS:
        return False
    rule = state.goal.opponent_win
    if rule is not None and state.turn >= rule.from_turn - 1:
        kinds = ({"removal", "sweeper"} if "removal" in rule.answers else set()) | (
            {"counterspell"} if "counterspell" in rule.answers else set())
        idx = find_card(state, name, state.hand)
        if not any(i != idx and state.cards[i].effect.held & kinds for i in state.hand):
            return False
    return True


def _fuel(state: GameState, idx: int) -> bool:
    """In a prowess deck, a card the pilot otherwise never casts is cast on its
    own turn for the trigger when a creature can attack: held removal (Bolt a
    blocker, as a player would), keeping the last answer to a near win attempt;
    and an MDFC's spell face once this turn's land is down and lands are plenty."""
    card = state.cards[idx]
    if not state.spell_engine or card.is_creature or card.is_commander:
        return False
    if not any(can_attack(state, p) for p in state.battlefield):
        return False
    held = card.effect.held
    if card.is_mdfc_land and not held:
        lands = sum(1 for p in state.battlefield if p.is_land)
        return state.lands_played >= 1 and lands >= _MDFC_SPELL_AT_LANDS
    removal_only = held <= {"removal"} or (held <= {"removal", "sweeper"} and card.effect.spares_you)
    if not held or not removal_only:
        return False
    rule = state.goal.opponent_win
    if rule is not None and "removal" in rule.answers and state.turn >= rule.from_turn - 1:
        kinds = {"removal", "sweeper"} | ({"counterspell"} if "counterspell" in rule.answers else set())
        if not any(i != idx and state.cards[i].effect.held & kinds for i in state.hand):
            return False
    return True


def _completes_thing(state: GameState, idx: int) -> bool:
    """Would this permanent, on the battlefield, bring the thing online now?"""
    card = state.cards[idx]
    if not card.is_permanent or card.is_commander or evaluate(state, state.goal.thing):
        return False
    probe = Permanent(card=idx, name=card.name, power=card.effect.power,
                      is_creature=card.is_creature, entered=state.turn_index)
    state.battlefield.append(probe)
    try:
        return evaluate(state, state.goal.thing)
    finally:
        state.battlefield.remove(probe)


def _cost(state: GameState, idx: int) -> int:
    """Mana a card costs to cast now, commander tax included."""
    card = state.cards[idx]
    generic, pips = parse_cost(card.mana_cost)
    return generic + len(pips) + state.tax.get(idx, 0)


#: Actions that cast a card.
_CASTS = ("cast", "blitz", "graveyard_cast", "flashback")


def _keep(state: GameState, idx: int) -> bool:
    spec = state.goal.engine_for(state.cards[idx].name)
    return spec is not None and spec.keep


def _mass_reanimate_worth_it(state: GameState, idx: int) -> bool:
    """Living Death and Bringer of the Last Gift bury the board for the
    graveyard's creatures: cast one only when the graveyard holds more power
    than the board."""
    spec = state.goal.engine_for(state.cards[idx].name)
    if spec is None or not spec.mass_reanimate:
        return True
    returning = sum(state.cards[i].effect.power for i in state.graveyard if state.cards[i].is_creature)
    buried = sum(p.power for p in state.battlefield if p.is_creature)
    return returning > buried


def tier(state: GameState, idx: int):
    """The card's cast priority: an int tier, "hold", or None (never cast)."""
    card = state.cards[idx]
    spec = state.goal.engine_for(card.name)
    if spec is not None and spec.priority == "hold":
        return "hold"
    # Drawing the whole library (Enter the Infinite) decks you two turns later
    # unless the round it is cast in wins, so it is cast only when it does.
    if card.effect.draw_library or card.effect.exile_library or card.effect.thoracle:
        return "hold"
    if card.is_commander:
        return _COMMANDER_ON_CURVE if state.turn >= state.goal.commander_turn else COMMANDER
    # An overload-only rule adds a finisher mode; it doesn't make the card an engine piece.
    named = (spec is not None and not (spec.overload and adds_modes_only(spec))
             ) or card.name in _plan_names(state)
    if not named and card.effect.held and not card.is_permanent:
        return None
    if spec is not None and spec.extra_combat and not card.is_permanent:
        return None  # a combat instant (Great Train Heist): bought in combat, not cast in main
    if not named and card.is_mdfc_land and card.unmodeled:
        return None
    if card.effect.is_ramp:
        return RAMP
    if named:
        return ENGINE
    if card.effect.held:
        is_attachment = any(t in card.type_line for t in ("Equipment", "Aura"))
        return ENGINE if is_attachment and state.goal.archetype == "voltron" else OTHER
    if card.effect.draw_once or card.effect.draw_per_turn or card.effect.tutor:
        return VALUE
    return OTHER


def _plan_names(state: GameState) -> tuple[str, ...]:
    return condition_names(state.goal.thing) + condition_names(state.goal.win)


def _castable_index(state: GameState, name: str) -> int:
    idx = find_card(state, name, state.hand)
    return idx if idx is not None else find_card(state, name, state.command_zone)


def _wins_if_cast(state: GameState, action: dict) -> bool:
    """Look ahead: cast this, play out the rest of the round with the policy —
    the turn and any extra turns it brings — and report whether the round
    ends in a win. Cached per turn and board, since choose() asks again after
    every action while the card stays castable."""
    key = (state.turn_index, next(iter(action.values())), available_mana(state), len(state.hand),
           len(state.battlefield), state.lands_played)
    if key in state.lookahead_cache:
        return state.lookahead_cache[key]
    after = apply(state, action)
    after.looking_ahead = True
    while not after.over and after.turn == state.turn:
        apply(after, choose(after), in_place=True)
    wins = after.checkpoints["win"] == state.turn
    state.lookahead_cache[key] = wins
    return wins


def _extra_combat_on_offer(state: GameState) -> bool:
    """An extra combat could be bought this turn: a permanent that offers one
    (Aggravated Assault, Hellkite Charger) or a combat instant in hand."""
    on_board = any(p.card is not None and (spec := state.goal.engine_for(state.cards[p.card].name))
                   and spec.extra_combat for p in state.battlefield)
    in_hand = any((spec := state.goal.engine_for(state.cards[i].name)) and spec.extra_combat
                  and not state.cards[i].is_permanent for i in state.hand)
    return on_board or in_hand


def _hold_for_extra_combat(state: GameState, legal: list[dict]) -> bool:
    """Play the rest of the turn both ways — casting as usual, or passing with
    the mana up for an extra combat — and hold when holding wins the round, or
    deals HOLD_MARGIN more damage this turn. Cached per turn and board."""
    if not any("cast" in a for a in legal) or not _extra_combat_on_offer(state):
        return False
    key = ("hold", state.turn_index, available_mana(state), len(state.hand),
           len(state.battlefield), state.lands_played)
    if key in state.lookahead_cache:
        return state.lookahead_cache[key]
    cast = apply(state, choose_without_holding(state))
    cast.looking_ahead = True
    while not cast.over and cast.turn == state.turn:
        apply(cast, choose(cast), in_place=True)
    held = apply(state, {"pass": True})
    turn = state.turn
    held_wins = held.checkpoints["win"] == turn
    cast_wins = cast.checkpoints["win"] == turn
    hold = (held_wins and not cast_wins) or (not cast_wins and held.opponent_life_lost
                                            - cast.opponent_life_lost >= HOLD_MARGIN)
    state.lookahead_cache[key] = hold
    return hold


def choose_without_holding(state: GameState) -> dict:
    """The action choose() would take if holding for an extra combat were off."""
    was = state.looking_ahead
    state.looking_ahead = True
    try:
        return choose(state)
    finally:
        state.looking_ahead = was


def _hold_commander_for_kill(state: GameState, cmd: int) -> bool:
    """Hold the commander a turn when it can't win the turn it lands but can
    next turn alongside a finisher already in hand — so it never sits exposed
    to a round of removal. Only when removal is a risk."""
    if state.looking_ahead:
        return False
    d = state.goal.disruption
    if not state.disruption or d is None or d.commander_removal <= 0:
        return False
    win_names = set(condition_names(state.goal.win))
    finishers = [i for i in state.hand if state.cards[i].name in win_names]
    if not finishers:
        return False
    alt = state.cards[cmd].effect.alt_cost
    alt_size = sum(parse_cost(alt)[0:1]) + len(parse_cost(alt)[1]) if alt else None
    cheapest = min(state.cards[i].mana_value if alt_size is None else min(state.cards[i].mana_value, alt_size)
                   for i in finishers)
    need = state.cards[cmd].mana_value + state.tax.get(cmd, 0) + cheapest
    if available_mana(state) >= need:
        return False  # it can win this turn: cast it
    next_turn = production(state) + state.treasures + (1 if any(state.cards[i].is_land for i in state.hand) else 0)
    return next_turn >= need


def _multipliers(state: GameState, offered: set) -> list[str]:
    """With a Treasure engine out, a token doubler multiplies it; with an army
    out and no extra-combat source, an extra combat swings it again."""
    def spec_of(name):
        return state.goal.engine_for(name)

    board = [spec_of(p.name) for p in state.battlefield if p.card is not None]
    board = [b for b in board if b is not None]
    names = sorted(n for n in offered if n is not None and spec_of(n) is not None)
    out = []
    if any(b.treasure and b.on is not None for b in board):
        out += [n for n in names if spec_of(n).token_double or spec_of(n).treasure_extra]
    animated = any(b.animate_treasures for b in board)
    if (animated and state.treasures >= 3 and not any(b.extra_combat for b in board)
            and army_gets_through(state, state.turn)):
        out += [n for n in names if spec_of(n).extra_combat]
    return out


_ARMY_SCOPES = ("creature", "artifact", "Assassin", "Construct")


def _evasion_needed(state: GameState, offered: set) -> list[str]:
    """With a Treasure army out that a walled table stops, a tutor finds team
    evasion that reaches it (team flying or unblockable, or flying granted to
    artifacts or creatures) — the army is the deck's damage."""
    board = [state.goal.engine_for(p.name) for p in state.battlefield if p.card is not None]
    if not any(b is not None and b.animate_treasures for b in board) or state.treasures < 3:
        return []
    if army_gets_through(state, state.turn):
        return []

    def lifts(name):
        spec = state.goal.engine_for(name)
        return spec is not None and (spec.team_flying or spec.team_unblockable
                                     or spec.grants_flying in _ARMY_SCOPES)
    return sorted(n for n in offered if n is not None and lifts(n))


def _answer_needed(state: GameState, offered: set) -> list[str]:
    """With an opponent's win attempt due by next round and no answer held, a
    tutor finds one first — free answers before ones that cost mana."""
    rule = state.goal.opponent_win
    if rule is None or not any(state.turn <= r <= state.turn + 1 for r in state.attempt_rounds):
        return []
    kinds = set()
    if "removal" in rule.answers:
        kinds |= {"removal", "sweeper"}
    if "counterspell" in rule.answers:
        kinds.add("counterspell")
    if any(state.cards[i].effect.held & kinds for i in state.hand):
        return []
    if "removal" in rule.answers and removal_engines(state):
        return []
    answers = [i for i in state.library if state.cards[i].effect.held & kinds
               and state.cards[i].name in offered]
    return [state.cards[i].name for i in sorted(answers, key=lambda i: (state.cards[i].mana_value,
                                                                      state.cards[i].name))]


def _combo_halves(state: GameState) -> list[str]:
    """The missing half of a Thassa's Oracle combo whose other half is in hand
    or on the battlefield: a tutor completes the win before anything else."""
    zones = list(state.hand) + [p.card for p in state.battlefield if p.card is not None]
    have_oracle = any(state.cards[i].effect.thoracle for i in zones)
    have_exile = any(state.cards[i].effect.exile_library for i in zones)
    if have_oracle == have_exile:
        return []
    want = (lambda c: c.effect.exile_library) if have_oracle else (lambda c: c.effect.thoracle)
    return sorted({state.cards[i].name for i in state.library if want(state.cards[i])})


def _closest_combo(state: GameState, offered: set) -> list[str]:
    """The missing pieces of the battlefield combo nearest completion that a
    tutor can find, cheapest first. A piece in hand or the command zone counts
    as found; a combo already on the battlefield needs nothing."""
    have = ({p.name for p in state.battlefield}
            | {state.cards[i].name for i in state.hand + state.command_zone})
    best: tuple[int, list[str]] | None = None
    for cond in _battlefield_conditions(state.goal.win):
        missing = [slot for slot in cond.slots if not any(n in have for n in slot)]
        findable = [n for slot in missing for n in slot if n in offered]
        if not missing or not findable:
            continue
        if best is None or len(missing) < best[0]:
            best = (len(missing), findable)
    if best is None:
        return []

    def cost(name):
        idx = find_card(state, name, state.library)
        return (state.cards[idx].mana_value, name)

    return sorted(best[1], key=cost)


def _battlefield_conditions(cond):
    if cond.kind == "battlefield":
        yield cond
    for child in cond.children:
        yield from _battlefield_conditions(child)


def _put_back_choice(state: GameState) -> dict:
    """After Enter the Infinite: put back a self-shuffling extra turn (Nexus
    of Fate) to keep the loop going, else a land, else the least needed card."""
    def score(idx):
        card = state.cards[idx]
        if card.effect.shuffle_self and card.effect.extra_turns:
            return (0, 0, card.name)
        if card.is_land:
            return (1, 0, card.name)
        rank = tier(state, idx)
        rank = OTHER + 1 if rank in (None, "hold") else rank
        return (2, -rank, card.name)

    return {"put_back": state.cards[min(state.hand, key=score)].name}


def _pick_land(state: GameState, lands: list[dict]) -> dict:
    """A tapped land on a turn it costs nothing, otherwise an untapped one.

    When the hand holds both, each is tried on a copy of the game and the turn
    is played out: the tapped land goes down whenever it spends as much mana as
    the untapped one would, so the untapped land is saved for a turn that needs
    it. Within each kind, a land adding a missing color comes first. An MDFC is
    played as a land only when nothing else is. Holding up instant-speed mana
    does not count, because the sim's disruption answers cost nothing.
    """
    have = {c for p in state.battlefield if p.is_land and p.card is not None
            for c in state.cards[p.card].effect.land_colors}

    def card_of(action):
        return state.cards[find_card(state, action["play_land"], state.hand)]

    def score(action):
        card = card_of(action)
        new_colors = len(card.effect.land_colors - have)
        return (card.is_mdfc_land, card.effect.enters_tapped, -new_colors, card.name)

    ranked = sorted(lands, key=score)
    plain = [a for a in ranked if not card_of(a).is_mdfc_land]
    untapped = [a for a in plain if not card_of(a).effect.enters_tapped]
    tapped = [a for a in plain if card_of(a).effect.enters_tapped]
    if untapped and tapped and (
            not _anything_affordable(state)
            or _spend_after(state, tapped[0]) >= _spend_after(state, untapped[0])):
        return tapped[0]
    return ranked[0]


def _anything_affordable(state: GameState) -> bool:
    """Could one more untapped mana pay for anything? A shortcut past the
    look-ahead: when no card costs that little, the tapped land is free."""
    budget = available_mana(state) + 1
    alt = min((sum(1 for _ in parse_cost(c)[1]) + parse_cost(c)[0] for c in _alt_costs(state)),
              default=None)

    def cost(i):
        printed = state.cards[i].mana_value
        return (printed if alt is None else min(printed, alt)) + state.tax.get(i, 0)

    return any(not state.cards[i].is_land and cost(i) <= budget
               for i in state.hand + state.command_zone)


def _spend_after(state: GameState, land: dict) -> int:
    """Mana the policy spends this turn if it plays `land` now (on a copy)."""
    after = apply(state, land)
    while True:
        action = choose(after)
        if "pass" in action:
            return sum(after.spent_this_turn.values())
        apply(after, action, in_place=True)


def _draw_out_missing(state: GameState) -> list[str]:
    """The library's draw-out win cards (empty-library winners first, then
    Thassa's Oracle) when none is in hand or on the battlefield; else []."""
    def winner(card):
        spec = state.goal.engine_for(card.name)
        return spec is not None and spec.empty_draw_wins

    held = [state.cards[i] for i in state.hand] + [
        state.cards[p.card] for p in state.battlefield if p.card is not None]
    if any(winner(c) or c.effect.thoracle for c in held):
        return []
    names = {state.cards[i].name: (0 if winner(state.cards[i]) else 1) for i in state.library
             if winner(state.cards[i]) or state.cards[i].effect.thoracle}
    return sorted(names, key=lambda n: (names[n], n))


def _tutor_choice(state: GameState, legal: list[dict]) -> dict:
    """The first missing piece of the thing, then of the win; otherwise the
    highest-priority, most expensive card available."""
    offered = {a["tutor"] for a in legal}
    present = {p.name for p in state.battlefield} | {state.cards[i].name for i in state.hand}
    wanted = (_answer_needed(state, offered) + _evasion_needed(state, offered)
              + _combo_halves(state) + _closest_combo(state, offered)
              + _draw_out_missing(state)
              + _multipliers(state, offered)
              + list(_plan_names(state))
              + [name for name, _ in state.goal.engine])
    for name in wanted:
        if name in offered and name not in present:
            return {"tutor": name}

    def score(name):
        idx = find_card(state, name, state.library)
        rank = tier(state, idx)
        rank = OTHER + 1 if rank in (None, "hold") else rank
        return (rank, -state.cards[idx].mana_value, name)

    candidates = [name for name in offered if name is not None]
    if not candidates:
        return {"tutor": None}
    return {"tutor": min(candidates, key=score)}
