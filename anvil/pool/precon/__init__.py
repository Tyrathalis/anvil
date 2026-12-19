"""Commander precon pool pipeline, a sibling of anvil.pool.dc and anvil.pool.pauper.

The source is the precon benchmark's deck folder (ADR-0130, addendum of
11-19; ADR-0140): `decks/pc-NNN.dck`, Forge's own deck files, and
`deck-map.json`, which names each one and gives its release year.
`scripts/precon_benchmark_decks.py` writes that folder. Nothing is fetched,
and no ban list applies: the decks are played as printed (ADR-0140,
decision 1).

The slot's files live under `data/pool/precon/` with their own `CURRENT`
pin, so a build never touches the Duel Commander pool's pin at
`data/pool/CURRENT`. A deck keeps its file as it is, bytes and name, and is
filed under the folder the benchmark's decks are installed in. A training
game and a benchmark read therefore name one deck the same way.
"""

from __future__ import annotations

# The folder under Forge's Commander deck store that holds the benchmark's
# installed decks (`~/.forge/decks/commander/anvil-precons-178/`).
STORE_SUBDIR = "anvil-precons-178"
