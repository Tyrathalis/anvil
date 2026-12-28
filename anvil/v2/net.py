"""V2Net: the option scorer that answers every ask (contracts 4.1).

    score = query(state, ask, picks so far) . key(candidate) / sqrt(d)

The input is `encode.Encoded` positions, collated by `batch.collate`: tokens of
typed leaves, with no fixed width. One trunk reads every token. Three outputs
read the trunk after its output norm:

- **The scorer.** A candidate is an option's token after the trunk, a card's
  name built from its token's leaves outside the trunk, a number built from its
  own features and its place in the legal range, or the stop.
  Every answer is decoded one pick at a time against `contract.open_picks`
  (the charter's decision 3); a pick is fed back with its place in the answer,
  so two answers that differ only in order give different states (4.1.6). A
  payment's asks are asks like any other (4.1.4).
- **The value** predicts the seat's expected score under ADR-0141. It is a
  branch: layers of its own over all of the trunk's tokens, and then a head on
  their readout and their mean (`ValueBranch`; docs/design/v2-first-rung.md,
  section 3d). A state written before 12-28 has a head on the trunk's readout
  alone (`value_layers` 0).
- **The allocation head** predicts whether a search at the ask would change
  the answer. Its architecture is here and its fit is Build 5's; it takes no
  loss in a run that trains with search off (4.1.7).

`value_stopgrad` and `alloc_stopgrad` cut each head from the trunk after the
output norm: with a switch set, that head's loss gives every parameter outside
the head a gradient of exactly zero (4.1.8). `families` names every parameter
once, for the gradient-norm rows (4.6).

The sizes are the scorer pilot's: width 512, 10 layers, 8 heads
(docs/design/v2-scorer-pilot.md; the charter, 12-16).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import torch
from torch import nn

from anvil.v2 import encode

NEG = -1e9
N_FREQ = 8
D_NUM = 2 * N_FREQ + 2
D_NUM_CAND = 5 * D_NUM + 2          # batch.number_features' width
STOP = 0                            # the stop's place among a step's candidates


def number_features(v: torch.Tensor, n_freq: int = N_FREQ) -> torch.Tensor:
    """A number as a feature vector with no largest representable value: its
    value at several scales, its signed logarithm and whether it is zero.
    (...,) -> (..., 2 * n_freq + 2)."""
    v = v.to(torch.float32)
    freqs = torch.pi / (2.0 ** torch.arange(n_freq, device=v.device, dtype=torch.float32))
    ang = v.unsqueeze(-1) * freqs
    return torch.cat([ang.sin(), ang.cos(),
                      (torch.sign(v) * torch.log1p(v.abs())).unsqueeze(-1),
                      (v == 0).float().unsqueeze(-1)], dim=-1)


@dataclass(frozen=True)
class NetConfig:
    """The architecture and its sizes (contracts 4.2). The tables are named by
    stem; their sizes are read from them when the network is built."""

    arch: str = "v2"
    d_model: int = 512
    n_heads: int = 8
    n_layers: int = 10
    value_layers: int = 2               # the value's own; 0 is the head of a state written before 12-28
    d_id: int = 48
    d_ptr: int = 64
    n_buckets: int = encode.N_BUCKETS
    max_pointers: int = 1024
    card_stem: str = ""
    abil_stem: str = ""
    n_cards: int = 0
    d_card_text: int = 0
    n_abil: int = 0
    d_abil: int = 0

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def read(cls, cfg: dict[str, Any]) -> "NetConfig":
        """A checkpoint's config. One that does not name the value's layers was written before it had any."""
        return cls(**{"value_layers": 0, **cfg})


def _mlp(d_in: int, d: int, d_out: int | None = None) -> nn.Sequential:
    return nn.Sequential(nn.Linear(d_in, d), nn.GELU(), nn.Linear(d, d_out or d))


class ValueBranch(nn.Module):
    """The value's own layers on the trunk's tokens, and then a head on their readout and their mean. The mean is
    the tokens' own, without the padding. With no layers it is the head alone."""

    def __init__(self, d: int, heads: int, layers: int):
        super().__init__()
        self.layers = nn.ModuleList(nn.TransformerEncoderLayer(
            d, heads, dim_feedforward=4 * d, activation="gelu", batch_first=True, norm_first=True, dropout=0.0)
            for _ in range(layers))
        with torch.no_grad():                   # each layer starts by adding little, as the trunk's do
            for each in self.layers:
                assert isinstance(each, nn.TransformerEncoderLayer)
                each.self_attn.out_proj.weight /= (2 * layers) ** 0.5
                each.linear2.weight /= (2 * layers) ** 0.5
        self.head = nn.Sequential(nn.LayerNorm(2 * d), nn.Linear(2 * d, d), nn.GELU(), nn.Linear(d, 1))

    def forward(self, feats: torch.Tensor, pad: torch.Tensor, half: bool = False) -> torch.Tensor:
        """The logit of each position. feats (B, T, d), pad (B, T) -> (B,)."""
        x = feats
        with torch.autocast("cuda", torch.bfloat16, enabled=half and x.is_cuda):
            for each in self.layers:
                x = each(x, src_key_padding_mask=pad)
        x = x.to(feats.dtype)
        real = (~pad).unsqueeze(-1)
        return self.head(torch.cat([x[:, 0], (x * real).sum(1) / real.sum(1)], -1)).squeeze(-1)


class V2Net(nn.Module):
    card_text: torch.Tensor
    abil_text: torch.Tensor
    ptr_code: torch.Tensor

    def __init__(self, cfg: NetConfig, card_text: torch.Tensor | None = None,
                 abil_text: torch.Tensor | None = None):
        super().__init__()
        self.cfg = cfg
        d = cfg.d_model
        self.d = d
        # The frozen text tables are not in a checkpoint: the config names their stems.
        if card_text is None:
            card_text = torch.zeros(cfg.n_cards, cfg.d_card_text)
        if abil_text is None:
            abil_text = torch.zeros(cfg.n_abil, cfg.d_abil)
        assert card_text.shape == (cfg.n_cards, cfg.d_card_text), "card table and config disagree"
        assert abil_text.shape == (cfg.n_abil, cfg.d_abil), "ability table and config disagree"
        self.register_buffer("card_text", card_text.to(torch.float16), persistent=False)
        self.register_buffer("abil_text", abil_text.to(torch.float16), persistent=False)
        gen = torch.Generator().manual_seed(20261217)
        # A pointer's code is fixed and random: every place is alike to the network, so a
        # place seen rarely is no worse learned than one seen often.
        self.register_buffer("ptr_code", torch.randn(cfg.max_pointers, cfg.d_ptr, generator=gen))

        # ---- leaves ----
        self.sym = nn.Embedding(cfg.n_buckets, d)
        nn.init.normal_(self.sym.weight, std=0.02)
        self.card_id = nn.Embedding(max(cfg.n_cards, 1), cfg.d_id)
        nn.init.normal_(self.card_id.weight, std=0.02)
        self.card_fuse = _mlp(cfg.d_card_text + cfg.d_id, d)
        self.abil_proj = _mlp(cfg.d_abil, d)
        self.num_proj = _mlp(D_NUM, d)
        self.ptr_proj = nn.Linear(cfg.d_ptr, d)
        self.bind = _mlp(2 * d, d)
        self.tok_norm = nn.LayerNorm(d)

        # ---- trunk ----
        layer = nn.TransformerEncoderLayer(
            d, cfg.n_heads, dim_feedforward=4 * d, activation="gelu", batch_first=True,
            norm_first=True, dropout=0.0)
        self.trunk = nn.TransformerEncoder(layer, cfg.n_layers, enable_nested_tensor=False)
        with torch.no_grad():                     # the encoder copies one layer: here each starts apart, and adds little
            for each in self.trunk.layers:
                assert isinstance(each, nn.TransformerEncoderLayer)
                each.self_attn._reset_parameters()
                each.linear1.reset_parameters()
                each.linear2.reset_parameters()
                each.self_attn.out_proj.weight /= (2 * cfg.n_layers) ** 0.5
                each.linear2.weight /= (2 * cfg.n_layers) ** 0.5
        self.out_norm = nn.LayerNorm(d)

        # ---- the scorer ----
        self.stop = nn.Parameter(torch.zeros(d))
        nn.init.normal_(self.stop, std=0.02)
        self.num_cand = _mlp(D_NUM_CAND, d)
        self.loose = _mlp(d, d)                   # an option the trunk does not read: a card's name
        self.key = _mlp(d, d)
        self.query = _mlp(3 * d, d)
        self.pick_mem = _mlp(d + D_NUM, d)        # a pick and its place in the answer
        self.count_proj = nn.Linear(D_NUM, d)     # how many picks the answer holds so far

        # ---- the other two outputs ----
        self.value_head = ValueBranch(d, cfg.n_heads, cfg.value_layers) if cfg.value_layers else _mlp(d, d, 1)
        self.alloc_head = _mlp(2 * d, d, 1)
        self.value_stopgrad = False
        self.alloc_stopgrad = False
        self.half_trunk = False                   # the trainer's switch: the trunk in half precision on a GPU

    # --- construction -------------------------------------------------------------

    @classmethod
    def from_tables(cls, card_stem: str | Path, abil_stem: str | Path, **sizes: Any) -> "V2Net":
        from safetensors.torch import load_file

        card = load_file(f"{card_stem}.safetensors")["embeddings"]
        abil = load_file(f"{abil_stem}.safetensors")["embeddings"]
        cfg = NetConfig(card_stem=str(card_stem), abil_stem=str(abil_stem),
                        n_cards=card.shape[0], d_card_text=card.shape[1],
                        n_abil=abil.shape[0], d_abil=abil.shape[1], **sizes)
        return cls(cfg, card, abil)

    @classmethod
    def from_config(cls, cfg: dict[str, Any] | NetConfig) -> "V2Net":
        """Build a network a checkpoint names, with its tables read from their stems."""
        if not isinstance(cfg, NetConfig):
            cfg = NetConfig.read(cfg)
        if cfg.arch != "v2":
            raise ValueError(f"unknown checkpoint arch {cfg.arch!r}")
        if not cfg.card_stem:
            return cls(cfg)
        from safetensors.torch import load_file

        for stem, n in ((cfg.card_stem, cfg.n_cards), (cfg.abil_stem, cfg.n_abil)):
            meta = json.loads(Path(f"{stem}.json").read_text())
            if meta["count"] != n:
                raise ValueError(f"table {stem} has {meta['count']} rows; the checkpoint has {n}")
        return cls(cfg, load_file(f"{cfg.card_stem}.safetensors")["embeddings"],
                   load_file(f"{cfg.abil_stem}.safetensors")["embeddings"])

    def families(self) -> dict[str, list[nn.Parameter]]:
        """Every parameter in exactly one family (contracts 4.6)."""
        groups = {
            "leaves": [self.sym, self.card_id, self.card_fuse, self.abil_proj, self.num_proj,
                       self.ptr_proj, self.bind, self.tok_norm],
            "trunk": [self.trunk, self.out_norm],
            "scorer": [self.num_cand, self.loose, self.key, self.query, self.pick_mem, self.count_proj],
            "value": [self.value_head],
            "alloc": [self.alloc_head],
        }
        out = {name: [p for m in mods for p in m.parameters()] for name, mods in groups.items()}
        out["scorer"].append(self.stop)
        return out

    # --- the trunk ----------------------------------------------------------------

    def tokens(self, b: Any) -> tuple[torch.Tensor, torch.Tensor]:
        """The token vectors before the trunk: each the sum of its leaves. The
        trunk's (B, T, d), and the loose tokens' (N, d)."""
        d = self.d
        dt = self.sym.weight.dtype
        path = self.sym(b.leaf_path).sum(1)                       # (L, d)
        vec = path
        kind = b.leaf_kind
        payload = torch.zeros_like(path)
        bound = kind != encode.SYM
        m = kind == encode.NUM
        if m.any():
            payload[m] = self.num_proj(number_features(b.leaf_num[m]).to(dt)).to(payload.dtype)
        m = kind == encode.CARD
        if m.any():
            row = b.leaf_row[m]
            text = self.card_text[row].to(dt)
            payload[m] = self.card_fuse(torch.cat([text, self.card_id(row)], -1)).to(payload.dtype)
        m = kind == encode.ABIL
        if m.any():
            text = self.abil_text[b.leaf_row[m]].to(dt)
            payload[m] = self.abil_proj(text).to(payload.dtype)
        m = kind == encode.PTR
        if m.any():
            payload[m] = self.ptr_proj(self.ptr_code[b.leaf_row[m]].to(dt)).to(payload.dtype)
        if bound.any():
            vec = torch.where(bound.unsqueeze(-1),
                              self.bind(torch.cat([path, payload], -1)).to(path.dtype), path)
        n_b, n_t = b.pad.shape
        flat = torch.zeros(n_b * n_t + int(b.n_loose), d, dtype=vec.dtype, device=vec.device)
        flat = self.tok_norm(flat.index_add(0, b.leaf_tok, vec))
        return flat[: n_b * n_t].view(n_b, n_t, d), flat[n_b * n_t:]

    def encode(self, b: Any) -> tuple[torch.Tensor, torch.Tensor]:
        """The trunk's output after its norm, (B, T, d), and the vectors of the
        stop and of every option of the batch, (1 + O, d): the candidates that
        are not numbers. An option in the trunk is its token's output, and a
        loose one its token through a layer of its own."""
        toks, loose = self.tokens(b)
        with torch.autocast("cuda", torch.bfloat16, enabled=self.half_trunk and toks.is_cuda):
            feats = self.trunk(toks, src_key_padding_mask=b.pad)
        feats = self.out_norm(feats.to(toks.dtype))
        every = torch.cat([feats.reshape(-1, self.d), self.loose(loose).to(feats.dtype)])
        return feats, torch.cat([self.stop.to(feats.dtype).unsqueeze(0), every[b.opt_at]])

    # --- the outputs --------------------------------------------------------------

    def value(self, feats: torch.Tensor, pad: torch.Tensor) -> torch.Tensor:
        """The value's logit; the seat's expected score is its sigmoid. (B,)."""
        if self.value_stopgrad:
            feats = feats.detach()
        if isinstance(self.value_head, ValueBranch):
            return self.value_head(feats, pad, self.half_trunk)
        return self.value_head(feats[:, 0]).squeeze(-1)

    def allocation(self, feats: torch.Tensor, b: Any) -> torch.Tensor:
        """The allocation head's logit: whether a search here would change the answer. (B,)."""
        x = torch.cat([feats[:, 0], self._ask(feats, b)], -1)
        if self.alloc_stopgrad:
            x = x.detach()
        return self.alloc_head(x).squeeze(-1)

    def _ask(self, feats: torch.Tensor, b: Any) -> torch.Tensor:
        return feats[torch.arange(feats.shape[0], device=feats.device), b.ask_tok]

    def number_candidates(self, feat: torch.Tensor) -> torch.Tensor:
        """Candidates that are numbers, from `batch.number_features`. (..., F) -> (..., d)."""
        return self.num_cand(feat.to(self.num_cand[0].weight.dtype))  # type: ignore[union-attr]

    def memory(self, picked: torch.Tensor, place: torch.Tensor) -> torch.Tensor:
        """What one pick leaves in the answer's memory: the candidate with its
        place in the answer, through a map that is not linear, so that a
        reorder of the same picks is another memory. (N, d), (N,) -> (N, d)."""
        dt = self.sym.weight.dtype
        return self.pick_mem(torch.cat([picked.to(dt), number_features(place).to(dt)], -1))

    def queries(self, state: torch.Tensor, ask: torch.Tensor, mem: torch.Tensor,
                n_picked: torch.Tensor) -> torch.Tensor:
        """One decoder step's query for each of N answers. state, ask, mem (N, d); n_picked (N,)."""
        mem = mem + self.count_proj(number_features(n_picked).to(self.sym.weight.dtype))
        return self.query(torch.cat([state, ask, mem], -1))

    def scores(self, q: torch.Tensor, keys: torch.Tensor, step: torch.Tensor, place: torch.Tensor,
               vec: torch.Tensor, width: int) -> torch.Tensor:
        """The scores of N steps' open candidates in a table (N, width), closed
        places at NEG. `q` (N, d) are the queries and `keys` (V, d) the keys of
        the vectors; candidate i stands at `place[i]` of step `step[i]` and is
        vector `vec[i]`. The trainer and the server both score here."""
        s = (keys[vec] * q[step]).sum(-1) / self.d ** 0.5
        out = torch.full((q.shape[0], width), NEG, dtype=s.dtype, device=s.device)
        return out.index_put((step, place), s)

    def forward(self, b: Any, value: bool = True) -> dict[str, torch.Tensor]:
        """Teacher-forced: every decoder step of every answer in the batch.

        Returns `scores` (S, C) with closed candidates at NEG, `value` (B,) and
        `alloc` (B,) logits, and `feats`; with `value` off, no value. A step's candidates are its
        position's stop and options, or the numbers of its level; its memory
        holds the picks before it in the same answer (`b.pair_src`,
        `b.pair_dst`)."""
        feats, vectors = self.encode(b)
        out = {"feats": feats, "alloc": self.allocation(feats, b)}
        if value:
            out["value"] = self.value(feats, b.pad)
        if b.step_pos.shape[0] == 0:
            out["scores"] = feats.new_zeros(0, 1)
            return out
        vectors = torch.cat([vectors, self.number_candidates(b.num_feat).to(vectors.dtype)])
        left = self.memory(vectors[b.step_vec], b.step_place)
        mem = torch.zeros_like(left).index_add(0, b.pair_dst, left[b.pair_src])
        q = self.queries(feats[b.step_pos, 0], self._ask(feats, b)[b.step_pos], mem, b.step_place)
        out["scores"] = self.scores(q, self.key(vectors), b.cand_step, b.cand_place, b.cand_vec,
                                    b.step_open.shape[1])
        return out
