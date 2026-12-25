"""Mana arithmetic from a seat's own observation: Forge card scripts parsed to costs and mana
abilities, the sources a seat has untapped, and whether they pay a cost.

The schedule surface is served and trained through it (`anvil.training.sched_targets`,
`anvil.bridge.certify`). The arithmetic is optimistic: X is 0, a Phyrexian pip is paid with life, and a
"Combo", "Any" or colour-identity ability makes any colour. A cost it cannot read comes back as
`uncertain`, never guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
CARDSFOLDER = ROOT.parent / "forge" / "forge-gui" / "res" / "cardsfolder"
TOKENSCRIPTS = ROOT.parent / "forge" / "forge-gui" / "res" / "tokenscripts"

ANY_COLOR = frozenset("WUBRGC")
BASIC_PROD = {
    "Plains": "W",
    "Island": "U",
    "Swamp": "B",
    "Mountain": "R",
    "Forest": "G",
    "Wastes": "C",
}
# Activation-cost words that don't require mana (payable-from-public).
NONMANA_COST = re.compile(
    r"^(T|Q|Sac<[^>]*>|Discard<[^>]*>|PayLife<[^>]*>|ExileFromHand<[^>]*>|"
    r"Mill<[^>]*>|SubCounter<[^>]*>|AddCounter<[^>]*>|Return<[^>]*>|"
    r"Reveal<[^>]*>|tapXType<[^>]*>|Untap)$"
)


# ---------------------------------------------------------------- mana costs


@dataclass
class Cost:
    generic: int = 0
    pips: list = field(default_factory=list)  # list[frozenset] — any member pays
    twobrid: int = 0  # count of "2/C" pips already folded into pips as color-or-2
    twobrid_colors: list = field(default_factory=list)
    phyrexian: int = 0  # pips payable with 2 life each (optimistic: free)
    x: int = 0
    snow: int = 0
    uncertain: str | None = None


def parse_mana_cost(s: str) -> Cost:
    """Forge ManaCost grammar: space-separated tokens — int (generic), single
    letters WUBRGCS, X, two-letter hybrids "BG", two-brid "2R", phyrexian "BP",
    hybrid-phyrexian "GUP", colorless-hybrid "CW". "no cost" => uncastable as a
    spell (lands); callers treat it as free."""
    c = Cost()
    s = (s or "").strip()
    if not s or s == "no cost":
        return c
    for tok in s.replace("/", "").split():
        if tok.isdigit():
            c.generic += int(tok)
        elif tok == "X":
            c.x += 1  # X=0 is the optimistic minimum
        elif tok == "S":
            c.snow += 1
            c.uncertain = "snow"
        elif tok in ("W", "U", "B", "R", "G", "C"):
            c.pips.append(frozenset(tok))
        elif tok.endswith("P") and all(ch in "WUBRGC2" for ch in tok[:-1]):
            c.phyrexian += 1  # payable via 2 life — optimistic: free
        elif tok[0] == "2" and len(tok) == 2 and tok[1] in "WUBRG":
            c.twobrid += 1
            c.twobrid_colors.append(frozenset(tok[1]))
        elif all(ch in "WUBRGC" for ch in tok) and 2 <= len(tok) <= 3:
            c.pips.append(frozenset(tok))
        else:
            c.uncertain = f"cost_token:{tok}"
    return c


def can_pay(cost: Cost, sources: list[frozenset], extra_generic: int = 0) -> bool:
    """Backtracking pip assignment. `sources` — one frozenset of producible
    colors per untapped source (each usable once, any color also pays generic).
    Optimistic: X=0, phyrexian free. extra_generic = commander tax."""
    generic = cost.generic + extra_generic
    pips = sorted(cost.pips, key=len)  # most-constrained first

    def assign(i: int, avail: list[frozenset]) -> bool:
        if i == len(pips):
            # two-brid: each pays with its color or 2 generic; try color-greedy
            # then fall through to the generic check with the leftovers.
            return _twobrid(0, avail)
        pip = pips[i]
        seen: set[int] = set()
        for j, src in enumerate(avail):
            if src & pip and id(src) not in seen:
                seen.add(id(src))
                if assign(i + 1, avail[:j] + avail[j + 1 :]):
                    return True
        return False

    def _twobrid(k: int, avail: list[frozenset]) -> bool:
        if k == len(cost.twobrid_colors):
            return len(avail) >= generic
        col = cost.twobrid_colors[k]
        for j, src in enumerate(avail):
            if src & col and _twobrid(k + 1, avail[:j] + avail[j + 1 :]):
                return True
        # pay 2 generic instead
        return len(avail) >= 2 and _twobrid(k + 1, avail[2:])

    return assign(0, list(sources))


# ---------------------------------------------------------------- card table


class ProdUnit(NamedTuple):
    """One mana ability's production (v2, sick-aware instrument)."""

    colors: frozenset
    amount: int
    variable: bool
    needs_tap: bool  # {T}/{Q} in the activation cost — summoning-sickness-gated
    conditional: bool  # RestrictValid$ spend restriction or tapXType board cost
    zone: str  # "battlefield" (default) or "hand" (ActivationZone$ Hand)


@dataclass
class CardInfo:
    name: str
    cost: Cost
    types: str = ""
    prod: list = field(default_factory=list)  # ProdUnit entries
    chained: bool = False  # has a mana ability whose activation costs mana
    multiface: bool = False
    altcost: bool = False  # S:Mode$ AlternativeCost — printed cost unreliable
    keywords: str = ""
    # cost-modifying statics: (amount | None if unquantifiable, valid, activator)
    raises: list = field(default_factory=list)
    reduces: list = field(default_factory=list)


def _parse_face(lines: list[str], multiface: bool) -> CardInfo | None:
    name = cost_s = types = keywords = ""
    prod: list[frozenset] = []
    raises: list = []
    reduces: list = []
    chained = altcost = False
    for line in lines:
        if line.startswith("Name:") and not name:
            name = line[5:].strip()
        elif line.startswith("ManaCost:") and not cost_s:
            cost_s = line[9:].strip()
        elif line.startswith("Types:") and not types:
            types = line[6:].strip()
        elif line.startswith("K:"):
            keywords += line[2:].strip() + ";"
        elif "Mode$ AlternativeCost" in line:
            altcost = True
        elif "Mode$ RaiseCost" in line or "Mode$ ReduceCost" in line:
            parts = dict(
                (kv.split("$", 1) + [""])[:2]
                for kv in (p.strip() for p in line.split("|"))
                if "$" in kv
            )
            if parts.get("Type", "Spell").strip() not in ("Spell", ""):
                continue  # ability-cost statics — out of scope (spell casts only)
            amt_s = parts.get("Amount", "1").strip()
            amt = int(amt_s) if amt_s.isdigit() else None
            entry = (amt, parts.get("ValidCard", parts.get("ValidSpell", "Card")).strip(),
                     parts.get("Activator", "").strip())
            (raises if "RaiseCost" in line else reduces).append(entry)
        elif line.startswith("A:AB$ Mana") or line.startswith("A:AB$ ManaReflected"):
            parts = dict(
                (kv.split("$", 1) + [""])[:2]
                for kv in (p.strip() for p in line[2:].split("|"))
                if "$" in kv
            )
            azone = parts.get("ActivationZone", "Battlefield").strip()
            if azone not in ("Battlefield", "Hand"):
                continue  # command/graveyard-activated mana — out of scope
            acost = parts.get("Cost", "").strip()
            tokens = [t for t in acost.split() if t]
            needs_mana = not all(NONMANA_COST.match(t) for t in tokens)
            if needs_mana:
                chained = True
                continue
            needs_tap = any(t in ("T", "Q") for t in tokens)
            conditional = ("RestrictValid" in parts) or any(
                t.startswith("tapXType<") for t in tokens
            )
            produced = parts.get("Produced", "Any").strip()
            amt_s = parts.get("Amount", "1").strip()
            amount, variable = (int(amt_s), False) if amt_s.isdigit() else (1, True)
            if line.startswith("A:AB$ ManaReflected"):
                colors = ANY_COLOR  # depends on board — optimistic
            elif produced.startswith("Combo"):
                rest = produced[5:].strip()
                if rest in ("ColorIdentity", "Any") or not rest:
                    colors = ANY_COLOR
                else:
                    colors = frozenset(t for t in rest.split() if t in ANY_COLOR)
            elif produced == "Any":
                colors = ANY_COLOR
            elif produced in ANY_COLOR:
                colors = frozenset(produced)
            else:
                colors = ANY_COLOR  # Special/Defined variants — optimistic
            prod.append(ProdUnit(colors, amount, variable, needs_tap,
                                 conditional, azone.lower()))
    if not name:
        return None
    # basic land subtypes grant intrinsic abilities (scripts carry no A: line)
    for sub, col in BASIC_PROD.items():
        if types and sub in types.split():
            prod.append(ProdUnit(frozenset(col), 1, False, True, False,
                                 "battlefield"))
    return CardInfo(name, parse_mana_cost(cost_s), types, prod, chained,
                    multiface, altcost, keywords, raises, reduces)


def _parse_script(text: str) -> list[CardInfo]:
    """All faces — back faces (MDFC lands etc.) resolve as battlefield sources
    under their own names."""
    sections: list[list[str]] = [[]]
    for line in text.splitlines():
        if line.strip() == "ALTERNATE":
            sections.append([])
        else:
            sections[-1].append(line)
    multiface = len(sections) > 1
    return [f for s in sections if (f := _parse_face(s, multiface))]


def build_card_table() -> dict[str, CardInfo]:
    table: dict[str, CardInfo] = {}
    for folder in (CARDSFOLDER, TOKENSCRIPTS):
        for path in folder.rglob("*.txt"):
            try:
                faces = _parse_script(path.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            for info in faces:
                table.setdefault(info.name, info)
    # token display names drop the " Token" suffix in obs entity names
    for name in list(table):
        if name.endswith(" Token"):
            table.setdefault(name[: -len(" Token")], table[name])
    return table


# ---------------------------------------------------------------- costs of an option

BRACES = re.compile(r"\{([^}]+)\}")
# spell SA texts that lead with an alternate-cost mode ("Bestow {2}{W} (...)",
# "Channel — {3}{R}, Discard ...") — anything else displaying effect text is
# the plain cast at printed cost
ALT_KEYWORD = re.compile(
    r"^(Bestow|Channel|Flashback|Overload|Dash|Evoke|Prototype|Madness|Escape"
    r"|Foretell|Disturb|Jump-start|Spectacle|Surge|Emerge|Cleave|Blitz|Unearth"
    r"|Retrace|Awaken|Mutate|Morph|Disguise|Cycling|\w+cycling)\b"
)
FREE_TOKENS = {"T", "Q", "E"}  # tap/untap/energy — payable without mana


def cost_from_sa(sa: str) -> tuple[Cost | None, set[str]]:
    """Extract the leading brace-run cost from an SA text. The cost segment
    ends at the first period OR the first '(' — reminder text repeats the
    cost ("Reconfigure {2} ({2}: Attach ...)") and would double it.
    Returns (cost, non-mana tokens seen); cost None if no braces at all."""
    cut = len(sa)
    for ch in ".(":
        i = sa.find(ch)
        if i >= 0:
            cut = min(cut, i)
    toks = [t.replace("/", "") for t in BRACES.findall(sa[:cut]) if t.strip()]
    if not toks:
        return None, set()
    free = {t for t in toks if t in FREE_TOKENS}
    mana = [t for t in toks if t not in FREE_TOKENS
            and (t.isdigit() or all(ch in "WUBRGCSXP" for ch in t))]
    return parse_mana_cost(" ".join(mana)), free


MANA_ABILITY_SA = re.compile(r"Add \{")


class SourceViews(NamedTuple):
    """Affordability source units from the seat's own observation. Each
    PERMANENT taps once: its abilities are choose-one alternatives, so a
    host contributes max-amount units of the union of every color its
    AVAILABLE abilities can make (optimistic). Three nested availability
    views (v2, sick-aware — `sick` IS emitted for battlefield creatures,
    ADR-0063 addendum):
      now  — unconditional abilities usable this turn
      cond — + spend-restricted / board-cost production (RestrictValid,
             tapXType): applicability unsettleable from the obs
      full — + tap-production on summoning-sick hosts (unusable in fact:
             payable only here => knowably unaffordable via sickness)"""

    now: list
    cond: list
    full: list
    chained: bool
    var_amount: bool
    unknown_untapped: int


def source_views(obs: dict, seat: int, table: dict[str, CardInfo]) -> SourceViews:
    src_now: list[frozenset] = []
    src_cond: list[frozenset] = []
    src_full: list[frozenset] = []
    chained_avail = var_amount_avail = False
    unknown_untapped = 0
    for e in obs.get("ents", []):
        if e.get("c") != seat:
            continue
        ez = e.get("z")
        if ez not in ("battlefield", "hand"):
            continue
        info = table.get(e.get("n", ""))
        if info is None:
            if ez == "battlefield" and not e.get("tap"):
                unknown_untapped += 1
            continue
        abz = [u for u in info.prod if u.zone == ez]
        tapped, sick = bool(e.get("tap")), bool(e.get("sick"))

        def _collapse(view: list, out: list) -> None:
            if view:
                allcolors = frozenset().union(*(u.colors for u in view))
                out.extend([allcolors] * max(u.amount for u in view))

        usable = [u for u in abz if not (u.needs_tap and (tapped or sick))]
        _collapse([u for u in usable if not u.conditional], src_now)
        _collapse(usable, src_cond)
        _collapse([u for u in abz if not (u.needs_tap and tapped)], src_full)
        if any(u.variable for u in usable):
            # variable-amount production that could actually be activated
            # this turn (tapped/sick hosts can't rescue affordability)
            var_amount_avail = True
        if info.chained and ez == "battlefield" and not tapped:
            chained_avail = True
    return SourceViews(src_now, src_cond, src_full, chained_avail,
                       var_amount_avail, unknown_untapped)


def cmc(cost: Cost, extra: int = 0) -> int:
    """Optimistic converted cost in source-units (X=0, phyrexian free,
    twobrid at its 1-pip color mode)."""
    return cost.generic + len(cost.pips) + len(cost.twobrid_colors) + extra


def resolve_cost(opt: dict, ents: dict, table: dict) -> tuple[str, Cost | None, int, str]:
    """-> (bucket, cost, extra_generic, name). bucket in
    {land, mana_ability, ability, spell, uncertain}."""
    sa = str(opt.get("sa") or "")
    kind = opt.get("kind")
    ent = ents.get(opt.get("e"))
    name = (ent or {}).get("n", "")
    if kind == "land":
        return "land", None, 0, name
    if kind == "ability":
        if MANA_ABILITY_SA.search(sa.split(".", 1)[0]):
            return "mana_ability", None, 0, name
        cost, free = cost_from_sa(sa)
        if ent is not None and "T" in free and ent.get("z") == "battlefield" \
                and (ent.get("tap") or ent.get("sick")):
            # {T} ability on a tapped/sick host — unaffordable on its face
            return "ability", Cost(generic=10 ** 6), 0, name
        return "ability", cost or Cost(), 0, name
    # spell cast
    if ent is None:
        return "uncertain", None, 0, name
    card = table.get(name)
    if card is None:
        return "uncertain", None, 0, name
    if card.altcost:
        return "uncertain", None, 0, name
    extra = 0
    if ent.get("z") == "command":
        extra = 0  # filled by caller from obs (needs seat context)
    plain = sa.startswith(f"{name} - ") or sa == name
    if plain:
        cost = card.cost
    elif ALT_KEYWORD.match(sa):
        cost, _ = cost_from_sa(sa)
        if cost is None:
            return "uncertain", None, extra, name
    elif card.multiface:
        return "uncertain", None, extra, name
    else:
        cost = card.cost
    if cost.uncertain:
        return "uncertain", None, extra, name
    return "spell", cost, extra, name
