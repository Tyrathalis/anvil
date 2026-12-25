"""Line 21 of the bar: every permanent's characteristics can be recovered."""

from __future__ import annotations

import collections
import itertools
import json
from pathlib import Path

from anvil.v2.check.found import Counts, Records

PERMANENT = {"Artifact", "Battle", "Creature", "Enchantment", "Land", "Planeswalker", "Dungeon", "Plane"}
PT_TYPES = ("Creature", "Vehicle", "Spacecraft")


COLOUR_WORDS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}


def script_words(part: str) -> dict[str, set[str]]:
    """The types, colours and plain keywords one face's script prints. A keyword with a parameter is left out: the
    engine writes some of those for rules no card prints."""
    line = dict(ln.split(":", 1) for ln in part.splitlines()[::-1] if ":" in ln)
    kw = {ln[2:].strip() for ln in part.splitlines() if ln.startswith("K:") and ":" not in ln[2:]}
    col = {COLOUR_WORDS[x] for x in line["Colors"].strip().split(",") if x in COLOUR_WORDS} if "Colors" in line \
        else set(line.get("ManaCost", "")) & set("WUBRG") if line.get("ManaCost", "").strip() != "no cost" else set()
    return {"ty": set(line.get("Types", "").split()), "col": set() if "Devoid" in kw else col, "kw": kw}


class Faces:
    """The front faces a reader has a row for: the card table's names, with each one's printed types."""

    CARD_TYPES = PERMANENT | {"Instant", "Sorcery", "Kindred"}

    def __init__(self, rows: set[str], types: dict[str, str], backs: set[str],
                 scripts: dict[str, tuple[str, str]] | None = None, tokens: Path | None = None) -> None:
        """`scripts` gives a face's own part of its card's script, and the whole; `tokens` is their folder."""
        self.rows, self.types, self.backs = rows, types, backs
        self.scripts, self.tokens = scripts or {}, tokens
        self._tokens: dict[str, list[str]] | None = None

    def script(self, name: str) -> str:
        """The whole script of the card a face belongs to, or of a split card's first half."""
        return self.scripts.get(name, self.scripts.get(name.split(" // ")[0], ("", "")))[1]

    def printed(self, name: str, token: bool) -> dict[str, list[set[str]]]:
        """The types, the colours and the plain keywords a script prints under a name, each in every way it is
        printed: tokens share names. A split card's are both halves'."""
        parts = [[self.scripts[x][0]] for x in ([name] if name in self.scripts else name.split(" // ")) if x in self.scripts]
        if not parts and token:
            parts = [self._token_scripts().get(name, [])]
        out: dict[str, list[set[str]]] = {}
        for ways in itertools.product(*parts) if parts else ():
            got = [script_words(x) for x in ways]
            for k in ("ty", "col", "kw"):
                words = set().union(*(g[k] for g in got))
                if words:
                    out.setdefault(k, []).append(words)
        return out

    def _token_scripts(self) -> dict[str, list[str]]:
        if self._tokens is None:
            self._tokens = {}
            for path in sorted(self.tokens.glob("*.txt")) if self.tokens else ():
                text = path.read_text(encoding="utf-8", errors="replace")
                self._tokens.setdefault(text.split("Name:", 1)[-1].split("\n", 1)[0].strip(), []).append(text)
        return self._tokens

    @classmethod
    def load(cls, stem: str) -> "Faces":
        from anvil.encoder.cardtext import _scan_files, normalize, parse_faces
        from anvil.pool import CARDSFOLDER
        rows = set(json.loads(Path(f"{stem}.json").read_text())["names"])
        files = _scan_files()
        types: dict[str, str] = {}
        backs: set[str] = set()
        scripts: dict[str, tuple[str, str]] = {}
        for name in rows:
            path = files.get(normalize(name.split(" // ")[0]))
            if path is None:
                continue
            text = Path(path).read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
            front, *rest = parse_faces(text)
            for face, part in zip((front, *rest), text.split("\nALTERNATE\n")):
                scripts[face["name"]] = (part, text)
            types[front["name"]] = types[name] = front.get("types", "")
            backs |= {f["name"] for f in rest}
        return cls(rows, types, backs - set(types), scripts, CARDSFOLDER.parent / "tokenscripts")

    def why_not(self, name: str, pt: bool) -> str | None:
        """Why a permanent of this name, with no `ty`, does not say what it is; None where its row says it."""
        front = name if name in self.rows else name.split(" // ")[0]
        if name in self.backs:
            return "a back face"
        if front not in self.rows:
            return "a name with no row"
        types = self.types.get(front)
        if types is None:
            return None                     # a row whose script this checkout does not have: nothing to hold it to
        if not PERMANENT & set(types.split()):
            return "a front face that is no permanent"
        if pt and not any(x in types for x in PT_TYPES):
            return "a power and toughness on a front face that has none"
        if not pt and "Creature" in types.split():
            return "no power and toughness on a creature's front face"
        return None


def characteristics(records: Records, faces: Faces) -> tuple[list[tuple[str, str]], Counts]:
    """Line 21 on one game: a problem's kind and where, for each permanent of each observation."""
    bad: list[tuple[str, str]] = []
    n: Counts = collections.Counter()
    first: dict[int, str] = {}
    for r in records:
        if r["k"] != "dec" or not r.get("obs"):
            continue
        for c in r["obs"]["ents"]:
            own = first.setdefault(c["e"], c.get("n", ""))
            if c["z"] != "battlefield":
                continue
            n["permanents"] += 1
            where = f"ask {r['s']}: {c.get('n')!r} ({c['e']})"
            if "ty" in c:
                n["with words of its own"] += 1
                if not {"col", "kw"} <= set(c):
                    bad.append(("types with no colours or no keywords", where))
            elif c.get("fd"):
                bad.append(("a face-down card with no characteristics", where))
            elif c.get("tok"):
                bad.append(("a token with no characteristics", where))
            else:
                n["on its name's row"] += 1
                why = faces.why_not(c.get("n", ""), "pt" in c)
                if why is None and own != c.get("n") and own in faces.rows and c.get("n") not in own:
                    why = "a copy"          # it was another card, and no row says what the copying changed
                if why:
                    bad.append((why, where))
    return bad, n
