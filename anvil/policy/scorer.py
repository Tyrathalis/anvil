"""ScorerNet: the v2 scorer pilot's network (docs/design/v2-scorer-pilot.md).

Every decision is one function, score(state, context, candidate):

    logit = query(state, context, picks so far) . key(candidate) / sqrt(d)

A context is a factor (which question is asked), the task, the asking method
and a context candidate (the creature a combat row is about, the spell whose
targets are being chosen, the ability a surface resolves). A candidate is an
entity's trunk output, a player, an ability descriptor, a number carried as
its value, or a literal (pass, stop, yes, no, none). A selection is decoded
one pick at a time; each pick is fed back into the query as a running sum.

The scorer has no head per task and no fixed width: a number is a candidate,
so a range of any size is a list of candidates, and a decode runs for as many
picks as its caller asks. The widths that remain (T_MAX, SURF_MAX, X_CLASSES,
COMBAT_COUNT_MAX) belong to today's batch layout and to the server's reply
shape, and are read from the batch or passed in by `act`.

The trunk, the card encoder and the state assembler are AnvilNet's classes at
a fresh initialisation, with a layer norm on the trunk's output that AnvilNet
does not have. The assembler's plan and schedule parameters are built and
never read (about 2.2M of the count). The value head stays: it is an output,
not a decision.

`forward` returns teacher-forced logits in the layouts AnvilNet.forward uses,
so a distillation loss compares the two factor by factor. The two combat
layouts differ, since the scorer has no count head:

    atk_n_logits  (B, A, K+1)  how many of a row's group attack, 0..K
    blk_n_logits  (B, A, K+1)  how many of a blocking group block, 1..K
                               (index 0 closed)

`act` returns what AnvilNet.act returns, so the model server plays it.
"""

from __future__ import annotations

import math

import torch
from torch import nn

from anvil.encoder.cards import CardEncoder
from anvil.policy.model import ATK_TGT_MASK, AnvilNet
from anvil.state.tokens import StateAssembler

LITERALS = {"pass": 0, "stop": 1, "yes": 2, "no": 3, "none": 4}
FACTORS = {
    "choose": 0,  # the priority pick: pass or a candidate
    "target": 1,  # a cast's targets, and the mulligan tuck
    "x": 2,
    "yesno": 3,
    "number": 4,
    "atk_n": 5,  # how many of a combat row's group attack
    "atk_tgt": 6,
    "blk": 7,  # which attacker a combat row blocks, or none
    "blk_n": 8,  # how many of a blocking group block
    "surface": 9,
}
NEG = -1e9
N_FREQ = 8
D_NUM = 2 * N_FREQ + 2  # number_features' width


def number_features(v: torch.Tensor, n_freq: int = N_FREQ) -> torch.Tensor:
    """A number as a feature vector: its value at several scales, with no
    largest representable value. The periodic part repeats every 2^n_freq;
    the signed logarithm tells such values apart. (…,) -> (…, 2 * n_freq + 2)."""
    v = v.to(torch.float32)
    freqs = torch.pi / (2.0 ** torch.arange(n_freq, device=v.device, dtype=torch.float32))
    ang = v.unsqueeze(-1) * freqs
    return torch.cat(
        [ang.sin(), ang.cos(), (torch.sign(v) * torch.log1p(v.abs())).unsqueeze(-1), (v == 0).float().unsqueeze(-1)],
        dim=-1,
    )


def _gather_rows(x: torch.Tensor, rows: torch.Tensor) -> torch.Tensor:
    """x (B, N, d), rows (B, K) with -1 for none -> (B, K, d), zeros at -1."""
    d = x.shape[-1]
    g = x.gather(1, rows.clamp(min=0).unsqueeze(-1).expand(-1, -1, d))
    return g * (rows >= 0).unsqueeze(-1)


def _take(vecs: torch.Tensor, pick: torch.Tensor) -> torch.Tensor:
    """vecs (B, K, d), pick (B,) -> (B, d)."""
    return vecs.gather(1, pick.view(-1, 1, 1).expand(-1, 1, vecs.shape[-1])).squeeze(1)


class ScorerNet(nn.Module):
    arch = "scorer"

    def __init__(
        self,
        card_encoder: CardEncoder,
        n_entity_features: int,
        n_global: int,
        n_players: int,
        n_player_features: int,
        n_methods: int,
        history_k: int,
        d_model: int = 512,
        n_heads: int = 8,
        n_layers: int = 10,
        n_sa: int = 0,
        d_abil: int = 2560,
    ):
        super().__init__()
        from anvil.policy.surfaces import OPT_KINDS, SURF_MAX
        from anvil.training.dataset import COMBAT_COUNT_MAX, KINDS, T_MAX, TASKS, X_CLASSES

        self.cards = card_encoder
        d_card = int(card_encoder.fuse[-1].out_features)  # type: ignore[arg-type]
        self.assemble = StateAssembler(
            d_model, d_card, n_entity_features, n_global, n_players, n_player_features,
            n_methods, history_k, n_sa=n_sa, d_abil=d_abil,
        )
        layer = nn.TransformerEncoderLayer(
            d_model, n_heads, dim_feedforward=4 * d_model, activation="gelu",
            batch_first=True, norm_first=True, dropout=0.0,
        )
        self.trunk = nn.TransformerEncoder(layer, n_layers)
        self.out_norm = nn.LayerNorm(d_model)
        d = d_model
        self.d = d

        # ---- the candidate: one vector space for every kind ----
        self.player_proj = nn.Linear(n_player_features, d)
        self.sa_emb = nn.Embedding(n_sa + 1, 64) if n_sa else None  # +1 = OOV id
        self.kind_emb = nn.Embedding(len(KINDS), 8)
        self.sa_proj = nn.Linear(64 + 8, d)
        self.abil_proj = nn.Linear(d_abil, d)
        self.num_proj = nn.Sequential(nn.Linear(D_NUM, d), nn.GELU(), nn.Linear(d, d))
        self.lit_emb = nn.Embedding(len(LITERALS), d)
        self.opt_kind_emb = nn.Embedding(len(OPT_KINDS), d)
        self.key = nn.Sequential(nn.Linear(d, d), nn.GELU(), nn.Linear(d, d))

        # ---- the context and the query ----
        self.factor_emb = nn.Embedding(len(FACTORS), d)
        self.task_emb = nn.Embedding(len(TASKS), d)
        # +2 = the OOV id and the pad (-1 -> 0), AnvilNet's surf_method_emb layout
        self.method_emb = nn.Embedding(n_methods + 2, d)
        self.ctx_proj = nn.Linear(d, d)
        self.count_proj = nn.Linear(D_NUM, d)  # how many picks this decode has made
        self.query = nn.Sequential(nn.Linear(3 * d, d), nn.GELU(), nn.Linear(d, d))
        # a pick fed back: the context candidate it answered, and the pick
        # not linear: a sum of linear maps of (context, pick) pairs is the same sum when two
        # contexts swap their picks, and would forget which blocker took which attacker
        self.pick_proj = nn.Sequential(nn.Linear(2 * d, d), nn.GELU(), nn.Linear(d, d))

        self.value_head = nn.Sequential(nn.Linear(d, d), nn.GELU(), nn.Linear(d, 1))
        self.register_buffer("abil_vec", torch.zeros(1, d_abil), persistent=False)

        # today's batch layout and the server's reply shape: the number list a
        # number or X ask is scored over (x_classes), the decode lengths act()
        # replies with, the largest group. The scorer itself takes any list.
        self.t_max = T_MAX
        self.surf_max = SURF_MAX
        self.x_classes = X_CLASSES
        self.count_max = COMBAT_COUNT_MAX
        # switches the trainer and server set on AnvilNet; no effect here
        self.value_stopgrad = False
        self.alloc_stopgrad = False

    # ------------------------------------------------------------------
    # the scorer
    # ------------------------------------------------------------------

    def set_ability_table(self, vectors: torch.Tensor) -> None:
        self.abil_vec = vectors.to(self.abil_proj.weight.device, torch.float32).contiguous()

    def load_compat(self, state: dict) -> None:
        """The loader's entry point for a checkpoint; a scorer checkpoint has
        no older layout to absorb."""
        self.load_state_dict(state)

    def _abil(self, idx: torch.Tensor) -> torch.Tensor:
        v = self.abil_vec[idx.clamp(min=0, max=self.abil_vec.shape[0] - 1)]
        return self.abil_proj(v) * (idx >= 0).unsqueeze(-1)

    def _lit(self, name: str, b: int) -> torch.Tensor:
        return self.lit_emb.weight[LITERALS[name]].expand(b, 1, -1)

    def _numbers(self, values: torch.Tensor) -> torch.Tensor:
        """values (K,) or (B, K) -> candidate vectors of the same leading shape."""
        return self.num_proj(number_features(values).to(self.num_proj[0].weight.dtype))  # type: ignore[arg-type]

    def _query(
        self,
        state: torch.Tensor,
        factor: "int | torch.Tensor",
        task: torch.Tensor,
        prev: torch.Tensor,
        n_picked: torch.Tensor,
        ctx: "torch.Tensor | None" = None,
        method: "torch.Tensor | None" = None,
    ) -> torch.Tensor:
        if isinstance(factor, int):
            f = self.factor_emb.weight[factor].expand_as(state)
        else:
            f = self.factor_emb(factor)
        c = f + self.task_emb(task)
        c = c + self.count_proj(number_features(n_picked).to(f.dtype))
        if ctx is not None:
            c = c + self.ctx_proj(ctx)
        if method is not None:
            c = c + self.method_emb(method.clamp(min=0) + 1 * (method >= 0))
        return self.query(torch.cat([state, c, prev], dim=-1))

    def score(self, q: torch.Tensor, cand: torch.Tensor) -> torch.Tensor:
        """q (B, d), cand (B, K, d) candidate vectors -> logits (B, K)."""
        return (self.key(cand) @ q.unsqueeze(-1)).squeeze(-1) / self.d**0.5

    def _feed(self, prev: torch.Tensor, ctx: "torch.Tensor | None", picked: torch.Tensor,
              on: torch.Tensor) -> torch.Tensor:
        c = torch.zeros_like(picked) if ctx is None else ctx
        return prev + self.pick_proj(torch.cat([c, picked], dim=-1)) * on.unsqueeze(-1)

    # ------------------------------------------------------------------
    # the state, and each surface's candidate list
    # ------------------------------------------------------------------

    def _encode(self, batch: dict):
        card_vecs = self.cards(batch["ent_emb"])
        ak = batch.get("stack_ak")
        if ak is not None and "stack_abil" not in batch:
            v = self.abil_vec[ak.clamp(min=0, max=self.abil_vec.shape[0] - 1)]
            batch["stack_abil"] = v * (ak >= 0).unsqueeze(-1)
        tokens, pad = self.assemble(card_vecs, batch)
        out = self.out_norm(self.trunk(tokens, src_key_padding_mask=pad))
        n_ent = batch["entities"].shape[1]
        return out[:, 0], out[:, 1], out[:, 2 : 2 + n_ent]

    def _choose_cands(self, ent_out: torch.Tensor, batch: dict) -> torch.Tensor:
        """(B, C, d): slot 0 = pass, the rest a host entity plus its ability
        descriptor. The ability's text is not read here (the pilot's scope)."""
        b = ent_out.shape[0]
        v = _gather_rows(ent_out, batch["cand_rows"])
        sa = batch["cand_sa"]
        if self.sa_emb is not None:
            desc = self.sa_proj(
                torch.cat([self.sa_emb(sa.clamp(min=0)), self.kind_emb(batch["cand_kind"].clamp(min=0))], dim=-1)
            )
            v = v + desc * (sa >= 0).unsqueeze(-1)
        return torch.cat([self._lit("pass", b), v[:, 1:]], dim=1)

    def _choose_logits(self, state, ent_out, batch, zero, pass_delta: "float | torch.Tensor" = 0.0):
        cands = self._choose_cands(ent_out, batch)
        q = self._query(state, FACTORS["choose"], batch["task"], torch.zeros_like(state), zero)
        lg = self.score(q, cands)
        if not (isinstance(pass_delta, float) and pass_delta == 0.0):
            lg = torch.cat([lg[:, :1] + pass_delta, lg[:, 1:]], dim=1)
        lg = lg.masked_fill(~batch["cand_mask"], NEG)
        allow = batch.get("cand_allow")
        if allow is not None:
            lg = lg.masked_fill(~allow, NEG)
        return lg, cands

    def _target_cands(self, ent_out: torch.Tensor, batch: dict) -> torch.Tensor:
        """(B, N + P + 1, d): entity rows, players, stop (the target decoder's
        class layout)."""
        b = ent_out.shape[0]
        return torch.cat([ent_out, self.player_proj(batch["players"]), self._lit("stop", b)], dim=1)

    def _surface_cands(self, ent_out: torch.Tensor, batch: dict) -> torch.Tensor:
        """(B, O + 1, d): the option set, then stop."""
        b = ent_out.shape[0]
        pis = batch["opt_pi"]
        p_all = self.player_proj(batch["players"])
        v = (
            _gather_rows(ent_out, batch["opt_row"])
            + _gather_rows(p_all, pis)
            + self._abil(batch["opt_ak"])
            + self.opt_kind_emb(batch["opt_kind"].clamp(min=0))
        )
        return torch.cat([v, self._lit("stop", b)], dim=1)

    def _decode(
        self,
        state: torch.Tensor,
        cands: torch.Tensor,
        closed: torch.Tensor,
        steps: int,
        *,
        factor: int,
        task: torch.Tensor,
        ctx: "torch.Tensor | None" = None,
        method: "torch.Tensor | None" = None,
        labels: "torch.Tensor | None" = None,
        lo: "torch.Tensor | None" = None,
        hi: "torch.Tensor | None" = None,
        repeat: "torch.Tensor | None" = None,
        noise: "torch.Tensor | None" = None,
        temperature: float = 1.0,
    ) -> dict:
        """One selection, a pick at a time, over cands (B, K, d) whose LAST
        slot is stop. closed (B, K) marks candidates that are never legal.
        lo / hi given = the option-set rules (stop closed below lo picks and
        forced at hi; a picked option is closed unless `repeat`); absent = a
        candidate may be picked again (the cast decoder's rule). labels (B,
        steps) = teacher forcing (-1 = no pick: the decode has stopped).
        Returns logits (B, steps, K), and without labels the picks (stop
        latched) with their summed log-probability and entropy."""
        b, k, _ = cands.shape
        stop = k - 1
        dev = cands.device
        prev = torch.zeros_like(state)
        n_picked = torch.zeros(b, dtype=torch.int64, device=dev)
        picked = torch.zeros(b, k, dtype=torch.bool, device=dev)
        stopped = torch.zeros(b, dtype=torch.bool, device=dev)
        logp = torch.zeros(b, device=dev)
        ent = torch.zeros(b, device=dev)
        cols = torch.arange(k, device=dev).unsqueeze(0)
        logits, picks = [], []
        for t in range(steps):
            q = self._query(state, factor, task, prev, n_picked, ctx=ctx, method=method)
            mask = closed
            if lo is not None:
                assert hi is not None, "lo and hi come together"
                seen = picked if repeat is None else picked & ~repeat.unsqueeze(-1)
                mask = mask | seen
                mask = mask | ((cols == stop) & (n_picked < lo).unsqueeze(-1))
                mask = mask | ((cols != stop) & (n_picked >= hi).unsqueeze(-1))
            lg = self.score(q, cands).masked_fill(mask, NEG)
            logits.append(lg)
            if labels is not None:
                pick = labels[:, t]
                pick = torch.where(pick >= 0, pick, torch.full_like(pick, stop))
            else:
                lgf = lg.float()
                raw = lgf.argmax(-1) if noise is None else (lgf + noise[:, t]).argmax(-1)
                pick = torch.where(stopped, torch.full_like(raw, stop), raw)
                if noise is not None:
                    lp = torch.log_softmax(lgf / temperature, dim=-1)
                    active = (~stopped).float()
                    logp = logp + lp.gather(1, pick.unsqueeze(1)).squeeze(1) * active
                    ent = ent - (lp.exp() * lp).sum(-1) * active
                picks.append(pick)
            is_stop = pick == stop
            stopped = stopped | is_stop
            picked = picked | (nn.functional.one_hot(pick, k).bool() & ~is_stop.unsqueeze(-1))
            n_picked = n_picked + (~is_stop).long()
            prev = self._feed(prev, ctx, _take(cands, pick), ~is_stop)
        out = {"logits": torch.stack(logits, dim=1)}
        if labels is None:
            out["picks"] = torch.stack(picks, dim=1)
            out["logp"] = logp
            out["ent"] = ent
        return out

    def _surface(self, state, ent_out, batch, steps, labels=None, noise=None, temperature=1.0):
        cands = self._surface_cands(ent_out, batch)
        b = cands.shape[0]
        closed = torch.cat(
            [~batch["opt_mask"], torch.zeros(b, 1, dtype=torch.bool, device=cands.device)], dim=1
        )
        rep = batch["opt_repeat"].bool() if "opt_repeat" in batch else None
        return self._decode(
            state, cands, closed, steps, factor=FACTORS["surface"], task=batch["task"],
            ctx=self._abil(batch["surf_ctx_ak"]), method=batch["surf_method"],
            labels=labels, lo=batch["opt_min"], hi=batch["opt_max"], repeat=rep,
            noise=noise, temperature=temperature,
        )

    def _ctx_row(self, ent_out: torch.Tensor, batch: dict) -> torch.Tensor:
        return _gather_rows(ent_out, batch["ctx_row"].unsqueeze(1)).squeeze(1)

    def _yesno_logit(self, state, ent_out, batch, zero) -> torch.Tensor:
        b = state.shape[0]
        q = self._query(state, FACTORS["yesno"], batch["task"], torch.zeros_like(state), zero,
                        ctx=self._ctx_row(ent_out, batch))
        lg = self.score(q, torch.cat([self._lit("no", b), self._lit("yes", b)], dim=1))
        return lg[:, 1] - lg[:, 0]

    def _number_logits(self, state, ent_out, batch, zero) -> torch.Tensor:
        """Scores over the numbers 0..x_classes-1, closed outside [lo, hi]. The
        list is today's batch layout; the scorer takes any list."""
        vals = torch.arange(self.x_classes, device=state.device)
        cands = self._numbers(vals).unsqueeze(0).expand(state.shape[0], -1, -1)
        q = self._query(state, FACTORS["number"], batch["task"], torch.zeros_like(state), zero,
                        ctx=self._ctx_row(ent_out, batch))
        lg = self.score(q, cands)
        return lg.masked_fill(
            (vals < batch["num_lo"].unsqueeze(-1)) | (vals > batch["num_hi"].unsqueeze(-1)), NEG
        )

    def _x_logits(self, state, src, batch, zero) -> torch.Tensor:
        vals = torch.arange(self.x_classes, device=state.device)
        cands = self._numbers(vals).unsqueeze(0).expand(state.shape[0], -1, -1)
        q = self._query(state, FACTORS["x"], batch["task"], torch.zeros_like(state), zero, ctx=src)
        return self.score(q, cands)

    def _combat(self, state, ent_out, batch, labels: "dict | None" = None,
                noise: "dict | None" = None, temperature: float = 1.0) -> dict:
        """Attack and block, one combat row at a time; every row's picks are
        fed to the rows after it. An attack row answers how many of its group
        attack (0..count) and then what they attack; a block row answers which
        attacker it blocks (or none) and then how many of its group block.
        labels = the teacher-forced picks {n (B, A), tgt (B, A), blk (B, A)},
        -1 where the stored game has none. Without labels the rows are decoded
        (greedy, or sampled under AnvilNet's noise layout)."""
        from anvil.training.dataset import TASKS

        b, a = batch["cmb_rows"].shape
        dev = state.device
        task = batch["task"]
        is_atk = task == TASKS["attack"]
        kmax = int(batch["cmb_count"].max().clamp(min=1)) if labels is not None else self.count_max
        kmax = max(kmax, 1)
        vals = torch.arange(kmax + 1, device=dev)
        num_c = self._numbers(vals).unsqueeze(0).expand(b, -1, -1)  # (B, K+1, d)
        tgt_c = torch.cat([ent_out, self.player_proj(batch["players"])], dim=1)  # (B, N+P, d)
        blk_c = torch.cat([_gather_rows(ent_out, batch["blk_atk_rows"]), self._lit("none", b)], dim=1)
        m = blk_c.shape[1] - 1

        ent_illegal = ~batch["ent_mask"]
        p_illegal = torch.zeros(b, batch["players"].shape[1], dtype=torch.bool, device=dev)
        if ATK_TGT_MASK and "atk_tgt_ok" in batch:
            ent_illegal = ent_illegal | ~batch["atk_tgt_ok"]
            if p_illegal.shape[1] > 0:
                p_illegal[:, 0] = True  # the seat itself
        tgt_closed = torch.cat([ent_illegal, p_illegal], dim=1)
        blk_closed = torch.cat([~batch["blk_atk_mask"], torch.zeros(b, 1, dtype=torch.bool, device=dev)], dim=1)

        f_first = torch.where(is_atk, FACTORS["atk_n"], FACTORS["blk"])
        f_second = torch.where(is_atk, FACTORS["atk_tgt"], FACTORS["blk_n"])
        prev = torch.zeros_like(state)
        done = torch.zeros(b, dtype=torch.int64, device=dev)
        o: dict[str, list] = {k: [] for k in ("atk_n", "atk_tgt", "blk", "blk_n")}
        picks: dict[str, list] = {k: [] for k in ("n", "tgt", "blk")}
        mu: dict[str, list] = {k: [] for k in (
            "lp_atk", "lp_cnt", "lp_tgt", "lp_blk", "ent_atk", "ent_cnt", "ent_tgt", "ent_blk")}

        def sample(lg, nz, name=None):
            lgf = lg.float()
            if nz is None:
                return lgf.argmax(-1)
            pick = (lgf + nz).argmax(-1)
            if name:
                lp = torch.log_softmax(lgf / temperature, dim=-1)
                mu[f"lp_{name}"].append(lp.gather(1, pick.unsqueeze(1)).squeeze(1))
                if f"ent_{name}" in mu:
                    mu[f"ent_{name}"].append(-(lp.exp() * lp).sum(-1))
            return pick

        for r in range(a):
            row = _gather_rows(ent_out, batch["cmb_rows"][:, r : r + 1]).squeeze(1)
            real = batch["cmb_rows"][:, r] >= 0
            count = batch["cmb_count"][:, r].clamp(min=1)
            over = vals.unsqueeze(0) > count.unsqueeze(-1)  # (B, K+1)

            # ---- first pick: attack -> how many; block -> which attacker ----
            q = self._query(state, f_first, task, prev, done, ctx=row)
            n_lg = self.score(q, num_c).masked_fill(over, NEG)
            b_lg = self.score(q, blk_c).masked_fill(blk_closed, NEG)
            o["atk_n"].append(n_lg)
            o["blk"].append(b_lg)
            if labels is not None:
                n_pick = labels["n"][:, r]
                b_pick = labels["blk"][:, r]
            else:
                # the attack number is decoded as AnvilNet decodes it: attack
                # or not, then how many, so one noise layout serves both nets
                lgf = n_lg.float()
                # log-odds of sending at least one; closed numbers add nothing
                yes_logit = torch.logsumexp(lgf[:, 1:], dim=-1) - lgf[:, 0]
                rest = lgf.clone()
                rest[:, 0] = NEG
                if noise is None:
                    yes = yes_logit > 0
                    k_pick = rest.argmax(-1)
                else:
                    yes = (yes_logit + noise["atk"][:, r]) > 0
                    k_pick = (rest[:, 1:] + noise["cnt"][:, r, :kmax]).argmax(-1) + 1
                    z = yes_logit / temperature
                    mu["lp_atk"].append(nn.functional.logsigmoid(torch.where(yes, z, -z)))
                    pz = torch.sigmoid(z)
                    mu["ent_atk"].append(
                        -(pz * nn.functional.logsigmoid(z) + (1 - pz) * nn.functional.logsigmoid(-z))
                    )
                    lpk = torch.log_softmax(rest[:, 1:] / temperature, dim=-1)
                    mu["lp_cnt"].append(lpk.gather(1, (k_pick - 1).unsqueeze(1)).squeeze(1))
                    mu["ent_cnt"].append(-(lpk.exp() * lpk).sum(-1))
                n_pick = torch.where(yes, k_pick, torch.zeros_like(k_pick))
                b_pick = sample(b_lg, None if noise is None else noise["blk"][:, r], "blk")
            n_on = is_atk & real & (n_pick >= 0)
            b_on = ~is_atk & real & (b_pick >= 0)
            first = torch.where(
                is_atk.unsqueeze(-1), _take(num_c, n_pick.clamp(min=0)), _take(blk_c, b_pick.clamp(min=0))
            )
            prev = self._feed(prev, row, first, n_on | b_on)
            done = done + (n_on | b_on).long()

            # ---- second pick: attack -> the defender; block -> how many ----
            q = self._query(state, f_second, task, prev, done, ctx=row)
            t_lg = self.score(q, tgt_c).masked_fill(tgt_closed, NEG)
            k_lg = self.score(q, num_c).masked_fill(over | (vals == 0).unsqueeze(0), NEG)
            o["atk_tgt"].append(t_lg)
            o["blk_n"].append(k_lg)
            if labels is not None:
                t_pick = labels["tgt"][:, r]
                k2 = labels["n"][:, r]
            else:
                t_pick = sample(t_lg, None if noise is None else noise["atk_tgt"][:, r], "tgt")
                if noise is None:
                    k2 = k_lg.float().argmax(-1)
                else:
                    k2 = (k_lg.float()[:, 1:] + noise["cnt"][:, r, :kmax]).argmax(-1) + 1
                    lpk = torch.log_softmax(k_lg.float()[:, 1:] / temperature, dim=-1)
                    lp_b = lpk.gather(1, (k2 - 1).unsqueeze(1)).squeeze(1)
                    mu["lp_cnt"][-1] = torch.where(is_atk, mu["lp_cnt"][-1], lp_b)
                    mu["ent_cnt"][-1] = torch.where(is_atk, mu["ent_cnt"][-1], -(lpk.exp() * lpk).sum(-1))
            t_on = is_atk & real & (n_pick > 0) & (t_pick >= 0)
            k_on = ~is_atk & real & (b_pick >= 0) & (b_pick < m) & (count > 1) & (k2 >= 1)
            second = torch.where(
                is_atk.unsqueeze(-1), _take(tgt_c, t_pick.clamp(min=0)), _take(num_c, k2.clamp(min=0))
            )
            prev = self._feed(prev, row, second, t_on | k_on)
            done = done + (t_on | k_on).long()
            if labels is None:
                picks["n"].append(torch.where(is_atk, n_pick, k2))
                picks["tgt"].append(t_pick)
                picks["blk"].append(b_pick)

        out = {
            "atk_n_logits": torch.stack(o["atk_n"], dim=1),
            "atk_tgt_logits": torch.stack(o["atk_tgt"], dim=1),
            "blk_logits": torch.stack(o["blk"], dim=1),
            "blk_n_logits": torch.stack(o["blk_n"], dim=1),
        }
        if labels is None:
            out.update({k: torch.stack(v, dim=1) for k, v in picks.items()})
            out.update({k: torch.stack(v, dim=1) for k, v in mu.items() if v})
        return out

    @staticmethod
    def combat_labels(batch: dict) -> dict:
        """The stored combat picks as the scorer's teacher-forced labels."""
        atk = batch["atk_label"]
        cnt = batch["cmb_count_label"]
        n = torch.where(cnt >= 0, cnt + 1, torch.ones_like(cnt))  # a group of one, or unlabelled: 1
        n = torch.where(atk == 0, torch.zeros_like(n), n)
        n = torch.where((atk < 0) & (batch["blk_label"] < 0), torch.full_like(n, -1), n)
        return {"n": n, "tgt": batch["atk_tgt_labels"], "blk": batch["blk_label"]}

    # ------------------------------------------------------------------
    # AnvilNet's two entry points
    # ------------------------------------------------------------------

    @torch.no_grad()
    def combat_free(self, batch: dict) -> dict:
        """The combat logits when the rows are decoded on the net's own greedy
        picks, as act() does, in place of the stored ones. A diagnostic: a
        teacher that decides its rows independently has the same distribution
        at a row whatever the earlier rows picked, so these compare with it
        directly. Only a row's first factor is returned (how many attack, which
        attacker is blocked): its second is asked after the net's own first pick,
        which need not be the stored one the teacher's rows are indexed by."""
        state, _, ent_out = self._encode(batch)
        out = self._combat(state, ent_out, batch)
        return {k: out[k] for k in ("atk_n_logits", "blk_logits")}

    def forward(self, batch: dict) -> dict:
        state, plan, ent_out = self._encode(batch)
        b = state.shape[0]
        zero = torch.zeros(b, dtype=torch.int64, device=state.device)
        logits, cands = self._choose_logits(state, ent_out, batch, zero)

        # the chosen candidate is the context of its targets and its X
        lab = batch["label"].clamp(min=0)
        src = _take(cands, lab) * (batch["label"] > 0).unsqueeze(-1)
        tcands = self._target_cands(ent_out, batch)
        closed = AnvilNet._tgt_pad(batch, ent_out, batch["players"].shape[1], batch["label"])
        tl = batch["tgt_labels"]
        tgt = self._decode(
            state, tcands, closed, tl.shape[1], factor=FACTORS["target"], task=batch["task"],
            ctx=src, labels=tl,
        )
        out = {
            "policy_logits": logits,
            "tgt_logits": tgt["logits"],
            "x_logits": self._x_logits(state, src, batch, zero),
            "bool_logit": self._yesno_logit(state, ent_out, batch, zero),
            "num_logits": self._number_logits(state, ent_out, batch, zero),
            "plan": plan,
            "value_logit": self.value_head(state).squeeze(-1),
        }
        if bool((batch["cmb_rows"] >= 0).any()):
            out.update(self._combat(state, ent_out, batch, labels=self.combat_labels(batch)))
        if "opt_row" in batch:
            sl = batch["surf_labels"]
            out["surf_logits"] = self._surface(state, ent_out, batch, sl.shape[1], labels=sl)["logits"]
        return out

    @torch.no_grad()
    def act(
        self,
        batch: dict,
        pass_delta: "float | torch.Tensor" = 0.0,
        noise: "dict | None" = None,
        temperature: float = 1.0,
        sched_decode: bool = False,
    ) -> dict:
        """AnvilNet.act's reply from the scorer: greedy, or sampled under the
        same noise tensors with the same logp_* / ent_* bookkeeping."""
        state, plan, ent_out = self._encode(batch)
        b = state.shape[0]
        dev = state.device
        zero = torch.zeros(b, dtype=torch.int64, device=dev)
        n_ent = ent_out.shape[1]
        mu: dict[str, torch.Tensor] = {}

        def cat_pick(lg, nz, name):
            if noise is None:
                return lg.argmax(-1)
            lgf = lg.float()
            pick = (lgf + nz).argmax(-1)
            lp = torch.log_softmax(lgf / temperature, dim=-1)
            mu[f"logp_{name}"] = lp.gather(-1, pick.unsqueeze(-1)).squeeze(-1)
            mu[f"ent_{name}"] = -(lp.exp() * lp).sum(-1)
            return pick

        logits, cands = self._choose_logits(state, ent_out, batch, zero, pass_delta=pass_delta)
        choice = cat_pick(logits, noise and noise["choice"], "choice")
        src = _take(cands, choice) * (choice > 0).unsqueeze(-1)

        tcands = self._target_cands(ent_out, batch)
        closed = AnvilNet._tgt_pad(batch, ent_out, batch["players"].shape[1], choice)
        tgt = self._decode(
            state, tcands, closed, self.t_max + 1, factor=FACTORS["target"], task=batch["task"],
            ctx=src, noise=None if noise is None else noise["tgt"], temperature=temperature,
        )
        if noise is not None:
            mu["logp_tgt"], mu["ent_tgt"] = tgt["logp"], tgt["ent"]
        x_cls = cat_pick(self._x_logits(state, src, batch, zero), noise and noise["x"], "x")

        yn = self._yesno_logit(state, ent_out, batch, zero)
        if noise is None:
            bool_pick = yn > 0
        else:
            ynf = yn.float()
            bool_pick = (ynf + noise["bool"]) > 0
            z = ynf / temperature
            mu["logp_bool"] = nn.functional.logsigmoid(torch.where(bool_pick, z, -z))
            pz = torch.sigmoid(z)
            mu["ent_bool"] = -(pz * nn.functional.logsigmoid(z) + (1 - pz) * nn.functional.logsigmoid(-z))
        num = cat_pick(self._number_logits(state, ent_out, batch, zero), noise and noise["num"], "num")

        a = batch["cmb_rows"].shape[1]
        m = batch["blk_atk_rows"].shape[1]
        if bool((batch["cmb_rows"] >= 0).any()):
            cmb = self._combat(state, ent_out, batch, noise=noise, temperature=temperature)
            n_pick, atk_tgt, blk_pick = cmb["n"], cmb["tgt"], cmb["blk"]
            if noise is not None:
                mu["logp_atk"], mu["ent_atk"] = cmb["lp_atk"], cmb["ent_atk"]
                mu["logp_cnt"], mu["ent_cnt"] = cmb["lp_cnt"], cmb["ent_cnt"]
                mu["logp_atk_tgt"], mu["ent_atk_tgt"] = cmb["lp_tgt"], cmb["ent_tgt"]
                mu["logp_blk"], mu["ent_blk"] = cmb["lp_blk"], cmb["ent_blk"]
        else:
            n_pick = torch.zeros(b, a, dtype=torch.int64, device=dev)
            atk_tgt = torch.zeros(b, a, dtype=torch.int64, device=dev)
            blk_pick = torch.full((b, a), m, dtype=torch.int64, device=dev)
            if noise is not None:
                for k in ("logp_atk", "ent_atk", "logp_cnt", "ent_cnt", "logp_atk_tgt", "ent_atk_tgt",
                          "logp_blk", "ent_blk"):
                    mu[k] = torch.zeros(b, a, device=dev)

        extra: dict = {}
        if "opt_row" in batch:
            sd = self._surface(
                state, ent_out, batch, self.surf_max + 1,
                noise=noise["surf"] if noise is not None and "surf" in noise else None,
                temperature=temperature,
            )
            extra["surf_picks"] = sd["picks"]
            extra["surf_logp"] = sd["logp"]
        return {
            "choice": choice,
            "policy_logits": logits,
            # the payment gate and the allocation head are not in the pilot:
            # both read as never
            "pay_gate": torch.zeros(b, device=dev),
            "alloc": torch.zeros(b, device=dev),
            "plan": plan,
            **extra,
            "tgt_picks": tgt["picks"],
            "x_cls": x_cls,
            "n_ent": n_ent,
            "stop_idx": n_ent + batch["players"].shape[1],
            "bool": bool_pick,
            "num": num,
            "win": torch.sigmoid(self.value_head(state).squeeze(-1)),
            "atk_yes": n_pick > 0,
            "cmb_count": n_pick.clamp(min=1),
            "atk_tgt": atk_tgt,
            "blk_pick": blk_pick,
            **mu,
        }


def teacher_attack_number(atk_logits: torch.Tensor, cnt_logits: torch.Tensor, count: torch.Tensor,
                          k: int) -> torch.Tensor:
    """AnvilNet's two attack heads as one distribution over how many of a
    group attack: log p(0) = log(1 - p_attack); log p(j) = log p_attack +
    log p_count(j), and a group of one has only j = 1. atk (B, A), cnt (B, A,
    Kc) over 1..Kc, count (B, A) -> log-probabilities (B, A, k + 1)."""
    lp_yes = nn.functional.logsigmoid(atk_logits.float())
    lp_no = nn.functional.logsigmoid(-atk_logits.float())
    lc = torch.log_softmax(cnt_logits.float(), dim=-1)  # closed above the group size
    kc = lc.shape[-1]
    out = torch.full((*atk_logits.shape, k + 1), -math.inf, device=atk_logits.device)
    out[..., 0] = lp_no
    w = min(k, kc)
    out[..., 1 : w + 1] = lp_yes.unsqueeze(-1) + lc[..., :w]
    return out
