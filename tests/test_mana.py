"""Mana arithmetic (anvil/pool/mana.py): Forge ManaCost parsing, the payment matcher, card-script faces,
and the sources a seat has from its own observation."""

import pytest

from anvil.pool.mana import (
    CardInfo,
    Cost,
    ProdUnit,
    _parse_script,
    can_pay,
    cost_from_sa,
    parse_mana_cost,
    source_views,
)

W, U, B, R, G, C = (frozenset(x) for x in "WUBRG C".replace(" ", "C")[:6])
ANY = frozenset("WUBRGC")


def fs(*colors):
    return frozenset(colors)


# ---------------------------------------------------------------- cost parse


def test_parse_simple():
    c = parse_mana_cost("1 B")
    assert c.generic == 1 and c.pips == [fs("B")] and not c.uncertain


def test_parse_no_cost():
    c = parse_mana_cost("no cost")
    assert c.generic == 0 and not c.pips


def test_parse_hybrid_twobrid_phyrexian_x():
    c = parse_mana_cost("2 WU 2R BP X")
    assert c.generic == 2
    assert fs("W", "U") in c.pips
    assert c.twobrid == 1 and c.twobrid_colors == [fs("R")]
    assert c.phyrexian == 1 and c.x == 1 and not c.uncertain


def test_parse_snow_is_uncertain():
    assert parse_mana_cost("2 S").uncertain == "snow"


# ---------------------------------------------------------------- matcher


def test_can_pay_colored_assignment():
    # {W}{W} payable from W + WU, not from W + U
    cost = Cost(pips=[fs("W"), fs("W")])
    assert can_pay(cost, [fs("W"), fs("W", "U")])
    assert not can_pay(cost, [fs("W"), fs("U")])


def test_can_pay_generic_uses_leftovers():
    cost = Cost(generic=2, pips=[fs("B")])
    assert can_pay(cost, [fs("B"), fs("C"), fs("G")])
    assert not can_pay(cost, [fs("B"), fs("C")])


def test_can_pay_constrained_pip_ordering():
    # naive greedy on {W} first would burn the flexible source
    cost = Cost(pips=[fs("W", "U"), fs("W")])
    assert can_pay(cost, [fs("W"), fs("U")])


def test_can_pay_twobrid_branches():
    cost = Cost(twobrid=1, twobrid_colors=[fs("R")])
    assert can_pay(cost, [fs("R")])  # pay with the color
    assert can_pay(cost, [fs("C"), fs("C")])  # or 2 generic
    assert not can_pay(cost, [fs("C")])


def test_can_pay_commander_tax():
    cost = Cost(pips=[fs("U")])
    assert can_pay(cost, [fs("U"), fs("C"), fs("C")], extra_generic=2)
    assert not can_pay(cost, [fs("U"), fs("C")], extra_generic=2)


def test_can_pay_x_and_phyrexian_optimistic():
    # X=0 minimum, phyrexian payable via life — both free
    cost = Cost(x=1, phyrexian=2, pips=[fs("G")])
    assert can_pay(cost, [fs("G")])


# ---------------------------------------------------------------- sa costs


def test_cost_from_sa_stops_at_reminder_text():
    # reminder text repeats the cost — must not double it
    cost, _ = cost_from_sa("Reconfigure {2} ({2}: Attach to target creature)")
    assert cost.generic == 2 and not cost.pips


def test_cost_from_sa_channel():
    cost, free = cost_from_sa(
        "Channel — {3}{R}, Discard Sokenzan: Create two tokens.")
    assert cost.generic == 3 and cost.pips == [fs("R")] and not free


def test_cost_from_sa_tap_only_is_free():
    cost, free = cost_from_sa("{T}: Another target creature gains protection.")
    assert cost.generic == 0 and not cost.pips and "T" in free


# ---------------------------------------------------------------- scripts


def test_parse_dual_subtype_land_single_unit():
    # Land Mountain Plains — choose-one, ONE unit of {R,W}, never two sources
    faces = _parse_script("Name:Parlor\nManaCost:no cost\nTypes:Land Mountain Plains\n")
    prod = faces[0].prod
    assert len(prod) == 2  # two subtype alternatives...
    allcolors = frozenset().union(*(u.colors for u in prod))
    units = max(u.amount for u in prod)
    assert allcolors == fs("R", "W") and units == 1  # ...one unit at classify


def test_parse_amount_two():
    faces = _parse_script(
        "Name:Tomb\nManaCost:no cost\nTypes:Land\n"
        "A:AB$ Mana | Cost$ T | Produced$ C | Amount$ 2 | SpellDescription$ Add {C}{C}.\n")
    u, = faces[0].prod
    assert u.colors == fs("C") and u.amount == 2 and not u.variable
    assert u.needs_tap and not u.conditional and u.zone == "battlefield"


def test_parse_chained_mana_ability():
    faces = _parse_script(
        "Name:Filter\nManaCost:no cost\nTypes:Land\n"
        "A:AB$ Mana | Cost$ 1 T | Produced$ Combo B B | SpellDescription$ Add {B}{B}.\n")
    assert faces[0].chained and not faces[0].prod


def test_parse_alternative_cost_flag():
    faces = _parse_script(
        "Name:Daze2\nManaCost:1 U\nTypes:Instant\n"
        "S:Mode$ AlternativeCost | ValidSA$ Spell.Self | Cost$ Return<1/Island>\n")
    assert faces[0].altcost


def test_parse_raise_static():
    faces = _parse_script(
        "Name:Thalia2\nManaCost:1 W\nTypes:Creature Human\n"
        "S:Mode$ RaiseCost | ValidCard$ Card.nonCreature | Type$ Spell | Amount$ 1\n")
    assert faces[0].raises == [(1, "Card.nonCreature", "")]


def test_parse_restricted_production_is_conditional():
    # Delighted Halfling shape: unconditional {C} + RestrictValid any-color
    faces = _parse_script(
        "Name:Halfling2\nManaCost:G\nTypes:Creature Halfling\n"
        "A:AB$ Mana | Cost$ T | Produced$ C | SpellDescription$ Add {C}.\n"
        "A:AB$ Mana | Cost$ T | Produced$ Any | RestrictValid$ Spell.Legendary"
        " | SpellDescription$ Add one mana of any color.\n")
    uncond, cond = faces[0].prod
    assert not uncond.conditional and uncond.colors == fs("C")
    assert cond.conditional and cond.colors == ANY


def test_parse_tapxtype_cost_is_conditional_not_tap():
    # Urza shape: taps OTHER permanents — board-dependent, not sickness-gated
    faces = _parse_script(
        "Name:Urza2\nManaCost:2 U U\nTypes:Legendary Creature Human\n"
        "A:AB$ Mana | Cost$ tapXType<1/Artifact> | Produced$ U"
        " | SpellDescription$ Add {U}.\n")
    u, = faces[0].prod
    assert u.conditional and not u.needs_tap


def test_parse_activation_zone_scoping():
    # Simian shape: hand-activated -> zone "hand"; graveyard-activated -> out
    faces = _parse_script(
        "Name:Ape2\nManaCost:2 R\nTypes:Creature Ape\n"
        "A:AB$ Mana | Cost$ ExileFromHand<1/CARDNAME> | Produced$ R"
        " | ActivationZone$ Hand | SpellDescription$ Add {R}.\n")
    u, = faces[0].prod
    assert u.zone == "hand" and not u.needs_tap
    faces = _parse_script(
        "Name:Gy\nManaCost:B\nTypes:Creature Spirit\n"
        "A:AB$ Mana | Cost$ ExileFromGrave<1/CARDNAME> | Produced$ B"
        " | ActivationZone$ Graveyard | SpellDescription$ Add {B}.\n")
    assert not faces[0].prod


def test_parse_basic_land_intrinsic_needs_tap():
    faces = _parse_script("Name:F1\nManaCost:no cost\nTypes:Basic Land Forest\n")
    u, = faces[0].prod
    assert u.needs_tap and not u.conditional and u.colors == fs("G")


def test_parse_multiface_both_faces():
    faces = _parse_script(
        "Name:Front\nManaCost:1 U\nTypes:Instant\n"
        "ALTERNATE\n"
        "Name:Back Mire\nManaCost:no cost\nTypes:Land Swamp\n")
    assert [f.name for f in faces] == ["Front", "Back Mire"]
    assert all(f.multiface for f in faces)
    assert faces[1].prod  # back-face land resolves as a source


# ---------------------------------------------------------------- sources


def _unit(colors, *, variable=False, needs_tap=True, conditional=False, zone="battlefield"):
    return ProdUnit(fs(*colors), 1, variable, needs_tap, conditional, zone)


@pytest.mark.parametrize(("unit", "ent", "now", "cond", "full", "var_amount"), [
    pytest.param(_unit("G"), {}, 1, 1, 1, False, id="ready"),
    # a summoning-sick host cannot tap this turn, and the observation says so
    pytest.param(_unit("G"), {"sick": 1}, 0, 0, 1, False, id="sick"),
    pytest.param(_unit("G"), {"tap": 1}, 0, 0, 0, False, id="tapped"),
    pytest.param(_unit("G", needs_tap=False), {"tap": 1, "sick": 1}, 1, 1, 1, False, id="no tap in its cost"),
    # a restricted ability may not pay for this spell
    pytest.param(_unit("WUBRGC", conditional=True), {}, 0, 1, 1, False, id="conditional"),
    pytest.param(_unit("R", needs_tap=False, zone="hand"), {"z": "hand"}, 1, 1, 1, False, id="from the hand"),
    pytest.param(_unit("R", needs_tap=False, zone="hand"), {}, 0, 0, 0, False, id="a hand ability on the battlefield"),
    pytest.param(_unit("G"), {"c": 1}, 0, 0, 0, False, id="the other seat's"),
    # a variable amount counts one unit, and is flagged only where it can be made this turn
    pytest.param(_unit("G", variable=True), {}, 1, 1, 1, True, id="variable"),
    pytest.param(_unit("G", variable=True), {"tap": 1}, 0, 0, 0, False, id="variable, tapped"),
    pytest.param(_unit("G", variable=True), {"sick": 1}, 0, 0, 1, False, id="variable, sick"),
])
def test_source_views(unit, ent, now, cond, full, var_amount):
    table = {"Src": CardInfo("Src", Cost(), "Creature", [unit])}
    views = source_views({"ents": [{"e": 1, "n": "Src", "z": "battlefield", "c": 0, **ent}]}, 0, table)
    assert [len(views.now), len(views.cond), len(views.full)] == [now, cond, full]
    assert all(colors == unit.colors for colors in views.full) and views.var_amount is var_amount
    assert not views.chained and views.unknown_untapped == 0


def test_a_host_is_one_source_of_every_colour_it_can_make():
    dual = CardInfo("Dual", Cost(), "Land", [_unit("R"), _unit("W")])
    signet = CardInfo("Signet", Cost(), "Artifact", chained=True)
    ents = [{"e": 1, "n": "Dual", "z": "battlefield", "c": 0}, {"e": 2, "n": "Signet", "z": "battlefield", "c": 0},
            {"e": 3, "n": "Unknown", "z": "battlefield", "c": 0}]
    views = source_views({"ents": ents}, 0, {"Dual": dual, "Signet": signet})
    assert views.now == [fs("R", "W")] and views.chained and views.unknown_untapped == 1
    ents[1]["tap"] = ents[2]["tap"] = 1
    views = source_views({"ents": ents}, 0, {"Dual": dual, "Signet": signet})
    assert not views.chained and views.unknown_untapped == 0
