# What a v2 script needs to know of its pool; sourced, never run. POOL is `dc` (the live pool, the default) or `precon`
# (its 160 training decks; docs/design/v2-second-run.md). Sets
#   POOL_ARGS     the harness's arguments that draw a schedule from the pool
#   POOL_VERSION  the pool a run on a pairs file names
#   CARDS, ABILITIES            its text tables, once scripts/extend_v2_tables.py has made them from the label games
#   BASE_CARDS, BASE_ABILITIES  the tables that script extends
# `data/pool/CURRENT` is not read here and does not move: each pool has its own pin (`anvil.pool`).
POOL=${POOL:-dc}
case $POOL in
  dc)     POOL_ARGS=(--pool --pool-format dc); POOL_VERSION=cf2ca6ba; _abil=abil-cf2ca6ba ;;
  precon) POOL_ARGS=(--pool --pool-format precon --pool-decks train); POOL_VERSION=869c95f1; _abil=abil-precon ;;
  *) echo "no pool named $POOL (dc or precon)" >&2; exit 2 ;;
esac
CARDS=${CARDS:-data/embeddings/$POOL_VERSION-v2-qwen3}; ABILITIES=${ABILITIES:-data/embeddings/$_abil-v2-qwen3}
BASE_CARDS=data/embeddings/$POOL_VERSION-qwen3; BASE_ABILITIES=data/embeddings/$_abil-m14-qwen3
