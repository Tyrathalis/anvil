"""A Forge `.dck` file read as a Commander deck: names and counts, no printings."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_SECTION = re.compile(r"\[([^\]]+)\]")
_CARD = re.compile(r"(\d+)\s+(.+)")


class ShapeError(ValueError):
    pass


@dataclass
class Deck:
    commanders: list[str]
    main: list[tuple[int, str]]
    metadata: dict[str, str] = field(default_factory=dict)

    @property
    def size(self) -> int:
        return len(self.commanders) + sum(c for c, _ in self.main)

    @property
    def names(self) -> list[str]:
        """Every card name of the deck once, commanders first, in file order."""
        return list(dict.fromkeys([*self.commanders, *(n for _, n in self.main)]))


def card_name(entry: str) -> str:
    """`Sol Ring|C21|2` and the foil mark `Sol Ring+|C21` are both Sol Ring."""
    return entry.split("|")[0].strip().rstrip("+").strip()


def parse_dck(text: str) -> Deck:
    """Sections are matched without case, and a line that opens two
    (`[Sideboard][metadata]`, as some of Forge's files do) ends in the last.
    A deck is 100 cards with one commander or two; it is taken as printed, so
    nothing else of its shape is checked."""
    sections: dict[str, list[tuple[int, str]]] = {}
    metadata: dict[str, str] = {}
    section = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("["):
            opened = _SECTION.findall(line)
            if not opened:
                raise ShapeError(f"unparseable section line: {line!r}")
            section = opened[-1].strip().lower()
            continue
        if section == "metadata":
            key, sep, value = line.partition("=")
            if sep:
                metadata[key.strip().lower()] = value.strip()
            continue
        m = _CARD.fullmatch(line)
        if m is None or section is None:
            raise ShapeError(f"unparseable line: {line!r}")
        sections.setdefault(section, []).append((int(m.group(1)), card_name(m.group(2))))
    unknown = sorted(s for s, cards in sections.items() if cards and s not in ("commander", "main"))
    if unknown:
        raise ShapeError(f"cards in a section a Commander game does not deal: {unknown}")
    commanders = sections.get("commander", [])
    if not 1 <= len(commanders) <= 2 or any(c != 1 for c, _ in commanders):
        raise ShapeError(f"command zone is not one commander or a pair: {commanders}")
    deck = Deck([n for _, n in commanders], sections.get("main", []), metadata)
    if deck.size != 100:
        raise ShapeError(f"deck is {deck.size} cards, want 100")
    return deck
