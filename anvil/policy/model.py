"""AnvilNet: the card encoder, the state assembler, the trunk and every decision head.

Trunk: pre-LN transformer encoder, d=512, 8 heads, 10 layers. The priority
pointer scores PASS + candidate rows. A candidate is a (host entity, SA
descriptor) pair — the key adds a learned SA-string-vocab + kind embedding
when n_sa > 0 (n_sa=0 is the host-level architecture of the oldest
checkpoints). Target / X / one-field heads and the win-prob value head sit
beside it. The turn-plan latent (§3) is the second read-out token
(out[:, 1]); the plan aux heads (plan_*) supervise it.

Combat heads: factorized per-candidate-row declare-attackers/blockers —
attack yes/no logit + dedup count classes + target pointer per row; block
pointer over attacker rows ∪ a learned none key. Factorized, not
autoregressive.

Further heads: the payment head (pay_*), the schedule surface (sched_*), the
option-set surface decoder (surf_*, ADR-0105), the option scorer (opt_*,
score_options), the allocation head (alloc_*, ADR-0109) and the ability
table projections (abil_*, cand_abil_proj). A checkpoint older than a head
loads through load_compat, which leaves that head at its fresh init. A head
that was never fitted does not serve (the server's has_* checks).
"""

from __future__ import annotations

import os

import torch
from torch import nn

from anvil.encoder.cards import CardEncoder
from anvil.state.tokens import StateAssembler

# ADR-0137: the attack-target head scores only legal defenders. The variable
# restores the unmasked head for a control run; it is read once at import.
ATK_TGT_MASK = not os.environ.get("ANVIL_NO_ATK_TGT_MASK")


def masked_cross_entropy(logits, labels, ignore_index: int = -1):
    """Cross-entropy over the labelled rows; ZERO (not NaN) when a batch has none.
    `F.cross_entropy(..., ignore_index)` with reduction="mean" over zero valid
    rows returns NaN, and the target term was the one term in `losses` without
    an `.any()` guard — a NaN there poisons the whole step. Small-batch BC
    hits it; at batch 256 over priority windows a batch without a cast is
    essentially impossible."""
    valid = labels != ignore_index
    if not bool(valid.any()):
        return logits.new_zeros(())
    return nn.functional.cross_entropy(logits, labels, ignore_index=ignore_index)


def pad_state_proj(cur_w: torch.Tensor, saved_w: torch.Tensor, n_global: int) -> torch.Tensor:
    """A saved state_proj weight (globals + players columns, an older globals
    layout) re-laid onto today's column layout with ZERO weights on the new
    globals columns: the saved input x, mapped to today's layout through the
    same column map (widen_globals_columns), projects to the same output."""
    from anvil.encoder.transform import widen_globals_columns

    grow = cur_w.shape[1] - saved_w.shape[1]
    n_saved = n_global - grow  # the saved globals width
    cols = widen_globals_columns(n_saved)
    saved_w = saved_w.to(cur_w.device, cur_w.dtype)  # a CPU-loaded state onto a CUDA net
    padded = cur_w.new_zeros(cur_w.shape)
    padded[:, cols] = saved_w[:, :n_saved]
    padded[:, n_global:] = saved_w[:, n_saved:]
    return padded


class AnvilNet(nn.Module):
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
        self.cards = card_encoder
        d_card = card_encoder.fuse[-1].out_features
        self.assemble = StateAssembler(
            d_model,
            d_card,
            n_entity_features,
            n_global,
            n_players,
            n_player_features,
            n_methods,
            history_k,
            n_sa=n_sa,
            d_abil=d_abil,
        )
        layer = nn.TransformerEncoderLayer(
            d_model,
            n_heads,
            dim_feedforward=4 * d_model,
            activation="gelu",
            batch_first=True,
            norm_first=True,
            dropout=0.0,
        )
        self.trunk = nn.TransformerEncoder(layer, n_layers)
        self.pass_head = nn.Sequential(
            nn.Linear(d_model, d_model), nn.GELU(), nn.Linear(d_model, 1)
        )
        self.ptr_query = nn.Linear(d_model, d_model)
        self.ptr_key = nn.Linear(d_model, d_model)
        # SA-level candidates (M2 D2): the pointer key is the host entity's
        # trunk output plus a learned SA-descriptor vector (string-vocab
        # embedding + kind). n_sa=0 reproduces the M1 host-level architecture
        # (old checkpoints load and serve unchanged).
        if n_sa:
            self.sa_emb = nn.Embedding(n_sa + 1, 64)  # +1 = OOV id
            # ADR-0111: the ability TEXT beside the string id — the
            # pinned table's vector (keyed by the option's `ak`) projected into the
            # same 64-dim descriptor, zero-init (day-zero byte-identical; the
            # re-warm moves it). An OOV string (a card the vocab never saw) keys
            # on its text alone: a new set is an append, not a vocab rebuild.
            self.cand_abil_proj = nn.Linear(d_abil, 64)
            nn.init.zeros_(self.cand_abil_proj.weight)
            nn.init.zeros_(self.cand_abil_proj.bias)
            self.kind_emb = nn.Embedding(4, 8)  # dataset.KINDS
            self.sa_proj = nn.Linear(64 + 8, d_model)
        else:
            self.sa_emb = None
        self.value_head = nn.Sequential(
            nn.Linear(d_model, d_model), nn.GELU(), nn.Linear(d_model, 1)
        )
        # ADR-0119 ladder rung 2: a training-time switch, not an
        # architecture parameter (checkpoints carry no trace of it; the
        # trainer sets it from --value-stopgrad-trunk). When set, the value
        # head reads a DETACHED [STATE] read-out, so every value-side term
        # (V-trace, the anchor, the distill carry's value BCE) trains the
        # head alone and the trunk is the policy's — the drift's cause
        # removed by construction (ADR-0118: the loss lives in the trunk's
        # representation, fed by the value loss).
        self.value_stopgrad = False
        # The allocation head's twin of the switch above (the trainer sets it
        # from --alloc-stopgrad-trunk): when set, the head's loss trains the
        # head alone. Forward values do not change, so a server never sets it.
        self.alloc_stopgrad = False
        # target decoder (rung 1, autoregressive over T_MAX+1 slots incl. STOP)
        from anvil.training.dataset import T_MAX, TASKS, X_CLASSES

        self.t_max = T_MAX
        self.tgt_query = nn.Linear(3 * d_model, d_model)
        self.tgt_key = nn.Linear(d_model, d_model)
        self.player_key = nn.Linear(6, d_model)  # PLAYER_FEATURES -> key/vec
        self.stop_key = nn.Parameter(torch.randn(d_model) / d_model**0.5)
        self.slot_emb = nn.Parameter(torch.zeros(T_MAX + 1, d_model))
        self.x_head = nn.Sequential(
            nn.Linear(2 * d_model, d_model), nn.GELU(), nn.Linear(d_model, X_CLASSES)
        )
        # one-field heads (rung-1 family: mull_keep/trigger/binary as bools,
        # number as [lo,hi]-masked classes); input = [STATE] ⊕ ctx-entity ⊕ task
        self.task_emb = nn.Embedding(len(TASKS), 64)
        # ADR-0105: the option-set decoder for the decision
        # surfaces = THIS target decoder (tgt_query / tgt_key / player_key /
        # stop_key) restricted to a named option set, with the resolving
        # ability's table vector as the "source" the cast decoder gets from
        # its chosen candidate. New parameters only (fresh init; no priority
        # window reads them): the ability-table projection, an option-kind
        # embedding, the surface slot embeddings, a shape (task) embedding
        # and a method embedding for the query. The ability table itself is
        # a non-persistent buffer set from the cache (set_ability_table).
        from anvil.policy.surfaces import OPT_KINDS, SURF_MAX

        self.surf_max = SURF_MAX
        # role-specific copies of the target decoder's query / key maps —
        # initialized FROM the trained tgt_query / tgt_key on load (load_compat)
        # so a surface decodes in the cast decoder's entity space at day zero
        # and trains freely without moving cast targeting (byte-identical
        # priority windows; the option-set mechanism stays one decoder)
        self.surf_query = nn.Linear(3 * d_model, d_model)
        self.surf_key = nn.Linear(d_model, d_model)
        self.abil_proj = nn.Linear(d_abil, d_model)
        self.opt_kind_emb = nn.Embedding(len(OPT_KINDS), d_model)
        nn.init.zeros_(self.opt_kind_emb.weight)
        self.surf_slot_emb = nn.Parameter(torch.zeros(SURF_MAX + 1, d_model))
        self.surf_task_emb = nn.Embedding(len(TASKS), d_model)
        nn.init.zeros_(self.surf_task_emb.weight)
        # +2 = the OOV id (n_methods: a method the pinned vocab never saw, e.g.
        # playTriggerTargets) and the pad (-1 -> 0); (n_methods + 1) rows would
        # index one past the end on the OOV id
        self.surf_method_emb = nn.Embedding(n_methods + 2, d_model)
        nn.init.zeros_(self.surf_method_emb.weight)
        self.register_buffer("abil_vec", torch.zeros(1, d_abil), persistent=False)
        self.bool_head = nn.Sequential(
            nn.Linear(2 * d_model + 64, d_model), nn.GELU(), nn.Linear(d_model, 1)
        )
        self.num_head = nn.Sequential(
            nn.Linear(2 * d_model + 64, d_model), nn.GELU(), nn.Linear(d_model, X_CLASSES)
        )
        # combat heads (M2 D5): factorized per-candidate-row declarations.
        # Row input = candidate entity output ⊕ [STATE]. Param names keep the
        # atk_/blk_/cmb_ prefixes — load_compat lets pre-D5 checkpoints load
        # with these at fresh init.
        from anvil.training.dataset import COMBAT_COUNT_MAX

        self.atk_head = nn.Sequential(
            nn.Linear(2 * d_model, d_model), nn.GELU(), nn.Linear(d_model, 1)
        )
        self.cmb_count_head = nn.Sequential(
            nn.Linear(2 * d_model, d_model), nn.GELU(), nn.Linear(d_model, COMBAT_COUNT_MAX)
        )
        self.atk_tgt_query = nn.Linear(2 * d_model, d_model)
        self.atk_tgt_key = nn.Linear(d_model, d_model)
        self.atk_player_key = nn.Linear(n_player_features, d_model)
        self.blk_query = nn.Linear(2 * d_model, d_model)
        self.blk_key = nn.Linear(d_model, d_model)
        self.blk_none = nn.Parameter(torch.randn(d_model) / d_model**0.5)
        # payment sub-head params (M9 rung 3, Option A — no new head, the
        # pointer path scores goal options): a per-task option-0 bias (init
        # +2.0 on pay_class = argmax-auto at init with ~10-12% sampled
        # exploration; zero for every other task) and a ZERO-init goal-kind
        # embedding added into pay candidates' keys (zero = day-zero logits
        # unchanged; the ent_proj zero-pad precedent). The pay_ prefix keeps
        # pre-M9 checkpoints loadable at these inits.
        from anvil.training.dataset import PAY_KINDS

        self.pay_bias = nn.Parameter(torch.zeros(len(TASKS)))
        self._pay_task = TASKS["pay_class"]
        with torch.no_grad():
            self.pay_bias[TASKS["pay_class"]] = 2.0
        self.pay_kind_emb = nn.Embedding(len(PAY_KINDS), d_model)
        nn.init.zeros_(self.pay_kind_emb.weight)
        # M10 R5 (actuation pin 1, slot-conditions): the plan's schedule-
        # consistent goal option arrives as a MARKED candidate — a zero-init
        # vector added into the marked candidate's key (day-zero no-op; the
        # pay_kind_emb convention). Never dictates: follow/deviate is
        # telemetry (paymark_follow).
        self.pay_mark_emb = nn.Parameter(torch.zeros(d_model))
        # ADR-0105: the payment ROLE-COPY head — a
        # payment window scores its goal options with pay_query / pay_key
        # (initialized as copies of the priority pointer's maps by load_compat)
        # over the goal's PLAN as an entity SET (the mean trunk output of the
        # tapped entities; the M9 one-representative row is the fallback when
        # the set is absent) + the goal-kind embedding. Every other window
        # keeps the priority pointer untouched. The pay_ prefix keeps the
        # server's has_pay gate and the pay-only fits' trainable set.
        self.pay_query = nn.Linear(d_model, d_model)
        self.pay_key = nn.Linear(d_model, d_model)
        # ADR-0105: the payment DEVIATION GATE —
        # P(this payment window is a positive: some goal beats auto by the
        # leaf's bar) from the state read-out, trained with BCE on the pool's
        # free label (the pivotality pattern). The served head deviates only
        # where the gate clears p*; the picks stay the pointer's. Init = the
        # pool's base rate (logit −2.05 ≈ 11%), weights zero: an unfitted
        # gate never clears a serve threshold — never-serve-fresh-init by
        # construction. The pay_ prefix keeps load_compat + the trainable set.
        self.pay_gate = nn.Linear(d_model, 1)
        nn.init.zeros_(self.pay_gate.weight)
        with torch.no_grad():
            self.pay_gate.bias.fill_(-2.05)
        # ADR-0109 item 2: THE ALLOCATION HEAD — P(the
        # search would act at this priority window: its margin >= the acting
        # bar) from the [STATE] read-out, the pivotality head generalized
        # (fork D served, fork L's first output). Trained by BCE on the
        # search's own rows (scripts/alloc_fit.py fit; the loop regenerates
        # them per cycle); served on the "anvil.alloc" ask, where the worker
        # searches at p >= tau plus a uniform floor. Init = the era's base
        # rate (logit -2.29 ~ 9.2%), weights zero; the server serves the tag
        # only with an alloc_fit record (an unfitted head never allocates).
        self.alloc_head = nn.Linear(d_model, 1)
        nn.init.zeros_(self.alloc_head.weight)
        with torch.no_grad():
            self.alloc_head.bias.fill_(-2.29)
        # D6 plan-latent aux heads (m9-d6-plan-latent-spec §2, ADR-0074 joint
        # selection): emission supervision on out[:, 1] at turn-first windows.
        # plan_act_head = multi-hot over the SA vocab (+OOV) + 3 summary bits
        # (land_played / any_ability / attacked); plan_delta_head = the six
        # end-of-turn delta axes. Both only ever touched by the aux loss.
        self.plan_act_head = nn.Linear(d_model, (n_sa + 1 if n_sa else 1) + 3)
        self.plan_delta_head = nn.Sequential(
            nn.Linear(d_model, d_model), nn.GELU(), nn.Linear(d_model, 6)
        )
        # M10 v2 schedule surface (m10-build-spec §2). The decode head is the
        # emission surface: autoregressive pointer over the emission window's
        # candidates, SCHED_CAP+1 steps, class space = the candidate index
        # space with index 0 (the PASS slot) meaning STOP — mask reuses
        # cand_mask verbatim. Query conditions on [STATE] ⊕ [PLAN] ⊕ prev
        # (the [PLAN] readout is the emission representation, R1 continuity).
        # E head reads [PLAN] (7 EOT resource axes, v2_target_probe axes
        # verbatim); R head reads the per-step decoder state ⊕ picked vec
        # (2 running-ledger axes after slot k — the probe's emission-window
        # definition, per-slot). All supervised-only; never in forward()'s
        # policy outputs.
        if n_sa:
            from anvil.training.dataset import SCHED_CAP

            self.sched_cap = SCHED_CAP
            self.sched_query = nn.Linear(3 * d_model, d_model)
            self.sched_key = nn.Linear(d_model, d_model)
            self.sched_sa_proj = nn.Linear(64 + 8, d_model)  # shares sa_emb/kind_emb
            self.sched_stop_key = nn.Parameter(torch.randn(d_model) / d_model**0.5)
            self.sched_slot_emb = nn.Parameter(torch.zeros(SCHED_CAP + 1, d_model))
            self.sched_e_head = nn.Sequential(
                nn.Linear(d_model, d_model), nn.GELU(), nn.Linear(d_model, 7)
            )
            self.sched_r_head = nn.Sequential(
                nn.Linear(2 * d_model, d_model), nn.GELU(), nn.Linear(d_model, 2)
            )
            # M11 OPTION SCORER (m11-plan §1-2, ADR-0097): one score per
            # presented option = q([STATE]) · v(option), advantage semantics
            # (the natural line scores 0 by construction). Plan-type options
            # (a schedule arm) pool the arm's candidate keys (the sched_key
            # space): mean ⊕ sum ⊕ length embedding -> opt_pool. Single-
            # candidate options are the pointer logits themselves (Build 3
            # wires acting); Build 1 fits this head on certifier spreads.
            self.opt_query = nn.Linear(d_model, d_model)
            self.opt_len_emb = nn.Embedding(SCHED_CAP + 2, 16)
            self.opt_pool = nn.Linear(2 * d_model + 16, d_model)

    def score_options(
        self, state: torch.Tensor, keys: torch.Tensor, arms: list[list[list[int]]]
    ) -> list[torch.Tensor]:
        """Per batch item: scores over its plan-type options. keys = the
        window's _sched_keys output (B, C, d) — index 0 is STOP/PASS and is
        never an arm member; arms[b] = one candidate-index list per option
        (empty = hold-all). Returns one (n_options,) tensor per item."""
        q = self.opt_query(state)  # (B, d)
        d = keys.shape[-1]
        out = []
        for b, opts in enumerate(arms):
            vecs = []
            for idxs in opts:
                n = min(len(idxs), self.opt_len_emb.num_embeddings - 1)
                if idxs:
                    kv = keys[b, torch.tensor(idxs, device=keys.device)]
                    pooled = torch.cat([kv.mean(0), kv.sum(0)])
                else:
                    pooled = keys.new_zeros(2 * d)
                vecs.append(torch.cat([pooled, self.opt_len_emb.weight[n]]))
            if not vecs:
                out.append(keys.new_zeros(0))
                continue
            v = self.opt_pool(torch.stack(vecs))  # (n_opt, d)
            out.append((v @ q[b]) / d**0.5)
        return out

    # params new at M2 D5 (combat heads) / M9 rung 3 (pay_*) / M9 D6
    # (plan_* aux heads + the assembler's carry projection); absent from
    # older checkpoints and allowed missing on load — they keep their fresh init
    # sched_ / assemble.sched_ (M10 v2 schedule surface): absent from every
    # pre-M10 checkpoint; fresh init on load (sched_proj's fresh init is
    # zero — the identity contract)
    _D5_PREFIXES = (
        "surf_",
        "abil_",
        "cand_abil_proj",  # the text descriptor (zero-init)
        "alloc_",  # the allocation head (base-rate init; fitted by alloc_fit)
        "assemble.stack_",  # the stack entries (zero-init)
        "atk_",
        "blk_",
        "cmb_",
        "pay_",
        "plan_",
        "assemble.plan_proj.",
        "sched_",
        "assemble.sched_",
        "opt_",
    )

    def load_compat(self, state: dict) -> None:
        """Load a state_dict saved by an older architecture. Each growth is
        absorbed so the old checkpoint's outputs do not change:

        - task_emb, pay_bias and the surface embeddings grew rows (new
          tasks): saved rows load exactly, new rows keep their init.
        - the surface decoder's query / key start as copies of the target
          decoder's, and the pay query / key as copies of the priority
          pointer's, when the checkpoint has none.
        - ent_proj gained input columns (entity features): ZERO-padded, not
          fresh init, so outputs are byte-identical until the feature trains.
        - state_proj gained global columns: zero columns inserted where the
          new globals sit (pad_state_proj; ADR-0120).
        - head parameters newer than the checkpoint (_D5_PREFIXES) may be
          missing and keep their fresh init.

        Any OTHER mismatch still raises (this is not a blanket strict=False)."""
        cur = self.task_emb.weight
        saved = state.get("task_emb.weight")
        if saved is not None and saved.shape[0] < cur.shape[0]:
            merged = cur.detach().clone()
            merged[: saved.shape[0]] = saved
            state = {**state, "task_emb.weight": merged}
        # TASKS grew 9 -> 16 with the surface shapes; the per-task
        # pay bias and the surface shape embedding grow the same way (saved
        # rows exact, new rows keep their init — zero for both).
        for name in ("pay_bias", "surf_task_emb.weight", "surf_method_emb.weight"):
            cur_t = dict(self.named_parameters()).get(name)
            saved_t = state.get(name)
            if cur_t is not None and saved_t is not None and saved_t.shape[0] < cur_t.shape[0]:
                merged = cur_t.detach().clone()
                merged[: saved_t.shape[0]] = saved_t
                state = {**state, name: merged}
        # the surface decoder's query / key start as COPIES of the trained
        # target decoder's (a checkpoint that never fitted a surface)
        for role, src in (("surf_query", "tgt_query"), ("surf_key", "tgt_key"),
                          ("pay_query", "ptr_query"), ("pay_key", "ptr_key")):
            for part in ("weight", "bias"):
                if f"{role}.{part}" not in state and f"{src}.{part}" in state:
                    state = {**state, f"{role}.{part}": state[f"{src}.{part}"].clone()}
        cur_ep = self.assemble.ent_proj.weight
        saved_ep = state.get("assemble.ent_proj.weight")
        if saved_ep is not None and saved_ep.shape[1] < cur_ep.shape[1]:
            padded = cur_ep.new_zeros(cur_ep.shape)
            padded[:, : saved_ep.shape[1]] = saved_ep
            state = {**state, "assemble.ent_proj.weight": padded}
        # M9 boundary: GLOBAL_FEATURES growth (fmt one-hot). The new columns
        # sit mid-input for state_proj (players follow the globals), so the
        # zero-pad INSERTS: at the one-hot's end for a new format column
        # (ADR-0120 — the Build 4 scalars follow the one-hot, so a saved
        # checkpoint's scalar weights move past the new column), at the
        # globals' end for the scalars themselves. Zero, not fresh init:
        # pre-boundary checkpoints serve byte-identically.
        cur_sp = self.assemble.state_proj.weight
        saved_sp = state.get("assemble.state_proj.weight")
        if saved_sp is not None and saved_sp.shape[1] < cur_sp.shape[1]:
            state = {**state, "assemble.state_proj.weight": pad_state_proj(cur_sp, saved_sp, self.assemble.n_global)}
        missing, unexpected = self.load_state_dict(state, strict=False)
        bad = [k for k in missing if not k.startswith(self._D5_PREFIXES)]
        if bad or unexpected:
            raise RuntimeError(f"checkpoint mismatch: missing {bad}, unexpected {list(unexpected)}")

    def set_ability_table(self, vectors: torch.Tensor) -> None:
        """The ability table (anvil.encoder abilities): rows indexed by the
        loader's opt_ak / surf_ctx_ak. Row -1 (a missing key) reads as zeros
        through the clamp + mask below."""
        self.abil_vec = vectors.to(self.abil_proj.weight.device, torch.float32).contiguous()

    def _cand_abil(self, idx: "torch.Tensor | None"):
        """(B, C) ability-key rows -> the 64-dim text descriptor; -1 -> 0;
        0 (a scalar) when the batch carries no keys or the net is host-level."""
        if idx is None or self.sa_emb is None:
            return 0
        v = self.abil_vec[idx.clamp(min=0, max=self.abil_vec.shape[0] - 1)]
        return self.cand_abil_proj(v) * (idx >= 0).unsqueeze(-1)

    def _fill_stack(self, batch: dict) -> None:
        """Gather the raw table rows for the stack entries once per
        forward (the assembler adds them; zeros where the key is absent)."""
        ak = batch.get("stack_ak")
        if ak is not None and "stack_abil" not in batch:
            v = self.abil_vec[ak.clamp(min=0, max=self.abil_vec.shape[0] - 1)]
            batch["stack_abil"] = v * (ak >= 0).unsqueeze(-1)

    def _abil(self, idx: torch.Tensor) -> torch.Tensor:
        """(…) index tensor -> (…, d_model) projected ability vectors; -1 -> 0."""
        v = self.abil_vec[idx.clamp(min=0, max=self.abil_vec.shape[0] - 1)]
        return self.abil_proj(v) * (idx >= 0).unsqueeze(-1)

    def _surface_decode(
        self,
        state: torch.Tensor,
        ent_out: torch.Tensor,
        batch: dict,
        labels: "torch.Tensor | None" = None,
        temperature: float = 1.0,
        noise: "torch.Tensor | None" = None,
    ) -> dict:
        """The option-set decoder (ADR-0105). Keys: one per option in the
        batch's option set — an entity option keys on tgt_key(its row), a
        player option on player_key, an ability option on tgt_key(host row) +
        the ability table vector — each plus the option-kind embedding; slot
        O = STOP (stop_key). Query = tgt_query([state, src, prev]) + slot,
        src = the resolving ability's vector + shape + method embeddings,
        prev = the running sum of picked option vectors (the cast decoder's
        convention). Masks: padding; already-picked options; STOP closed
        below opt_min picks and forced at opt_max. labels given = teacher
        forcing (returns logits (B, S+1, O+1)); else greedy / sampled
        decoding (returns picks (B, S+1) with STOP = O, and per-example logp
        when sampling)."""
        b, n, d = ent_out.shape
        rows = batch["opt_row"]
        omask = batch["opt_mask"]
        O = rows.shape[1]
        ent_vec = ent_out.gather(1, rows.clamp(min=0).unsqueeze(-1).expand(-1, -1, d))
        ent_vec = ent_vec * (rows >= 0).unsqueeze(-1)
        p_all = self.player_key(batch["players"])  # (B,P,d)
        pis = batch["opt_pi"]
        p_vec = p_all.gather(1, pis.clamp(min=0).unsqueeze(-1).expand(-1, -1, d)) * (pis >= 0).unsqueeze(-1)
        a_vec = self._abil(batch["opt_ak"])
        kind_vec = self.opt_kind_emb(batch["opt_kind"].clamp(min=0))
        vecs = ent_vec + p_vec + a_vec  # (B,O,d): what a pick feeds back
        keys = self.surf_key(ent_vec) + p_vec + a_vec + kind_vec
        keys = torch.cat([keys, self.stop_key.expand(b, 1, -1)], dim=1)  # (B,O+1,d)
        vecs = torch.cat([vecs, torch.zeros_like(vecs[:, :1])], dim=1)
        src = (
            self._abil(batch["surf_ctx_ak"])
            + self.surf_task_emb(batch["task"])
            + self.surf_method_emb(batch["surf_method"].clamp(min=0) + 1 * (batch["surf_method"] >= 0))
        )
        lo = batch["opt_min"]
        hi = batch["opt_max"]
        # a repeat-allowed window (mode allowRepeat) never masks a
        # picked option; STOP's own slot is never "picked"
        rep = batch["opt_repeat"].bool() if "opt_repeat" in batch else torch.zeros(b, dtype=torch.bool, device=ent_out.device)
        pad = torch.cat([~omask, torch.zeros(b, 1, dtype=torch.bool, device=ent_out.device)], dim=1)
        prev = torch.zeros_like(src)
        picked = torch.zeros(b, O + 1, dtype=torch.bool, device=ent_out.device)
        n_picked = torch.zeros(b, dtype=torch.int64, device=ent_out.device)
        stopped = torch.zeros(b, dtype=torch.bool, device=ent_out.device)
        logits_out = []
        picks = []
        logp = torch.zeros(b, device=ent_out.device)
        for t in range(self.surf_max + 1):
            q = self.surf_query(torch.cat([state, src, prev], dim=-1)) + self.surf_slot_emb[t]
            lg = (keys @ q.unsqueeze(-1)).squeeze(-1) / d**0.5  # (B,O+1)
            mask = pad | (picked & ~rep.unsqueeze(-1))
            stop_closed = n_picked < lo
            stop_forced = n_picked >= hi
            mask[:, O] = mask[:, O] | stop_closed
            mask = mask | (stop_forced.unsqueeze(-1) & (torch.arange(O + 1, device=lg.device) < O).unsqueeze(0))
            lg = lg.masked_fill(mask, -1e9)
            logits_out.append(lg)
            if labels is not None:
                pick = labels[:, t]
                valid = pick >= 0
                pick = torch.where(valid, pick, torch.full_like(pick, O))
            else:
                if noise is None:
                    pick = lg.argmax(-1)
                else:
                    lgf = lg.float()
                    pick = (lgf + noise[:, t]).argmax(-1)
                    lp = torch.log_softmax(lgf / temperature, dim=-1)
                    logp = logp + lp.gather(1, pick.unsqueeze(1)).squeeze(1) * (~stopped).float()
                pick = torch.where(stopped, torch.full_like(pick, O), pick)
                picks.append(pick)
            is_stop = pick == O
            stopped = stopped | is_stop
            picked = picked | torch.nn.functional.one_hot(pick, O + 1).bool() & ~is_stop.unsqueeze(-1)
            n_picked = n_picked + (~is_stop).long()
            prev = prev + vecs.gather(1, pick.unsqueeze(-1).unsqueeze(-1).expand(-1, -1, d)).squeeze(1)
        out = {"surf_logits": torch.stack(logits_out, dim=1)}
        if labels is None:
            out["surf_picks"] = torch.stack(picks, dim=1)
            out["surf_logp"] = logp
        return out

    @staticmethod
    def _tgt_pad(batch: dict, ent_out: torch.Tensor, n_players: int, cand: torch.Tensor) -> torch.Tensor:
        """The target decoder's closed keys: the padding rows, plus (ADR-0122)
        every key outside the chosen candidate's legal-target union when the
        batch carries `tgt_allow` (absent = the pre-mask decoder exactly).
        forward passes the label, act the sampled choice — one function, so
        the mu recompute sees the distribution the pick was sampled from."""
        B = ent_out.shape[0]
        pad = torch.cat(
            [~batch["ent_mask"], torch.zeros(B, n_players + 1, dtype=torch.bool, device=ent_out.device)],
            dim=1,
        )
        allow = batch.get("tgt_allow")
        if allow is not None:
            idx = cand.clamp(min=0).view(B, 1, 1).expand(-1, 1, allow.shape[-1])
            sel = allow.to(ent_out.device).gather(1, idx).squeeze(1)
            pad = pad | ~sel
        return pad

    def _pointer_logits(
        self,
        state: torch.Tensor,
        ent_out: torch.Tensor,
        batch: dict,
        pass_delta: "float | torch.Tensor" = 0.0,
    ) -> torch.Tensor:
        # pass_delta: scalar, or (B,1) tensor for mixed micro-batches (D6
        # server batching: priority items carry the calibration delta,
        # other tasks 0) — broadcasts onto the PASS logit either way.
        """Pointer logits over candidates: index 0 = PASS, rest gather host
        rows; with SA-level candidates (n_sa > 0) the key adds a learned
        SA-descriptor vector. Shared by forward() and act() — the plumbing
        must not fork."""
        q = self.ptr_query(state).unsqueeze(1)  # (B,1,d)
        k = self.ptr_key(ent_out)  # (B,N,d)
        rows = batch["cand_rows"].clamp(min=0)  # (B,C); 0-safe gather
        k_cand = k.gather(1, rows.unsqueeze(-1).expand(-1, -1, k.shape[-1]))
        if self.sa_emb is not None:
            sa = self.sa_proj(
                torch.cat(
                    [
                        self.sa_emb(batch["cand_sa"].clamp(min=0)) + self._cand_abil(batch.get("cand_ak")),
                        self.kind_emb(batch["cand_kind"].clamp(min=0)),
                    ],
                    dim=-1,
                )
            )
            k_cand = k_cand + sa * (batch["cand_sa"] >= 0).unsqueeze(-1)  # PASS/pad: none
        pk = batch.get("cand_paykind")
        if pk is not None:
            # payment goal options (M9 rung 3): entless options (life/pool-
            # only plans) drop the aliased row-0 gather; the zero-init
            # goal-kind embedding joins the key. No-op for every other task
            # (pk = -1 everywhere) and for pre-M9 batches (field absent).
            ispay = pk >= 0
            k_cand = k_cand * ~(ispay & (batch["cand_rows"] < 0)).unsqueeze(-1)
            k_cand = k_cand + self.pay_kind_emb(pk.clamp(min=0)) * ispay.unsqueeze(-1)
        pm = batch.get("cand_paymark")
        if pm is not None:
            # M10 R5: the schedule-consistent MARKED candidate (zero-init
            # emb — day-zero identical; absent key — identical by construction)
            k_cand = k_cand + self.pay_mark_emb * pm.unsqueeze(-1)
        logits = (q * k_cand).sum(-1) / k.shape[-1] ** 0.5  # (B,C)
        task_t = batch.get("task")
        if pk is not None and task_t is not None and bool((task_t == self._pay_task).any()):
            # ADR-0105: the payment role-copy head on pay windows —
            # the goal's plan as an entity set, pooled, through pay_key; the
            # state through pay_query; the kind (and mark) embeddings as before
            ce = batch.get("cand_ents")
            sets = ce if ce is not None else batch["cand_rows"].unsqueeze(-1)  # (B,C,K)
            valid = (sets >= 0).unsqueeze(-1).to(ent_out.dtype)  # (B,C,K,1)
            idx = sets.clamp(min=0).unsqueeze(-1).expand(-1, -1, -1, ent_out.shape[-1])
            gathered = ent_out.unsqueeze(1).expand(-1, sets.shape[1], -1, -1).gather(2, idx)  # (B,C,K,d)
            pooled = (gathered * valid).sum(2) / valid.sum(2).clamp(min=1.0)  # (B,C,d)
            has_set = (valid.sum(2) > 0).to(ent_out.dtype)  # (B,C,1)
            k_pay = self.pay_key(pooled) * has_set + self.pay_kind_emb(pk.clamp(min=0)) * (pk >= 0).unsqueeze(-1)
            if pm is not None:
                k_pay = k_pay + self.pay_mark_emb * pm.unsqueeze(-1)
            logits_pay = (self.pay_query(state).unsqueeze(1) * k_pay).sum(-1) / k.shape[-1] ** 0.5
            logits = torch.where((task_t == self._pay_task).unsqueeze(-1), logits_pay, logits)
        pass_logit = self.pass_head(state) + pass_delta  # (B,1)
        task = batch.get("task")
        if task is not None:
            # option-0 auto bias, pay_class ONLY (M9 rung 3: +2.0 init). The
            # task mask keeps every other task's pass logit — value AND
            # gradient — exactly as before this param existed.
            ispay_item = (task == self._pay_task).float().unsqueeze(-1)
            pass_logit = pass_logit + self.pay_bias[task].unsqueeze(-1) * ispay_item
        logits = torch.cat([pass_logit, logits[:, 1:]], dim=1)  # slot 0 = PASS
        logits = logits.masked_fill(~batch["cand_mask"], -1e9)
        allow = batch.get("cand_allow")
        if allow is not None:
            # M10 reset (ADR-0094) binding execution: the serve rule narrows
            # the answerable set (land-first / the NEXT scheduled slot / hold
            # on spells). Applied to the LOGITS, so the sampled pick, its
            # logp and the loader's recompute all see one distribution — a
            # single-candidate mask gives logp 0 by construction (forced
            # answers carry no cast log-prob). Absent key = no narrowing.
            logits = logits.masked_fill(~allow, -1e9)
        return logits

    def _sched_keys(
        self, ent_out: torch.Tensor, batch: dict
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """Schedule-decode key/vec space over the window's candidates
        (m10-build-spec §2): index 0 = STOP (the PASS slot repurposed —
        cand_mask masks both identically), 1..C-1 = candidates. Shared by
        the teacher-forced and greedy decodes — the plumbing must not fork."""
        # hand-basis planner (m10-reset-draft §I): the decode's key space is
        # the sched_cand_* superset when the batch carries it (legal
        # candidates as a prefix + virtual ones), else the legal list
        pre = "sched_" if "sched_cand_rows" in batch else ""
        c_rows, c_sa, c_kind, c_mask = (
            batch[pre + "cand_rows"], batch[pre + "cand_sa"],
            batch[pre + "cand_kind"], batch[pre + "cand_mask"],
        )
        rows = c_rows.clamp(min=0)
        d = ent_out.shape[-1]
        k = self.sched_key(ent_out).gather(1, rows.unsqueeze(-1).expand(-1, -1, d))
        sa = self.sched_sa_proj(
            torch.cat(
                [
                    self.sa_emb(c_sa.clamp(min=0)) + self._cand_abil(batch.get(pre + "cand_ak")),
                    self.kind_emb(c_kind.clamp(min=0)),
                ],
                dim=-1,
            )
        )
        k = k + sa * (c_sa >= 0).unsqueeze(-1)
        vecs = ent_out.gather(1, rows.unsqueeze(-1).expand(-1, -1, d))
        vecs = vecs * (c_rows >= 0).unsqueeze(-1)
        b = ent_out.shape[0]
        k = torch.cat([self.sched_stop_key.expand(b, 1, -1), k[:, 1:]], dim=1)
        vecs = torch.cat([torch.zeros_like(vecs[:, :1]), vecs[:, 1:]], dim=1)
        return k, vecs, c_mask

    def _sched_decode_tf(
        self, state: torch.Tensor, plan: torch.Tensor, ent_out: torch.Tensor, batch: dict
    ) -> tuple[torch.Tensor, torch.Tensor]:
        """Teacher-forced schedule decode + per-step R predictions.
        sched_tgt: (B, SCHED_CAP) candidate ids, 0 = STOP, -1 = pad (post-
        stop). Returns (sched_logits (B, CAP+1, C), sched_r (B, CAP, 2))."""
        keys, vecs, mask = self._sched_keys(ent_out, batch)
        d = keys.shape[-1]
        prev = torch.zeros_like(state)
        logits, rs = [], []
        for t in range(self.sched_cap + 1):
            qv = self.sched_query(torch.cat([state, plan, prev], dim=-1)) + self.sched_slot_emb[t]
            lg = (keys @ qv.unsqueeze(-1)).squeeze(-1) / d**0.5
            logits.append(lg.masked_fill(~mask, -1e9))
            if t < self.sched_cap:
                lab = batch["sched_tgt"][:, t].clamp(min=0)
                picked = vecs.gather(
                    1, lab.unsqueeze(-1).unsqueeze(-1).expand(-1, -1, vecs.shape[-1])
                ).squeeze(1)
                picked = picked * (batch["sched_tgt"][:, t] > 0).unsqueeze(-1)
                rs.append(self.sched_r_head(torch.cat([qv, picked], dim=-1)))
                prev = prev + picked
        return torch.stack(logits, dim=1), torch.stack(rs, dim=1)

    @torch.no_grad()
    def _sched_decode_greedy(
        self, state: torch.Tensor, plan: torch.Tensor, ent_out: torch.Tensor, batch: dict
    ) -> torch.Tensor:
        """Greedy emission decode (serve). Deterministic — the decode is
        supervised, never PG. Returns picks (B, SCHED_CAP): candidate ids,
        0 = STOP latched (post-stop slots forced 0). The per-slot pick is
        sched_slot_pick (ADR-0090): STOP only when it outweighs ALL
        candidates combined — a plain argmax lets the STOP class (the
        plurality class at every slot >= 1 once the head learns the label
        marginal) beat each candidate individually and collapses emitted
        length to ~1 (measured: 52% pure-hold / mean 1.0 against labels
        at 8% / 2.45)."""
        keys, vecs, mask = self._sched_keys(ent_out, batch)
        d = keys.shape[-1]
        prev = torch.zeros_like(state)
        stopped = torch.zeros(state.shape[0], dtype=torch.bool, device=state.device)
        picks = []
        # ADR-0094: the emitted schedule is an ACTION; its log-prob under the
        # head's per-slot softmax (each pick incl. the STOP that ends the
        # decode; post-stop slots contribute nothing) rides the mu row as
        # `sched.lp` — the V-trace ratio's numerator once the planner PG lands.
        lp = torch.zeros(state.shape[0], dtype=torch.float32, device=state.device)
        for t in range(self.sched_cap):
            qv = self.sched_query(torch.cat([state, plan, prev], dim=-1)) + self.sched_slot_emb[t]
            lg = (keys @ qv.unsqueeze(-1)).squeeze(-1) / d**0.5
            lgm = lg.masked_fill(~mask, -1e9)
            raw = sched_slot_pick(lgm)
            pick = torch.where(stopped, torch.zeros_like(raw), raw)
            picks.append(pick)
            lsm = torch.log_softmax(lgm.float(), dim=-1)
            lp = lp + lsm.gather(1, pick.unsqueeze(1)).squeeze(1) * (~stopped).float()
            stopped = stopped | (pick == 0)
            picked = vecs.gather(
                1, pick.unsqueeze(-1).unsqueeze(-1).expand(-1, -1, vecs.shape[-1])
            ).squeeze(1)
            prev = prev + picked  # STOP's vec is zeros
        self._last_sched_lp = lp
        return torch.stack(picks, dim=1)

    def _combat_outputs(self, state: torch.Tensor, ent_out: torch.Tensor, batch: dict) -> dict:
        """Combat-head logits (D5), shared by forward() and act(). Per
        candidate row (cmb_rows): attack yes/no logit; count-class logits
        masked to [1, group size]; attack-target pointer over the legal
        defenders (players, and the entity rows batch["atk_tgt_ok"] marks:
        ADR-0137; without the field or under ANVIL_NO_ATK_TGT_MASK every
        entity row is scored, the behavior before the mask);
        block pointer over attacker slots + the learned none key at index M."""
        d = ent_out.shape[-1]
        rows = batch["cmb_rows"].clamp(min=0)
        row_vec = ent_out.gather(1, rows.unsqueeze(-1).expand(-1, -1, d))
        cin = torch.cat([row_vec, state.unsqueeze(1).expand_as(row_vec)], dim=-1)

        atk_logits = self.atk_head(cin).squeeze(-1)  # (B,A)

        cnt_logits = self.cmb_count_head(cin)  # (B,A,Kmax)
        rng = torch.arange(cnt_logits.shape[-1], device=cnt_logits.device)
        cnt_logits = cnt_logits.masked_fill(
            rng >= batch["cmb_count"].unsqueeze(-1).clamp(min=1), -1e9
        )

        q = self.atk_tgt_query(cin)  # (B,A,d)
        tkeys = torch.cat([self.atk_tgt_key(ent_out), self.atk_player_key(batch["players"])], dim=1)
        tgt_logits = q @ tkeys.transpose(1, 2) / d**0.5  # (B,A,N+P)
        ent_illegal = ~batch["ent_mask"]
        if ATK_TGT_MASK and "atk_tgt_ok" in batch:
            # ADR-0137: only the engine's legal defenders stay in the softmax
            ent_illegal = ent_illegal | ~batch["atk_tgt_ok"]
        player_illegal = torch.zeros(
            ent_out.shape[0],
            batch["players"].shape[1],
            dtype=torch.bool,
            device=ent_out.device,
        )
        if ATK_TGT_MASK and "atk_tgt_ok" in batch and player_illegal.shape[1] > 0:
            # Player column 0 is always SELF in self-first player rows; a player
            # can never attack themselves.
            player_illegal[:, 0] = True
        pmask = torch.cat([ent_illegal, player_illegal], dim=1)
        tgt_logits = tgt_logits.masked_fill(pmask.unsqueeze(1), -1e9)

        arows = batch["blk_atk_rows"].clamp(min=0)
        akeys = self.blk_key(ent_out.gather(1, arows.unsqueeze(-1).expand(-1, -1, d)))
        keys = torch.cat([akeys, self.blk_none.expand(ent_out.shape[0], 1, -1)], dim=1)
        blk_logits = self.blk_query(cin) @ keys.transpose(1, 2) / d**0.5  # (B,A,M+1)
        bmask = torch.cat(
            [
                ~batch["blk_atk_mask"],
                torch.zeros(ent_out.shape[0], 1, dtype=torch.bool, device=ent_out.device),
            ],
            dim=1,
        )
        blk_logits = blk_logits.masked_fill(bmask.unsqueeze(1), -1e9)

        return {
            "atk_logits": atk_logits,
            "cmb_count_logits": cnt_logits,
            "atk_tgt_logits": tgt_logits,
            "blk_logits": blk_logits,
        }

    def forward(self, batch: dict) -> dict:
        card_vecs = self.cards(batch["ent_emb"])
        self._fill_stack(batch)
        tokens, pad = self.assemble(card_vecs, batch)
        out = self.trunk(tokens, src_key_padding_mask=pad)
        state = out[:, 0]  # [STATE] read-out
        plan = out[:, 1]  # [PLAN] latent (supervised by the plan aux heads)
        n_ent = batch["entities"].shape[1]
        ent_out = out[:, 2 : 2 + n_ent]  # entity token outputs

        logits = self._pointer_logits(state, ent_out, batch)

        # ---- teacher-forced target decoder + X head (cast windows only) ----
        # source vector: entity output at the labeled source row (pass or
        # masked SA label -> zeros; masked windows pad their tgt/x labels too)
        lab = batch["label"].clamp(min=0)
        rows_src = batch["cand_rows"].gather(1, lab.unsqueeze(1)).clamp(min=0)
        src_vec = ent_out.gather(1, rows_src.unsqueeze(-1).expand(-1, -1, ent_out.shape[-1]))
        src_vec = src_vec.squeeze(1) * (batch["label"] > 0).unsqueeze(-1)

        p_keys = self.player_key(batch["players"])  # (B,P,d)
        keys = torch.cat(
            [self.tgt_key(ent_out), p_keys, self.stop_key.expand(ent_out.shape[0], 1, -1)], dim=1
        )
        vecs = torch.cat(
            [ent_out, p_keys, torch.zeros_like(p_keys[:, :1])], dim=1
        )  # STOP adds nothing
        pad = self._tgt_pad(batch, ent_out, p_keys.shape[1], batch["label"])
        tgt_logits = []
        prev = torch.zeros_like(src_vec)
        d = keys.shape[-1]
        for t in range(self.t_max + 1):
            q = self.tgt_query(torch.cat([state, src_vec, prev], dim=-1)) + self.slot_emb[t]
            lg = (keys @ q.unsqueeze(-1)).squeeze(-1) / d**0.5
            lg = lg.masked_fill(pad, -1e9)
            tgt_logits.append(lg)
            if t < self.t_max:  # teacher-force the true pick into prev
                lab = batch["tgt_labels"][:, t].clamp(min=0)
                picked = vecs.gather(
                    1, lab.unsqueeze(-1).unsqueeze(-1).expand(-1, -1, vecs.shape[-1])
                ).squeeze(1)
                prev = prev + picked * (batch["tgt_labels"][:, t] >= 0).unsqueeze(-1)
        tgt_logits = torch.stack(tgt_logits, dim=1)  # (B, T+1, N+P+1)

        x_logits = self.x_head(torch.cat([state, src_vec], dim=-1))

        # one-field heads: ctx entity output (zeros when ctx_row = -1) + task emb
        ctx = ent_out.gather(
            1,
            batch["ctx_row"]
            .clamp(min=0)
            .unsqueeze(-1)
            .unsqueeze(-1)
            .expand(-1, -1, ent_out.shape[-1]),
        ).squeeze(1)
        ctx = ctx * (batch["ctx_row"] >= 0).unsqueeze(-1)
        of_in = torch.cat([state, ctx, self.task_emb(batch["task"])], dim=-1)
        bool_logit = self.bool_head(of_in).squeeze(-1)
        num_logits = self.num_head(of_in)
        rng = torch.arange(num_logits.shape[-1], device=num_logits.device)
        num_logits = num_logits.masked_fill(
            (rng < batch["num_lo"].unsqueeze(-1)) | (rng > batch["num_hi"].unsqueeze(-1)), -1e9
        )

        out_dict = {
            "policy_logits": logits,
            "tgt_logits": tgt_logits,
            "x_logits": x_logits,
            "bool_logit": bool_logit,
            "num_logits": num_logits,
            "plan": plan,
            "value_logit": self.value_head(
                state.detach() if self.value_stopgrad else state
            ).squeeze(-1),
            "pay_gate": self.pay_gate(state).squeeze(-1),
            "alloc": self.alloc_head(state.detach() if self.alloc_stopgrad else state).squeeze(-1),
            **self._combat_outputs(state, ent_out, batch),
        }
        # ADR-0105: surface windows carry an option set; the
        # option-set decoder runs teacher-forced on their labels. Absent
        # keys = no surface in the batch = the decoder never runs.
        if "opt_row" in batch:
            out_dict["surf_logits"] = self._surface_decode(
                state, ent_out, batch, labels=batch["surf_labels"]
            )["surf_logits"]
        # M10 v2 aux surfaces (supervised-only; emission rows carry
        # sched_tgt). Loss wiring gates on these keys' presence.
        if getattr(self, "sched_cap", None) and "sched_tgt" in batch:
            sched_logits, sched_r = self._sched_decode_tf(state, plan, ent_out, batch)
            out_dict["sched_logits"] = sched_logits
            out_dict["sched_r"] = sched_r
            out_dict["sched_e"] = self.sched_e_head(plan)
        return out_dict

    @torch.no_grad()
    def act(
        self,
        batch: dict,
        pass_delta: "float | torch.Tensor" = 0.0,
        noise: "dict | None" = None,
        temperature: float = 1.0,
        sched_decode: bool = False,
    ) -> dict:
        """Greedy inference (M1 D8 serve path). Mirrors forward()'s encode and
        pointer plumbing but conditions the target decoder on the MODEL's
        candidate choice and feeds its own picks back (forward teacher-forces
        both). pass_delta is the post-hoc PASS-boundary calibration knob
        (calibrate_pass.py). Any change to forward()'s tensor plumbing must
        land here too.

        noise (M2 D6, sampling.pad_noise output) switches every head from
        argmax to Gumbel-max sampling and adds fp32 per-head logp_*/ent_* of
        the sampled picks under the temperature-scaled distribution — the
        behavior policy mu the V-trace learner corrects against. noise=None
        is byte-identical to the pre-D6 greedy path."""
        card_vecs = self.cards(batch["ent_emb"])
        self._fill_stack(batch)
        tokens, pad = self.assemble(card_vecs, batch)
        out = self.trunk(tokens, src_key_padding_mask=pad)
        state = out[:, 0]
        n_ent = batch["entities"].shape[1]
        ent_out = out[:, 2 : 2 + n_ent]

        mu: dict[str, torch.Tensor] = {}

        def cat_pick(lg: torch.Tensor, nz: "torch.Tensor | None", name: str):
            """Sampled (or greedy) pick over the last dim + logp/ent bookkeeping."""
            if noise is None:
                return lg.argmax(-1)
            lgf = lg.float()
            pick = (lgf + nz).argmax(-1)
            lp = torch.log_softmax(lgf / temperature, dim=-1)
            mu[f"logp_{name}"] = lp.gather(-1, pick.unsqueeze(-1)).squeeze(-1)
            mu[f"ent_{name}"] = -(lp.exp() * lp).sum(-1)
            return pick

        def bern_pick(lg: torch.Tensor, nz: "torch.Tensor | None", name: str):
            if noise is None:
                return lg > 0
            lgf = lg.float()
            pick = (lgf + nz) > 0
            z = lgf / temperature
            mu[f"logp_{name}"] = torch.nn.functional.logsigmoid(torch.where(pick, z, -z))
            p = torch.sigmoid(z)
            mu[f"ent_{name}"] = -(
                p * torch.nn.functional.logsigmoid(z) + (1 - p) * torch.nn.functional.logsigmoid(-z)
            )
            return pick

        logits = self._pointer_logits(state, ent_out, batch, pass_delta=pass_delta)
        choice = cat_pick(logits, noise and noise["choice"], "choice")

        rows_src = batch["cand_rows"].gather(1, choice.unsqueeze(1)).clamp(min=0)
        src_vec = ent_out.gather(1, rows_src.unsqueeze(-1).expand(-1, -1, ent_out.shape[-1]))
        src_vec = src_vec.squeeze(1) * (choice > 0).unsqueeze(-1)

        p_keys = self.player_key(batch["players"])
        keys = torch.cat(
            [self.tgt_key(ent_out), p_keys, self.stop_key.expand(ent_out.shape[0], 1, -1)], dim=1
        )
        vecs = torch.cat([ent_out, p_keys, torch.zeros_like(p_keys[:, :1])], dim=1)
        kpad = self._tgt_pad(batch, ent_out, p_keys.shape[1], choice)
        d = keys.shape[-1]
        stop_idx = n_ent + p_keys.shape[1]
        prev = torch.zeros_like(src_vec)
        stopped = torch.zeros(ent_out.shape[0], dtype=torch.bool, device=ent_out.device)
        picks = []
        if noise is not None:
            # slot factors accumulate while un-stopped (the STOP pick itself
            # is a factor; post-stop slots are forced and contribute nothing)
            mu["logp_tgt"] = torch.zeros(ent_out.shape[0], device=ent_out.device)
            mu["ent_tgt"] = torch.zeros(ent_out.shape[0], device=ent_out.device)
        for t in range(self.t_max + 1):
            qv = self.tgt_query(torch.cat([state, src_vec, prev], dim=-1)) + self.slot_emb[t]
            lg = (keys @ qv.unsqueeze(-1)).squeeze(-1) / d**0.5
            lg = lg.masked_fill(kpad, -1e9)
            if noise is None:
                raw = lg.argmax(-1)
            else:
                lgf = lg.float()
                raw = (lgf + noise["tgt"][:, t]).argmax(-1)
                lp = torch.log_softmax(lgf / temperature, dim=-1)
                active = (~stopped).float()
                pick_ = torch.where(stopped, torch.full_like(raw, stop_idx), raw)
                mu["logp_tgt"] += lp.gather(1, pick_.unsqueeze(1)).squeeze(1) * active
                mu["ent_tgt"] += -(lp.exp() * lp).sum(-1) * active
            pick = torch.where(stopped, torch.full_like(raw, stop_idx), raw)
            picks.append(pick)
            stopped = stopped | (pick == stop_idx)
            picked = vecs.gather(
                1, pick.unsqueeze(-1).unsqueeze(-1).expand(-1, -1, vecs.shape[-1])
            ).squeeze(1)
            prev = prev + picked  # STOP's vec is zeros; post-stop slots add nothing

        x_cls = cat_pick(
            self.x_head(torch.cat([state, src_vec], dim=-1)), noise and noise["x"], "x"
        )

        ctx = ent_out.gather(
            1,
            batch["ctx_row"]
            .clamp(min=0)
            .unsqueeze(-1)
            .unsqueeze(-1)
            .expand(-1, -1, ent_out.shape[-1]),
        ).squeeze(1)
        ctx = ctx * (batch["ctx_row"] >= 0).unsqueeze(-1)
        of_in = torch.cat([state, ctx, self.task_emb(batch["task"])], dim=-1)
        num_logits = self.num_head(of_in)
        rng = torch.arange(num_logits.shape[-1], device=num_logits.device)
        num_logits = num_logits.masked_fill(
            (rng < batch["num_lo"].unsqueeze(-1)) | (rng > batch["num_hi"].unsqueeze(-1)), -1e9
        )

        cmb = self._combat_outputs(state, ent_out, batch)
        sched: dict = {}
        if "opt_row" in batch:
            # the surface answer (greedy, or sampled under the
            # serve noise's "surf" factor at the temperature)
            sd = self._surface_decode(
                state, ent_out, batch, temperature=temperature,
                noise=noise["surf"] if noise is not None and "surf" in noise else None,
            )
            sched["surf_picks"] = sd["surf_picks"]
            sched["surf_logp"] = sd["surf_logp"]
        if sched_decode and getattr(self, "sched_cap", None):
            # M10 v2 emission decode (serve reads it at emission/revision
            # windows only; greedy — supervised head, never PG)
            sched["sched_picks"] = self._sched_decode_greedy(state, out[:, 1], ent_out, batch)
            sched["sched_lp"] = self._last_sched_lp
        return {
            "choice": choice,
            # ADR-0105: the pointer logits (slot 0 = pass / auto) —
            # the server's payment margin bar reads them; no other consumer
            "policy_logits": logits,
            # the payment deviation gate (P(positive window)); the server's
            # --pay-gate reads it on pay windows
            "pay_gate": torch.sigmoid(self.pay_gate(state).squeeze(-1)),
            # the allocation head's P(act) — the anvil.alloc ask
            "alloc": torch.sigmoid(self.alloc_head(state).squeeze(-1)),
            "plan": out[:, 1],  # D6 serve carry: the emitted plan vector
            **sched,
            "tgt_picks": torch.stack(picks, dim=1),
            "x_cls": x_cls,
            "n_ent": n_ent,
            "stop_idx": stop_idx,
            "bool": bern_pick(self.bool_head(of_in).squeeze(-1), noise and noise["bool"], "bool"),
            "num": cat_pick(num_logits, noise and noise["num"], "num"),
            "win": torch.sigmoid(self.value_head(state).squeeze(-1)),
            # combat picks (D5): per-row attack yes/no, group count k
            # (count-class argmax + 1), target class over [0,N)∪[N,N+P),
            # block slot over [0,M]∪{M=none}
            # sampled per-row logp_/ent_ stay (B,A) — the server slices
            # real rows and applies the composite inclusion rules
            "atk_yes": bern_pick(cmb["atk_logits"], noise and noise["atk"], "atk"),
            "cmb_count": cat_pick(cmb["cmb_count_logits"], noise and noise["cnt"], "cnt") + 1,
            "atk_tgt": cat_pick(cmb["atk_tgt_logits"], noise and noise["atk_tgt"], "atk_tgt"),
            "blk_pick": cat_pick(cmb["blk_logits"], noise and noise["blk"], "blk"),
            **mu,
        }

    def losses(
        self,
        batch: dict,
        pass_weight: float = 1.0,
        tgt_weight: float = 1.0,
        x_weight: float = 0.5,
        value_weight: float = 0.5,
        onefield_weight: float = 0.5,
        combat_weight: float = 1.0,
    ) -> dict:
        out = self(batch)
        prio = batch["task"] == 0
        # label -1 = SA-level-ambiguous (masked from the policy loss; the
        # window still trains value and contributes host-level metrics)
        valid = batch["label"] >= 0
        lab = batch["label"].clamp(min=0)
        ce = nn.functional.cross_entropy(out["policy_logits"], lab, reduction="none")
        w = (
            torch.where(lab == 0, torch.full_like(ce, pass_weight), torch.ones_like(ce))
            * (prio & valid).float()
        )
        policy = (ce * w).sum() / w.sum().clamp(min=1e-6)

        tl = out["tgt_logits"]
        target = masked_cross_entropy(tl.flatten(0, 1), batch["tgt_labels"].flatten())

        xmask = batch["x_val"] >= 0
        if xmask.any():
            x = nn.functional.cross_entropy(out["x_logits"][xmask], batch["x_val"][xmask])
        else:
            x = torch.zeros((), device=policy.device)

        bmask = batch["bool_label"] >= 0
        if bmask.any():
            boolL = nn.functional.binary_cross_entropy_with_logits(
                out["bool_logit"][bmask], batch["bool_label"][bmask].float()
            )
        else:
            boolL = torch.zeros((), device=policy.device)

        nmask = (batch["num_label"] >= 0) & (batch["forced"] == 0)
        if nmask.any():
            num = nn.functional.cross_entropy(out["num_logits"][nmask], batch["num_label"][nmask])
        else:
            num = torch.zeros((), device=policy.device)

        vmask = batch["has_outcome"].bool()
        if vmask.any():
            value = nn.functional.binary_cross_entropy_with_logits(
                out["value_logit"][vmask], batch["won"][vmask].float()
            )
        else:
            value = torch.zeros((), device=policy.device)

        # ---- combat losses (D5): every mask is label-carried, so each term
        # fires only on its own task's rows ----
        zero = torch.zeros((), device=policy.device)
        am = batch["atk_label"] >= 0
        atkL = (
            nn.functional.binary_cross_entropy_with_logits(
                out["atk_logits"][am], batch["atk_label"][am].float()
            )
            if am.any()
            else zero
        )
        cm = batch["cmb_count_label"] >= 0
        cntL = (
            nn.functional.cross_entropy(out["cmb_count_logits"][cm], batch["cmb_count_label"][cm])
            if cm.any()
            else zero
        )
        atm = batch["atk_tgt_labels"] >= 0
        atgtL = (
            nn.functional.cross_entropy(out["atk_tgt_logits"][atm], batch["atk_tgt_labels"][atm])
            if atm.any()
            else zero
        )
        bm = batch["blk_label"] >= 0
        blkL = (
            nn.functional.cross_entropy(out["blk_logits"][bm], batch["blk_label"][bm])
            if bm.any()
            else zero
        )

        with torch.no_grad():
            pred = out["policy_logits"].argmax(1)
            pbasis = prio & valid
            acc = ((pred == lab) & pbasis).sum() / pbasis.sum().clamp(min=1)
            nonpass = (lab > 0) & pbasis
            acc_np = ((pred == lab) & nonpass).sum() / nonpass.sum().clamp(min=1)
            tmask = batch["tgt_labels"] >= 0
            tacc = ((tl.argmax(-1) == batch["tgt_labels"]) & tmask).sum() / tmask.sum().clamp(min=1)
            acc_atk = (
                ((out["atk_logits"] > 0) == (batch["atk_label"] == 1)) & am
            ).sum() / am.sum().clamp(min=1)
            acc_blk = (
                (out["blk_logits"].argmax(-1) == batch["blk_label"]) & bm
            ).sum() / bm.sum().clamp(min=1)
        return {
            "policy": policy,
            "target": target,
            "x": x,
            "value": value,
            "bool": boolL,
            "num": num,
            "atk": atkL,
            "cmb_count": cntL,
            "atk_tgt": atgtL,
            "blk": blkL,
            "loss": policy
            + tgt_weight * target
            + x_weight * x
            + value_weight * value
            + onefield_weight * (boolL + num)
            + combat_weight * (atkL + cntL + atgtL + blkL),
            "acc": acc,
            "acc_nonpass": acc_np,
            "acc_target": tacc,
            "acc_atk": acc_atk,
            "acc_blk": acc_blk,
        }


def sched_slot_pick(masked_logits: torch.Tensor) -> torch.Tensor:
    """One decode slot's pick from masked logits (B, C; index 0 = STOP,
    invalid candidates at -1e9). ADR-0090: STOP is chosen only when it
    outweighs ALL candidates combined (p_stop > 0.5); otherwise the argmax
    over candidates 1..C-1. A plain argmax over the whole row lets a
    plurality STOP class beat every candidate individually — a length
    collapse (measured: labels mean 2.45, emissions mean 1.0).
    A row with no valid candidate resolves to STOP by construction — and a
    batch whose candidate axis is the PASS/STOP slot alone (a single-item
    micro-batch at a mulligan / attack / pass-only priority window) has no
    candidate to argmax over: STOP outright (ADR-0094: an empty reduction
    raises and the answer falls back to the heuristic; mixed micro-batches
    padding the axis mask the case)."""
    if masked_logits.shape[1] < 2:
        return torch.zeros(masked_logits.shape[0], dtype=torch.int64, device=masked_logits.device)
    p_stop = masked_logits.softmax(-1)[:, 0]
    cand = masked_logits[:, 1:].argmax(-1) + 1
    return torch.where(p_stop > 0.5, torch.zeros_like(cand), cand)
