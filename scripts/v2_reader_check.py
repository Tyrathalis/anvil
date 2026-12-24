"""Read a run of v2 frames end to end through the store's reader and the encoder.

Build 2 of docs/design/m14-plan.md, item 1 of its order of work: every game of
a run is read for every seat through `anvil.v2.store` (and so through
`SeatView` and nothing else), and every position that has an observation is
encoded by `anvil.v2.encode`. The proof has three parts.

- **No refusal.** A frame the view refuses, a field the encoder has no rule
  for and a position over a registered limit are each counted by their reason.
  The run passes with none.
- **The reader joins an answer to its ask.** Every recorded answer, put in the
  view's option places, is a legal answer of the view's ask (`check_answer`),
  and every game has an outcome `anvil.outcome` reads.
- **No field is dropped silently.** On a sample of positions, every scalar the
  seat was given is changed, one at a time, and the encoding must change. The
  scalars that are names and not content are listed and exempt: the seat's own
  index, an action's ordinal, an engine call's ordinal, a card's alias where
  nothing points at it, and the stops' list, which is the environment's.

    uv run python scripts/v2_reader_check.py data/runs/<run> [--games N] [--audit N] [--out F]

It prints the counts and exits 1 when a part fails. One game is in memory at a time.
"""

from __future__ import annotations

import argparse
import copy
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Iterator

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from anvil import outcome  # noqa: E402
from anvil.v2 import contract as C  # noqa: E402
from anvil.v2 import encode, store  # noqa: E402

CARD_STEM = "data/embeddings/cf2ca6ba-qwen3"
ABIL_STEM = "data/embeddings/abil-cf2ca6ba-m14-qwen3"

# Scalars whose value is a name and no content. Changing one alone may leave the encoding
# as it was: the seat's own index (every player is given relative to it), an action's
# ordinal (only whether an event belongs to the open action is read), an engine call's
# ordinal and its parent's (the reader joins a call's answers by them), and an alias, which
# says which token a reference points at and nothing when no reference names it. The stops'
# list is the environment's: the seat is not asked at a stopped step and no source gives
# the skip a probability (contracts 2.10.4), so the network is not given the list.
NAMES_ONLY = ("ask.p", "ask.act", "ask.call", "ask.par", "act", "call", "e", "header.stops")


def _same(a: encode.Encoded, b: encode.Encoded) -> bool:
    """Whether two encodings are one input to the network. The arrays' order
    within a token is no part of it: a token is the sum of its leaves."""
    return encode.same_input(a, b)


def _scalars(v: Any, path: tuple = ()) -> Iterator[tuple]:
    if isinstance(v, dict):
        for k, x in v.items():
            yield from _scalars(x, path + (k,))
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from _scalars(x, path + (i,))
    else:
        yield path


def _get(v: Any, path: tuple) -> Any:
    for k in path:
        v = v[k]
    return v


def _set(v: Any, path: tuple, x: Any) -> None:
    for k in path[:-1]:
        v = v[k]
    v[path[-1]] = x


def _changes(x: Any) -> list[Any]:
    if isinstance(x, bool):
        return [not x]
    if isinstance(x, (int, float)):
        return [x + 1, 0 if x else 7]
    if isinstance(x, str):
        return ["~" + x]             # at the front: a split card is read by its first face
    return ["~"]


def _label(path: tuple) -> str:
    return ".".join("[]" if isinstance(k, int) else str(k) for k in path)


def audit(enc: encode.Encoder, pos: store.Position, silent: Counter, exempt: Counter,
          tried: Counter) -> None:
    """Change every scalar of one position alone; a change the encoding does
    not show is a field dropped silently."""
    base = enc.encode(pos)
    whole = {"header": pos.header, "ask": pos.ask, "history": pos.history,
             "pending": pos.pending}
    for path in _scalars(whole):
        label = _label(path)
        tried[label] += 1
        seen = False
        for new in _changes(_get(whole, path)):
            other = copy.deepcopy(whole)
            _set(other, path, new)
            mutated = store.Position(pos.seat, pos.s, other["header"], other["ask"],
                                     other["history"], other["pending"], pos.cut)
            try:
                if not _same(base, enc.encode(mutated)):
                    seen = True
                    break
            except (encode.Unread, encode.OverLimit, KeyError, TypeError, ValueError):
                seen = True              # the encoder refused the changed value: it read it
                break
        if not seen:
            if label in NAMES_ONLY or label.startswith("header.stops.") or label.endswith((".e", ".act", ".call", ".e.[]")) or path[-1] == "e":
                exempt[label] += 1
            else:
                silent[label] += 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--games", type=int, default=None)
    ap.add_argument("--audit", type=int, default=120, help="positions to change scalar by scalar")
    ap.add_argument("--out", type=Path, default=None, help="write the summary as JSON")
    args = ap.parse_args()

    tables = encode.Tables.load(CARD_STEM, ABIL_STEM)
    enc = encode.Encoder(tables, track_paths=True)
    audit_enc = encode.Encoder(tables)
    n = Counter()
    refused, unread, over, bad_answer = Counter(), Counter(), Counter(), Counter()
    by_task, by_form, by_who, outcomes = Counter(), Counter(), Counter(), Counter()
    tokens, loose, leaves, history, pending = [], [], [], [], []
    silent, exempt, tried = Counter(), Counter(), Counter()
    sample: list[store.Position] = []
    t0 = time.time()
    for frame in store.frames(args.run, args.games):
        n["games"] += 1
        o = outcome.classify_end(frame.end, len(frame.game["players"]))
        outcomes[o.kind + (f":{o.cause}" if o.cause else "")] += 1
        for seat in range(len(frame.game["players"])):
            n["seat_games"] += 1
            try:
                game = store.read_seat(frame, seat)
            except C.Refusal as e:
                refused[str(e).split(":")[-1].strip()[:60]] += 1
                continue
            for pos in game.positions:
                n["positions"] += 1
                task = pos.task or "(no task)"
                by_form[pos.ask["form"]] += 1
                if pos.answer is None:
                    n["unanswered"] += 1
                elif "ans" not in pos.answer:
                    n["faults_with_no_answer"] += 1    # a fault that applied no answer the ask could hold
                else:
                    by_who[pos.answer["by"]] += 1
                    for b in C.check_answer(pos.ask, pos.answer["ans"]):
                        bad_answer[f"{task}: {b[:50]}"] += 1
                if "obs" not in pos.ask:
                    n["no_observation"] += 1
                    continue
                try:
                    e = enc.encode(pos)
                except encode.Unread as err:
                    unread[str(err)[:80]] += 1
                    continue
                except encode.OverLimit as err:
                    over[str(err)[:40]] += 1
                    continue
                n["encoded"] += 1
                if pos.decision:
                    n["decisions"] += 1
                    by_task[task] += 1
                    tokens.append(e.n_tok)
                    loose.append(e.n_loose)
                    leaves.append(e.n_leaves)
                    history.append(len(pos.history))
                    pending.append(len(pos.pending))
                    # A spread sample for the audit: reservoir by a fixed stride.
                    if n["decisions"] % 997 == 1 or (pos.pending and n["decisions"] % 97 == 1):
                        sample.append(pos)
    read_s = time.time() - t0

    t1 = time.time()
    for pos in sample[: args.audit]:
        audit(audit_enc, pos, silent, exempt, tried)
    audit_s = time.time() - t1

    def dist(xs: list[int]) -> dict[str, float]:
        if not xs:
            return {}
        xs = sorted(xs)
        return {"mean": round(statistics.mean(xs), 1), "p50": xs[len(xs) // 2],
                "p99": xs[int(len(xs) * 0.99)], "max": xs[-1]}

    summary = {
        "run": args.run.name, "counts": dict(n), "outcomes": dict(outcomes),
        "refused": dict(refused), "unread": dict(unread), "over_limit": dict(over),
        "bad_answers": dict(bad_answer), "answerers": dict(by_who), "forms": dict(by_form),
        "decisions_by_task": dict(by_task.most_common()),
        "tokens": dist(tokens), "names_beside_the_trunk": dist(loose), "leaves": dist(leaves), "history": dist(history),
        "pending": dist(pending), "encoder": dict(enc.counts), "paths": len(enc.paths),
        "audit": {"positions": min(len(sample), args.audit), "scalars": sum(tried.values()),
                  "silent": dict(silent), "exempt": dict(exempt.most_common())},
        "seconds": {"read_and_encode": round(read_s, 1), "audit": round(audit_s, 1)},
    }
    print(json.dumps(summary, indent=1))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({**summary, "leaf_paths": dict(enc.paths.most_common())},
                                       indent=1))
    failed = bool(refused or unread or over or bad_answer or silent or n["unanswered"])
    print("FAIL" if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
