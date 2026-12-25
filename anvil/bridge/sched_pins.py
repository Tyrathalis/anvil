"""The constants of the schedule arms and of the paired strength read.

They were set before the data they judge existed (docs/design/m10-ceiling-spec.md, "Launch commit") and
are not tuned afterwards. `anvil.bridge.sched_arms`, `anvil.bridge.certify` and
`scripts/sched_paired_read.py` import them and do not redefine them.
"""

# ---------------------------------------------------------------- seeds
# Census seed base — the 2052xxxx block named in the pre-registration
# (suffix = launch date). Harness -seedbase convention (splitmix per-game).
CENSUS_SEED_BASE = 20520825
CENSUS_GAMES = 500  # paygoals2 pair list: 100 pairs x gpp 5

# The seed of the seeded arm fill.
SAMPLE_RNG_SEED = 20520825

def arm_fill_seed(g: int, t: int) -> int:
    """Per-turn child seed for the n>=4 seeded-random ordered-subset arm
    fill — iteration-order-independent, so a partial replan reproduces
    any turn's arms without replaying the global rng stream."""
    return SAMPLE_RNG_SEED * 1_000_003 + g * 1_009 + t

# -------------------------------------------------------- frame constants
ARM_CAP = 16          # directed arms per turn (natural excluded)
K_ROLLS = 8
MIN_VALID_ROLLS = 2   # a window is read on at least this many roll pairs with no crash on either side

# ------------------------------------------- M10 reset: paired strength read
# ADR-0094 Fork 4 pins (m10-reset-draft §D4; adjudicated 2026-09-03). The
# fixed population is drawn ONCE from the ceiling census (user decision
# 2026-09-03: reuse over fresh generation — apples-to-apples with the
# ADR-0078/0084 stratum numbers, replay parity proven on that census);
# stratified on the eval critic of record at the fork window (own-turn
# MAIN1); reused for every candidate from probe7 through promotion.
PAIRED_RNG_SEED = 20280903     # one rng, one draw order: primary then context
PAIRED_N = 600                 # v < PAIRED_VMAX windows (the funded stratum)
PAIRED_CONTEXT_N = 200         # v >= PAIRED_VMAX windows: context, never gating
PAIRED_VMAX = 0.45
PAIRED_CRITIC = "data/training/d4-critic-fullvis/last.pt"  # eval critic of record
# The bar: the ADR-0078 threshold scale (+2.2pp/game) read as a per-window
# paired dwr on the stratum (each completion runs to game end, so a window's
# dwr IS a per-game claim from that state). FUND = mean dwr >= bar with the
# 95% CI excluding zero; HALT (day-zero rule) = mean dwr <= -bar.
PAIRED_BAR = 0.022
