"""The scorer pilot's drift instrument: the priority decision by game (registry O-084).

`scorer_distill --eval-only <ckpt> --drift` runs the teacher and the student teacher-forced over
stored games, as every evaluation does, and writes beside eval.json:

    drift_games.jsonl   one row a (store, game, seat): the counts below and the store's identity
    drift.json          the summary: each rate with its standard errors

Two such directories are compared with

    uv run python -m anvil.training.scorer_drift <a>/drift_games.jsonl <b>/drift_games.jsonl --pair index

which prints each rate on both sides and the difference a - b with its standard error.

What is counted. A window here is a priority window with more than one open candidate, the rows
eval.json's `choose` is read on. The teacher's and the student's picks are their top candidates;
candidate 0 is pass. Each window is one of

    both_pass      both pass
    t_act_s_pass   the teacher acts and the student passes
    t_pass_s_act   the teacher passes and the student acts
    act_same       both act, on the same candidate
    act_other      both act, on different candidates

`agree_teacher_acts` is act_same / t_act, eval.json's `choose_act`: the raw rate.

A play asked again. On a game where the play the teacher wants is not made, the card stays and the
teacher wants it at each later window, so the raw rate counts one refusal many times, and counts
it more on a game the student played than on one the teacher played. Two counts of the
teacher-acts windows leave repeats out. Both depend on the teacher's picks alone, so a rate on
one store's games compares with the same rate on another's:

    first_game   the first window of the seat's game where the teacher's pick is this play; the
                 lead figure (`agree_first_game`)
    first_turn   the first such window of the turn

`first_game` also drops a play that was made and is rightly wanted again (an ability used every
turn). Each count scores a play at the first window it counts and drops the later ones. The raw
rate and both counts are printed together.

A play is a candidate's identity from the loader (dataset.cand_keys): the entity id of the
candidate's first wire option and its normalized ability string, within one seat of one game. The
loader folds some distinct entities into one candidate, and the identity names only the first, so
when that entity leaves, the same candidate comes back under another entity's id and is counted
as a new play. `teacher_pick_merged` counts the teacher-acts windows whose picked candidate stands
for more than one entity id.

`first_ask` is a diagnostic of repeated refusals inside one store and is not a drift figure. It
counts every teacher-acts window but those where the teacher's pick is a play it picked earlier in
the game and the stored game has not made since. It depends on the stored game's picks: on games
the teacher played, a repeatable play the student disagrees on is made every time and counted
every time, and on games the student played the same disagreement is counted once. Its rates must
not be differenced across stores played by different policies; the summary keeps them under
`within_store`, and the comparison prints them only with `--pair game`, where both sides read the
same stored games. A stored pick is not made when the record's return is null (an engine veto: the
loader reads a pass) or when the loader could not match it to a candidate (`stored_unmatched`
counts those windows). A play that leaves and comes back without being made (a later untap) stays
on the list.

The teacher's margin is its top probability less its second, over the open candidates, and the
teacher-acts windows are split by it (`margin_p`); `margin_logit` is the same split by the logit
gap.

`first_diff` is the first window of a seat's game where the two picks differ, by kind: past it a
game the student played would have left the stored path.

Clusters. A rate is sum(numerator) / sum(denominator) over clusters. With `game` a cluster is one
stored game, (store, game index): both seats of a self-play game together. With `index` it is the
game index across stores, for a read given as its two seat stores, which play one seed at an
index from both seats; it needs every row to carry one seed base and at most one row a (seat,
index). Rows that carry a pairs hash must carry the same one; a store without one is named
(`stores_without_pairs_hash`) and its deck pairs go unchecked. The summary names the mode used,
the cluster count and the count of stored games.

Standard errors. `se` is the ratio estimator's over clusters,
sqrt(G / (G - 1) * sum_c (y_c - R x_c)^2) / sum(x), which allows for clusters having different
window counts; it is None unless two clusters have a denominator (in a paired comparison, two
on each side). `game_mean` and `game_mean_se`
are the unweighted mean of the clusters' own rates and its standard error. `se_iid` treats windows
as independent and shows what clustering adds. None of them covers the variance between two fits
of one recipe.

Comparison. `--pair none` treats the sides as separate samples: the difference's error is the
root of the two sides' squared errors, each clustered by `--cluster`. `--pair game` pairs stored
games by store identity (the manifest's run id) and game index: two students read on the same
stores. `--pair index` pairs the game index, for two reads on one seed base. A paired comparison
is over the clusters present on both sides with the same seats; the others are counted by side
and left out of the rates, and it fails when none match.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from typing import Any, Callable, Iterable

MARGIN_P_EDGES = (0.0, 0.1, 0.3, 0.6)  # the lower edges of the probability-margin bins
MARGIN_LOGIT_EDGES = (0.0, 0.5, 1.5, 3.0)
KINDS = ("both_pass", "t_act_s_pass", "t_pass_s_act", "act_same", "act_other")
FIRSTS = ("first_game", "first_turn", "first_ask")
LEAD = "agree_first_game"


def _bin(edges: tuple, v: float) -> int:
    i = 0
    for j, e in enumerate(edges):
        if v >= e:
            i = j
    return i


def priority_windows(t_logits, s_logits, batch: dict, meta: dict) -> list[tuple]:
    """One tuple for each priority window of a batch with a real choice: (store, game, seat,
    sequence number, turn, teacher's pick, student's pick, stored pick, teacher's play, stored play,
    probability margin, logit margin, divergence, whether the teacher's pick stands for more than
    one entity id). `meta` holds the batch's `meta_*` lists (scorer_distill.collate_ids). The mask
    and the divergence are scorer_loss's `choose`."""
    import torch

    from anvil.training.dataset import TASKS
    from anvil.training.scorer_loss import _OPEN, _kl

    t_lg, s_lg = t_logits.float(), s_logits.float()
    real = (batch["task"] == TASKS["priority"]) & ((t_lg > _OPEN).sum(-1) > 1)
    if not bool(real.any()):
        return []
    kl = _kl(torch.log_softmax(t_lg, -1), torch.log_softmax(s_lg, -1))
    top2 = t_lg.topk(2, dim=-1).values
    p2 = torch.softmax(t_lg, -1).topk(2, dim=-1).values
    tt, st = t_lg.argmax(-1).tolist(), s_lg.argmax(-1).tolist()
    lab = batch["label"].tolist()
    mp, ml, kl = (p2[:, 0] - p2[:, 1]).tolist(), (top2[:, 0] - top2[:, 1]).tolist(), kl.tolist()
    out = []
    for i in real.nonzero().squeeze(-1).tolist():
        keys = meta["meta_cand_keys"][i]

        def key(c: int):
            return keys[c] if 0 < c < len(keys) and keys[c] is not None else None

        def play(c: int):
            k = key(c)
            return None if k is None else (k[0], k[1])

        tk = key(tt[i])
        out.append((meta["meta_store"][i], meta["meta_g"][i], meta["meta_p"][i], meta["meta_s"][i],
                    meta["meta_t"][i], tt[i], st[i], lab[i], play(tt[i]), play(lab[i]), mp[i], ml[i], kl[i],
                    bool(tk is not None and len(tk) > 2 and tk[2] > 1)))
    return out


def game_rows(windows: Iterable[tuple], stores: list[dict] | None = None) -> list[dict]:
    """The windows of `priority_windows`, counted by (store, game, seat) in decision order.
    stores[i] is the identity of the store at position i: `store` its path, `store_id` the name
    stored games are paired on, `seed_base` and `pairs_sha256` from its manifest."""
    by: dict[tuple, list[tuple]] = defaultdict(list)
    for w in windows:
        by[w[:3]].append(w)
    rows = []
    for (si, g, p), ws in sorted(by.items()):
        ws.sort(key=lambda w: w[3])
        ident = stores[si] if stores else {"store": str(si), "store_id": str(si)}
        r: dict[str, Any] = {"si": si, "store": ident["store"], "store_id": ident["store_id"],
                             "seed_base": ident.get("seed_base"), "pairs_sha256": ident.get("pairs_sha256"),
                             "g": g, "seat": p,
                             "n": len(ws), "t_act": 0, "t_pass": 0, **{k: 0 for k in KINDS},
                             "kl": 0.0, "kl_act": 0.0, "t_pick_merged": 0, "stored_unmatched": 0}
        for f in FIRSTS:
            r[f] = {"n": 0, "same": 0, "s_pass": 0}
        r["margin_p"] = [{"n": 0, "same": 0} for _ in MARGIN_P_EDGES]
        r["margin_logit"] = [{"n": 0, "same": 0} for _ in MARGIN_LOGIT_EDGES]
        r["first_diff"] = None
        seen_game: set = set()
        seen_turn: set = set()
        unmade: set = set()  # plays the teacher picked that the stored game has not made since
        for i, (_, _, _, s, turn, tt, st, lab, t_play, l_play, mp, ml, kl, merged) in enumerate(ws):
            kind = ("both_pass" if st == 0 else "t_pass_s_act") if tt == 0 else (
                "t_act_s_pass" if st == 0 else "act_same" if st == tt else "act_other")
            r[kind] += 1
            r["kl"] += kl
            r["stored_unmatched"] += int(lab < 0)
            if tt != st and r["first_diff"] is None:
                r["first_diff"] = {"i": i, "s": s, "turn": turn, "kind": kind}
            if tt > 0:
                r["t_act"] += 1
                r["kl_act"] += kl
                r["t_pick_merged"] += int(merged)
                same = int(st == tt)
                counted = {
                    "first_game": t_play not in seen_game,
                    "first_turn": (t_play, turn) not in seen_turn,
                    "first_ask": t_play not in unmade,
                }
                for f in FIRSTS:
                    if counted[f] or t_play is None:  # a pick with no play to key on is never a repeat
                        r[f]["n"] += 1
                        r[f]["same"] += same
                        r[f]["s_pass"] += int(st == 0)
                for name, edges, v in (("margin_p", MARGIN_P_EDGES, mp), ("margin_logit", MARGIN_LOGIT_EDGES, ml)):
                    b = r[name][_bin(edges, v)]
                    b["n"] += 1
                    b["same"] += same
                if t_play is not None:
                    seen_game.add(t_play)
                    seen_turn.add((t_play, turn))
                    if lab != tt:
                        unmade.add(t_play)
            else:
                r["t_pass"] += 1
            if l_play is not None:
                unmade.discard(l_play)
        rows.append(r)
    return rows


def _pick(path: str) -> Callable[[dict], float]:
    """A row's value at a dotted path; a number in the path indexes a list."""
    parts = [int(x) if x.isdigit() else x for x in path.split(".")]

    def get(r: dict) -> float:
        v: Any = r
        for x in parts:
            v = v[x]
        return v

    return get


def _store_id(r: dict) -> Any:
    return r.get("store_id", r.get("store", r.get("si")))


def cluster_key(cluster: str) -> Callable[[dict], Any]:
    """A row's cluster: `game`, the stored game; `index`, the game index across stores."""
    if cluster == "game":
        return lambda r: (_store_id(r), r["g"])
    if cluster == "index":
        return lambda r: r["g"]
    raise ValueError(f"no cluster mode {cluster!r}")


def seed_base_of(rows: list[dict]) -> Any:
    """The one seed base of rows that can be clustered by index; raises ValueError when they carry
    none, more than one, two pairs hashes, or two rows for one (seat, index)."""
    bases = {r.get("seed_base") for r in rows}
    if len(bases) != 1 or None in bases:
        raise ValueError(f"index clustering needs one seed base on every row; these carry {sorted(map(str, bases))}")
    hashes = pairs_hashes(rows)
    if len(hashes) > 1:
        raise ValueError(f"index clustering needs one set of deck pairs; these rows carry {len(hashes)} pairs hashes")
    seen: set = set()
    for r in rows:
        k = (r["seat"], r["g"])
        if k in seen:
            raise ValueError(f"index clustering needs at most one row a (seat, index); seat {k[0]} index {k[1]} "
                             "has two (stores of different games share the index)")
        seen.add(k)
    return next(iter(bases))


def pairs_hashes(rows: list[dict]) -> set:
    """The pairs hashes the rows carry."""
    return {r["pairs_sha256"] for r in rows if r.get("pairs_sha256") is not None}


def without_pairs_hash(rows: list[dict]) -> list[str]:
    """The stores whose rows carry no pairs hash."""
    return sorted({str(_store_id(r)) for r in rows if r.get("pairs_sha256") is None})


def _clusters(rows: list[dict], num: Callable, den: Callable, key: Callable) -> dict[Any, list[float]]:
    out: dict[Any, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for r in rows:
        c = out[key(r)]
        c[0] += num(r)
        c[1] += den(r)
    return out


def ratio(rows: list[dict], num: str, den: str, binary: bool = True, cluster: str = "game") -> dict:
    """sum(num) / sum(den) over the rows with its standard errors (the module docstring)."""
    cl = _clusters(rows, _pick(num), _pick(den), cluster_key(cluster))
    y, x = sum(c[0] for c in cl.values()), sum(c[1] for c in cl.values())
    if x <= 0:
        return {"rate": None, "num": y, "den": x, "se": None}
    rate, g = y / x, len(cl)
    own = [c[0] / c[1] for c in cl.values() if c[1] > 0]
    several = len(own) > 1
    out = {"rate": rate, "num": y, "den": x, "clusters": g,
           "se": math.sqrt(g / (g - 1) * sum((c[0] - rate * c[1]) ** 2 for c in cl.values())) / x if several else None}
    if binary:
        out["se_iid"] = math.sqrt(max(rate * (1 - rate), 0.0) / x)
    m = sum(own) / len(own)
    out["game_mean"] = m
    out["game_mean_se"] = math.sqrt(sum((v - m) ** 2 for v in own) / (len(own) - 1) / len(own)) if several else None
    out["clusters_with_den"] = len(own)
    return out


def measures() -> list[tuple[str, str, str, bool]]:
    """(name, numerator, denominator, is a proportion) of every rate that compares across stores;
    the lead figure first, then the count by turn and the raw rate."""
    firsts = ("first_game", "first_turn")
    out = [
        (LEAD, "first_game.same", "first_game.n", True),
        ("agree_first_turn", "first_turn.same", "first_turn.n", True),
        ("agree_teacher_acts", "act_same", "t_act", True),
        *[(f"counted_{f}", f"{f}.n", "t_act", True) for f in firsts],
        ("t_act_s_pass", "t_act_s_pass", "t_act", True),
        *[(f"t_act_s_pass_{f}", f"{f}.s_pass", f"{f}.n", True) for f in firsts],
        ("act_other", "act_other", "t_act", True),
        ("t_pass_s_act", "t_pass_s_act", "t_pass", True),
        ("t_act_s_pass_of_all", "t_act_s_pass", "n", True),
        ("t_pass_s_act_of_all", "t_pass_s_act", "n", True),
        ("act_other_of_all", "act_other", "n", True),
        ("teacher_acts_of_all", "t_act", "n", True),
        ("kl", "kl", "n", False),
        ("kl_teacher_acts", "kl_act", "t_act", False),
    ]
    for name, edges in (("margin_p", MARGIN_P_EDGES), ("margin_logit", MARGIN_LOGIT_EDGES)):
        out += [(f"agree_{name}_{e:g}", f"{name}.{i}.same", f"{name}.{i}.n", True) for i, e in enumerate(edges)]
    return out


def within_store_measures() -> list[tuple[str, str, str, bool]]:
    """The `first_ask` rates: repeated refusals inside one store, never differenced across stores
    played by different policies."""
    return [
        ("agree_first_ask", "first_ask.same", "first_ask.n", True),
        ("counted_first_ask", "first_ask.n", "t_act", True),
        ("t_act_s_pass_first_ask", "first_ask.s_pass", "first_ask.n", True),
    ]


def summarize_drift(rows: list[dict], cluster: str = "game") -> dict:
    """The summary of a set of game rows: every rate of `measures`, the within-store diagnostic,
    the identity counts and the first differences. Raises ValueError when the rows cannot be
    clustered by `cluster`."""
    if cluster == "index":
        seed_base_of(rows)
    key = cluster_key(cluster)

    def rates(ms):
        return {name: ratio(rows, num, den, binary, cluster) for name, num, den, binary in ms}

    out: dict[str, Any] = {
        "cluster": cluster,
        "clusters": len({key(r) for r in rows}),
        "games": len({(_store_id(r), r["g"]) for r in rows}),
        "seat_games": len(rows),
        "windows": sum(r["n"] for r in rows),
        "seed_bases": sorted({str(r.get("seed_base")) for r in rows}),
        "pairs_sha256": sorted(pairs_hashes(rows)),
        "stores_without_pairs_hash": without_pairs_hash(rows),
        "lead": LEAD,
        "teacher_pick_merged": sum(r["t_pick_merged"] for r in rows),
        "stored_unmatched": sum(r["stored_unmatched"] for r in rows),
        "margin_p_edges": list(MARGIN_P_EDGES),
        "margin_logit_edges": list(MARGIN_LOGIT_EDGES),
        "rates": rates(measures()),
        "within_store": rates(within_store_measures()),
    }
    fd: dict[str, int] = {"none": 0, **{k: 0 for k in KINDS if k not in ("both_pass", "act_same")}}
    for r in rows:
        fd[r["first_diff"]["kind"] if r["first_diff"] else "none"] += 1
    out["first_diff"] = fd
    return out


def difference(a: list[dict], b: list[dict], pair: str = "none", cluster: str = "game") -> dict:
    """Each rate on two sets of game rows and a - b with its standard error (the module docstring,
    Comparison). `cluster` is read with pair `none`; a paired comparison clusters as it pairs.
    Raises ValueError when the rows cannot be clustered or paired as asked."""
    if pair not in ("none", "game", "index"):
        raise ValueError(f"no pair mode {pair!r}")
    out: dict[str, Any] = {"pair": pair, "cluster": cluster if pair == "none" else pair, "rates": {}}
    if pair == "none":
        if cluster == "index":
            seed_base_of(a), seed_base_of(b)
        for name, num, den, binary in measures():
            ra, rb = ratio(a, num, den, binary, cluster), ratio(b, num, den, binary, cluster)
            row = {"a": ra["rate"], "b": rb["rate"], "diff": None, "se": None}
            if ra["rate"] is not None and rb["rate"] is not None:
                row["diff"] = ra["rate"] - rb["rate"]
                if ra["se"] is not None and rb["se"] is not None:
                    row["se"] = math.hypot(ra["se"], rb["se"])
            out["rates"][name] = row
        return out

    if pair == "index":
        base_a, base_b = seed_base_of(a), seed_base_of(b)
        if base_a != base_b:
            raise ValueError(f"the sides are on different seed bases ({base_a} and {base_b})")
        if len(pairs_hashes(a) | pairs_hashes(b)) > 1:
            raise ValueError("the sides are on different deck pairs (their pairs hashes differ)")
        out["stores_without_pairs_hash"] = sorted(set(without_pairs_hash(a)) | set(without_pairs_hash(b)))
    key = cluster_key(pair)
    seats: list[dict[Any, set]] = []
    for rows in (a, b):
        by: dict[Any, set] = defaultdict(set)
        for r in rows:
            by[key(r)].add(r["seat"])
        seats.append(by)
    matched = {k for k in seats[0] if seats[1].get(k) == seats[0][k]}
    if not matched:
        raise ValueError(f"no cluster is on both sides with the same seats (pair {pair}); "
                         f"{len(seats[0])} on a and {len(seats[1])} on b")
    out.update({"matched": len(matched), "unmatched_a": len(set(seats[0]) - matched),
                "unmatched_b": len(set(seats[1]) - matched)})
    a, b = [r for r in a if key(r) in matched], [r for r in b if key(r) in matched]
    g = len(matched)
    ms = measures() + (within_store_measures() if pair == "game" else [])
    for name, num, den, _ in ms:
        ca, cb = (_clusters(rows, _pick(num), _pick(den), key) for rows in (a, b))
        xa, xb = sum(c[1] for c in ca.values()), sum(c[1] for c in cb.values())
        if xa <= 0 or xb <= 0:
            out["rates"][name] = {"a": None, "b": None, "diff": None, "se": None}
            continue
        ra, rb = sum(c[0] for c in ca.values()) / xa, sum(c[0] for c in cb.values()) / xb
        res = [(ca[k][0] - ra * ca[k][1]) / xa - (cb[k][0] - rb * cb[k][1]) / xb for k in matched]
        informative = min(sum(1 for k in matched if c[k][1] > 0) for c in (ca, cb))  # on each side
        out["rates"][name] = {"a": ra, "b": rb, "diff": ra - rb,
                              "se": math.sqrt(g / (g - 1) * sum(v * v for v in res)) if informative > 1 else None}
    return out


def read_rows(path: str) -> list[dict]:
    with open(path) as f:
        return [json.loads(ln) for ln in f if ln.strip()]


def _rate_line(name: str, r: dict) -> str:
    if r["rate"] is None:
        return f"  {name:32s} no windows"
    se = f"{r['se']:.4f}" if r.get("se") is not None else "n/a"
    iid = f", iid {r['se_iid']:.4f}" if "se_iid" in r else ""
    gm = f"{r['game_mean_se']:.4f}" if r.get("game_mean_se") is not None else "n/a"
    return (f"  {name:32s} {r['rate']:.4f} +/- {se} ({r['num']:g} of {r['den']:g}{iid}; "
            f"mean of {r['clusters_with_den']} clusters {r['game_mean']:.4f} +/- {gm})")


def format_summary(s: dict) -> str:
    lines = [f"{s['clusters']} clusters by {s['cluster']}, {s['games']} games, {s['seat_games']} seat-games, "
             f"{s['windows']} priority windows with a choice; the teacher's pick stands for more than one "
             f"entity at {s['teacher_pick_merged']} windows; {s['stored_unmatched']} stored picks unmatched",
             f"lead figure: {s['lead']}"]
    if s["cluster"] == "index" and s.get("stores_without_pairs_hash"):
        lines.insert(1, "no pairs hash, deck pairs unchecked: " + ", ".join(s["stores_without_pairs_hash"]))
    lines += [_rate_line(name, r) for name, r in s["rates"].items()]
    lines.append("within this store only (repeated refusals; not a figure to difference across stores):")
    lines += [_rate_line(name, r) for name, r in s["within_store"].items()]
    lines.append("first difference by seat-game: " + ", ".join(f"{k} {v}" for k, v in s["first_diff"].items()))
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="compare two drift_games.jsonl files (a - b)")
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--pair", default="none", choices=("none", "game", "index"))
    ap.add_argument("--cluster", default="game", choices=("game", "index"),
                    help="each side's clusters with --pair none; a paired comparison clusters as it pairs")
    ap.add_argument("--out", default=None, help="also write the table here as JSON")
    a = ap.parse_args()
    try:
        res = difference(read_rows(a.a), read_rows(a.b), a.pair, a.cluster)
    except ValueError as e:
        raise SystemExit(f"[drift] {e}") from e
    if a.pair == "none":
        print(f"unpaired, each side clustered by {res['cluster']}")
    else:
        print(f"paired by {a.pair}: {res['matched']} clusters on both sides; left out, "
              f"{res['unmatched_a']} of a and {res['unmatched_b']} of b")
        if res.get("stores_without_pairs_hash"):
            print("no pairs hash, deck pairs unchecked: " + ", ".join(res["stores_without_pairs_hash"]))
    for name, r in res["rates"].items():
        if r["diff"] is None:
            print(f"{name:32s} no windows on a side")
            continue
        se = f"{r['se']:.4f}" if r["se"] is not None else "n/a"
        print(f"{name:32s} a {r['a']:.4f}  b {r['b']:.4f}  a-b {r['diff']:+.4f} +/- {se}")
    if a.out:
        with open(a.out, "w") as f:
            f.write(json.dumps({"a": a.a, "b": a.b, **res}, indent=1) + "\n")


if __name__ == "__main__":
    main()
