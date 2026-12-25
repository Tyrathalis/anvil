"""Add rows to an embedding table (ADR-0105, ADR-0110 addendum 09-16).

The base's rows are copied byte for byte, since every network fitted on the
table reads them, and only the new texts are embedded, by the same model at the
same revision. A sample of the base's own texts is embedded again first and
must agree with the stored rows; a table whose rows cannot be made again is not
extended.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
from pathlib import Path
from typing import Any, Sequence

MIN_COSINE = 0.995


def extend(base: str | Path, out: str | Path, index: str, new: dict[str, str], sources: Sequence[str],
           columns: dict[str, dict[str, Any]] | None = None, model: str = "qwen3", batch: int = 16,
           sample: int = 16) -> Path:
    """Write the table `out` as `base` with a row for each of `new` (a text by its key) after its own. `index`
    is the manifest's list of the rows' keys (`names` or `keys`); `columns` gives the new rows' values in the
    manifest's other lists of that length."""
    import torch
    from safetensors.torch import load_file, save_file
    from sentence_transformers import SentenceTransformer

    from anvil.encoder.__main__ import MODELS
    from anvil.pool.forge_db import fork_commit
    from anvil.torch.utils import get_torch_device

    base, out, columns = Path(base), Path(out), columns or {}
    meta = json.loads(Path(f"{base}.json").read_text())
    texts = json.loads(texts_path(base, index).read_text())
    emb = load_file(f"{base}.safetensors")["embeddings"]
    rows = meta[index]
    if not emb.shape[0] == len(rows) == len(texts) or set(rows) != set(texts):
        raise SystemExit("the base table's rows, keys and texts are not of one length and one set")
    if meta["model"] != MODELS[model]:
        raise SystemExit(f"base model {meta['model']} != {MODELS[model]}")
    again = sorted(set(new) & set(rows))
    if again:
        raise SystemExit(f"{len(again)} new rows are in the base already: {again[:5]}")
    if Path(f"{out}.safetensors").exists():
        raise SystemExit(f"{out}.safetensors exists: a changed table is a new file")

    kwargs = {"torch_dtype": torch.float16} if model == "qwen3" else {}
    encoder = SentenceTransformer(MODELS[model], device=get_torch_device(), model_kwargs=kwargs)
    revision = getattr(getattr(encoder[0], "auto_model", None), "config", None)
    revision = getattr(revision, "_commit_hash", None) or "unknown"
    if revision != meta.get("model_revision"):
        raise SystemExit(f"model revision {revision} != base {meta.get('model_revision')}")

    def encode(corpus: list[str]) -> torch.Tensor:
        v = encoder.encode(corpus, batch_size=batch, show_progress_bar=False,
                           convert_to_tensor=True, normalize_embeddings=True)
        return v.to(torch.float16).cpu().contiguous()

    idx = list(range(0, len(rows), max(1, len(rows) // sample)))[:sample]
    cos = torch.nn.functional.cosine_similarity(
        encode([texts[rows[i]] for i in idx]).float(), emb[idx].float(), dim=1)
    print(f"[extend] {len(idx)} base rows embedded again: cosine min {cos.min():.5f}, mean {cos.mean():.5f}")
    if not cos.min() >= MIN_COSINE:
        raise SystemExit("the base's rows cannot be made again; refusing to extend")

    keys = sorted(new)
    made = encode([new[k] for k in keys]) if keys else emb[:0]
    if not torch.isfinite(made).all():
        raise SystemExit("a new row is not finite")
    table = torch.cat([emb, made], 0).contiguous()
    texts = {**texts, **{k: new[k] for k in keys}}
    all_rows = rows + keys
    save_file({"embeddings": table}, f"{out}.safetensors")
    manifest = {
        **meta,
        "fork_commit": fork_commit(),
        "created": _dt.datetime.now().isoformat(timespec="seconds"),
        "count": table.shape[0],
        "text_sha256": hashlib.sha256("\x00".join(texts[k] for k in all_rows).encode()).hexdigest(),
        "base": str(base),
        "base_count": len(rows),
        "sources": list(meta.get("sources", [])) + list(sources),
        index: all_rows,
        **{c: meta[c] + [values[k] for k in keys] for c, values in columns.items()},
    }
    Path(f"{out}.json").write_text(json.dumps(manifest, indent=1) + "\n")
    texts_path(out, index).write_text(json.dumps(texts, indent=1, ensure_ascii=False) + "\n")
    written = load_file(f"{out}.safetensors")["embeddings"]
    if not torch.equal(written[: len(rows)], emb):
        raise SystemExit("the base's rows are not byte-identical after the write")
    print(f"[extend] {len(keys)} rows added to {len(rows)}: {table.shape[0]} x {table.shape[1]} -> {out}.safetensors")
    return out


def texts_path(stem: str | Path, index: str) -> Path:
    """The texts beside a table: an ability table's under its whole stem, and a card table's under the pool's
    name, without the model (`anvil.encoder embed` and `texts`)."""
    stem = Path(stem)
    return stem.with_name(f"{stem.name if index == 'keys' else stem.name.rsplit('-', 1)[0]}-texts.json")
