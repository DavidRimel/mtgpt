from mtgpt.effects import effect_from_dict, effect_of, effect_to_dict, is_unmodeled

from simdeck import (COUNTERSPELL, DEMONIC_TUTOR, LLANOWAR, NIGHTS_WHISPER,
                     RAMPANT_GROWTH, SOL_RING, SWORDS, TEFERIS_PROTECTION, card, forest)

G = frozenset("G")
BG = frozenset("BG")


def test_sol_ring_makes_two_colorless():
    effect = effect_of(SOL_RING, G)
    assert (effect.mana, effect.mana_colors) == (2, frozenset("C"))
    assert effect.is_ramp


def test_dork_makes_one_green():
    effect = effect_of(LLANOWAR, G)
    assert (effect.mana, effect.mana_colors, effect.power) == (1, G, 1.0)


def test_any_color_is_bounded_by_identity():
    birds = card("Birds of Paradise", "Creature — Bird",
                 "Flying\n{T}: Add one mana of any color.", mana_cost="{G}", power=0.0)
    assert effect_of(birds, BG).mana_colors == BG


def test_either_color_is_one_mana():
    talisman = card("Talisman", "Artifact", "{T}: Add {B} or {G}.", mana_cost="{2}")
    assert (effect_of(talisman, BG).mana, effect_of(talisman, BG).mana_colors) == (1, BG)


def test_talisman_multiple_alternatives():
    # Multiple {T}: Add lines are alternatives (tapping is the cost), so mana = max
    # and mana_colors = union of all colors across lines
    talisman = card("Talisman", "Artifact",
                    "{T}: Add {C}.\n{T}: Add {B} or {G}. This artifact deals 1 damage to you.",
                    mana_cost="{2}")
    effect = effect_of(talisman, BG)
    assert effect.mana == 1
    assert effect.mana_colors == frozenset("BCG")


def test_mana_filter_counts_its_net_mana():
    # {1}, {T}: Add {B}{B} produces 2 but costs 1, net = 1
    filt = card("Filter", "Artifact", "{1}, {T}: Add {B}{B}.", mana_cost="{2}")
    effect = effect_of(filt, BG)
    assert (effect.mana, effect.mana_colors) == (1, frozenset("B"))
    # A Signet produces net mana and is thus modeled
    signet = card("Signet", "Artifact", "{1}, {T}: Add {B}{G}.", mana_cost="{2}")
    effect = effect_of(signet, BG)
    assert (effect.mana, effect.mana_colors) == (1, BG)
    assert not is_unmodeled(signet, effect)


def test_generic_cost_mana():
    # {2}, {T}: Add {B}{B} produces 2 but costs 2, net = 0
    cost2 = card("Cost2", "Artifact", "{2}, {T}: Add {B}{B}.", mana_cost="{3}")
    assert effect_of(cost2, BG).mana == 0
    # {2}, {T}: Add {C}{C}{C} produces 3 but costs 2, net = 1
    cost2_plus = card("Cost2Plus", "Artifact", "{2}, {T}: Add {C}{C}{C}.", mana_cost="{3}")
    assert effect_of(cost2_plus, BG).mana == 1


def test_ritual_is_one_shot_mana():
    ritual = card("Dark Ritual", "Instant", "Add {B}{B}{B}.", mana_cost="{B}", identity="B")
    effect = effect_of(ritual, frozenset("B"))
    assert (effect.mana, effect.mana_once) == (0, 3)


def test_treasure_on_enter_is_counted():
    maker = card("Maker", "Creature — Goblin",
                 "When this creature enters, create a Treasure token.", power=1.0)
    assert effect_of(maker, G).treasure_once == 1


def test_whenever_treasure_is_skipped():
    tithe = card("Smothering Tithe", "Enchantment",
                 "Whenever an opponent draws a card, that player may pay {2}. If the "
                 "player doesn't, you create a Treasure token.")
    effect = effect_of(tithe, G)
    assert effect.treasure_once == 0  # not a Treasure on cast
    assert effect.opp_draw_treasure  # modeled as opponents' draws instead


def test_rampant_growth_fetches_one_tapped():
    effect = effect_of(RAMPANT_GROWTH, G)
    assert (effect.fetch_battlefield, effect.fetch_hand, effect.fetch_tapped) == (1, 0, True)
    assert effect.tutor is None


def test_cultivate_fetches_one_to_battlefield_one_to_hand():
    cultivate = card(
        "Cultivate", "Sorcery",
        "Search your library for up to two basic land cards, reveal those cards, put "
        "one onto the battlefield tapped and the other into your hand, then shuffle.")
    effect = effect_of(cultivate, G)
    assert (effect.fetch_battlefield, effect.fetch_hand, effect.fetch_tapped) == (1, 1, True)


def test_explosive_vegetation_fetches_two():
    veg = card("Explosive Vegetation", "Sorcery",
               "Search your library for up to two basic land cards, put them onto the "
               "battlefield tapped, then shuffle.")
    assert effect_of(veg, G).fetch_battlefield == 2


def test_draw_spell_and_upkeep_draw():
    arena = card("Phyrexian Arena", "Enchantment",
                 "At the beginning of your upkeep, you draw a card and you lose 1 life.")
    assert effect_of(NIGHTS_WHISPER, G).draw_once == 2
    assert effect_of(arena, G).draw_per_turn == 1


def test_activated_draw_is_skipped():
    loot = card("Loot", "Artifact", "{2}, {T}: Draw a card.")
    assert effect_of(loot, G).draw_once == 0


def test_tutor_restrictions():
    worldly = card("Worldly Tutor", "Instant",
                   "Search your library for a creature card, reveal it, then shuffle "
                   "and put the card on top.")
    mystical = card("Mystical Tutor", "Instant",
                    "Search your library for an instant or sorcery card, reveal it, then "
                    "shuffle and put that card on top.")
    assert effect_of(DEMONIC_TUTOR, G).tutor == "any"
    assert effect_of(worldly, G).tutor == "creature"
    assert effect_of(mystical, G).tutor == "instant|sorcery"


def test_tutor_strips_non_prefix():
    # "noncreature, nonland" should strip "non" and find "card" → "any"
    tutor = card("Tutor", "Instant",
                 "Search your library for a noncreature, nonland card, reveal it, "
                 "put it into your hand, then shuffle.")
    assert effect_of(tutor, G).tutor == "any"


def test_lands():
    tower = card("Command Tower", "Land",
                 "{T}: Add one mana of any color in your commander's color identity.",
                 produced_mana="WUBRG")
    gate = card("Gate", "Land — Gate", "This land enters tapped.\n{T}: Add {B} or {G}.",
                produced_mana="BG")
    checkland = card("Check", "Land",
                     "This land enters tapped unless you control a Forest.\n{T}: Add {B} or {G}.",
                     produced_mana="BG")
    wilds = card("Evolving Wilds", "Land",
                 "{T}, Sacrifice this land: Search your library for a basic land card, "
                 "put it onto the battlefield tapped, then shuffle.")
    assert effect_of(forest(), G).land_colors == G
    assert effect_of(tower, BG).land_colors == BG
    assert effect_of(gate, BG).enters_tapped
    assert not effect_of(checkland, BG).enters_tapped
    assert effect_of(wilds, BG).land_colors == BG
    assert effect_of(wilds, BG).enters_tapped
    # Shockland is optimistic: assume life payment is made, so untapped
    shock = card("Shock", "Land — Island Swamp",
                 "As this land enters the battlefield, you may pay 2 life. If you don't, "
                 "it enters tapped.",
                 produced_mana="UB")
    assert not effect_of(shock, BG).enters_tapped


def test_mdfc_land_face_colors():
    mdfc = card("Spell // Land", "Sorcery // Land", "Draw two cards.", produced_mana="G")
    effect = effect_of(mdfc, G)
    assert effect.land_colors == G
    assert effect.draw_once == 2


def test_equipment_power_bonus():
    splitter = card("Bonesplitter", "Artifact — Equipment",
                    "Equipped creature gets +2/+0.\nEquip {1}", mana_cost="{1}")
    assert effect_of(splitter, G).power_bonus == 2


def test_interaction_is_held():
    assert effect_of(SWORDS, G).held == frozenset({"removal"})
    assert effect_of(COUNTERSPELL, G).held == frozenset({"counterspell"})
    teferi = effect_of(TEFERIS_PROTECTION, G)
    assert "protection" in teferi.held and teferi.wipe_proof


def test_unmodeled_ignores_keyword_only_creatures():
    vanilla = card("Serra Angel", "Creature — Angel", "Flying, vigilance", power=4.0)
    atraxa = card("Atraxa", "Legendary Creature — Angel",
                  "Flying\nAt the beginning of your end step, proliferate.", power=4.0)
    assert not is_unmodeled(vanilla, effect_of(vanilla, G))
    assert is_unmodeled(atraxa, effect_of(atraxa, G))
    assert not is_unmodeled(forest(), effect_of(forest(), G))


def test_effect_round_trips_through_dict():
    effect = effect_of(TEFERIS_PROTECTION, G)
    assert effect_from_dict(effect_to_dict(effect)) == effect


def test_activated_land_search_with_a_mana_cost_is_not_ramp():
    bauble = card("Wayfarer's Bauble", "Artifact",
                  "{2}, {T}, Sacrifice this artifact: Search your library for a basic land "
                  "card, put it onto the battlefield tapped, then shuffle.", mana_cost="{1}")
    assert effect_of(bauble, G).fetch_battlefield == 0


def test_free_sacrifice_land_search_is_ramp():
    elder = card("Sakura-Tribe Elder", "Creature — Snake Shaman",
                 "Sacrifice this creature: Search your library for a basic land card, put "
                 "that card onto the battlefield tapped, then shuffle.",
                 mana_cost="{1}{G}", power=1.0)
    assert effect_of(elder, G).fetch_battlefield == 1


def test_activated_tutor_with_a_mana_cost_is_not_a_tutor():
    survival = card("Survival of the Fittest", "Enchantment",
                    "{G}, Discard a creature card: Search your library for a creature card, "
                    "reveal it, put it into your hand, then shuffle.", mana_cost="{1}{G}")
    assert effect_of(survival, G).tutor is None


def test_extra_turn_counts_and_self_shuffle():
    nexus = card("Nexus of Fate", "Instant", "Take an extra turn after this one.\nIf Nexus of Fate "
                 "would be put into a graveyard from anywhere, reveal Nexus of Fate and shuffle it "
                 "into its owner's library instead.", mana_cost="{5}{U}{U}")
    beacon = card("Beacon of Tomorrows", "Sorcery", "Target player takes an extra turn after this "
                  "one. Shuffle Beacon of Tomorrows into its owner's library.", mana_cost="{6}{U}{U}")
    stretch = card("Time Stretch", "Sorcery", "Target player takes two extra turns after this one.",
                   mana_cost="{8}{U}{U}")
    assert (effect_of(nexus, G).extra_turns, effect_of(nexus, G).shuffle_self) == (1, True)
    assert (effect_of(beacon, G).extra_turns, effect_of(beacon, G).shuffle_self) == (1, True)
    assert (effect_of(stretch, G).extra_turns, effect_of(stretch, G).shuffle_self) == (2, False)
    assert not is_unmodeled(stretch, effect_of(stretch, G))


def test_enter_the_infinite_draws_the_library_and_puts_one_back():
    eti = card("Enter the Infinite", "Sorcery", "Draw cards equal to the number of cards in your "
               "library, then put a card from your hand on top of your library. You have no maximum "
               "hand size until your next turn.", mana_cost="{8}{U}{U}{U}{U}")
    effect = effect_of(eti, G)
    assert (effect.draw_library, effect.put_back) == (True, 1)
    assert effect.draw_once == 0
    assert not is_unmodeled(eti, effect)


def test_sacrifice_for_mana_is_one_shot():
    petal = card("Lotus Petal", "Artifact", "{T}, Sacrifice this artifact: Add one mana of any color.",
                 mana_cost="{0}")
    effect = effect_of(petal, G)
    assert (effect.mana, effect.treasure_once) == (0, 1)


def test_instant_stax_is_held_as_an_answer():
    silence = card("Silence", "Instant", "Your opponents can't cast spells this turn.", mana_cost="{W}")
    assert "counterspell" in effect_of(silence, G).held


def test_treasure_reminder_text_is_not_an_activated_cost():
    big_score = card("Big Score", "Instant", "As an additional cost to cast this spell, discard a "
                     "card.\nDraw two cards and create two Treasure tokens. (They're artifacts with "
                     "\"{T}, Sacrifice this token: Add one mana of any color.\")", mana_cost="{3}{R}")
    effect = effect_of(big_score, frozenset("R"))
    assert effect.draw_once == 2
    assert effect.treasure_once == 2
