# Forge Discord #ai-plotting survey

**Doc status:** survey · Forge Discord #ai-plotting, read 2026-07-16

**Date read:** 2026-07-16 (full channel history, 2025-08-08 creation → present, ~965 messages, read via the desktop app; read-only — nothing posted).
**Where:** Forge Discord server, channel `#ai-plotting` (under "Features"). One thread ("@infinitecursive did you publish"). Sibling channel `#ai-decks` hosted a 2022 tree-search plan by marthinwurer; `#ai-dumb-not-cheating` is player-complaint territory, not ML.
**Why this doc:** complements [prior-work-survey.md](prior-work-survey.md). Design conversations for Forge happen in Discord/PRs, never issues — this is the standing record of who is doing AI-on-Forge and what they've hit.

**Follow-up archaeology (2026-07-16, same day):** deep dives landed as companion docs — [survey-dive-austinio-rl-branch.md](survey-dive-austinio-rl-branch.md) (his 54%-parity headline was a silent-fallback artifact; true 29-31%; PPO program fully documented-failed; MCTS is a one-ply UCB1 bandit over unfixed GameCopier), [survey-dive-manabrew-harness.md](survey-dive-manabrew-harness.md) (their whole Forge patch is ~40 lines; **found our shared pre-shuffle CardPool-hash-order determinism hole** — queued in [upstream-worklist.md](upstream-worklist.md); they're a live GameSnapshot-restore consumer), and [survey-dive-pricepredictor-magezero.md](survey-dive-pricepredictor-magezero.md) (price-predictor = a working Tutor prototype with counter-based per-card labels + auditor-scorer reward-hacking canary; MageZero searches with `see_opponent_hand: true` — determinized-leaky training environment). Corpus-side checks (aura label integrity, never-cast pool audit) recorded below in §2 updates.

## 1. Who is doing what (projects and approaches)

| Person (GitHub) | Project | Approach | Status (as of Jul 2026) |
|---|---|---|---|
| **Austinio** (`austinio7116`, **Forge core dev**) | `forge:ai_investigation` branch — full BC→RL gameplay pipeline, built with Claude Code in days (Mar 2026), ~8K LOC | forge-ai-rl module, **PlayerControllerRL**, feature encoders, model server, trajectory recording; 1000-game heuristic corpora → value net + 7 decision heads → ONNX in-game inference; then PPO self-play (value-delta GAE rewards, terminal-anchored) | Imitation ≈ 25-35% WR vs heuristic; PPO plateaued (~33%); moving toward ExIt/search ideas; paused since mid-April (RLAI_PLAN.md / RLAI_PAPER.md / RLAI_IMPROVEMENTS.md in-branch) |
| **Kryptic** | Independent replication of Austinio's pipeline | Same scripts; strong experimental hygiene instincts (CI-width callouts, leakage hunts, codex-driven code review) | Found the train/val game-leakage bug, the heuristic-fallback fake-win bug; built seeded twin-replay divergence tooling; PPO 200 rounds/220h → 24.5%→33.2% then flat. **09-07: ran Anvil itself** on a mono-green stompy mirror (Constructed, custom pool): BC 38.9% (n=2,000) → V-trace self-play 55.2% after 25 iterations (n=1,000, se ±1.6) — the first external replication of the loop ([devlog](../devlog/2026-09-07-session2.md)). **09-17: a second run on four mono-coloured decks** (`constructed-four-rl-4000`, 8,000-game BC 40.6% → 40 iterations × 2,000 games → **51.1% at iter 30 / 50.6% at iter 40**, n 8,000 each, a plateau from iter 20; a 40,000-game heuristic reference matrix; the red mirror 35–39% the one structural deficit, Blue Tempo +5 to +11 where the heuristic plays it at 15–27%) — the §5 09-17 follow-up; decks + workbook at [community/constructed-four/](community/constructed-four/) |
| **talor** (`Talor-A/forge`; `talor-a/tinymtg`) | Fork continuing Austinio's work; **09-15: `tinymtg`**, an own TypeScript engine (<10K LOC, deterministic, forge-script translated ahead of time, 4,500 cards, no perf work yet) | Added unit tests (found bugs), macOS MPS backend, diverse decks from cubecobra exports, cosine-similarity reward shaping for block/target heads; **Monte-Carlo rollout visualizer using GameCopier**; **08-10: the AI block-legality cache as a PR against our fork ([Tyrathalis/forge#1](https://github.com/Tyrathalis/forge/pull/1), merged 08-11; 09-16 he asks that it be upstreamed)** | Active late May; `rltrain collect` = 5000 games/16 threads JSONL; ~0.5% game-failure rate (undiagnosed) |
| **LordOfThePigs** (`npiguet`) | Sealed **deck-builder** model, now **draft agent** (Tutor-adjacent, not gameplay) | Card transformer over card text + 544-dim embeddings pre-trained on per-card stats from 1M forge-vs-itself games; MLM pretraining helps; simulated-annealing deck search → distilled single-pass (3-4ms) | **Beats Forge SealedDeckBuilder 78% Bo7.** Draft agent: BC picker 85% match/top-3 99%; RL above BC failing (offline RL on fixed corpus dead; switching to online). 3-machine harness ≈ 200K games/day |
| **manabrew** (`witchesofthehill/manabrew` — khaliostr, fedepoi, Anacleto) | **Rust/wasm GPL port of Forge** + Tauri client, self-host multiplayer | **Lockstep parity harness**: serializes java Forge gamestate, drives it via JSONL/stdin-stdout, compares snapshots every turn+priority vs the Rust engine; **patched Forge for seeded determinism** ("seed controls library order and makes sure all decisions are the same") | Public since ~June; java Forge playable through manabrew; Rust ~50% faster/lighter but "still isn't completely correct"; offered the harness for AI control use. **09-15 (itemfive): the Rust port is being dropped**; the product is Java Forge built to wasm (`@manabrew/forge-wasm`) behind their protocol; **09-16 (khaliostr): upstreaming engine perf found by profiling forge-wasm (Card-Forge #11916 merged 09-14, #11925 merged 09-16), evaluation-loop budgets held back (they change play once exhausted), a Java `forge-engine` module that splits the front end from the engine (Java / wasm / server), Endstep's server-side patches integrated** |
| **coda** | **Python port** of Forge (Claude-assisted) | JSON-over-Websockets protocol mirroring Forge's; Pyodide/wasm ambitions; browser TCEC-style tournament server idea | Early; engaged and thoughtful about authoritative-server/hidden-info hygiene |
| **wingedsheep** | `mtg-llm-benchmark` + **argentum-engine** (own rules engine: Portal, Onslaught, Khans, Dominaria, Bloomburrow) | LLMs draft/deckbuild → exported to Forge (Forge AI plays); engine has an LLM AI mode | Side project cadence |
| **marthinwurer** | AlphaZero-on-Forge ambition (since 2022 in #ai-decks) | **PR #8427 "Break out main loop step"** — mainLoopStep()/setupFirstTurn() so you can "copy the game state and step through priority by priority… important for any kind of tree-search AI"; plan: random player → MCTS | Engine-side groundwork only; low activity since Sep 2025 |
| **infinitecursive** (`benhunter/forge` PR #4) | "Simple AI" / multi-AI plumbing | Minimum-viable "None" AI (pass everything, first option) + GUI AI-picker spike; proposal: common interfaces shared by all AIs, tests for unenforced interface behaviors | Jan 2026; wants consensus before upstream PRs; wary of "refactors rejected due to unintended consequences" |
| **PFR-Science** | Bitpacked game-record format + decoder model (Standard-only) | Game-state deltas, <1KB/game target, "1+ billion games on a retail SSD"; BC off Forge AI then self-play with noise/node-masking | Mostly talk (Aug 2025 era); described the BC→RL shape Anvil uses |
| **Verinax** | Gemini-in-Forge | LobbyPlayerGemini/PlayerControllerGemini + GameStateSerializer→JSON→Gemini API; falls back to default AI on timeout | Working demo (Gemini Lite), May 2026 |
| **TBSTeun** (`timboode/forge`, `forge-llm`) | LLM seats for Forge (10-06): an opt-in Maven profile, `PlayerControllerLlm` over `PlayerControllerAi`, no core edits | Model takes priority / attacks / blocks only from an engine-enumerated legal-action list with "cannot do" reasons; stock AI pays mana and mulligans; per-turn compaction; MCP card lookup; any OpenAI-compatible endpoint or opencode | Working; deepseek-v4.1-flash beat him in a 4-seat Commander pod ($0.87 / 50-turn game); not headed for mainline by him; distillation of a small local model next (§5 10-05 → 10-06). **10-30:** intelligence tiers (five model / effort settings), Forge-agreement stats (47 / 44 / 64%), decision chains with breakpoints, an OpenAI-compatible API and a pi harness beside opencode; a first distillation after ≈ 100 logged games (§5 10-26 → 10-30) |
| Others | int_matt/krafczyk `mtg_draft_ai` (JPype pack sampler, phone-inference interest); Eternalyze0 `mtg_bot`; MattDTO (PettingZoo/gym proposals, 10M-URL HF dataset); GreySim (Threadripper compute offers); xanxer6rB, itemfive, Fuzz (channel shepherd, monthly check-ins) | | |

Adjacent XMage projects referenced: **MageZero** (WillWroble — AlphaZero-style, ~250 g/h with 300 MCTS sims/decision) and **Mage Bench** (mage-bench.com — LLMs play via XMage, $0.62–$40/game in tokens; HN thread mid-Feb 2026). MTG Bench (CallumFerg, HN 6/11/26) = LLM benchmark with **no rules engine** (noted disapprovingly by coda).

### Repo activity snapshot (GitHub, checked 2026-07-16)

| Repo | Last real commit | 30-day pace | Verdict |
|---|---|---|---|
| `witchesofthehill/manabrew` | **today** (ops/staging deploys) | ≥100 commits | Production-mode, hottest project |
| `wingedsheep/argentum-engine` | **today** (PR #1298; VOW cleave cards, CR 702.149c) | ≥100 commits, multiple outside contributors | Very active, real OSS traction (43★) |
| `npiguet/price-predictor` | Jun 14 (Jun 10: **"draft-agent live Forge integration spec"**) | steady docs/specs cadence | Active, matches his Jun 15 Discord status |
| `WillWroble/MageZero` | May 22-23 (+README Jun 19) | 1 commit | Simmering (41★) |
| `Talor-A/forge` | May 29 (loss graphs, direnv) | 0 | Quiet ~7 weeks |
| `austinio7116/forge` `ai_investigation` | **Mar 29** — final commits went beyond Discord: mulligan/block **MCTS budgets**, XL **107M-param** presets, paper §5.4.8 | 0 | Stalled 3.5 months at its most interesting point |
| `benhunter/forge` | AI work Feb 1-8 (`ai-simple`, plus unmerged `codex/add-mcts-ai-option-and-factory`, per-slot AI profile branches); master = upstream sync Jun 20 | 0 (AI) | AI thread dormant; PR #4 closed Feb 1 |
| `krafczyk/mtg_draft_ai` | Oct 2025 | 0 | Dormant |
| `Eternalyze0/mtg_bot` | Sep 2025 | 0 | Dormant |
| `wingedsheep/mtg-llm-benchmark` | Aug 2025 | 0 | Superseded by argentum-engine |
| `misprit7/MTGAI` | Dec 2020 | 0 | Dead |

coda's Python port has no public repo yet (nothing linked in-channel; nothing findable under that handle).

## 2. Engine pain points they hit (Anvil-relevant)

Independent rediscoveries of things Anvil already engineered around — strong confirmation of our design choices, and a map of what bites newcomers:

- **Engine reliability at scale:** LordOfThePigs: "Forge AI crashing, hanging, or going into a quasi-infinite loop is a common enough occurrence that my harness launches single-threaded workers with a supervisor killing stuck processes." talor: ~0.5% of games fail (10K-game runs), undiagnosed. (= our chunked workers, hard-cap, failure census.)
- **Server-fallback corpus poisoning:** Austinio found "a nasty bug where if the RL AI player can't connect to the ML server it reverts to using the heuristic AI so this could even give some fake wins" — trajectories carry `fallback=True`. (= our "never read a bridge answer without checking `fallback`" rule and 0-fallback gates.)
- **Train/val leakage by game:** Kryptic caught random splits ignoring file/game identity (val acc 95%→80% after fix; "this issue or similar in 4 places", plus 2-files-per-game double leakage). (= our deterministic hash splits by game and pair.)
- **Eval resolution ignorance → late correction:** rounds evaluated on 100–400 games (±9 / ±4.5pp CI) while chasing 1–3pp effects; Gemini/GreySim's "10,000 games to confirm 1%" landed mid-project. (= our paired-seed arms, Ante variance reduction as first-class.)
- **AI-path omniscience:** talor: "the RL player is technically omniscient… the repos linked above do use this." Their models train on hidden info. (= our leak-tested info-set transform; a real differentiator.)
- **Factorized-decision coupling:** Austinio: choosing the spell first, then being forced into a bad target — "I need to make the spell and target decision together." (= CastPlan composite actions.)
- **Aura/Attach targeting invisible to features:** `sa.usesTargeting()` is false for auras (Enchant mechanic ≠ normal targeting), so their aura target/polarity features were silently all-zero and the model couldn't learn aura placement. **Action item: verify Anvil's CastPlan/obs join captures Attach/aura placement targets** (our sub-target serialization may already cover it — worth a 20-minute check against a Rancor-style deck).
- **Encoder collapse under value-only training:** Austinio's 512-dim embedding retained almost no factual state (opp-life R² < 0; "learned to discard everything but win-prob correlates") until joint multi-head training. Rhymes with our D5 input-conditioning diagnosis (different mechanism, same "value head can't read the board" symptom class).
- **Entropy-bonus overdose:** raised ent coef 0.005→0.03 chasing exploration, then self-corrected: "we went too high — the model doesn't need to randomly bounce its own creatures to 'explore'"; proposed **per-head entropy** (high for attacks, near-zero for targeting). ADR-0017's collapse is the same force; per-head entropy floors are an idea worth stealing if the hinge floor proves too blunt.
- **Idle-turn leak:** losses had 29.1% idle-turns-with-castable-spells vs 8.6% in wins — their version of our veto/forced-pass leak (they saw it in outcomes; we measured it at the mechanism).
- **Heuristic-teacher bias in corpora:** LordOfThePigs' deck models learned Forge-AI biases (over-values creatures, W/G over R/U "because the Forge AI knows how to use creatures well"); also **"a list of about 2-3 thousand cards that the Forge AI will never play under any circumstances"** is common knowledge ("yes of course lol"). Relevant to pool curation and to interpreting BC ceilings.
- **Observer purity:** Kryptic wanted "what would the heuristic do" recorded at every decision under the RL policy; codex concluded it can't be done without side effects outside PRIORITY/DECLARE_ATTACKERS/DECLARE_BLOCKERS. (= our D2 finding that the option scan is not a pure observer.)
- **Performance:** their fleet numbers are comparable to ours (Austinio 1,600 g/h on 16 threads for a 4-deck toy meta; 30s JVM init amortized by process reuse — LordOfThePigs). Kryptic's trajectories are ~65MB/game (260GB per 4K games) vs our ~47KB/game — three orders of magnitude; our zstd-framed store is a genuine asset. Token-heavy board-state slowdown is community-known (64KB Claude-written optimization proposal cross-posted from the contribution channel, Mar 8).

## 3. GameCopier / GameSnapshot / PR #11203

- **Zero Discord mentions of PR #11203, GameSnapshot, or the consolidation** (server-wide searches). The review conversation lived entirely in the PR.
- **GameCopier has users who don't know it was broken:** talor (Jun 3) uses it for Monte-Carlo rollouts/MCTS ("gamecopier allows cloning a game and then you can run it in a parallel thread… only useful in training because tree rollouts reveal hidden information"). Austinio's Claude-generated plan (Mar 27) recommends ExIt "since the game engine supports state copying." Both predate the #11203 merge (2026-07-12); both forks are pinned before the fixes.
- Only other mention: a newcomer reading GameCopier to learn the codebase (2024), and marthinwurer's 2022 #ai-decks tree-search plan.

## 4. Engagement opportunities (Forge conversations happen here, not in issues)

Ranked by value-for-effort; all are single messages into #ai-plotting unless noted:

1. **Answer Fuzz's monthly check-in (posted today, 2026-07-16, unanswered).** A natural, zero-cost opening to introduce Anvil publicly: repo is public, PR #11203 is merged, and the channel is *exactly* the audience. Content that would land: BC agent at ~47-51% vs the heuristic in real games (they're stuck at 25-35%), 113K-game corpus at 47KB/game, and the RL loop running.
2. **Tell the rollout users about #11203 + forkcheck.** talor and Austinio both build on GameCopier for search/rollouts with no fidelity gate. One message: "GameCopier had id-renumbering + two static corruption bug classes; fixed upstream in #11203 (merged Jul 12) — rebase past `1922ce411a`; we maintain a fork-fidelity regression harness (`forkcheck`) if you want the gate." This also builds the constituency for the maintainer-blessed Copier→Snapshot consolidation follow-up (tool4ever's "should also help with your project" applies to them too).
3. **manabrew's determinism patch vs ours.** They independently patched Forge for seeded determinism ("seed controls library order… all decisions same across games and engine"). Comparing notes could converge on an upstreamable determinism surface — which is load-bearing for four Anvil systems. Their lockstep parity harness is also conceptually adjacent to forkcheck's twin mode; both sides would learn something.
4. **The common-interface conversation (infinitecursive/MattDTO/Fuzz).** "An abstraction layer to plug AI into" is exactly `PlayerControllerAnvil` + the bridge protocol's six game-agnostic answer shapes. When the multi-AI refactor conversation resumes, Anvil's decision-surface census (109 methods, ~88 real decisions) and the bridge protocol doc are the strongest prior art in existence. fedepoi's "standardized mtg open interface" vision points the same direction.
5. **Warn about the entropy/self-play failure mode (optional, goodwill).** ADR-0017's diagnosis (always-on entropy bonus has no equilibrium under near-zero advantages; mirror self-play makes it the only persistent gradient) directly explains behavior Austinio saw and half-fixed by intuition. A short write-up would be a high-credibility introduction.
6. **LordOfThePigs' harness/scale** (200K games/day on 3 machines, java process reuse) and his card-transformer embedding results (per-card stats from 1M games beat raw features for deck quality) are worth reading before Tutor work starts.

## 4b. Corpus checks triggered by the survey (2026-07-16, full-corpus sweep; record `data/runs/never-cast-audit-20260716.json`)

Both checks ran over the whole BC corpus (113,592 games / 65.8M priority windows / 6,114,435 casts; cast count cross-checks the D2 sweep exactly; 0 unresolved hosts).

- **Aura/Attach label integrity: CLEAN — Anvil does not have Austinio's bug in any form.** 64,035 aura casts across all 49 pool auras; 63,830 carry the attach target in the CastPlan's top-level `tgt` (Forge exposes aura attachment as normal SA targeting; `usesTargeting()` is true — Austinio's bug was in *his* encoder's use of `getValidTgts()` descriptor strings, which Anvil never reads). The **only** target-less residue is Demonic Ruckus × 205 = its **Plot** mode (exile-from-hand, correctly targetless; its 363 real casts all targeted). Animate Dead (enchant-from-graveyard templating) shows 2,170/2,170 targeted. The serve-side realizer applies targets on every `usesTargeting()` node symmetrically (CastPlanRealizer), so the path is clean end-to-end.
- **Never-cast pool audit: 138/1,701 pool cards have zero cast labels in the corpus.** Decomposition: **95 are `AI:RemoveDeck:All`** (the community's known "2–3K cards the Forge AI never plays" mechanism — 125 such cards are in our pool, so 30 flagged cards *do* get cast; the flag gates deck inclusion, not casting), 9 more carry weaker `AI:RemoveDeck` flags, and **34 are unflagged heuristic blind spots** — cards the AI had as a timing-legal candidate, often *millions* of times, and never once cast: Intuition (2.39M candidate windows), Sauron's Ransom (1.16M), Tithe (736K), a cluster of **6 auras** (Sentinel's Mark, Saving Grace, Dog Umbra, Brilliant Wings, Military Discipline, Treachery — the AttachAi apparently never fires for them), Yawgmoth's Will, Expropriate, and **Rick, Steadfast Leader — a maindeck payoff in two Winota lists with 16K candidate windows and zero casts** (correction 2026-07-16: an earlier revision of this doc called him a commander — he is not; he's maindeck in decks 864092/864793, commanded by Winota). Only **6 cards were never even a candidate**, all name-representation artifacts of split/room cards ('Dead', 'Fire', 'Life', 'Double Jump', 'Roaring Furnace', 'Walk-In Closet' — the fused faces cast under other names). Implications: (a) the 34+95 are **structural BC blind spots** — no imitation signal exists; under the legality-only realizer they remain *reachable*, so they're RL-exploration-only cards and prime Grindstone drill candidates; (b) teacher-corpus decks carrying them donate dead slots — relevant to interpreting per-deck arms; (c) for Tutor, `AI:RemoveDeck` flags and cast-rate-given-candidacy are cheap card features our store already yields.

## 5. Corrections/notes for our records

- The prior-work survey's "Forge's GameCopier/simulation layer is reportedly unstable" now has a named community witness (Hanmac, Jan 2026): the boardstate-simulation AI path "isn't used that much, I think because it's too expensive" — cost, not just instability.
- The channel is livelier than "lightly-used" suggests: bursty (dead Oct–Dec 2025; very hot Mar–Jun 2026), driven by Claude Code/codex lowering the barrier — three independent BC→RL pipelines appeared in four months, all hitting walls Anvil has already documented and passed.
- Nobody in the channel knows about Anvil (searches for the project return only the Oni-Cult Anvil card).
- **2026-09-07 update (LordOfThePigs, Discord, two messages):** (1) he is now training embeddings
  *effect-grounded* — the tokens of an ability's cost related directly to the observed effect (what
  card was tapped, what mana left the pool) and likewise for every effect type (replacements,
  stack-based effects); concept doc
  [2026-09-04-ability-effect-model-design.md](https://github.com/npiguet/price-predictor/blob/master/experiments/2026-09-04-ability-effect-model-design.md),
  no results yet. His claim: token embeddings that have proven able to predict their own game effect
  are a much better basis for a game-playing agent than his current ones, and raw-text pre-trained
  embeddings from another project cannot do it well because words carry MTG-specific meaning general
  embeddings miss. (2) On the teacher-bias line in §2: most of his three models' bias comes from the
  *target* they optimise (decks the Forge AI plays well), not from the teacher (Forge's deck builder /
  drafter); the models' behaviour is fairly different from their teachers'. He was disappointed the
  card embeddings carried little information, surprised that even so the models vastly outperform the
  teacher; the probes gave him what the new version needs. **Anvil relevance:** claim (1) is a direct
  challenge to ADR-0007/0012 (pinned Qwen3 text embeddings) at the moment Build 4 of M12 re-decides
  the ability-text path (text-hash-keyed LLM embeddings, fork I). Our store already carries the
  observed effects (the obs stream + the payment telemetry), so an effect-grounded target is buildable
  from banked data. Routed by name as a **Build 4 fork** for the user: effect-grounded ability
  embeddings vs the pinned LLM text embeddings, with ADR-0049 (representation was not the bottleneck
  at M6) as the prior and his results, when they land, as the external read. Not acted on.
- **2026-09-08/09 update (Discord, banked 09-09).** (1) **LordOfThePigs' design doc read**
  ([2026-09-04-ability-effect-model-design.md](https://github.com/npiguet/price-predictor/blob/master/experiments/2026-09-04-ability-effect-model-design.md);
  status *not yet run*, collection + first pretraining pending, feasibility verified in Forge source
  09-04..09-06): the data = his gen-4 corpus (974K Forge self-play games) instrumented by three Forge
  patches (a `TriggerHandler` attribution hook with a closed 147-member mutation enum, a replacement
  execution hook, a resolution-bracket pointer for sub-abilities) into seven record kinds (resolution,
  rewrite, continuous-effect, trigger-fire, playability verdicts, combat, counterfactual probes) over
  33,680 card names (89% of unique ability texts appear once; 21.9% of cards never cast). The model =
  an offline **ability encoder keyed per unique ability text** (script surface primary, prose paired;
  cost vs effect role tags; **keyword-expansion dropout**: keyword tokens replaced by their definition
  text with probability p in training, always expanded for unknown keywords at inference) + an
  in-game state-conditional effect head over entity tokens predicting per-entity outcomes (zone,
  tapped, damage, counters, P/T, control, attachments), per-player deltas, token creation, and an
  [ACT] slot (playability, cost paid, trigger fired); multi-task, Poisson count heads, an
  identity-only baseline as the memorization ceiling, card-disjoint-by-newest-set and game-disjoint
  held-outs, behavioural canaries (ward vs its spelled-out twin, role polarity of {R} in cost vs
  effect, zero-shot one-keyword-withheld). **Anvil relevance (fork K stands as adjudicated 09-07):**
  our pin is the engine's canonical script text hash-keyed per ability, which already resolves his
  "words mean something specific" objection by construction (the script parameters ARE the effect's
  language; the ADR-0105 frozen probe decodes every effect class at AUC 0.98–1.00 from that
  embedding); what his design adds that ours does not have is (a) keyword-expansion dropout — a cheap
  augmentation for our own table (Forge's reminder-text templates are the same source), and (b) the
  held-out-by-newest-set + identity-only-baseline evaluation, which is our held-out-card probe
  (m12-plan fork K) stated as a benchmark; his per-record-kind effect targets are the effect-prediction
  auxiliary loss we deferred pending the probe. Nothing changes now; his results are the external read.
  (2) **Kryptic's follow-ups**: the 55.2% mirror result stands; his question "what should the new
  benchmark be" — our answer on record: the heuristic is strong with blind spots, ~65% vs the
  heuristic looks reachable on our pool by the headroom accounting (ADR-0075's payment headroom, the
  planning gap), not yet taught. **chrismaghuhn** asked about rejected/traj 0.24 → 0.49 — the
  user's answer: incidents per 64-step segment, not the share of invalid outputs; a degenerate
  "let the engine pick" behaviour we hold down (the M9 finding: not the strength mechanism), fine
  under `--reask` unless it keeps growing. (3) **talor**: "not much result playing with the veto
  penalty"; asked whether anyone looked at manabrew ("their JSON API … less hacky than working around
  forge's rpc limitations"); reported **good results on Modal** (its lowest GPU tier ≈ 5× his
  MacBook for the train step — "with such a small model the limiting factor is cycles"); hardware =
  **M4 Pro, 48 GB**. (4) **khaliostr (manabrew maintainer)**: the manabrew protocol is ready for
  interop with Forge or any engine; **`@manabrew/forge-wasm`** released standalone
  ([npm](https://www.npmjs.com/package/@manabrew/forge-wasm), v0.2.0, 2026-08-31, AGPL-3.0, 72 MB
  unpacked: Forge compiled with **GraalVM Web Image**, runs on a worker thread in Node ≥ 20 or a
  cross-origin-isolated browser, one synchronous game per worker, a `cardset.rkyv` archive with
  per-game card-script selection, `createForgeEngine({onState, onPrompt}) → startGame({deck,
  opponentDecks}) → respond(prompt.id, action)`, typed by `@manabrew/protocol` ^5.4, multiplayer
  seats, `directive()` for out-of-band concession); "happy to support more RL-specific scenarios if
  you give us leads".

  **Assessment for Anvil (forge-wasm):** not relevant to the research loop, for three reasons we have
  measured rather than assumed. (a) *The transport is not our bottleneck*: the gRPC bridge tax is
  +2.6% at 16 workers (ADR-0003) and the serve path is wait-dominated (0.05 ms Python-active vs 5.3 ms
  wall per request, ADR-0032) but hidden behind worker parallelism; the clock is the JVM engine
  (generation ≈ 80% of an iteration on a CUDA box — Kryptic's monitor: gen_s ~1,400 vs train_s
  ~290) and, in the train phase, the loader (the GPU sits ~90% idle, rl.py bench 07-25). A WASM Forge
  under GraalVM Web Image runs without HotSpot's JIT profile and one synchronous game per worker —
  slower per game than the JVM by an unmeasured factor (2–5× is the usual Web Image gap), the wrong
  direction for a throughput-bound loop. (b) *The decision surface*: their protocol speaks the human
  prompt surface (`Prompt`/`PromptOutput`); Anvil's census counts 64 firing `PlayerController`
  callbacks, many of them fired inside legality/payability probing (the 07-18 review's gap list,
  §2 of the survey dive), and manabrew's `DeterministicController` routes around Forge's AI. (c) *The
  search machinery has no counterpart there*: GameCopier copies with seeded determinization, RNG
  capture/restore, the forkcheck proof, the surface directives — all fork-side Java. Where it could
  matter later: a browser-hosted Mentor surface (WASM Forge + an ONNX policy) — the same shape as
  fork H's Android ship, routed with it. **The one actionable item is his ask**: the RL-harness needs
  list we can hand him — (1) state forking with seed control and restore-in-place (GameSnapshot /
  GameCopier semantics), (2) RNG capture/restore and a per-thread `MyRandom`, (3) callback coverage
  beyond the prompt surface with a probing-vs-real flag (the field guide's "option scan is not a pure
  observer"), (4) batched headless multi-game per process with per-game seeds and provenance pins
  (engine commit, cardset version — his `BUILD_COMMIT` / `CARDSET_ARCHIVE_VERSION` already do this),
  (5) an AI-opponent seat that stays deterministic. The M3-candidates item "determinism-hooks
  collaboration with manabrew" is the same conversation, still open.

  **Configuring Anvil on an M4 Pro (talor; the honest picture, from our own measurements):** the loop
  is engine-bound, not GPU-bound. Generation scales with worker count: `--workers` ≈ physical cores −
  2 (an M4 Pro's 12–14 cores → 10–12 workers; JVM heap 2–3 g each fits 48 GB), and an M4 P-core's
  single-thread speed is at or above a desktop x86 core, so per-worker games/hour should match ours —
  fewer workers is the whole difference. The model server is fine on `--device mps` or even `cpu`
  (the forward is small; the serve path is wait-dominated anyway) — the one thing to verify is the
  hard-coded bf16 autocast (`torch.autocast(device, bfloat16)` in the server and rl.py: supported on
  MPS only in recent torch; a `--no-autocast` switch is a two-line change if not). The train phase
  is where his 5× Modal number lives, but train is ~20% of an iteration on a CUDA box, so a 5× slower
  train step makes an iteration ~1.8× longer, not 5×; `selfplay.py` does not expose `--device` for
  the rl/server subprocesses today (a small patch: forward it to both). Splitting generation (local)
  from training (Modal) is feasible because `anvil.training.rl` is a standalone step over the ingested
  store — rsync the store up, pull `last.pt` down — but the loop does not do it for you.

### Draft replies (09-09; the user posts; nothing posted from here)

To khaliostr:

> Thanks — congratulations on shipping forge-wasm. For our loop the engine, not the transport, is the
> clock (our gRPC hop costs ~2.6% at 16 workers), so we'll stay JVM-side, but here is what an RL
> harness needs from an engine interface, in case it helps the protocol: (1) state forking with seed
> control and restore-in-place; (2) RNG capture/restore (and a per-thread RNG — you already did that
> one); (3) decision callbacks beyond the human prompt surface, with a flag that says whether a
> callback fires inside a legality/payability probe or for real; (4) batched headless multi-game per
> process with per-game seeds and engine/cardset version pins on every record (your BUILD_COMMIT /
> CARDSET_ARCHIVE_VERSION are exactly right); (5) an AI-opponent seat that stays deterministic. Happy
> to compare notes on (1)–(3); we have a fork-fidelity harness that measures them.

To Kryptic (the RPC question):

> The "limitations" aren't really the RPC: our bridge tax measures +2.6% at 16 workers and the serve
> path hides its latency behind worker parallelism. The hard part is Forge's decision surface itself —
> ~64 controller callbacks that fire during play, some of them inside legality/payability probing —
> and any interface, JSON or gRPC, has to answer those consistently. That's engine work either way.

To talor (the M4 question):

> Our loop is engine-bound: generation is ~80% of an iteration on a CUDA box and it's JVM work, so an
> M4 Pro's cores matter more than its GPU — `--workers` ≈ cores − 2 (10–12 for you, heap ~3 g each
> fits 48 GB) and per-worker throughput should match ours; fewer workers is the whole difference. The
> server runs fine on `--device mps`/`cpu` (check the bf16 autocast on your torch). The 5× Modal gap
> you saw is the train step, which is the smaller phase — expect ~1.8× longer iterations locally, not
> 5×. Modal-for-training-only is feasible (rl is a standalone step over the store) but the loop won't
> split it for you yet.
- **2026-09-09 update (Discord, Shedletsky / itemfive).** **Shedletsky** (mtgbattles.com; learning
  draft pick rank from what Forge can play well, by simulated games) asked for a test harness with
  a stack of benchmark positions — "chess problems for M:TG" — sensitive enough to read decision
  quality without the 20,000+ games a subtle improvement needs for significance; **Astra pointed him
  at Anvil as "maybe the most sophisticated version of this"** and told him not to write his own.
  **itemfive** offered two sources: [Possibility Storm](https://www.possibilitystorm.com/) ("can you
  win this turn?", 150+ puzzles over 10 years) and the [17lands public datasets](https://www.17lands.com/public_datasets)
  (draft picks AND play data, "match the human choices"; Shedletsky asked whether it filters by
  player skill). **Facts for us:** (a) **Forge ships the puzzles already** — `forge-gui/res/puzzle/`
  holds 371 `.pzl` files (metadata: goal / turns / difficulty; `[state]`: life totals, active
  player and phase, every zone's cards by name and set), **278 of them Possibility Storm** — so a
  puzzle battery is a harness over an engine format we already drive, not a scrape; (b) the
  puzzles' cards are mostly OFF our pool (the network's card table is the pool manifest, 1,701
  cards), so the battery is playable by the network only after **Build 4's open-vocabulary card
  text** (fork I) — or by the search directive alone (the engine values off-pool cards fine; the
  heuristic + lookahead control arm shape) as a puzzle-solving read of the value head; (c) 17lands
  play data is human Limited play on Arena formats — off-pool and off-format, but **the first
  human-games corpus the closeout's skill token / human-shaped levels item needs** (m12-plan done-when
  8; it "needs human games"), reachable once multi-format readiness lands. **Routed by name:** the
  Possibility Storm puzzle battery as a Build 4 read (the search directive solving "win this turn"
  puzzles = a deterministic value-head + search benchmark with exact answers, no games to simulate)
  and 17lands as the skill-token corpus candidate at the closeout. Neither scraped now.

  **Grindstone, honestly, for the reply** (the milestone table + standing rules): what works — drills
  as CERTIFIED evaluation instruments: a window is a drill only if the engine rolled out the
  alternatives (paired counterfactual rollouts, ~8 rolls, horizon part of the label's type), the
  certified "best" is an equivalence CLASS never an index, every drill is provenance-traced to a real
  game, re-certified in era against the winner's curse; certified windows convert to game outcomes
  (+9.2pp per window at game end, ADR-0075). What did not — drills as a TRAINING lever: the first
  drill win (+1.98pp, M4) was one-shot per curation method (M5: −0.58pp on the repeat), critic-ordered
  curation TIED uniform (M8), the natural-timing probe failed (ADR-0060), no promotion since M4 —
  the signal the loop lacked was density, not selection (M6/M7), and the search directive replaced
  drills as the teacher in M12. On his sensitivity question: a certified battery is far more
  sensitive PER GAME for the decisions it covers, but it reads only the positions you selected and
  selection is the hard part (mined windows were non-predictive; uniform sampling found 3.2% of
  payment windows certifiable) — and the aggregate strength claim still needs games: paired by
  seed (common random numbers) 600 games resolve ±1.8pp and 2,000 resolve ±1.1pp, which is where
  his 20,000 unpaired games go.

### Draft reply (09-09; the user posts)

To Shedletsky:

> Anvil's drill system is the thing Astra meant, and here's the honest version. What works: drills
> as certified *evaluation* instruments — a position becomes a drill only when the engine has rolled
> out the alternatives (paired counterfactual rollouts, the horizon is part of the label), the
> "correct answer" is an equivalence class of equally good lines rather than one index, every drill
> traces to a real game, and we re-certify to catch the winner's curse. Certified positions do
> convert to game outcomes (+9pp per position at game end in our last measurement). What didn't:
> drills as a *training* lever — the first drill-curated run gained ~2pp, the repeat gained nothing,
> critic-ordered selection tied uniform, and we moved on to search-based teaching. On sensitivity:
> a battery is much more sensitive per game for the decisions it covers, but it only reads the
> positions you picked, and picking is the hard part (our mined "interesting" windows were
> non-predictive; uniform sampling found ~3% of windows where the choice mattered). The aggregate
> strength claim still needs games — but pair them by seed (common random numbers): 600 paired
> games resolve about ±1.8pp for us, 2,000 about ±1.1pp. Two useful facts: Forge already ships
> 278 Possibility Storm puzzles as loadable `.pzl` states under `forge-gui/res/puzzle/`, so a
> "win this turn" battery is a harness over a format the engine has, not a scrape; and 17lands'
> play data is the only human-play corpus around, though it's Limited on Arena.

### 09-10 follow-up: the Forge MCP / "UCI for MTG" thread (the user posted the drill reply 09-09 17:17; read 09-10, nothing posted)

- **Shedletsky (09-10 09:47):** has anyone built an MCP server for Forge so an LLM (Astra) can play a
  seat directly; wants to "scalably generate thousands of game positions with labeled answers that
  are at least directionally correct"; wishes for a UCI-like common protocol so any two MTG AIs can
  be plugged together. Astra priced a Forge MCP at 3–6 weeks (his gloss: "so it could implement it
  in 30 minutes", the multiplayer plumbing reusable). talor: "mcp is a great idea actually".
- **itemfive (10:07–10:35):** human ↔ human / human ↔ AI-on-server protocols exist (the Manabrew
  protocol, `docs.manabrew.app/protocol/`, a Forge fork supports it); AI ↔ AI is the hard one —
  card state, token representation, **choice selection and ordering**. His K'un-Lun Warrior example
  ("you may sacrifice an artifact or discard a card; if you do, draw"): the same ability prompts as
  a yes/no chain, as a three-button choice with a paid-cost mark, or other shapes — two engines /
  AIs that pick different shapes cannot talk. The Manabrew protocol "is fine for LLM-style AIs",
  not for tree search.
- **Shedletsky:** "possibly the best representation is just English, but that makes any tree
  search suck"; his prior project (an AI mafia server) converged on English because the LLMs that
  can reason over a formalization reason as well over the prose and lose nothing.
- **Fuzz (00:53):** confirms the channel is for AI (and advanced AI workings).

**Assessment (user, 09-10: a Forge MCP is probably not very useful to us, but a neat idea).** Agreed,
with the reasons on record:

- **Not on the loop's path.** The loop is engine-bound (bridge tax 2.6%, the server wait-dominated,
  cores idle at 8 workers); an MCP seat is a prompt-per-callback LLM — orders of magnitude slower
  per decision than the 64-callback gRPC bridge, no search machinery, no batching. The same verdict
  as `@manabrew/forge-wasm` (09-09): relevant only as a Mentor surface (fork H) — an LLM coach
  sitting on the bridge's callback stream, which is exactly what `PlayerControllerAnvil` already
  exposes; an MCP over the bridge would be a thin adapter, not a new engine binding.
- **His actual goal ("thousands of labeled positions, directionally correct") is the drill
  question again**, answered in the 09-09 reply: labels must be engine-adjudicated (paired rollouts),
  never an LLM's opinion of a position — the design invariant (every LLM judgment downstream-
  verified). An LLM playing a seat generates trajectories, not labels; the labels still come from
  the certifier / the search directive's leaf family.
- **The UCI question is the interesting one, and itemfive has it right: the blocker is choice
  representation, not state.** Our answer, for the record: the canonical representation of a
  choice is **the engine's own callback surface** — the seat is asked exactly what Forge asks its
  heuristic (the 20 named callbacks, the priority option list, the seven answer shapes), and the
  option identity is the ability's canonical engine text (`AbilityKey`, the 09-07 pin). That is
  UCI-shaped (any AI plugs in at that boundary and speaks the same protocol — Anvil, the
  heuristic, a random bridge, an LLM) but engine-specific: it canonicalizes by choosing ONE
  engine's prompt shapes, which is the only way the K'un-Lun ambiguity resolves (Forge's
  `PermanentCreatureAi` confirmAction shape IS the shape). A cross-engine UCI would have to
  standardize prompt shapes per rules text, i.e. re-derive one engine's choice model for every
  engine — the same 3–6-week estimate multiplied by engines. Not our problem to solve; the bridge
  protocol spec ([bridge-protocol-v0.md](bridge-protocol-v0.md)) is the public artifact if anyone
  asks "what would a Forge UCI look like".
- **"English as the representation"** is the LLM-native answer and is right for Mentor's
  narration layer; for search it is what fork K rejected (the ability text is embedded once,
  hash-keyed, and the decision surface stays structured — the effect probe AUC 0.98–1.00 says the
  structure loses nothing an LLM would recover).

Routed: nothing new. Mentor-in-browser / an LLM seat over the bridge stays with fork H; a
"what a Forge UCI looks like" note could be a short reply if the thread asks.

**User (09-10):** the Manabrew protocol (`@manabrew/protocol` v5, JSON) is the cross-engine contract
— manabrew's Rust engine and Forge (via `@manabrew/forge-wasm`, or the patched JVM Forge behind
their lockstep harness) both speak it — so any MCP / "UCI" effort in the community ought to start
there rather than invent a protocol; Anvil stays plugged into Forge's controller directly (the
protocol is the human prompt surface, not the 64-callback controller surface, and none of the
search machinery lives there) — no conversion, at least for now.

### 09-13 follow-up: LLM puzzles, LordOfThePigs's draft stack + ability-effect model, Dan B (statisticaldrafting.com) on self-play for limited (read 09-13; the user posted the short reply below)

- **Fuzz (09-10 19:51):** LLMs can already solve puzzles (they know the rules); the in-play gain
  would come from memory; infinite combos are the slow part. **itemfive (21:05):** a Phase developer
  has put serious work into auto-recognizing and executing infinite combos in play.
- **LordOfThePigs (09-11 05:34–09:08), the draft stack in one post** (specs in `npiguet/price-predictor`):
  per-card played/win statistics from ~1M forge-vs-forge sealed games
  (`specs/2026-05-03-card-winnability-pretraining.md`) → a text-only card encoder that predicts
  those statistics for unseen cards (`experiments/2026-05-11-sealed-encoder-hparam-sweep.md`) →
  a deck scorer trained on game outcomes → a deck builder over it (simulated annealing first,
  then a small transformer, `specs/2026-05-19-one-shot-deck-picker.md`) → a draft agent trained
  online (GRPO, `specs/2026-08-04-draft-agent-gen3-online-grpo.md`) to maximize its own deck score
  minus the pod's average; **Forge AI piloting its decks wins >80% vs Forge-built decks**, on all
  draftable sets (>28K cards), not a restricted pool. Behaviour analyses:
  `experiments/2026-08-28-encoder-preferences.md`, `2026-08-27-scorer-preferences.md`,
  `2026-08-29-draft-agent-behaviour.md`. **Now:** ability-level embeddings trained by predicting
  what an ability does to the battlefield when it resolves — two transformers (abilities, game
  state), `experiments/2026-09-04-ability-effect-model-design.md` — with no concrete plan yet for
  a player on top; the candidate is a **"game state scorer"** (per-player visible-info views of
  full-game snapshots labelled by outcome, then a tree search over score increase).
  *Our record:* the ability-effect model is fork K's probe as a training objective (our pin keeps
  the pinned LLM over canonical ability text, hash-keyed; the effect loss stayed an instrument at
  AUC 0.98–1.00, [ADR-0105](../decisions/ADR-0105-m12-build3-decision-surfaces-and-ability-representation.md));
  the state scorer + tree search is Build 1 + Build 2 of M12 (the value head inside the trunk,
  the budgeted lookahead) — our numbers for what that buys are in the reply below. Not Anvil-changing.
- **Dan B (09-12 20:03; maintains statisticaldrafting.com, pick orders learned from 17lands
  data):** 17lands is the bottleneck; wants self-play agents for limited; asks how much work has
  been done on self-play agents that play games of limited, and specifically **how easy/hard it
  would be to train an MCTS-type approach to play a set (his example: the Hobbit set) at a
  reasonably strong level, and how much compute per game.** The presumed purpose: card-quality
  statistics for drafting without 17lands.

**The compute estimate for Dan B (from our run records; one consumer box = Ryzen 9 7950X 16c/32t +
RTX 4090 throughout).** Everything below is "match the Forge heuristic", which is the level every
Forge-based learner in this channel has reached and roughly where all of them sit; "reasonably
strong" beyond it is the open problem (our M12).

| Stage | What it cost us / others | Source |
|---|---|---|
| Engine throughput, heuristic vs heuristic | 64 games/min at 16 workers (~5 s of one core per game); 1,700 g/h with a network seat over the bridge at w=16 | [ADR-0003](../decisions/ADR-0003-m0-closeout.md), [ADR-0009](../decisions/ADR-0009-m1-closeout.md) |
| Imitation (BC) on the heuristic's games | 113,592 games (~30 h generation) → 46.8% vs the heuristic on a 1,701-card pool; **4,000 games → 38.9% on a single-deck mirror** (Kryptic) | [ADR-0009](../decisions/ADR-0009-m1-closeout.md), [devlog 09-07](../devlog/2026-09-07-session2.md) |
| Self-play to parity (V-trace, no search) | Kryptic's mirror: 25 iterations × 480 games ≈ 12K games, ~28 min/iteration (gen ~1,400 s + train ~290 s) ≈ **12 h on one box, 38.9% → 55.2%**; our full pool: parity at M3 (0.5121) then +2pp by M4 over several 20-iteration runs | [devlog 09-07](../devlog/2026-09-07-session2.md), [ADR-0026](../decisions/ADR-0026-m3-closeout.md), [ADR-0033](../decisions/ADR-0033-m4-closeout.md) |
| The failure mode to avoid | Austinio/Kryptic PPO: 200 rounds / 220 h → 30–35%, flat (small-N per-round evals, value-delta rewards) | §1, [devlog 09-07](../devlog/2026-09-07-session2.md) |
| Search on top ("MCTS-type") | our budgeted one-ply lookahead at the day-zero settings: 1.75× forward calls, 2.1–3× wall vs plain play, buys **+2.5pp** for the heuristic and for the network alike (the value head carries it); MageZero (AlphaZero-style on XMage, 300 sims/decision) ≈ 250 g/h ≈ 15× slower than plain play | [ADR-0104](../decisions/ADR-0104-m12-build2-acting-rule-and-dayzero-read.md), §1 |

So for one limited set (~250–300 cards, sealed/draft decks): **on the order of 10⁴–10⁵ heuristic
games for imitation (hours to a day of one 16-core box) plus ~10⁴–10⁵ self-play games (a day or
two on one 4090 + the same CPU) gets a plain policy to heuristic parity; per game that is ~5 CPU-
seconds at heuristic speed, ~2–3× that with a shallow value-head lookahead, ~15× with a full
MCTS budget.** The CPU is the bottleneck, not the GPU (the loop is engine-bound; the 4090 idles at
8 workers). A set is larger than Kryptic's mirror but far narrower than our pool, so the cost sits
between his numbers and ours, closer to his — the deck distribution is the thing he has to supply
(Forge's sealed builder, or LordOfThePigs's drafter, which already beats it >80%).

The caveats that matter for his purpose:

- **"Match the heuristic" ≠ strong.** No learner in this channel has beaten the Forge heuristic
  by more than a few pp with a network alone; our whole M12 is about whether search as the
  behaviour policy gets past that (the day-zero read: lookahead +2.5pp for either policy). A
  self-play limited agent's card statistics will therefore look like the heuristic's card statistics
  plus a small correction — and the heuristic's known holes (declines half of mode choices, no
  combat-ordering sense, payment slack ≈ +3pp/game, [ADR-0075](../decisions/ADR-0075-window-rate-sweep.md))
  are exactly the places where a card's value is mis-measured.
- **For card quality you may not need a learned player at all.** LordOfThePigs's stack derives
  per-card played/win statistics straight from ~1M forge-vs-forge games and pretrains a text-only
  encoder on them; that is the 17lands-replacement he is asking for, and it is already built and
  analysed. A learned player only changes those statistics where it plays differently from the
  heuristic in card-relevant ways — which is the same open question.
- **The rule we would push hardest:** never read strength from per-round small-N evals; a
  2,000-game paired read every 5–10 iterations (±1.1pp) is what separates the runs that climbed
  from the ones that reported climbing ([standing-rules.md](../standing-rules.md)).

**Posted reply (the user, 09-13; supersedes the longer draft below, which stays for the numbers):**

> Well, how strong do you need? LordOfThePigs is getting really good drafting data from running
> Forge's standard heuristic bot against itself, but if you want less-consistently-biased play, my
> guess is that the Anvil architecture can currently get to par with Forge on most arbitrary sets
> with a few days of training time on one consumer box. Kryptic recently tried Anvil on a
> single-deck mirror, and it reached a 55% winrate against the heuristic with less than a day of
> training. For scale, Forge itself runs ~5 CPU-seconds per game heuristic-vs-heuristic, so a
> 16-core desktop does ~60 games/min. The CPU is the bottleneck, including on ML bots. Shallow
> search added another ~2.5pp in our read, to either Anvil or the heuristic bot, at ~3× the
> compute. But I don't think anyone's managed to get much past 55% against the heuristic bot, so
> if you don't care about its issues with signets, sticking with the heuristic is probably good
> enough.

Unposted longer draft (the numbers, if he follows up):

> Some numbers from Anvil (BC → V-trace self-play on Forge, 1v1 Commander, ~1.7K-card pool), all
> on one box (7950X + 4090). Forge runs ~64 games/min heuristic-vs-heuristic at 16 workers, ~1.7K
> games/h with a network seat in the loop; the engine's CPU is the bottleneck, the GPU mostly
> idles. Imitation on ~114K heuristic games got us to ~47% vs the heuristic; V-trace self-play
> from there reached parity (~51%) and then +2pp. The clean data point for a narrow pool is
> Kryptic's run last week on a single-deck mirror: 4K BC games → 39%, then 25 iterations × 480
> self-play games (~12h, ~28 min/iteration) → 55%. A set is between that and our pool, so I'd
> budget ~10⁴–10⁵ heuristic games + ~10⁴–10⁵ self-play games, a few days on one consumer box, to
> match the Forge heuristic on one set. Per game: ~5 CPU-seconds plain, ~2–3× that with a shallow
> value-head lookahead (what we run; it's worth about +2.5pp for either policy), ~15× with a full
> AlphaZero-style MCTS budget (MageZero on XMage ran ~250 games/h at 300 sims/decision). Two
> caveats: nobody here has beaten the heuristic by more than a few pp with a network yet, so
> "reasonably strong" past parity is the open problem, and the card statistics such an agent
> produces will mostly be the heuristic's statistics; and for card quality per se,
> LordOfThePigs's card-winnability stats from ~1M forge-vs-forge games are already the thing —
> a learned pilot only moves them where it plays differently from the heuristic. Also: read
> strength with ≥2,000-game paired evals every few iterations, never per-round 100-game evals —
> that's what separated the runs that climbed from the ones that reported climbing.

**Dan B's follow-up (09-13 21:06):** the goal is 17lands-style draft statistics from self-play; a
few misplays are fine, "a reasonably-human play style would be a big plus."

*Assessment (for the record):* his stats split in two. The game-side family (GIH WR, OH WR, IWD)
needs per-game draw/cast logs plus the outcome and a pilot whose errors are **card-uniform**; the
heuristic's known holes are card-class-correlated (declined modes → charms/Confluences, payment
slack → mana rocks, no combat ordering → tricks), and Anvil inherits the payment one (the head
withheld after five negative reads). The pick-side family (ATA, ALSA) is circular in self-play:
it describes the drafter, not the cards. Useful honesty check: each card's winrate under two
pilots (heuristic vs trained, plain vs search) — the cards whose number moves are where pilot bias
is the error bar. Ante's AIVAT correction applies to per-card winrates and would cut games per
card. Human-like play: no human Forge corpus exists (17lands has draws and outcomes, no in-game
decisions); ours arrives only after blunder detection gives Forge players a reason to record
games — the Mentor route. Not Anvil-changing; nothing routed.

**Posted reply (the user, 09-13):**

> Hm, yeah, human-like is trickier. I'm hoping to eventually give Anvil the ability to target
> human-like skill levels, but I'm not aware of any human-play database usable to train such a
> thing, since 17lands doesn't have within-game decisions. My plan was to eventually use the Anvil
> model to implement blunder detection, so Forge players could record their games and have the bot
> identify mistakes, and then convince some of those players to send me their recorded games to
> calibrate human play and difficulty ratings.
>
> Is your hope to use self-play data to determine the value of cards in the draft? Or are you
> hoping to directly generate pick orders from bot drafting? For the former, I'd guess that both
> the heuristic bot and Anvil are good enough for most purposes, but you'll get a systematic bias
> on the cards they aren't good at, like signets. I'm still hoping I'll be able to fix that
> problem, but it's been persistent, even in Anvil. For draft orders themselves, LordOfThePigs
> seems to be significantly outperforming the Forge default drafting bot, but probably neither
> drafting bot really drafts in a human-like way.

**09-14 follow-up (the morning thread; nothing posted):** Dan B ran 30K HOB games on the stock bot
(blue loses, Smaug top common — the instants bias at colour level), asked where Anvil is
(itemfive: the repo); Shedletsky (100K games/day, offering raw Forge logs; decklist-level pilot
hints; the two-card-synergy question), LordOfThePigs (1M games = a week on 3 machines; rules of
thumb: good at combat, bad at spells, esp. instants), talor (fixed-deck curricula train faster;
cubecobra decks through Forge show white/red aggro over-realized), chrismaghuhn (pilot bias
leaks into rankings; keep win/loss as reward, plans as conditioning; paired seeds). Two
corrections for our record: **17lands' replay data does carry per-turn human actions** (casts,
attacks, blocks; no decision context) — routed as a Mentor calibration lead; and the repo needed
a newcomer path → [quickstart-custom-pool.md](quickstart-custom-pool.md) (09-14), which also
exposed and fixed the selfplay/final_read Commander hard-coding.

### 09-14/15 follow-up: pre-release freeze proposal, tinymtg, LordOfThePigs's card win rates, the GUI-owned combat legality (read 09-15; the user posted the quickstart link 09-14)

**#ai-plotting (09-14 → 09-15):**

- **The user (09-14 10:48)** posted the [custom-pool quickstart](quickstart-custom-pool.md) for the
  external users, with the position on pre-release meta prediction: no bot is human-like enough to
  decipher a Limited meta before release; break the question into what the existing tools can
  answer precisely; the fixed-matchup route works (Kryptic's single-deck mirror was the fastest
  climb seen here); a specific release lets you check against the real meta afterwards, but
  human-like play needs full replay data.
- **chrismaghuhn (09-14 10:52) — the pre-release freeze proposal:** freeze the pre-release
  predictions before Arena data exists, then compare against 17Lands afterwards — not just
  archetype win rates but **where Anvil and Forge disagree and which one lands closer to human
  play**; over a few sets that maps the simulator's and the pilot's biases instead of a one-off
  tier list. *Our read:* a cheap, well-posed external validation that costs us nothing until a new
  set is in the pool — the pool pipeline is set-sized by construction ([ADR-0018](../decisions/ADR-0018-ruleset-scope-clarification.md)),
  the quickstart already builds a pool from any decklist, and Build 4's text-hash-keyed ability
  text + format-as-features is what makes an unseen set playable by the network. The disagreement
  read (Anvil vs the heuristic vs 17lands per card / archetype) is the same instrument as the
  17lands skill-token corpus routed at the closeout. **Routed by name: "the pre-release freeze"
  as a closeout-era read** (a Limited set through the pool pipeline, predictions committed before
  release, the 17lands comparison after; a set that lands during the big run's envelope is the
  natural first sample). Nothing to build now; the sets are not on the M12 path (no Pauper / no
  Limited in M12).
- **talor (09-14 18:53 → 09-15 16:13) — `tinymtg`** ([github.com/talor-a/tinymtg](https://github.com/talor-a/tinymtg),
  public 09-15): a TypeScript rules engine under a 10K-LOC target, "a fun side project" —
  playable state, no performance work yet, **fully deterministic**, 4,500 cards from Forge's
  catalog playable. The card model: a `CardDef` (attributes + abilities authored in JS, a mix of
  callbacks and structured effects); `forge/parser.ts` translates forge-script to it **ahead of
  time** — the engine never interprets Forge's grammar, so it is not tied to Forge. Effects are an
  array, not forge-script's `SubAbility` chain, which he already finds limiting (Rite of
  Consumption plumbing a variable across effects; replacement effects are callbacks for the same
  reason). chrismaghuhn's questions (language, gameplay vs throughput, card implementation,
  determinism / snapshot / fork, the benchmark unit, open source) are the right checklist; the
  "faster than any alternative" claim is a goal, not a measurement (no optimization done, no
  benchmark named). itemfive: "forge-script does the same thing, we just took different routes.
  And forge works." *Our record:* a translated-subset engine over forge-script is the shape the
  gated Rust-subset item assumed; a 4,500-card ahead-of-time translation is a data point that the
  translation is tractable. Throughput is still not binding for us (the JFR week: the mask memo,
  PR 11916, the box's cores), so the item stays gated. Fidelity is the question for any such
  engine — and the only way it enters our world is through a forkcheck-style twin against Java
  Forge (manabrew's lockstep harness is that instrument). Not Anvil-changing; watch the benchmark
  when it comes.
- **itemfive — `mtgish`** ([github.com/i5jb/mtgish](https://github.com/i5jb/mtgish) + a proof-of-
  concept card creator): a common card format so that rules-engine authors can "interpret mtgish"
  once and have the whole library; documents the rules and provides test cases. His own TS engine
  has 10K lines of type definitions, 2K for tokens + layer-1 copy, 5K of tests, "and it doesn't
  even work". Adjacent to fork I (the open card vocabulary) only as a format; nothing routed.
- **LordOfThePigs (09-15 05:17, 05:42) — the card win-rate data, shared for Shedletsky:** a
  `cards-win-rates.7z` on Google Drive plus a folder with the **Bo1 match outcomes and the list of
  cards played by both players per match** used to derive them (from his forge-vs-forge sealed
  harness; the ~1M-game corpus behind the winnability pretraining, §1 09-13). *Our read:* a
  heuristic-derived per-card played/win table across all draftable sets is a Tutor pretraining
  asset and a pool-curation signal (the "cards the Forge AI never plays" list, §2), and a natural
  comparison for our own pool's card statistics; it carries the heuristic's biases (§2) exactly
  as our corpora do. **Not downloaded** (the user decides; the Drive links are in the channel).
  Worth pulling when Tutor work opens — routed by name there.
- Fuzz: "deck hints" as an LLM-AI input (a Forge deck-file feature); nothing for us.

**#contribution-questions (09-15):**

- **Sudo_Dudo (12:55) asked why the GUI module owns combat / damage-assignment legality rather
  than forge-game. Jetz (core): not a design choice — it predates the module split; "ideally any
  validation and legality stuff like that could be specified or checked entirely by the game
  module. But it's a lot of stuff to relocate in an elegant way." The same holds for
  `PlayerControllerHuman` and the cost / target `Input`s, which carry a lot of validation logic
  (at least in the shared gui module, not duplicated across desktop and mobile).** *Our record:*
  this is the field guide's finding stated by a maintainer — the engine never validates AI-path
  combat ([forge-ai-field-guide.md](../forge-ai-field-guide.md): `CombatUtil.validateBlocks` runs
  for human input only; the requirement fixed-point is ours, [ADR-0016](../decisions/ADR-0016-d5-closeout.md)),
  and evening 3's damage surface had to carry its own modern-rule enumerator family for the same
  reason ([ADR-0105](../decisions/ADR-0105-m12-build3-decision-surfaces-and-ability-representation.md)).
  A maintainer naming the relocation as desirable-but-large is the opening for an engine-side
  legality surface as an upstream contribution (blocks: the requirement fixed-point; damage: the
  lethal-assignment rule) — small, tested, and both a GUI rewrite (Sudo_Dudo's Arena-look client)
  and every AI controller would consume it. **Routed by name to the upstream worklist** (the
  rebase era; no M12 dependency).
- Sudo_Dudo wants an Arena-look match UI; his friends won't play on Forge's. talor pointed at
  manabrew.app as a web front end over Forge; itemfive listed the front-end landscape:
  **Manabrew and Endstep (forge-ish forks), Phase (independent; some forge-isms), Argentum.**
  MostCromulent: coordinate rather than reinvent, ideally something incorporable into Forge proper.
  itemfive: **Endstep keeps a patches repository; manabrew is dropping its port-Forge-to-Rust
  effort** and contributed the patches that build Forge to wasm for the web; the state of their
  generic engine-to-frontend protocol and whether it would ever be incorporated is unknown.
  *Our record:* the §1 manabrew row is out of date on the port (the Rust engine is being dropped;
  the product is now Java Forge in wasm behind their protocol) — corrected in the table. The
  Arena-look demand is the playable branch's / Chronicle's audience; nothing routed.

### 09-16 follow-up: Shedletsky's runner fleet, the AI-speed thread, talor's cache PR, khaliostr's engine module (read 09-16; the user posted once, 09:15)

**#ai-plotting (09-15 22:29 → 09-16 09:15):**

- **Shedletsky (09-15 22:29): "finally got all of the bottlenecks out of my ersatz distributed
  mtg compute cluster"** with a dashboard screenshot — *Simulation capacity · Runner fleet*:
  4 recent machines, 92 maintained workers (requested target 92), 90 active games, **1,097
  games/min over the last minute (+189 vs the previous), 1,024.80 over 5 min, 1,020.93 over 15
  min**, workers 98% busy, 2 failures in the last minute, 3 runners online. ≈ 61K games/hour;
  ≈ 12 games per worker-minute ≈ 5 s per game per worker (heuristic-only play, presumably the
  Limited formats of his winnability corpus — inferred, not stated). Failures ≈ 0.2% of games,
  the same order as talor's 0.5% (§2) and our crash census. *Our record:* the same shape as our
  fleet supervisor (a maintained worker count, a requested target, busy %, a per-minute rate) but
  multi-machine; our recipe is 294 g/h on one box because the search and the served network are
  the price, not the engine. A multi-machine runner fleet is the lever if the big run's envelope
  ever needs more than the box — noted, nothing routed.
- **LordOfThePigs (04:36): Forge AI "several times faster"** after moving his checkout from March
  to last week. **khaliostr (04:50):** work is happening; on some boards the AI is still really
  slow — forge-wasm sees the AI take minutes on a choice. **Fuzz (05:05):** the AI needs to skip
  past thinking on big board states — "a card in hand and evaluates every possible use for that
  card against 100 board objects." **khaliostr (05:28):** the same in production; instrumenting
  decision latency in the browser made the pathological states visible (exhaustive evaluation of
  actions / targets); **they added budgets inside the evaluation / declaration loops** (needed on
  wasm, no threaded timeout there; desktop stalls measured too) — **not upstreamed because, unlike
  the cache / perf work, a budget changes AI play once it is exhausted**; offered to split them
  out. **TRT (06:01):** many API heuristics are written poorly or check more accurately than they
  need to; a clean effort should group helpers, give them slow / fast modes, reuse `AiCache`;
  **"relying on nondeterminism should remain a last resort."** *Our record:* (a) the March → September
  speedup is upstream's own cache / perf work (khaliostr's #11916 and #11925 among it; §1 corrected:
  khaliostr is the author of both, they were never ours — we had queued #11916 for the rebase as
  a pending upstream PR, and it merged 09-14); (b) Fuzz's class is the JFR read's — the payability
  mask, the static checks, the replacement scans per candidate × board object — and our
  mana-source memo (fork `1dd36f7342`) is a patch for exactly that class, an upstream candidate;
  (c) **the budgets are a hazard for us if they land as wall-clock defaults: deterministic replay
  is load-bearing for four systems; our position when the split-out comes is count-based budgets
  (the search directive's budget unit is forward calls for this reason), flag-gated, off by
  default; TRT's line is the same position** → routed to the upstream worklist as a watch item.
- **talor (08:35, again in #contribution-questions 08:44): "this should probably get upstreamed"
  — [Tyrathalis/forge#1](https://github.com/Tyrathalis/forge/pull/1)**, his AI block-legality
  cache PR against OUR fork (opened 08-10, merged 08-11 as fork `8044e36366` + our follow-up
  `6f5e1643b2`): `predictNextCombatsRemainingLife` was up to 60% of long games re-walking static
  abilities for the same attacker / blocker pairs across assignment passes; a per-invocation cache;
  hit rate 30–60%; **500-game read: total CPU −15.6% (3,887 → 3,282 s), median 5.25 → 4.41 s, p90
  15.57 → 13.15 s, faster in 478/500, determinism preserved 500/500.** *Our record:* this is the
  fork's `AiBlockController` delta (195 lines) and one of the rebase's two real conflicts (upstream
  #11790 changed the same region 09-06) → **queued on the upstream worklist as the first post-launch
  upstream patch**, talor as author.
- **The user (09:15):** preparing the long Anvil run, then proposing upstream patches one at a
  time while it runs; asked for priorities. *Our record:* the upstream worklist's schedule is now
  stated publicly — the big run's envelope is the upstreaming window.

**#contribution-questions (09-16 03:38 → 08:44), continuing the 09-15 GUI-legality thread:**

- **khaliostr (03:38, 05:22):** keen to collaborate with upstream; a batch of engine perf
  improvements from profiling forge-wasm being upstreamed; **Endstep's patches integrated for
  server-side play** (not their wasm path — one game per browser runtime — but the hosted case);
  **the Forge front-end / back-end boundary split as a module that lives entirely in Java and
  keeps Forge semantics** — Manabrew's web UI sits on it through their protocol, nothing
  Manabrew-specific in the layer; **their `forge-engine` layer runs as a Java module, compiles to
  wasm (browser / node, callable from other languages), or runs as a server exposing Forge through
  the Manabrew protocol**; not upstream — that would need the module upstreamed and the existing
  UI bindings moved onto its API, "a fairly sizable undertaking," but working in their repo.
  **Fuzz (05:11):** an engine independent of the UI is the end state. *Our record:* the engine-side
  legality surface (the 09-15 item) and khaliostr's module are the same direction from two ends —
  a validated engine API for any controller is what his module needs and what our controller
  carries fork-side. The §1 manabrew row corrected (the module, the perf upstreaming, Endstep).
  Nothing on the M12 path changes.

### 09-17 follow-up: TRT's AiCache condition on the cache PR, the anytime-search / metrics thread, Kryptic's four-deck matchup read (read 09-17; the user posted twice on Jev, nothing else)

**#contribution-questions (09-16 05:11 → 14:14), the tail of the engine-module thread:**

- **TRT (10:46), replying to talor's cache PR post ([Tyrathalis/forge#1](https://github.com/Tyrathalis/forge/pull/1)):
  "thanks, though existing systems need to be reused for less technical debt — in this case
  AiCache."** *Our record:* a maintainer's condition on the first post-launch upstream patch,
  recorded on the worklist item. `AiCache` (forge-ai) is a global static string-keyed multimap of
  (result, args) rows with per-arg comparator functions, linearly scanned, cleared once per
  `AiController.chooseSpellAbilityToPlay` (its own TODO: "add different scopes + staleness
  indicator"); today `AiDeckStatistics`, `ComputerUtil` and `ComputerUtilCombat` use it. talor's
  cache is scoped to one `assignBlockers` invocation with the context entries cleared on every
  combat mutation — a scope `AiCache` does not have, and its once-per-priority clear is coarser
  than the mutation clears the block cache needs. So "reuse AiCache" means either (a) the pair
  entries move into `AiCache` under a key that names the combat mutation epoch, or (b) `AiCache`
  gains the scope its TODO names, and the block cache is the first user. (b) is the smaller
  diff for the maintainers and the one that answers TRT's "group the helpers, slow / fast
  modes" direction from the same day. The fork keeps talor's version until the PR is written
  (identity-gated in every forkcheck since 08-11; the PR is a rewrite of the storage, not of
  what is cached) — routed to the worklist item.
- Fuzz on Java → JavaScript: a few methods unsupported, a `returnSelf()` workaround, TypeScript
  might have fared better. Colour; nothing for us.

**#ai-plotting (09-16 09:32 → 09-17 08:49):**

- **khaliostr (09:32) on talor's cache:** anything that cuts AI thinking time and the cost of
  statics / effects is welcome for their use case. Confirms the cache PR's audience beyond us
  (Manabrew's wasm build has no threaded timeout — every AI millisecond is a UI stall there).
- **Shedletsky (13:05): with the exhaustive search the AI sometimes has "infinite options and
  will hang forever"**; two PRs for the cases he found; the better fix is up the tree — chess's
  standing "winning line": keep the current best answer, improve it while there is time, return
  it when time runs out, so a move is always ready within the budget. **~1% of games between
  random decks of unlimited cards hang past his 3–10 minute cutoff, and the hangs correlate with
  specific cards, not an independent draw, so they bias his statistics.** TRT (13:13): the AI is
  greedy — "first thing playable" is already the shape; reusing an earlier phase's answer would
  obviously misplay. Shedletsky (13:46): "i don't think it matters what the AI does if it takes
  10 minutes to figure it out." *Our record:* (a) the anytime shape is exactly the search
  directive's contract — a budget in forward calls, the natural line always in the option set,
  so an answer exists at any cutoff ([ADR-0101](../decisions/ADR-0101-architecture-review-m12-recharter.md)
  Build 0) — the count-based budget is the point (the 09-16 watch item: a wall-clock cutoff
  breaks seeded replay); (b) the hang class is ours too: Build 0's game-time / repetition caps,
  then the Build 2 loop game → the loop guard (fork `b4825285529`: a bounded engine re-ask,
  `Census.loopCheck`, the 900 s clock allowance), and the crash census counts the residual by
  seed and class; (c) **his statistics point is right and worth restating to the channel: a hang
  cap is a card-correlated censor, so a fleet that drops hung games biases every per-card rate
  toward the cards that never hang** — our census records the seed and the kill reason so the
  censored set is a named population, not a silent drop. His two PRs are the upstream shape;
  the loop guard is a candidate to describe when the budget conversation resumes. Nothing routed
  beyond the existing watch item.
- **Dan B (19:33 → 20:36): an AlphaZero-style agent for a limited format** — MageZero as the
  agent, distributed CPU training on AWS (Ray), games between random 17lands decklists; asked
  Forge vs XMage, MageZero vs LordOfThePigs's baseline. **chrismaghuhn (19:51):** XMage for
  MageZero — the state extraction and MCTS / self-play plumbing exist there, Forge would mean
  building the ML interface; **MageZero is deck-local, and random 17lands decks want a policy over
  arbitrary pools — the bigger architectural problem than the distributed training**; prototype
  one format + a small fixed deck pool, validate legal-action completeness / hidden information
  / throughput, then Ray / AWS. Dan B settled on deck 1 vs deck 2 first, then any-vs-any. *Our
  record:* the deck-local warning is the §1 MageZero note (a fixed-deck agent searching with
  `see_opponent_hand: true`) said by someone else; "one format + a fixed pool, then widen" is the
  pool-scaling rule ([ADR-0018](../decisions/ADR-0018-ruleset-scope-clarification.md)) restated for
  limited. Anvil already plays arbitrary decks from a pool (the card-text embedding path is the
  answer to "deck-local"); if he asks, the quickstart is the reply. Nothing routed.
- **The metrics sub-thread (talor 20:04, chrismaghuhn 20:09 / 20:16):** talor — spells cast and
  game length are cheap and track learning ("more spells cast seems to correlate with better
  performing, since at the start the ai needs to learn to do anything at all"); the harder ones
  are target sanity (own creature targeted with a good effect, opponent's with a bad one).
  chrismaghuhn — two families: **behavioral sanity** (spells cast, mana spent, passing with a
  playable action, bad targeting) and **strength on a fixed evaluation set** against frozen
  checkpoints / scripted baselines; keep matchups separate, not an aggregate; deck 1 vs 2 for a
  clean curve, then a cross-play matrix; **checkpoint × opponent × archetype separates genuine
  improvement from getting stuck from cycling between strategies**; his four rows — environment
  health (spells cast, game length, illegal actions, hangs), behavior health (bad targets,
  wasted mana, idle turns, pass-with-play), learning (value error, policy entropy, BC agreement,
  training curves), actual strength (large fixed eval sets, per-matchup win rates, frozen
  opponents / checkpoints, held-out decks). *Our record:* this is the monitor's panel set named
  from outside — environment health = the crash census + veto rate; behavior health = casts /
  game, first-veto rate, the pay directed-fail / salvage rows, the drills; learning = kl_mu,
  entropy, v0, BC agreement; actual strength = the arms read vs the frozen heuristic and
  `final_read.py`'s 2,000-game paired protocol on a fixed population ([ADR-0096](../decisions/ADR-0096-m10-closeout.md)).
  His "cycling between strategies" is the mirror-population hazard of the fixed-population rule.
  Kryptic's workbook below is the checkpoint × opponent × archetype matrix built the same day.
  Nothing new to route; the four-row framing is a good structure for the quickstart's "what to
  watch" paragraph — noted for the documentation pass.
- **talor (20:23, 21:43): TypeSafe's Jev** (a "System One" decision model, no chat) — can it play
  MTG? Their chess post: Jev V13 vs frontier LLMs at 5+0 blitz, one API call per move — Fable
  outplayed it, Astra was quick. **The user (20:31, 21:53) posted:** it likely plays passably
  and fast, and would lose to Fable or Astra at their own speeds. Colour; nothing for us.
- **Shedletsky (09-17 00:42): the fitness metrics of his deck-evolution population**
  ([mtgbattles.com/Lab](https://mtgbattles.com/Lab)): (1) the 25th / 50th / 75th / 100th
  percentile decks (clusters of five) against a fixed set of **standard-candle decks** that never
  change — the win rate should rise if learning is happening; (2) **periodically resurrect decks
  cut from the population as unfit and count how many are re-eliminated after X generations** —
  most should be if fitness is increasing. *Our record:* (1) is the frozen-reference rule (the
  heuristic + `iter-019` as our candles); (2) is a held-out re-test of the selector against its
  own past verdicts — a curation-audit shape we do not have and Tutor could use (a resurrected
  deck's re-elimination rate is a selector consistency read that needs no new opponents).
  **Routed by name to Tutor's scoping** (the deck-search fitness audit); nothing on M12.

**Kryptic (09-17 08:49): a second Anvil run — gen / clone / RL on the four mono-coloured decks**
(the same four he and Austinio used months ago; the `.dck` files and the workbook are kept at
[community/constructed-four/](community/constructed-four/)). Blue Tempo (Delver, Augur, Snapcaster,
Counterspell, Mana Leak, Spell Pierce, Opt, Ponder, Thought Scour, Vapor Snag), Green Stompy
(Elves, Mystic, Tusker, Baloth, Strangleroot, Experiment One, Rancor, Aspect of Hydra, Vines,
Giant Growth), Red Aggro (Bolt, Shock, Swiftspear, Goblin Guide, Eidolon, Lava Spike, Searing
Blaze, Rift Bolt, Shard Volley, Skullcrack), White Weenie (Lions, Vanguard, Dryad Militant,
Soldier of the Pantheon, Precinct Captain, Thalia's Lieutenant, Honor of the Pure, Path, Brave
the Elements, Raise the Alarm); 20 basics each. His command line (the second reference
Constructed recipe, after the 09-07 mirror):

```
python -m anvil.training.selfplay --name constructed-four-rl-4000 \
  --ckpt data/training/constructed-four-auto-20260909-211341/last.pt \
  --pairs-file data/pool/custom/constructed-four-rl-pairs-40k.txt \
  --format Constructed --pool-version constructed-four-v1 \
  --iterations 40 --games 2000 --games-per-pair 2 --heur-frac 0.5 --workers 4 \
  --reask --penalty 0.01 --penalty-grouping first --chunk 10 --port 50076 \
  --seed-base 20260904 --rl-workers 0 --rl-seg 64 --guard-kl 0.15 --guard-veto-mult 20.0 \
  --traj-per-step 4 --epochs 1 --lr 1e-5 \
  --arms-every 10 --arms-games 4000 --arms-pairs data/pool/custom/constructed-four-arms-pairs-800.txt \
  --no-inhibit
```

(For the first ~25 iterations the arms read was 2,000 games every 5; from there 4,000 every
10. The workbook's Wilson CIs; crashes / non-won games count as non-model wins, as
`arms_report.json` does. Every off-diagonal cell pools both seat assignments; his mirror cells
compare against 50%.)

*The reads, verbatim from the workbook:*

| Arm | Games | Model wins | Overall (95% CI) |
|---|---|---|---|
| Heuristic vs heuristic (`HvH_40000`) | 40,000 | — | the reference matrix |
| BC (`constructed-four-auto`, 8,000 imitation games) | 8,000 | 3,248 | **40.6% [39.5, 41.7]** |
| RL iter 5 / 10 / 15 / 20 | 4,000 each | 1,749 / 1,805 / 1,968 / 2,025 | 43.7 / 45.1 / 49.2 / 50.6 |
| RL iter 30 | 8,000 | 4,091 | **51.1% [50.0, 52.2]** |
| RL iter 40 | 8,000 | 4,051 | **50.6% [49.5, 51.7]** |

The heuristic-vs-heuristic matrix (row deck's win rate, 40,000 games, seat 0 on the diagonal):
Blue Tempo 51.3 / **15.1** / **26.5** / **16.3**; Green Stompy 84.9 / 50.9 / 66.2 / 51.0; Red
Aggro 73.5 / 33.8 / 51.6 / 32.2; White Weenie 83.7 / 49.0 / 67.8 / 52.8 (columns Blue / Green /
Red / White). Under the heuristic the deck order is Green ≈ White > Red ≫ Blue; the seat-0
edge in the mirrors is 1–3pp.

The model-vs-heuristic matrices (model deck = row, 500 games per cell, each cell's 95% CI
≈ ±4.4pp, a cell-vs-cell difference ≈ ±6.2pp), as the change vs the heuristic's own rate in the
same matchup (mirror cells vs 50%):

| Model deck → heuristic deck | vs Blue | vs Green | vs Red | vs White |
|---|---|---|---|---|
| Blue Tempo (iter 30 / 40) | +5.8 / +2.6 | **+10.7 / +5.1** | +2.1 / −1.7 | +5.1 / +6.1 |
| Green Stompy | −0.1 / −0.9 | −0.6 / −1.4 | +4.4 / +3.6 | −3.2 / −5.4 |
| Red Aggro | +2.9 / +7.3 | **−7.6 / −7.4** | **−14.8 / −11.2** | +2.2 / +8.0 |
| White Weenie | +6.7 / +5.1 | −0.4 / −5.8 | +4.4 / +6.0 | +0.6 / +0.2 |

vs the BC every cell is up (+0.9 to +27.2); the BC's Red row was the catastrophe (BC Red Aggro
14.9–18.1% off-diagonal, 16.7% in the mirror, 53.6% vs the heuristic's Blue where the heuristic
itself takes 73.5) — imitation on 8,000 games could not play burn at all, and the loop recovered
most of it (Red vs Blue 53.6 → 80.8, Red vs White 14.9 → 40.2) but not to the heuristic's level
against Green or in the mirror.

*His monitor (40 iterations, the screenshot):* reward 0.459 → 0.495 and v0 0.45 → 0.48–0.50
(peaking at iters 32–35); **entropy RISING 0.25 → 0.34 (iter 32) → 0.29** — the opposite of
his 09-07 mirror's decline; kl_mu 0.005 → 0.12 (iter 35) → 0.075, against his 0.15 guard;
veto rate 0.025 → 0.12–0.25 (×5–10; his guard sits at ×20, never tripped); first-veto rate
0.025 → 0.16–0.22; rejected / traj 0.35 → 2.2–3.6 (×7–10); casts / game 20 → 21–25 with a
spike at iters 30–36 coincident with the entropy / kl / veto excursion; turns median 12–13;
**pay deviation (sampled) 0.32 → 0.10 (iter 10) → 0.85–0.97 (iters 30–40)** with directed_fail
and salvage exactly 0 throughout (every deviation executed clean); pay_bias 1.481 → 1.486 →
1.476 and pay_kind_emb rms 0.0001 → 0.003 (the head's own parameters barely moved — the
deviation rate rode the shared trunk); gen_s ≈ 6,200–7,300 for 2,000 games on 4 workers
(≈ 1,100 g/h), train_s ≈ 1,450 → ≈ 2.2 h per iteration, ≈ 88 h for the run.

*Our read (for the record; a draft reply below):*

1. **The aggregate is a plateau from iter 20** (50.6 → 51.1 → 50.6; iter 40 − iter 30 = −0.5pp
   ± 1.55 at n 8,000 + 8,000 — a null, not a decline). His "gains slowed" is the right reading;
   "went down" is not supported. Per-cell iter-30-vs-40 differences are ±6pp reads on 500 games
   each, so the "some matchups better, some worse" pattern between 30 and 40 is noise except
   possibly the Blue row (−3 to −6) and the Red row (+3.6 to +5.8), both marginal. The rule he
   already applied on 09-07 (small-N per-round evals never carry a claim) applies to cells.
2. **The plateau's onset coincides with the guard curves' climb** (iters 20–35: vetoes ×5–10,
   rejected intents ×7–10, entropy +0.09, kl_mu to 0.12). Under the standing veto account the
   veto channel is the model's affordability probe and its rise is not by itself the strength
   mechanism ([ADR-0072](../decisions/ADR-0072-d4-control-run-veto-collapse-falsified.md)) — but
   this run's entropy RISES while the vetoes climb, which is the policy broadening onto casts it
   cannot afford rather than collapsing; his 09-07 run had the opposite entropy slope under a
   ×4 veto guard. The `--guard-veto-mult 20` he chose never binds; the ×4 of the first run
   would have paused the run near iter 20, roughly where the strength stopped moving. Not a
   claim of cause; the one cheap test is an arms read of the iter-20 ckpt at 8,000 games against
   iter 30 / 40 (if 50.6 at n 4,000 holds at n 8,000, twenty iterations bought nothing, and the
   guard question is live).
3. **The red mirror is the one structural deficit:** 35.2 [31.1, 39.5] / 38.8 [34.6, 43.1]
   against 50 — −11 to −15pp, real at 500 games — plus Red vs Green at −7.5. Burn is the deck
   whose decisions are the ones imitation learns worst and the loop reaches slowest: face vs
   creature for every burn spell (the target choice, coupled with the cast in our CastPlan but
   trained only from the heuristic's targets), Eidolon's symmetric trigger, Searing Blaze's
   landfall timing, Rift Bolt's suspend line and Shard Volley's land sacrifice as sequencing
   choices. The BC's Red row (15–18%) says the imitation had almost nothing to start from; the
   loop's +20pp on it is the largest single-row gain in the run and it still sits below the
   heuristic. A trace-level read of Red-mirror games (face-vs-creature target rate, burn spells
   cast per turn, Eidolon kept or traded) against the heuristic's would locate it — talor's
   "bad targeting" metric class; our instrument for it is the drill (Grindstone), which he does
   not have to build.
4. **Blue Tempo's gains are the interesting positive:** the heuristic plays the deck at 15–27%
   against the other three; the model as Blue gains +5 to +11 vs Green and White (the
   counterspell / bounce decisions the heuristic is known to play badly — a spell-focused deck
   is where a learned policy beats a scripted one first), and the model AGAINST the heuristic's
   Blue gains +3 to +7 (Red, White) — exploiting the heuristic's Blue, a different thing from
   playing Blue well. His question "is mono-blue just bad, or is the heuristic bad at it?" has
   a bounded answer: at least +5 to +11pp of the heuristic's deficit is play, not deck; the
   deck's ceiling under good play is not identifiable from this data.
5. **The pay panel is a watch item for him:** the sampled deviation rate at 0.9 with zero
   directed failures means the head directs nine of ten payments and the engine executes
   every one — but our five served pay heads each read within one SE of zero-to-negative
   ([ADR-0105](../decisions/ADR-0105-m12-build3-decision-surfaces-and-ability-representation.md)
   addenda: −0.3 to −1.7pp), and the headroom under perfect payment is ≈ +3pp/game in ≈ 3% of
   windows ([ADR-0075](../decisions/ADR-0075-window-rate-sweep.md)) — a 90% deviation rate
   is far past where auto was already right. On the M12 recipe the tag is withheld
   (`final_read.py --server-tags` without the pay tag reads the same ckpt with auto payment);
   an ablation arm of that shape would price it on his run in one 8,000-game read. **And the
   probe cost: if his fork jar predates 09-09 (`15863de0b4a`, `quietProbe`), every bridged
   payment window draws RNG and writes AI memory — the ≈ 2.7pp every M12 network arm carried
   ([ADR-0105](../decisions/ADR-0105-m12-build3-decision-surfaces-and-ability-representation.md)
   evening 4)**; his BC dir is dated 09-09 21:13, five hours after the fix landed, so it is a
   question, not a diagnosis.
6. **Design notes we take from it:** (a) the per-matchup matrix at equal cell weights is the
   right shape (chrismaghuhn's checkpoint × opponent × archetype, built), and the cell CI is
   the reason our reads pair seeds and fix the population — 500 games per cell reads a ±6pp
   change, the aggregate ±1.5; (b) the second external run on a different pool again lands
   the loop at parity with the heuristic from a BC well below it (40.6 → 50.6–51.1 over 20
   iterations) — the 09-07 mirror reached 55.2 by iter 25 on one deck, this one plateaus at
   parity across four; a four-deck population is the harder and more honest read; (c) his
   40,000-game heuristic matrix is a free calibration set for the format-as-features work
   (the deck-strength prior the value head has to learn is right there). Nothing on M12
   changes; the four `.dck` files are the natural second smoke pool for the quickstart.

### Draft replies (09-17; the user posts; nothing posted from here)

To Kryptic:

> This is a great read — the matrix is exactly the checkpoint × opponent × archetype shape
> Chris was describing last night, and 40,000 heuristic games as the reference is more than
> most papers manage. A few thoughts:
>
> 1. On "went down from 30 to 40": at 8,000 games each, 51.1 → 50.6 is −0.5 ± 1.5, so it's a
> plateau since ~iter 20, not a decline. And each cell is 500 games (±4.4pp), so a cell-to-cell
> change needs ~±6pp before it means anything — the mixed per-matchup picture between 30 and
> 40 is mostly noise. Your own round-112 lesson from the PPO days, applied to cells.
>
> 2. The plateau starts right where the guard curves take off (iters 20–35: veto rate ×5–10,
> rejected/traj ×7–10, entropy rising, kl_mu brushing your 0.15 guard). With `--guard-veto-mult
> 20` the veto guard never binds; the ×4 you used in the stompy run would have paused it near
> iter 20. I can't claim cause from here, but the cheap test is an 8,000-game arms read of the
> iter-20 ckpt next to 30 and 40: if it's the same 50.6, the last twenty iterations bought
> nothing and the guard setting is the first suspect.
>
> 3. The red mirror at 35–39% vs 50 is the one real structural deficit (Red vs Green −7.5 is
> the other). Burn is the deck imitation learned worst (your BC Red row was 15–18%!) and the
> loop recovered +20pp of it, but every burn spell is a face-vs-creature target decision plus
> Eidolon / Searing Blaze / Rift Bolt sequencing, and those are trained only from the
> heuristic's choices. If you want to locate it: face-vs-creature rate and burn-per-turn in the
> red-mirror traces vs the heuristic's — talor's "bad targeting" class.
>
> 4. The blue result is the interesting positive: the heuristic plays the deck at 15–27%, and
> as Blue the model gains +5 to +11 vs Green / White (counterspells and bounce are where a
> learned policy beats a script first). Note it also gains +3 to +7 *against* the heuristic's
> Blue — that's exploiting the heuristic's blue play, a different thing. So at least +5–11pp of
> mono-blue's deficit is play, not deck; the deck's ceiling isn't identifiable from this.
>
> 5. One thing from your monitor I'd look at: pay deviation (sampled) at ~0.9 by iter 30. That
> is the payment head directing nine of ten payments (all executing clean, good), but my reads
> on five served payment heads were each zero to slightly negative, and the headroom over auto
> payment is only ~3pp in ~3% of windows. On the M12 recipe the tag is withheld. An 8,000-game
> arm of iter-40 with the pay tag off (`final_read.py --server-tags` minus the pay tag) would
> price it. Also: which fork commit is your jar? If it predates 09-09 (`15863de0b4a`), the
> bridged payment probe drew RNG and wrote AI memory on every window and cost every network
> arm ~2.7pp on my pool — your BC directory is timestamped five hours after that fix, so this
> is a question, not a diagnosis.
>
> And the 40,000-game heuristic matrix by itself is useful to me — thanks for the .dck files;
> they'll be the second smoke pool in the quickstart.

To Shedletsky (the hang / anytime point):

> Your statistics point deserves restating: a hang cap is a card-correlated censor, so a fleet
> that drops hung games biases every per-card rate toward the cards that never hang. Two
> things from my side, for what they're worth: Anvil's search runs on a count budget (network
> forward calls) with the natural line always in the option set, so an answer exists at any
> cutoff and seeded replay still works — a wall-clock cutoff would break replay for every
> seeded consumer, which is why I'd argue for count-based budgets if the split-out lands. And
> for the residual hangs I run a loop guard in the fork (a bounded engine re-ask plus a
> repetition check) and count what it kills by seed and class, so the censored set is a named
> population rather than a silent drop. Happy to describe either if useful.

**Addendum (09-17 11:41) — chrismaghuhn's reply to Kryptic:** (1) iter 30 → 40 "looks less like
a uniform plateau and more like the shared policy shifting strength between matchups": the
overall moves 51.1 → 50.6 but Red improves in all four cells (+4.4 / +0.2 / +3.6 / +5.8) while
Blue / Green / White mostly regress — cross-matchup interference rather than "RL stopped
learning"; (2) KL, veto rate, first-veto, rejected/traj and pay deviation all rise sharply
where reward flattens — not claiming the guard causes the plateau from one run, but correlate
per-iteration accepted / rejected updates with the matchup deltas; (3) the mono-red mirror
(BC 16.7 → RL30 35.2 → RL40 38.8, far below 50) as a fixed **standard-candle matchup** for
finding the missing capability; the matrices beat the aggregate.

*Our read:* (1) is worth testing but is not established by the workbook. Row-pooled, the Red
row's iter-30 → 40 change is ≈ +3.5pp on 2,000 vs 2,000 games (± 3.1 at 95%, t ≈ 2.2) and the
Blue row's ≈ −2.9 (± 2.8, t ≈ 2.0); Green (−1.2) and White (−1.5) are null — two marginal
row-level signals of opposite sign from four rows tested, on a fixed-subset arms read that is
ONE observation ([standing rule](../standing-rules.md)). The reallocation hypothesis has a free
test in his own run: **the iteration stores carry the deck pair per game and half of each
iteration's 2,000 games are against the heuristic (`--heur-frac 0.5`), so every iteration is a
1,000-game matchup read (≈ 62 per cell; ≈ 310 per cell pooled over five)** — a per-iteration
matchup curve for all 40 iterations with no new games, which either shows the Red row rising as
the Blue row falls across iterations 20–40 or shows two noise draws. That is the concrete form
of his "correlate with the matchup deltas." **On (2), a correction to carry into the reply:
there is no accepted / rejected update series to correlate** — Anvil's guards HALT the loop
(the checkpoint is not accepted, a `REJECTED` marker, exit 3, a human re-runs), so a tripped
guard would have ended the run; every one of his 40 iterations was accepted, and the trainer's
own KL abort sits at 5× the guard (0.75). The monitor's `rejected/traj` is rejected **intents**
(vetoed casts per trajectory), not rejected updates. The curves he names are real and
coincident with the plateau; the instrument is the iteration-20 ckpt read and a re-run from
iter 20 under the ×4 veto guard, not a correlation. (3) yes — a fixed matchup as a candle is
the fixed-population read ([ADR-0096](../decisions/ADR-0096-m10-closeout.md)); in our vocabulary
the missing-capability question is then answered per decision, not per matchup: the drill
(Grindstone) takes real red-mirror games, finds the windows where the rollout value disagrees
with the pick, and names the decision class (face vs creature, Eidolon, Searing Blaze timing).
The 40,000-game heuristic mirror at 51.6% seat 0 is the candle's own calibration.

Draft reply (the user posts):

> Chris's reallocation read is worth testing, and Kryptic, you can test it without a single new
> game: the iteration stores carry the deck pair, and half of each iteration's 2,000 games are
> against the heuristic, so every iteration is already a 1,000-game matchup read (~62 per cell,
> ~310 pooled over five). Plot the Red row and the Blue row across all 40 iterations; if Red
> rises as Blue falls through 20–40 it's reallocation, if they wander it's two noise draws (row-
> pooled, 30 → 40 is Red +3.5 ± 3.1 and Blue −2.9 ± 2.8, both marginal, from four rows tested).
> One correction on the guard idea: there's no accepted/rejected update series in Anvil's loop —
> a tripped guard halts the run and a human re-runs it, so all 40 of these iterations were
> accepted; `rejected/traj` is rejected *intents* (vetoed casts), not updates. The curves are
> real and coincident with the plateau, which is why I'd read the iter-20 ckpt at 8,000 games
> and, if it matches, re-run from 20 with the ×4 veto guard. And yes on the red mirror as a
> standard candle — that's exactly how I use fixed matchups; the next step there is per
> decision rather than per matchup (which windows does a rollout disagree with the pick on).

### 09-18 → 09-21 follow-up: Kryptic's iter-50 read, chrismaghuhn's interference tests, khaliostr's wasm question (read 09-21; nothing posted from here)

**Kryptic (09-18 17:06, 17:24) — iter 50 of the four-deck run** (8,000-game overall reads, the
16-cell matrix at 500 games per cell, the 50-iteration monitor):

- **Overall:** BC 40.6 → iter30 51.1 → iter40 50.6 → iter50 52.5, each ± 1.1pp. iter50 − iter30 =
  +1.4 ± 1.5, iter50 − iter40 = +1.9 ± 1.5: **flat within noise since iter 30**, not "slowed".
- **The matrix (model deck × reference deck):** the diagonal (mirrors) 53.2 / 55.8 / **34.2** / 56.8.
  The reference columns say the heuristic's Blue Tempo is a weak deck (the model wins 53–89% against
  it; HvH Blue vs Green ≈ 15%), so deck strength dominates the off-diagonal. iter50 − iter40 by row,
  pooled over the four cells (2,000 games, ± 2.2pp): Blue +1.4, Green +3.3, Red −1.2, White +4.0 —
  1.5–1.8 SE at best; **the "redistribution between strategies" is not established at this N**. The
  one hard fact is the **Red mirror: 34.2% at 500 games is 3.5 SE below 50%**, and its path is
  BC ≈ 17 → iter30 ≈ 35 → iter40 ≈ 39 → iter50 34 — the model's Red is the deck that never reached
  the heuristic's.
- **The monitor is the more useful read:** veto rate 3% → 15–34%, first-veto 3% → 13–31%, kl_mu
  0.02 → 0.10–0.23, rejected/traj 0.5 → 3–5, entropy rising 0.26 → 0.30–0.40 — every one turns at
  iter ≈ 22–30, the iteration the aggregate stopped moving. Our loop's guards halt at KL 0.06 and 1.5×
  the starting veto rate; **his last twenty iterations ran in a regime ours would have stopped.**
  Separately, **pay deviation (sampled) 0.1 → 0.95 with `pay_bias` drifting down**: the M9 pay head
  served sampled with no fitted target — our evening-4 finding (ADR-0105) was that a served untrained
  pay head cost 2.6pp, and its climb (iter 15–30) coincides with his plateau. The cheap test is an arm
  with the pay tag withheld (auto payment) on the same checkpoint.

**chrismaghuhn (09-18 21:51)** reads the iter40 → iter50 matrix as shared-policy interference (Red
regressing while Green/White improve) and proposes: per-deck validation loss, per-deck action
frequencies over generations, **cosine similarity between gradients from the four decks' batches**,
and an ablation with a learned deck embedding; the Red mirror as the fixed diagnostic case. *Our
record:* the same hypothesis as our 09-19 note (cross-deck over-generalization). The gradient cosine is
the cheapest direct test and worth doing; the per-deck action frequencies are what our per-deck
decision census would show (with Kryptic's own "what would the heuristic do here" column, the
observer-purity idea from July). The caution stands: at ±4.4pp per cell the matrix cannot carry the
claim yet; the Red mirror can. Anvil has no explicit deck embedding either (the deck is visible only
through its cards); ADR-0110's format-as-features is the nearest thing and is zero-init until the loop.

**khaliostr (09-21 14:32)** has been "toying with a very silly model that could run inside WASM"
(trained against the Forge bot and on his human games; "so far it's not great") and asks whether
Anvil's model could ever be small enough to run in wasm, given the compute it takes to train and run.
*Our answer (the user's view, 09-21, recorded here):*

- **Inference: yes, and it is the same export the phone ship needs (fork H).** The served build is
  71.9M parameters, but 17.3M is the retired M10 planner head and ~2M the inert schedule heads; the
  pilot's inference set is the 31.5M trunk + the card/ability tables (≈ 8M, precomputable per pool) +
  the pointer / surface / target heads (< 1M each) ≈ 45M → ≈ 45 MB at int8. One forward per
  decision, a few hundred tokens: ORT-web with SIMD + threads ≈ 50–150 ms on a laptop CPU, WebGPU
  ≈ 10 ms — fine for network-alone play at a human's pace. Not the search: a searched window is
  hundreds of forwards plus a game copy per candidate, and the copies are the engine's, not the
  net's. The real port cost is the featurizer (Python → JS), which is the same port fork H owes in
  Java. For manabrew the engine is already wasm-native (Rust); and per the user (09-21) an
  experimental **forge-wasm** fork now runs Forge itself in a browser, which is what the thread is
  about — so the engine is not the blocker on either side.
- **Training in wasm: not the net, the games.** The bottleneck is not GPU and never was — our
  generation is 24 engine workers on CPU at ≈ 350 games/hour under search (the GPU is 60% busy at a
  mean batch of two); a wasm engine runs ≈ 1.5–2× slower than native with SIMD, worse without
  threads, background tabs are throttled, and no browser training framework is mature enough to run
  the learner. The one shape where browsers help is the Leela-Zero one: **volunteer tabs generate
  games with a frozen quantized net and upload trajectories; the learner stays on a box.** That is
  the shape to consider on either engine now that both run in a browser — the learner stays native,
  the tabs are game generators; the per-tab game rate is the number that decides whether it is worth
  wiring (a throttled tab's wasm engine vs a native core).

### Draft replies (09-21; the user posts; nothing posted from here)

To khaliostr:

> Inference in wasm: yes, I think so, and it's the same work as the Android ship I have queued.
> Today's checkpoint is ~72M params but ~20M of that is retired heads; the pilot's inference set is
> a ~32M trunk plus per-pool card tables and small pointer heads, ~45 MB at int8. One forward per
> decision at a few hundred tokens is 50–150 ms in ORT-web on CPU, ~10 ms on WebGPU — fine for
> network-alone play. The search is another story (hundreds of forwards and a game copy per
> candidate), but that's a server-side luxury, not the pilot. The real port cost is the featurizer.
> Since manabrew's engine is already wasm-native you don't have the blocker Forge has.
>
> Training in the browser I'd not try, but not because of the GPU — the GPU was never the
> bottleneck for us (60% busy at a mean batch of 2). The games are: 24 engine workers on CPU is
> what buys our ~350 games/hour, and a wasm engine in a throttled tab is a fraction of a core.
> The one shape that works is Leela Zero's: volunteer tabs generate games with a frozen quantized
> net and upload trajectories, the learner stays on one box. With forge-wasm that's on the table
> for both of us; the per-tab game rate is what decides whether it's worth wiring.

To Kryptic / Chris:

> Two things I'd look at before the interference tests. (1) The monitor: veto rate, first-veto,
> KL and rejected/traj all turn up at iter ~22–30, which is also where the aggregate stops moving
> (51.1 / 50.6 / 52.5 at ±1.1 is flat within noise since iter 30). Our loop halts at KL 0.06 and
> 1.5× the starting veto rate; your last twenty iterations ran past both. A KL brake or a guard
> would tell you whether the drift is buying anything. (2) The pay head: sampled deviation went
> 0.1 → 0.95 with the bias drifting down, i.e. an untrained pay head increasingly overriding auto
> payment. We measured a served untrained pay head at −2.6pp; an arm with the pay tag withheld on
> the same checkpoint is a cheap read. On the matrix: at 500 games a cell is ±4.4pp, and the rows
> pooled (±2.2) move 1.5–1.8 SE at most, so I'd not read redistribution from it yet — but the Red
> mirror at 34% is 3.5 SE below 50% and real. Chris's gradient-cosine test between deck batches is
> the cheapest direct check of the interference idea and I'd run it on that mirror first.

### 09-21 → 09-23 follow-up: forge-wasm in production, the NaN finding, generation rates, the search Q&A, the turn-count check (the user posted six replies; recorded 09-23)

**khaliostr (09-22 01:39):** inference, not training, was the wasm question; the SharedArrayBuffer /
threading side "is all pretty much sorted" — **forge-wasm has run in production for a couple of weeks
with 5k+ games completing correctly**; even though the engine is slower it beats a Forge server on the
network round trip and congestion; "if we can distill the model into something that could fit in wasm
and answer in 100 ms it'd be great"; they collect continuous PvP and PvAI data and would look at
distributed training. *The user's reply (06:29):* inference is fine, training would hit browser
bottlenecks; he will look at it as the model nears deployment; **full recordings of human games are
themselves valuable (difficulty calibration, human-like behavior); players could instead generate
model-update trajectories locally, though recordings are not a large privacy risk.** *Our record:* the
fork H export (ONNX; the Java featurizer port) is the shared work; a human-game corpus from forge-wasm
is the first real source for the difficulty dial and the skill-token work routed after the big run
(m12-plan out-of-scope list) — worth a named item when it exists.

**Kryptic (09-22 06:47): the target term's NaN** (his codex sweep; the image in the 09-22 devlog
entry): `losses()` computed the target cross-entropy with `ignore_index=-1` and no `.any()` guard — an
all-ignored batch is NaN. *Our record:* real, never hit here (BC batches of 256 priority windows; every
served checkpoint finite); fixed on the branch `nan-guard` (`masked_cross_entropy` + the trainer's
non-finite step skip; tests 2), merged after the shakedown. *The user's reply (08:26)* said exactly
that. Kryptic keeps working the four-deck pool "to complement your work" and asked whether the
Commander-from-cardpool route stands (it does).

**Generation rates (Kryptic 08:52 / the user 09:14 / Kryptic 09:18):** his — heuristic mirror
4,000–5,000 g/h, model vs model 600–800, model vs heuristic 1,200–1,500. Ours (24 workers on 32 cores,
this week's timestamps): **heuristic mirror ≈ 1,900; model vs heuristic without search 2,200–3,200;
model vs model under the recipe ≈ 300; model vs heuristic under search ≈ 430**; model vs model without
search not measured recently (800–1,600 at 16 workers historically). The heuristic-mirror ratio is
game length (our 22 turns vs his 13); his model games running at a quarter to a third of his heuristic
rate says his RL-side bottleneck is the model server (his GPU sits at ≈ 20%), where ours run two servers
with micro-batching (mean batch ≈ 4 at ≈ 130 rps). **Kryptic (09-23 12:37) asked whether our model
games are faster because they are shorter** — the tgtfix read's three arms on identical seeds answer it:
heuristic mirror 23.4 turns / 533 windows / 32.8 s per game vs model-vs-heuristic 22.2 / 508 / 29 s, i.e.
≈ 5% shorter (a third to a half of the wall difference); per decision window the model seat costs 56–59
ms vs the heuristic's 62 on the same seeds (47 on the 2,000-game read). *The user posted the numbers
(09-23).*

**The search Q&A (Kryptic 09:18 / 16:16; the user 10:40 / 18:27):** "is it MCTS, how new, how
controlled, is it helping?" — *the user's replies:* added 09-06 (after his 08-29 snapshot); not MCTS —
the fork per candidate, played forward to the next priority window with hidden cards sampled, the
leaf-value softmax played when the best leaf clears the margin and the loop trained toward that pick
beside the outcome signal, the allocation head for where and how deep; ≈ +2.5pp at play time for the
model or the heuristic alike, the training impact unknown, a searched game 4–10× the time, the current
run the evidence. *Our record:* the search directive has no reader-facing description (the quickstart
names the recipe string only) — **a documentation-pass item** (a design-doc section + a flag table).

**chrismaghuhn (09-23 06:25):** [laya-jev](https://github.com/artificial-intelligence-works/laya-jev)
as "a fast teacher?" — noted, not relevant to our route (the user); no action. The thread also had
people discussing LLMs playing MTG directly — noted, nothing for us.

### 09-24 follow-up: coda's 3 Card Blind solver + the "ai-meta" fixpoint question, Kryptic's reply (read 09-24; nothing posted from here)

**coda (09-24 02:09): the 3 Card Blind solver** ([rules](https://www.3cardblind.com/format-info/rules):
3 vs 3 cards, the winner determined by optimal play; [his solver](https://aesort.com/3cbsolver/);
the [human-adjudicated match history](https://www.3cardblind.com/statistics/match-history)) reaches
≈ 26% of the tournament games "despite pushing AI hard over many weeks"; he takes the point to be
that even 3-vs-3 is not practically provable, never mind 99! shuffles; he wonders how heuristic /
LLM results would align with the human-adjudicated history, and names the Hangarback Walker
matchup the judges never settled ([video](https://www.youtube.com/watch?v=hdaiKwKN50U)).
*Our record:* the proof framing is the one route Anvil never takes — the engine adjudicates every
claim, and every number is an estimate audited against rollouts (invariants one and four), so a
26% solve rate is not a surprise to us and not the bar. What *is* directly ours: a
human-adjudicated match history is a labeled benchmark of exactly the kind design §7 names
("pro-game move agreement ranked by decision difficulty"); at 3 cards a side with open lists the
game is near perfect-information, so an engine-adjudicated fork-and-play-forward (the search copy;
ADR-0117's one primitive) enumerates the matchup tree where our Commander search only samples it.
That is also the answer to his alignment question: play every tournament pairing with Forge's
heuristic (and later the model) on both seats, read the win fraction per pairing, and compare
against the judges' verdicts — a payoff-matrix agreement number, cheap on his own engine or on
Forge. The Hangarback matchup is the demo case: an exhaustive engine-adjudicated tree either
settles it or shows where the judges' "too complicated" is a real cycle. **No action for us**; the
Pauper testbed (fork G) remains our own small-format route, after the big run.

**coda (09-24 13:38): the "ai-meta"** — a deckbuilding AI against a challenger deck (or pool),
the challenger replaced by any deck that beats it; does it reach a best-deck fixpoint or a
nontransitive loop? **Kryptic (16:11):** super interesting; little work on deckbuilding
specifically; LordOfThePigs has done drafting and maybe deckbuilding; 3CB or general?
*Our record:* this is design §5's deferred "metagame outer loop: PSRO / double-oracle" question
exactly. The replace-the-champion loop is a best-response dynamic and the default expectation in
Magic is a cycle (aggro > control > midrange > aggro is the folk case; Kryptic's own 16-cell
matrix with the Red mirror at 34% shows how far a payoff matrix sits from transitive). The
standard fix keeps the population: build the payoff matrix, take the mixed Nash over it, train
the next best response against the mixture (PSRO / double oracle) — the "ai-meta" is then the
Nash support, not a single deck. Two things of ours bear on it: (1) Ante's exact ledger exists
for "deck-vs-population measurement" (§7), which is what makes a payoff matrix cheap enough to
iterate; (2) ADR-0018's stance that the DC meta decklists are the *human* meta's snapshot and the
pool is arbitrary-then-validated — the AI meta would be the same object computed under the AI's
play, and the gap between the two matrices is a direct read on where the agent plays differently
from humans. **The two coda posts join on 3CB:** the tournament match history is a
human-adjudicated payoff matrix over the entered decks; an engine-played matrix over the same
decks gives both the alignment number and the AI meta in one job, with 3-card decks making the
"deckbuilding" side a search over a tiny space. Forge's own limited deck builder and draft AI are
the built-in baseline Kryptic asks about; LordOfThePigs' sealed builder / draft agent is the
learned one on this server (survey §1). **No action for us** — Tutor's outer loop stays deferred
behind the big run (m12-plan out-of-scope list); noted as the community's first articulation of
the question we deferred.

### Draft replies (09-24; the user posts; nothing posted from here)

*To coda's solver post:* "26% doesn't surprise me — we gave up on proving anything and let the
engine adjudicate estimates instead. But your match history is a great benchmark: play every
tournament pairing with Forge's AI on both seats and compare per-pairing win fractions against
the judges' calls. At 3 cards with open lists an engine-driven fork-and-play-forward can enumerate
the tree, which is also how I'd settle the Hangarback game."

*To the ai-meta thread:* "Champion-replacement is a best-response loop, and Magic metas are
nontransitive by default, so I'd expect a cycle rather than a fixpoint. Keep the population
instead: payoff matrix over the decks, mixed Nash over it, train the next deck as a best response
to the mixture (PSRO / double oracle). The 'AI meta' is then the Nash support. For 3CB the deck
space is tiny, so the matrix is the whole job — and the same matrix against the human match
history gives you the alignment number from the other thread. It's the outer loop I deferred in
my own design (Tutor §5) until the pilot is worth building around."

### 09-26 → 10-01 follow-up: the MCTS question, Spellbench and cross-engine protocols, the in-process GUI seam (Card-Forge #12091), two newcomers asking for a stronger AI (read 10-01; the user posted once, 09-27 09:20)

**#ai-plotting:**

- **Kryptic (09-27 08:58): why this search and not MCTS — hidden information, or something
  else?** *The user's reply (09:20):* MCTS would help serve-time strength, but that is not the goal;
  search is too expensive on a phone, so the search runs at training time to improve the training
  signal and make the network stronger with search off. The search is one-ply with no backed-up
  tree statistics, so information from other branches cannot leak into the model, and it is much
  cheaper than a full tree. It also trains the allocation head that learns when to search, so a
  later model could get a chess clock and spend its own compute where it matters. A tree would be
  better at checking long forced lines. **Kryptic (09-28 11:12)** will read up on both before
  following up. *Our record:* consistent with the 09-23 search Q&A above and design §3e; the
  "chess clock" is the allocation head's served use, which is not scheduled (the big run trains
  it; serving it under a budget is a later product question). The shakedown's verdict (alloc,
  ADR-0115 addendum) is the evidence behind "trains the head that learns when to search".
- **Kryptic (09-28 11:12): Spellbench**, posted in the MageZero Discord —
  [site](https://jackmaiorino.github.io/spellbench/), [repo](https://github.com/jackmaiorino/spellbench):
  one agent protocol for Magic bots on any rules engine, plus a public leaderboard (Elo above a
  random bot, re-derived from committed match ledgers). Kryptic would like Forge-heuristic and
  later Anvil entries so our numbers compare with MageZero's. Not read from here.
- **itemfive (11:22 → 13:19): such protocols stay tied to one engine.** The Manabrew protocol has
  the same issue. Engines decompose one card's choice differently: K'un-Lun Warrior ("you may
  sacrifice an artifact or discard a card; if you do, draw") can be a cost menu then a card pick, one
  flat list of every (cost, card) pair plus decline, or two yes/no questions. All are correct, and
  an AI client would have to know they are equivalent, so Forge and XMage would have to agree on
  the ordering and wording card by card. Tokens are worse (near-arbitrary abilities and CR 607
  links); Manabrew sends forge-script for tokens as a fallback. His earlier hope was a code
  generator emitting matching forge-script and XMage code from one card format (a partial goal of
  `mtgish`). Doable, but it needs one agreed backend and per-card adapters to it. **mtg-kernel**
  (by the Spellbench author) appears to use forge-script and talks to MageZero/XMage on a limited
  pool (≈ 6 decks). chrismaghuhn agreed.
- **khaliostr (13:48 → 13:53): push the semantics into a small set of typed choice primitives**,
  so an adapter maps engine decisions rather than card implementations ("pay this optional cost by
  sacrificing X / discarding Y / decline"); the abstraction will leak in ugly cases, and Spellbench
  could measure how far it gets. Two Manabrew forks drive Forge over their protocol:
  [estherandrew-code/manabrew](https://github.com/estherandrew-code/manabrew) (play against an LLM)
  and [TrevorS/manabrew `fork/parity-loop`](https://github.com/TrevorS/manabrew/tree/fork/parity-loop)
  (gym-style RL training). Manabrew now has "manabot" in place of the Forge AI, playing over the
  wire. He counted about five new MTG projects last month ("lots of reinventing and bike
  shedding"). **Kryptic (13:55)** proposed the test: the Forge heuristic against the XMage heuristic
  over one protocol, on a small pool. khaliostr has it on his list.
- *Our record (the protocol thread):* our bridge already made khaliostr's move — every bridged
  callback reduces to one of six answer shapes keyed by a decision tag
  ([bridge-protocol-v0.md](bridge-protocol-v0.md)), and our 07-18 review of their v1 protocol
  ([manabrew-protocol-445-review.md](manabrew-protocol-445-review.md)) is the coverage side of the
  same question. itemfive's point is the one that binds for a learned agent: a policy trained on
  Forge's decomposition is off-distribution on another engine's decomposition of the same card,
  even through a perfect adapter, so a cross-engine Anvil entry would measure the adapter as much
  as the agent. Two further reads for any such leaderboard: (1) a uniform-random baseline is itself
  decomposition-dependent — random over a five-way flat list and random over two sequential yes/no
  questions are different players — so "Elo above random" does not carry across engines unless
  the random bots are made equivalent; (2) the honest cross-project number is the same engine with
  different agents, which is what Kryptic's heuristic-vs-heuristic test would calibrate first.
  **Routed (the user, 10-01): a Spellbench entry, after the big run**, once a format and a card
  chunk have been added and tested (the m12-plan out-of-scope list). The 10-01 read of the repo:
  v2 is 2-player Bo1 with Commander out of scope; the one rated board is `pauper-kernel` (8 Pauper
  decks on a private mtg-kernel build: g115 +388, a48 +238, c12 +226, the builtin heuristic +102
  over random); MageZero is not on the board (blocked on their XMage adapter, fixed-deck
  benchmarks and a fair mode); Forge is on their "Later" list. Our route would be a Forge
  environment adapter (their comparable adapters are priced at 17–27 agent-days) with Anvil as an
  engine-native agent through an extension (their gorge annex pattern), on a 60-card checkpoint.
  The harder part may be social: a canonical decision decomposition the engines agree on.
- **coda (09-30 11:16)** thanked itemfive for `mtgish` (he had an AI use it to generate card lists
  for the 3 Card Blind solver; "regexes over oracle text just don't cut it"). **itemfive (11:38,
  11:59):** [comby](https://comby.dev/) (structural search-and-replace that understands nested
  parentheses) let him rewrite reflexive triggers in bulk, e.g. `MustCost(RollAD6), If(CostWasPaid,
  [ReflexiveTrigger(:[3])])` → `Reflexive_RollDice_WhenYouDo(D6, :[3])`. *Our record:* `mtgish` is
  a parsed card format, so it is a structured alternative to embedding ability text for the ability
  table (ADR-0105); noted only, nothing routed.
- **Brad [CFX] (10-01 12:00, 12:09): any way to connect Forge to an LLM for a stronger AI?** He is
  on Android and has a Raspberry Pi 5. **itemfive (14:02):** LLMs are not that good yet; see
  [mage-bench.com](https://mage-bench.com/) (per-match cost and reasoning) and its HN thread.
  *Our record:* this is Anvil's target user — a stronger opponent on a phone, which is why search
  is training-time only (the reply to Kryptic above). Draft reply below.
- **Tolmet [VMVG] (16:40): what does "AI plotting" mean; is the repo open source; could he spend
  tokens on reinforcement learning or game simulations?** Dan B (17:02): building AI to play MTG.
  Draft reply below.

**#contribution-questions:**

- **Vyra (09-26 02:04 → 09-27 03:40):** scripted Runeblade Raiser (YTDM), still open on the
  GitHub project board. Found that after Patriar's Humiliation (HBG; "perpetually loses all
  abilities") and a bounce to hand, the card can no longer be cast, even on an empty board; YTDM
  image download also fails for it. **TRT:** a superseding PR is fine (an inactive dev's PR exists;
  study it first); the uncastable card is what perpetual loss of all abilities should do, and
  changing it would need confirmation that Arena behaves differently. Vyra's script wipes all
  abilities and re-adds the ETB trigger; TRT: a plain wipe also loses other perpetual effects.
  Vyra was beaten to an Omnipresence fix PR by one minute. *Our record:* Alchemy only; outside the
  pool and the playable worklist. Nothing for us.
- **MostCromulent (09-28 17:51): a multiplayer Forge server + web GUI**
  ([forge-gui-web](https://github.com/MostCromulent/forge/tree/forge-gui-web/forge-gui-web)) — one
  device runs the server, and every player, the host included, connects over the remote client path.
- **khaliostr (09-28 17:55 → 09-29 09:17): a generic headless Forge server speaking a common
  protocol, upstreamed**, so each project need not keep its own Forge ↔ client boundary; their
  [forge-harness](https://github.com/witchesofthehill/manabrew/tree/main/forge-harness) uses only
  Forge internals. Lighter option for the browser: [`@manabrew/forge-wasm`](https://www.npmjs.com/package/@manabrew/forge-wasm).
  **TRT (09-29 01:40 → 05:48):** shrink Forge's own API surface rather than emit JSON at the
  `PlayerController` level; start from the existing network protocol, which carries delta sync,
  and reuse it with a different encoder. `PlayerController` as the boundary is one layer above the
  network API, not below. khaliostr: Manabrew runs Forge in-process (library, native, wasm), so the
  network stack cannot be their boundary; today `ManaBrewInteractiveSession` /
  `ManaBrewInteractiveController` wrap many Forge internals. He found a seam at `IRemote` /
  `GameProtocolSender` and **spiked it (08:28): a stock `PlayerControllerHuman` vs the AI through
  the remote GUI machinery, fully in-process**, network path and tests intact. Most gameplay goes
  through `Input`s rather than `sendAndWait`, so he added an `awaitInput` hook that also works
  single-threaded for wasm. It would let Manabrew drop its custom `PlayerController` and copied
  Forge logic. TRT deferred to MostCromulent's scope first; MostCromulent will look at the weekend.
- **khaliostr (10-01 07:55): [Card-Forge#12091](https://github.com/Card-Forge/forge/pull/12091)**
  — "Make the remote GUI protocol usable without the network stack": the transport-independent
  part of `RemoteClientGuiGame` moves into `ProtocolGuiGame`, so offline play no longer loads Netty.
  **TRT (09:21):** always loading Netty is a recent regression he missed and wants gone. khaliostr
  added tests for the isolation boundary and the single-threaded path; TRT: tests are judged case
  by case (LLMs add many redundant ones), and this isolation may be worth guarding. Fuzz (04:08)
  noted it would help the AI crowd.
- *Our record (the headless-server thread):* our bridge sits at the `PlayerController` (the AI
  path, `PlayerControllerAnvil`), the layer TRT places above the network API; the proposed seam is
  the human path (`PlayerControllerHuman` + `Input`s). That matters for one standing gap: the
  `Input`s carry the validation the AI path skips (the GUI-owned combat legality thread of 09-15
  and the queued engine-side legality surface in [upstream-worklist.md](upstream-worklist.md)). An
  agent driven through this seam would inherit the human path's legality checks, at the price of
  the human path's decomposition. **No action:** our boundary does not move, and the research
  fork pins its engine. #12091 enters our world at the next upstream sync, which is a dataset
  boundary in any case; on the playable branch it removes the Netty load from offline play. Watch
  the PR; nothing routed.

### Draft replies (10-01; the user posts; nothing posted from here)

*To Brad:* "Not with an LLM yet — they're slow, expensive per game, and not strong (mage-bench
shows it). I'm training a neural agent on Forge's engine that's meant to run on a phone; it's
research-stage and Commander-only for now, so nothing to install yet, but this is exactly the use
it's for."

*To Tolmet:* "It's people building AIs that play Magic inside Forge (or other engines). Mine is
Anvil, open source: https://github.com/Tyrathalis/anvil (the quickstart is docs/design/quickstart-custom-pool.md). Token spend doesn't help much on the RL side — the
cost is games played on CPU and a GPU for training — but anyone with a spare box can run the
quickstart on their own decks and pool, which is what Kryptic did."

*To Kryptic on Spellbench (optional):* "The catch itemfive raised bites a learned agent hardest:
Anvil learned Forge's decomposition of each choice, so on another engine's decomposition it's
off-distribution even through a perfect adapter. Even 'Elo above random' doesn't carry across
engines — random over a flat five-option list and random over two yes/no prompts are different
players. Your Forge-heuristic vs XMage-heuristic test is the right first step: it measures the
adapter before anyone reads agent numbers off it."

### 10-01 → 10-02 follow-up: the user's intro post, Tolmet's headless question, Kryptic's target-mask thread (the user posted four replies; recorded 10-02)

**The user (10-01), answering Tolmet / Dan B:** ai-plotting as designing bots that play Magic,
mostly with machine learning; Anvil (github.com/Tyrathalis/anvil) is a transformer trained on Forge
gameplay; the trained model covers a limited pool (1v1 Commander, ≈ 1,700 cards from Duel
Commander lists) and is not much stronger than the heuristic; the bottleneck is training compute,
not coding tokens; the repo is open for anyone testing the architecture on other formats and pools.
Also: the model learns Forge's decision decomposition and would probably get confused by an engine
swap (the Spellbench thread above).

**Tolmet: headless games, "10k games really fast"?** *The user's reply:* Forge has a headless sim
mode on the command line, and Anvil trains through its own headless runner; ≈ 2K Commander games an
hour on 24 workers here, 60-card formats faster; the imitation corpus was ≈ 100K games (113.6K, the
ADR-0006 stopping rule), and 50K would already have done — the curve was flat past it.

**Kryptic (new thread): how cast targets reach the model.** His reading (from the early-September
repo): the model can pick any target and the engine rejects illegal ones; `-reask` removes the
spell; the veto penalty could teach the model to stop casting unfamiliar cards; he asked for a
validity mask over targets. *Our check:* right on the core — the cast-time target decoder is a free
pointer over every entity and player row, and the realizer vetoes (`no_shape_fit`); re-ask drops the
vetoed ability (not the card) for the rest of the window, so an ability gets one try at its targets
per window. Out of date on: the option mask (timing-legal and payable since Build 0, 09-06), the
penalty (0.02, once per window, with a 1.5× veto-rate guard). *The user's reply:* a legitimate risk,
modest in practice (imitation prior + text embeddings; ≈ 5% of cast attempts vetoed; the penalty
charged once per window); targeted drills can help; masking further to valid targets is possible.
**His follow-up:** after BC his four-deck runs veto 0.2 times per game, rising to ≈ 5 per game during
RL, mostly not recovered by re-ask, at > 50% win rate; a rise in unpayable vetoes too; he may try a
target mask himself. *The user's reply:* 0.2 → 5 is pathological; ours holds at 1.9 per game in
longer games because of the veto defenses (the penalty, the guard, the exact-payability option
mask — which should remove most of his unpayable vetoes; merge patches); Forge enumerates legal
targets (`TargetRestrictions.getAllCandidates`), so no per-card definitions are needed; the user
will test a mask and welcomes an alternate design to compare against, since mask gaps are the main
risk. *Our record:* the per-card veto breakdown and the routing (the Spider-Man 2099 option-mask
fix, then the union target mask behind the heuristic-agreement check, pre-big-run) are in the
running record's 10-02 entry. A Kryptic implementation, if it comes, is the cross-check on mask
exactness — compare the two masks' agreement rates on one labelled corpus.

**The baseline reads** (built 10-01, queued behind `settings-pass4` by `after-pass4`) came out of
this channel's strength questions: the model and the heuristic against uniform random, and Forge's
own simulation AI against the heuristic under our search, strength and cost — the second answers
whether our search (with the network-free `end` leaf) is a cheaper stronger-opponent option worth
upstreaming.

### 10-03 follow-up: chrismaghuhn's Argentum P1 (read 10-03; nothing posted from here)

**chrismaghuhn posted [argentum-p1](https://huggingface.co/chrismaghuhn/argentum-p1)** (Hugging
Face, MIT weights): policy models for wingedsheep's **Argentum** engine (survey §1), not Forge.
Standard (60-card 1v1) and Commander. A set transformer (3 layers, d_model 128, 4 heads, ≈ 2.7M
parameters for Standard) over card tokens (name, zone, types, colors, keywords, counters, P/T,
status; 384-dim bge-small rules-text embeddings on the Standard models) and a global token; the
opponent's hand and library are counts only. **The action space is top-level only:** each
engine-enumerated legal action is scored by a small MLP (kind, source token, pooled target tokens,
cost features) under one softmax; the engine AI fills in exact targets, mana payment and combat
damage assignment. Training: imitation of the engine AI (Standard: 48,592 games on 65 MTGGoldfish
meta decks fetched 10-02, 477 cards; 93.3% top-1 agreement), then PPO against a league (self, the
base model, the engine AI, past checkpoints; Standard 16 × 4,000 games; Commander imitation + two
DAgger rounds + 48 PPO iterations, ≈ 34K games total). Results (argmax): Standard on held-out decks
vs the engine AI 31% / 32% / 40% / 43% at PPO iterations 4 / 8 / 12 / 16 (≈ 340 games per match,
± 5pp), 57–63% vs its own base model; **Commander 55–45 vs the engine AI over 100 games** (± 10pp,
not distinguishable from parity; the card's Elo framing overstates it). ≈ 0.5% of rollout games
ended in engine exceptions.

*Our record:* a third independent replication of the imitate-then-RL shape (after Kryptic's Forge
runs), landing where Anvil did early — RL gains over its own imitation base, not a clear win over
the engine AI. Its answer to Kryptic's target question is to give the targets to the engine AI:
legal by construction, at the cost of the model never learning targets, payment or combat damage
(Anvil's pre-M2 stage; we keep the decisions and add the legality mask, running record 10-02). The
user's read: a smaller model on a more constrained decision surface, so weak but consistent
evidence that Anvil was larger than it needed to be while its surface was that small (already
suspected; ADR-0049 found representation was not the bottleneck at M6) — a different engine and
a noise-level Commander result keep it suggestive only. Not directly usable (Argentum's card
vocabulary and decomposition). **No action; kept in mind as a live project for a direct comparison
once cross-engine match protocols mature** (Argentum is on Spellbench's future-engine list; the
Spellbench entry is routed after the big run).

### 10-05 follow-up: Kryptic's fork found — his own target mask, and the ADR-0116 class found independently (read 10-05 evening; the user posted the target-mask reply below)

**Kryptic is `lonely-neutrino` on GitHub** (an Anvil fork pushed 10-06 00:14 UTC; a forge fork off
Austinio's, synced to our fork on 10-03 as `sync/tyrathalis-2026-10-03`). His Anvil main is 15 commits
ahead of ours: the constructed-four pipeline and its RL extension, mono-green / mono-red recipes, an
AMD ROCm setup (RX 7800 XT under WSL), fixed-deck and pair-schedule generation, a dual-checkpoint
model-match evaluation, staggered worker launches and dual-server routing, counterfactual
priority-candidate drills, an RL single-colour selection head (`feature/bridge-single-color-choices`).
Two items bear on our record:

- **He built his own target mask on 10-04 04:14 UTC** (`feature/legal-target-plan-mask` on both repos,
  ≈ 15 h before our gate chain launched), a different design from ADR-0122's union: a fork-side
  `CastTargetPlanEnumerator` enumerates complete target plans per option — a depth-first search over
  candidate sequences across every targeting node, X looped 0–16 into a per-plan X bitmask, must-target
  statics and divided-damage counts checked, the realizer's `tryApply` shared for the final check —
  bounded at 4 targets / 4,096 plans / 50,000 states per option; additive schema-v3 `tc` / `tp` fields
  behind `-targetmask legal-plans`. The Python side masks candidate, target-prefix (slot by slot,
  conditioned on the picks so far) and X decoding, shared by `act()` and `forward()`; an option whose
  enumeration completes with zero plans is removed from the candidate mask. Fallback to the unmasked path
  on any Charm node (modal), `TargetingPlayer`, and the three caps. Not default-on; his gate list is ours
  (agreement scan, timing, flag-off forkcheck, replay parity, paired read); his smoke was one Constructed
  game (2,474 options, max 8 plans per option). *Our read:* exact where it completes (it would take most
  of the realizer residue our paired read left, ≈ 0.7 `no_shape_fit` per game per seat, and it masks X,
  which we do not); on our pool the costs bind — modal spells were 1,522 of our first read's 1,586
  misses, so a large slice of Commander's targeted casts would run unmasked under his design; the DFS ×
  17 X values on 40-life boards is untimed; plans per option bloat the store where a union is one set;
  and dropping an option on a wrong "complete, zero plans" is the ADR-0005 failure our agreement bar
  guards against (the union never removes an option). The comparison worth running: both masks on one
  labelled heuristic corpus — ours at record time needs his jar on our tip, a fresh corpus and a
  validator adapter for `tc` / `tp` (half a day plus box time; a maintenance-window item once the big
  run is up). Decision with the user: comment first, do not gate the message on testing his branch.
- **He found the ADR-0116 player-target class independently on 09-21** — the same day as our ADR — from
  the mono-red mirror (BC 23.5% vs the heuristic, RL ≈ 37%), written up as `self_first_registered_v1`
  (`docs/player-target-indexing-fix.md` on `fix/player-target-indexing`): registered-seat refs in the
  records vs self-first rows in the model, the bridge mapping back through the seat list, the convention
  recorded in the checkpoint. An independent confirmation of the class and the fix.

**The user's reply (10-05, posted):**

> Okay, I've got a target mask in and tested. Ours is a per-option union: the fork walks every
> targeting node in the ability's chain, calls TargetRestrictions.getAllCandidates on each, and lists
> the union on the option; the decoder can only point inside it. I see you've got commits for one as
> well, so it'll be good to compare them! Yours is exact at the sequence level where it completes;
> ours is a superset, so it's cheaper on large boards and the realizer still vetoes the odd cross-node
> sequence. It also looks like yours falls back on modal spells, which would bite more in my card pool
> than yours. The other false eliminations we hit were targeting cards on the stack and some
> parent-defined target texts, which may apply to your fallback cases, too.
>
> Let me know your results when you're done testing! You might want to run our validator as a
> comparison point. It counts chosen-targets-outside-the-mask, so running both masks on one labelled
> heuristic corpus would show how often a union-legal choice is plan-illegal. The fork tip is
> 5bd040351f, --no-target-mask is the control arm.

### 10-03 → 10-05 follow-up: chrismaghuhn's deck scale-up and the combo census, the contribution-questions thread on frontends, Endstep's rollback offer, MostCromulent's perf ask, Anacleto's shared-wire proposal (read 10-05 evening from the user's paste; the draft replies below are the user's to post)

**#ai-plotting (10-03 → 10-05):**

- **chrismaghuhn (10-05 06:29, 07:47), answering the user's "one model on all combos?":** the
  separate combo model is parked; one policy on many decks first. The next Argentum run uses ≈ 2,000
  Standard tournament decks from the MTGO archive (2,054 distinct cards), so the combos real lists
  play appear in training and PPO can learn them from wins. **His census against Commander
  Spellbook:** 6,334 of its ≈ 113K combos use only cards his engine supports, ≈ 300 are
  Standard-legal; his earlier 60 meta decks held no complete combo (≈ 150 cases one piece short).
  Search "should find short combo kills by itself" in the real engine; a combo-hint model stays an
  option. *Our record:* the same order we took (breadth before a specialist head); his census is a
  20-minute check worth running on our pool once (Spellbook combos closed under the 1,701 cards,
  and how many the 113 DC lists complete) — a Tutor-side curiosity, not scheduled. No reply owed;
  the user's question was answered.
- The Kryptic target-mask thread (22 messages) is covered by the 10-01 → 10-02 and 10-05 entries
  above; the user's reply of this evening is the latest message in it.

**#contribution-questions (10-01 08:21 → 10-03 15:07), continuing the 09-26 → 10-01 entry:**

- **#12091 (khaliostr): TRT (10-01 08:21) calls the always-loaded Netty a recent regression** to be
  killed; khaliostr added tests guarding the isolation boundary and the single-threaded path and
  offered to drop them under the no-tests house rule; **TRT: "it depends, we've seen LLM add a lot
  of redundant or trivial ones — this isolation may be worth guarding."** *Our record:* the test bar
  stated by a maintainer — boundary-guarding tests welcome, per-method ones not. Our rule 3 ("one
  focused test per fix") is inside it.
- **adamcorvus87 (10-02 15:35): an Arena-inspired browser frontend** for Forge (a portable Windows
  app dropped into the Forge folder; Forge runs every rule). itemfive asked for the tech and the
  backend changes and pointed at the split efforts; **MostCromulent: "there are a bunch of these
  floating around"** — his own forge-gui-web aims at minimal backend changes so it can become a Forge
  module; in an ideal world Forge provides the protocol for downstream frontends, and a modern UI
  should ship in Forge too. nikthem: keep it as fast as the current UI. *Our record:* the fourth
  frontend fork this season (forge-gui-web, Manabrew, Endstep, now this); none touches the AI. The
  playable fork stays on the stock GUI — nothing to do.
- **Neur0nz (10-03 07:00), the Endstep developer, offers upstream whatever the core team wants:**
  card-script testing, **universal rollback via checkpointing**, performance and stability
  improvements; rollback would need work for vanilla Forge. khaliostr wants to look at the
  checkpointing + rollback and the stability work ("we've done similar work independently").
  **TRT (07:26): "a lot of LLM projects end up recreating stuff because they simply ignore existing
  systems that could be reused / scoping tickets / PR in progress"; stability upstreamed if none of
  that applies.** *Our record:* rollback-by-checkpoint is `GameSnapshot`'s territory — our Tier 4
  (the maintainer-blessed Copier → Snapshot consolidation) and the search's game copies live there,
  and our forkcheck instruments (the 500-game copy-vs-original digest, the twin determinism gate)
  are the test such a system lacks upstream. A note-comparing reply is worth one message (draft
  below); TRT's remark is rule 2 restated by a maintainer — quote it in the plan.
- **MostCromulent (10-03 12:41): "if you've got performance improvements (particularly small diff
  ones) I expect we'd be interested"; the biggest user-facing issue is the engine / AI slowdown on
  go-wide token decks**, a few recent tweaks notwithstanding. *Our record:* **this is the Tier 1.1
  opening.** The AI block-legality cache (talor's, fork `8044e36366` + `6f5e1643b2`) is exactly the
  go-wide fix — blocker assignment re-tests pair legality per candidate per mutation, quadratic in
  creatures, and tokens are where the count explodes; his 500-game read was −15.6% CPU, faster in
  478 / 500, deterministic 500 / 500. TRT's 09-16 condition (rebuild on `AiCache`) and the stock-play
  re-measure still apply; MostCromulent's ask is the maintainer-adjacent pull the item was waiting
  for. The 09-14 perf trio (the LKI copy's full view per event, the copier's `CardFactory` rebuild,
  the per-event replacement scan) is also go-wide-shaped and needs the stock profile first. Reply
  (draft below), then sequence 1.1 ahead of Tier 0's tail rather than beside it.
- **Anacleto (10-03 14:46): a shared, engine- and client-agnostic wire spec** across the open-source
  Magic projects; Manabrew extends `PlayerController` so every callback emits a protocol signal;
  upstream would rather see adapters at the `forge-gui` net layer, where translating Forge's prompts
  into a common protocol is a small layer — Manabrew would still keep its lower harness for its own
  UX. **TRT (15:07): consume from `ProtocolMethod` data and build on top; the enum could move out of
  the net package or even out of gui; "shared spec sounds good either way."** *Our record:* the
  position we hold (plan Tier 5): the hard part is Forge's ≈ 64 controller callbacks, some firing
  inside legality probes, and any protocol has to answer them consistently — engine work either way.
  Our bridge stays gRPC at the controller level for the big run; a shared spec is something to adopt
  at a boundary, not to design now. itemfive's 09-28 objection (decompositions differ per engine)
  still stands against the "engine-agnostic" half.

### Draft replies (10-05 evening; the user posts; nothing posted from here)

To MostCromulent (#contribution-questions, the go-wide perf ask) — **posted by the user 10-05 evening:**

> @talor's AI block-legality cache from a while back is probably the most relevant one for go-wide
> boards. predictNextCombatsRemainingLife re-walks static abilities for every attacker/blocker pair
> on every assignment pass, so the cost grows with the square of the creature count. On our fork it
> read as 15.6% less CPU over 500 Commander games on Anvil's cardpool, faster in 478 of them, with
> play unchanged in all 500. TRT asked for a version built on AiCache instead of new maps. I can get
> to that soon if you'd like it as a small performance PR, and there are a few other items of the
> same class I can test out and profile as well.

To Neur0nz (#contribution-questions, rollback via checkpointing) — **posted by the user 10-05 evening:**

> Anvil uses a lot of game copying, so checkpointing is relevant to me. After #11203, tool4ever's
> direction was to consolidate GameCopier onto the GameSnapshot path and delete the duplicate. Is
> your rollback a snapshot/restore of the Game object, or an event-log replay? We ran into some
> issues with foretold state and effect-card links with the former.

To Kryptic (#ai-plotting, "any performance impact from the target mask?") — **the user's version, 10-05 late evening (posted by the user):**

> Not much impact on either compute or strength. Zero compute impact, the read with-mask took 42.3
> minutes and the read without took 43. Strength was flat, or maybe a tiny bit down, with a 0.6pp
> winrate decline, +/- 0.5pp. Meanwhile, the target-shape vetoes dropped 38%. The remaining ones are a
> different class, cross-node refs the union can't express. The slight negative is probably because
> those decisions were previously falling back to the heuristic, but now the model needs to understand
> them itself. I'd expect to see the real impact once we start training with it.

(The numbers: the ADR-0122 paired read, `iter-019` masked vs unmasked on the same seeds and fleet,
−0.61 ± 0.49pp on 1,963 paired games; `no_shape_fit` −38%; wall 42.3 vs 43 min. The big run is the first
training under the mask; the first weekly segment read is where an effect would show.)

### 10-05 → 10-06 follow-up: TBSTeun's LLM seats for Forge (`timboode/forge`, `forge-llm`), the Queen chess-LM paper, chrismaghuhn's 5×5 matrix (read 10-06 evening from the user's paste; the user posted twice, 10-06 06:22 and the evening reply below)

**#ai-plotting (10-05 19:17 → 10-06 20:17):**

- **TBSTeun (10-05 19:17 → 10-06 20:17): LLMs as Forge players, working, repo public 10-06 20:09:**
  [timboode/forge](https://github.com/timboode/forge), module `forge-llm` behind an opt-in Maven
  profile (`mvn -Pllm -pl forge-llm -am compile`; `forge-llm/scripts/llm.cmd play --seats
  human,llm,llm,llm --deck1 <deck> --transcript <dir> --oc-model <id>`; Commander by default, other
  formats via `RunOptions`). **The scaffold is the point, and it is the Argentum P1 split:** the
  model takes three decisions only — priority actions, attacks, blocks — through a `DecisionAgent`;
  mulligans, mana payment and the rest stay with the stock AI (`PlayerControllerLlm` extends
  `PlayerControllerAi`; one coupling file, `bridge/AiBridge.java`; no core-file edits). The prompt
  carries a numbered legal-action list from the engine (`PriorityActionEnumerator`,
  `CombatActionEnumerator`) **with a parallel "cannot do right now" section giving the engine's
  reason** (mana, timing, targeting); the agent answers by action id, an invalid answer gets
  validation feedback in the same decision. Full prompt at the start of its turn (rules, decklist,
  deck-minus-seen, log, board, card texts), delta prompts mid-turn, a per-turn compaction
  (`previousTurnSummary`, `instantSummary`), a compact restart on overflow. Tools: an MCP card
  server (`lookupCard`: oracle text, rulings) launched by hand before the game; rulebook search.
  Providers: `opencode` (default; any model opencode serves) or
  `raw-inference-openai-compatible` (`OPENAI_API_ENDPOINT` / `OPENAI_API_KEY`; OpenRouter tested;
  per-provider validation quirks, "2 hours just getting qwen to work"). `--transcript` records
  every prompt and answer. **Models:** deepseek-v4.1-flash fast and "a very good magic player"
  (beat him in a 4-seat Commander pod with his best deck, one human + three LLM seats, 50 turns,
  **$0.87 for the game**); glm-5.3-flash 3–4 min per action; qwen-3.8-omni-flash acceptable;
  vibethinker 3b q8 plays legally but "misplayed everything". Each action is a few thousand input
  tokens and a few hundred output; every turn a compaction step. His next: distil a teacher into a
  small local model — **he asks the channel for transcripts of games played by capable models and
  will fine-tune and share the result.** Not headed for mainline by him ("I don't know the forge
  codebase that well"); one component of a bigger project; fixes will keep coming because he needs
  it. **Fuzz (02:32, 17:19):** Ollama? (yes, any OpenAI-compatible endpoint); Android via ONNX?
  (TBSTeun: too slow on-phone — thousands of input tokens per action; expose a home inference box
  instead). **The user (06:22):** neat if LLMs play well with the right scaffold; "might also be
  handy for dataset diversification"; looks forward to the setup.
- **talor (10-05 21:03): the Queen paper** ([queen-project.github.io](https://queen-project.github.io/);
  Adithya Bhaskar) — a 4B-parameter chess-language model playing at grandmaster level **and
  explaining its moves**, trained by what the author calls a natural-language analogue of AlphaZero
  (architectural + algorithmic changes; "applicable to many other domains"). talor asked TBSTeun
  for a repo and the cost per game.
- **chrismaghuhn (10-06 13:13): "my bot after 150K matches"** — a 5 × 5 model-deck × engine-deck
  winrate matrix over the five mono-colour decks (Argentum, not Forge; the P1 lineage of the 10-03
  entry). The cells sum to ≈ 3,600 games (33–480 per cell, ± 5–9pp), so 150K is the training count,
  not the read. Diagonal (mirrors) 44 / 33 / 48 / 43 / 38 — **every mirror below parity**; his red
  model is the strongest row (49–69%) and his blue the weakest (17–33%); the engine's red deck is
  the hardest column for every model (17–43%). Read as "red is the easiest deck to play and the
  hardest to beat" more than a model-skill signal. Compare Kryptic's four-deck Forge read (§5
  09-17): there the red mirror was the one deficit and Blue Tempo the model's edge — the opposite
  shape, on a different engine and loop.

*Our record:*

- **An LLM seat is the Verinax demo (May 2026) with the scaffold it lacked**, and the scaffold is
  the whole result: legal actions from the engine, the heuristic for payment and mulligans, tooling
  for text, compaction. That is a third confirmation (after Argentum P1 and Anvil's own pre-M2
  stage) that the top-level-only decision surface is where a non-search player gets to "plays
  sensibly" cheaply. His strength claim is one pod, unmeasured; mage-bench (the 10-01 Brad answer)
  stays the measured reference until someone runs the obvious read (draft below).
- **"Dataset diversification" (the user's post) is the heuristic-seats idiom with an LLM in the
  seat:** an LLM opponent generates trajectories, never labels (the design invariant; the 09-10
  MCP-thread verdict). It would plug in as a bridged seat, not through `forge-llm`'s controller,
  so the labels and the search stay ours. Price: ≈ $0.3–0.9 per 50-turn game at deepseek-flash
  rates for one LLM seat, so a 2,000-game diversification corpus is ≈ $600–1,800 and days of wall
  (minutes per game, not seconds; the loop makes ≈ 300–350 g/h at zero marginal cost). Feasible
  once as an opponent-distribution experiment after the big run, not before; **routed by name to
  the big run's closeout scoping, with Spellbench and the cross-engine comparison.** His
  transcripts (`--transcript`: prompt + answer per decision) are the data he wants for distillation;
  nothing of ours is in that shape, so no data to offer.
- **Queen is Mentor's shape in one model** — play and explain from the same weights — where fork H
  keeps a structured policy and a narration layer over the bridge's callback stream (the 09-10
  entry). A natural-language AlphaZero analogue is the alternative design for Mentor if the
  explanation quality of a narration layer disappoints; worth a read of the paper before Mentor is
  scoped, not now. The capability default (keep model capabilities unless dramatically weaker) does not reach
  it: Mentor is a product surface, not the pilot.
- **The Brad draft (10-01, "not strong") needs softening if it is ever reused:** deepseek-flash in
  TBSTeun's scaffold beat a human in a pod; the per-game price and the per-action latency are the
  standing objections for a phone, unchanged.

### Reply (10-06; nothing posted from here)

#### 10-07: TBSTeun's reply — a benchmark is coming, the hybrid is deliberate, and the one question is the heuristic's decision log

- **He is planning the benchmark himself:** "a couple hundred games with forge ai included in the next couple of weeks"; numbers offered when he gets there. His framing: the stock AI is not bad per se, but on the cards it reports as poorly understood "it is not always the best for my use-cases".
- **The hybrid is deliberate, and it is the handoff design:** the stock AI drives the cheap, play-degrading parts (tapping for mana, passing priority with nothing to do) and the LLM is handed control "only when it's really needed, when complex, strategic decisions have to be made". His next thought is ours in reverse: map where forge-ai excels and fails, make the failures detectable, hand off only then.
- **Two files posted:** a screenshot of Forge prompting the LLM and its reasoning (worth downloading — the state framing and the model's reply bear on Mentor's narration format and on the handoff idea), and a 6× recording of a Commander game vs three LLM opponents (`anonfilesnew.com/s/awh7VTsdwB0`; low value for us).
- **His question:** does the heuristic engine have debug logging rich enough to reconstruct its decision-making? "raw performance benchmarks are helpful, but in-depth decision making comparison capabilities even more so."
- **The answer, from the upstream tip (10-07 archaeology):** no such log exists. Every candidate play gets an `AiAbilityDecision` (rating + one of ≈ 50 `AiPlayDecision` reason codes) from its `SpellAbilityAi`, and the controller takes the first willing candidate in comparator order (`AiController.chooseSpellAbilityToPlay`); attacks are the 0–6 `aiAggression` level, blocks ordered passes. None of it is written anywhere: `GameLogEntryType` has no AI entry; the only switches are compile-time (`LOG_AI_ATTACKS` final false, `SpellAbilityPicker.printOutput` private false, `GameSimulator.debugPrint` a public static for the simulation profile only); the one stock print is the eval-thread stack at an AI timeout. **An opt-in AI decision log is a small, design-shaped upstream item (Tier 5 of the submission plan: Discord first) — and it is what Mentor's narration wants too.** What the fork has instead: the per-window legal option list + the pick (the agreement instrument), not the heuristic's reasons.

**The two prompt files, read 10-07** (saved beside this doc in `discord-attachments/2026-10-07-tbsteun/`:
`final_turn.txt` = the winning attack declaration of a 1-LLM-vs-stock-AI-ish pod at turn 50; `request_response.json`
= one full opencode request/response at turn 46 of a 3-LLM pod, deepseek-flash, variant `high`):

- **The prompt is a session with compaction, not a fresh state dump.** Header "decision N of this session";
  "What happened since your last decision" is a delta log of triggers and casts since the LLM last held
  control; the full state follows (players, battlefield grouped creatures / other permanents / lands with a
  `Plains x11 (1 untapped)` compaction, graveyard and exile by name, commander zone + cast count + tax,
  commander damage per source), then the hand, the stack, and **card text only for cards not shown before
  in this session** — the token-economy trick. Decision 5 at turn 46 and decision 7 at turn 50: the LLM is
  handed control a handful of times per game; the stock AI plays the rest.
- **The action list is engine-enumerated ids** (`[1] Attack with X -> player Y`, one row per attacker ×
  defender), with a **"CANNOT DO RIGHT NOW" block carrying the engine's reason** ("summoning sick") and a
  rules-query action (`[11] Query MTG rules`). This is our legal-option enumeration with the veto label
  attached, in prose. For the agreement-gap read his transcripts already hold the id list and the pick;
  what is missing is the heuristic's own pick on the same list — the decision-log item, again.
- **The price and latency of one decision (turn 46):** 31,097 tokens total, of which 28,928 cache reads,
  1,591 fresh input, 494 reasoning, 84 output; **$0.00085**; 4.0 s wall. The $0.87 / 50-turn game of 10-06
  is consistent with a few hundred such decisions. Cache reads carry the session.
- **The reasoning quality, two samples.** Turn 50: correct and tight — Champion of Lambholt's 8 power
  means Randy's 1–2-power creatures cannot block, 8+4+4+3 = 19 ≥ 17, swing with all four, lethal (it
  ignores Randy's seven cards and sixteen open lands with Aetherize / Cyclonic Rift in the yard, but with
  lethal on board and nothing better to do the attack is still right). Turn 46: a rambling 494-token
  "Hmm / Actually" loop that lands on a defensible all-in at the higher-life opponent for the Curse of
  Disturbance token; it mis-reads the formatter's commander line ("Kalemne in stack (suspended)").
- **A formatter bug to tell him about:** the `Commander:` line reports `in Stack` for a commander that is
  on the battlefield — `final_turn.txt` lists Leinore, Autumn Sovereign (#403) under the player's creatures
  (summoning sick) and the Commander line says "in Stack"; the same for Kalemne at turn 46. Likely the zone
  lookup reads a stale LKI/stack reference after the commander resolves. Worth a line in the thread; it is
  the kind of state-encoding defect the engine would never let a learned seat make (invariant 1).
- *To TBSTeun — the formatter bug, posted by the user 10-07:* "I've looked over your LLM prompt logs. Thanks for
  posting those! It looks like your formatter might have a bug where commanders that are on the battlefield
  show up as being 'in Stack', which is confusing your models." (With the Leinore / Kalemne instances as the
  pointer, if he asks.)
- **For Mentor:** the delta log + "text once per session" + grouped battlefield is a ready-made narration
  context shape; the `CANNOT DO` block with reasons is the coach's "why not" list for free.

**10-07, after the posts — TRT nods; TBSTeun will patch the formatter and offered to build the log:** TRT (10:41):
"extending / consolidating IHasForgeLog usage is possible" — the maintainer's named home for the AI decision log
(rule 8 satisfied; rule 2 in his words: the `aiLog` tag already exists in `forge-core`). TBSTeun (11:53): "Dang,
great catch. Hadn't noticed that yet. Will patch." (the commander in-Stack line); (11:54) "if the data is there
and just needs printing I think it should be manageable" — he may build it in `forge-llm`; the reply below asks
him to hold for the upstream PR. The design is in the upstream worklist (Tier 0.8). **His fork checked 10-07 afternoon: nothing on it** — last push 04:26 UTC (before the thread); `timboode:master` vs upstream differs only in `forge-llm` (130 files) + the root pom; no forge-ai / forge-game / forge-core change on any branch. (Code search does not index forks; use the compare endpoint.)

*To TRT — the user's version, 10-07 (supersedes the draft beneath it; it asks for the design's confirmation
before the diff, rule 8's shape; the "Teun, hold off" line is left for a follow-up once TRT answers):*

> It looks like IHasForgeLog already has an AI tag that's mostly unused but would work great for this. I think
> it would make sense to include the per-candidate opinion and the chosen ability at trace on the AI tag, the
> per-card reason where it currently collapses to CantPlayAi, and the attack aggression level in place of the
> LOG_AI_ATTACKS constant. It could have an AI writer stanza in tinylog.properties as the opt-in, like the
> NETWORK tag. Does this sound right to you?

**TRT confirms (13:36): "something like that"** — the one point raised: "for the static field we'd lose the compiler
optimizing the calls away I guess 🤔 though not having to rebuild might be better anyway" (javac folds the
`final boolean false` blocks out of the bytecode; a runtime guard stays in). The answer from the jar: tinylog 2.7's
`TaggedLogger.isTraceEnabled()` reads a final boolean set from the config at startup and short-circuits there, so
the per-candidate cost when off is one field load + a never-taken branch beside `canPlayAndPayFor`'s payment
simulation. **Build started 10-07 afternoon** (branch `ai-decision-log` on `../forge-upstream`).

*To TRT — draft 10-07 (the user's to post):*

> Right, javac folds the final boolean away and the guard stays in the bytecode. In tinylog 2.7 the tagged
> logger's isTraceEnabled() is a read of a final boolean set from the config at startup, short-circuiting there
> when trace isn't covered — so a field load and a never-taken branch per candidate, next to a
> canPlayAndPayFor that's doing real work. I'll guard every call so nothing is built when it's off, and put the
> PR up against master.

*To the thread — the earlier draft (superseded):*

> Thanks TRT, that's the right home for it. The AI tag on IHasForgeLog already exists and forge-ai doesn't use
> it yet; the candidate loop in AiController even has the "Ai thinks ..." print commented out at the exact spot.
> I'll draft it against master: the per-candidate opinion and the chosen ability at trace on the AI tag, the
> per-card reason where it currently collapses to CantPlayAi, the attack aggression level in place of the
> LOG_AI_ATTACKS constant, guarded so it costs nothing when off, and an AI writer stanza in tinylog.properties as
> the opt-in, like the NETWORK one. Blocks are a follow-up since they're passes, not reason codes. Teun, hold off
> building it in forge-llm; I'll have a PR up in the next day or two.

**10-15 — Kryptic asks: frozen critic or value anchor?** The answer from the record (ADR-0118 / 0119 / 0123):
neither label fits. The value head trains live on V-trace targets from the policy's own rollouts; the frozen
full-vis critic (`d4-critic-fullvis`) is evaluation and the Ante ledger only, never a bootstrap target; the anchor
is a weight-0.1 replay term on the Build 1 banks (pre-action states with K=8 rollout winrates, search leaves scored
by the full-vis critic), head-only, with the value gradient stopped at the trunk (trunk lr 3e-6 / head 1e-4). The
evidence: Spearman 0.374 → 0.256 over 16 iterations unanchored; the head-swap read put the drift in the trunk; the
no-anchor control stayed at 0.25 while the anchored cell climbed to 0.44; big-run iteration 124 reads 0.394. Kept
out of the reply: the ladder's era-bound winrate costs.

*To Kryptic — posted by the user 10-15:*

> Sort of partway for both. The value head trains live from the policy's own rollouts, but we also keep a frozen
> full-visibility critic for evaluation only. There's also a small low-weight anchor on the head to hold it against
> drift: a replay term on fixed rollout-labelled banks. Without it the head's state-ranking against fresh rollouts
> drifted from 0.37 to 0.25 over a few dozen iterations, and a head-swap read put the drift in the trunk's
> representation rather than the head, so the value gradient is now stopped at the trunk and the anchor holds the
> head. Let me know if you need any detail!

*To TBSTeun — **posted by the user 10-07** (the maintainer question in the same message; if no maintainer
checks in, the item stays on the upstream plan as Tier 5 for a later proposal, or goes on the fork as a
logging-only change — ADR-0025-exempt in kind, still needing its forkcheck proof, built on a worktree jar
while the big run holds the fork frozen):*

> Well, you can record a game log with the actions the heuristic actually took, and my fork records the
> legal options at each window, but there isn't currently a way to record the heuristic's reasoning. The
> heuristic works by running through candidates in a fixed order, but there's no way to log why it passes
> on each.
>
> It doesn't look too hard to implement. The reason codes already exist at the decision point, they just
> aren't written anywhere, and I'd be interested in that data as well. Do any maintainers have thoughts on
> an opt-in logging mode that records the reason for an AI player's decision?

*To TBSTeun — the earlier, longer draft (superseded):*

> Short answer: no, there's no decision log in the heuristic AI today. The information does exist at the decision point — every candidate play gets an AiPlayDecision reason code (WillPlay, WaitForMain2, CantAfford, TargetingFailed, MissingLogic, …) and the controller takes the first willing candidate in its sort order; attacks reduce to an aggression level 0–6 — but none of it is written anywhere, and the only switches are compile-time constants. The game log records plays, stack and combat, not reasons.
>
> It would be a small opt-in addition (a system property or AI profile flag that writes the reason code per candidate and the chosen one, plus the aggression level at declare-attackers, into the game log or stderr). I'd use it too — it's exactly the comparison you describe, and it's the kind of thing I'd rather float here before writing. If the maintainers are open to it I'm happy to draft it; if you'd rather carry it in your fork first, the hooks are AiController.chooseSpellAbilityToPlay and SpellAbilityAi.canPlayAIWithSubs.
>
> On the hybrid: that handoff split (stock AI for mana and empty priority, the model only for real decisions) is the right shape, and "make the failures detectable" is the interesting half. Looking forward to the numbers.

*To TBSTeun — **posted by the user 10-06 evening** (supersedes the draft beneath it):*

> Very neat, thanks for posting! If you have the inclination for a longer run, I'd be really
> interested to see how well an LLM does against the Forge heuristic bot. A hundred-game winrate
> for deepseek-flash on each side of a pair of fixed decks would be great reference data,
> especially with logs so we could check things like the agreement gap between the default AI and
> an LLM.

(The thread's one measured point, mage-bench, is on XMage; this would be the first on Forge.)

*To TBSTeun (the earlier draft, superseded):* "Since the CLI mode can seat an LLM against the stock AI, the one number
the thread would love is a 1v1 read: deepseek-flash vs the Forge AI on two fixed decks, ≈ 100 games
each way (± 5pp, ≈ $40 at your per-game cost). mage-bench is the only measured point so far and it's
on XMage. If you post a transcript dir I'd be curious how often the picked action id was the stock
AI's own choice — that's the cheap imitation-gap read."

### 10-07 → 10-16 follow-up: #12180 posted, gorge, Kryptic's iteration-60 instability and the Brave the Elements read, contribution-questions housekeeping (read 10-16 from the user's paste; the user posted both replies below)

**#ai-plotting.**
- **#12180, the AI decision log (posted by the user 10-07 16:03):** every call sits behind the level check; tinylog 2.7's tagged `isTraceEnabled()` is a read of a final boolean; a few-hundred-game sim benchmark offered. TRT (10-07 13:36): "something like that", noting that a runtime switch loses the compile-time elimination of the static field, and that not having to rebuild might be better anyway. **TBSTeun (10-08):** he will pull it into his fork once it merges. *State 10-16:* OPEN, no reviews or comments since 10-07; rule 5's day-25 ping applies from 10-07 (≈ 11-01).
- **Kryptic (10-16 13:05): would Anvil gain from [gorge](https://github.com/adams-shaun/gorge)?** dama (the developer) offers help hooking up a harness, says cross-engine validation for every Standard release is done, and mentions an afternoon's LLM-instructor + RL branch that plateaued or hit a speedbump. His link is a Claude Doc (it does not read through the artifact tool; not pursued). **What gorge is (README, read 10-16):** a pure-Go, deterministic, event-sourced engine (Apache-2.0) that *compiles Forge card scripts* into its own IR (the scripts are fetched, not shipped); bundled Constructed and Commander decks are fully supported except a named handful; "**not** ready for parity or production use". It runs ≈ 17.5 ms per bot-vs-bot game on one core (148.6 g/s on an FDN deck). `Clone()` at an intent boundary takes 7.8–10.7 µs. It has a step API (`Pending` / `Submit(Intent)` / `Advance`), `Decision.Options` as the legal list, an HTTP / SSE seat API, a versioned wire protocol, a PIMC seat (53.7% vs a 50.4% control at 664 ms per decision) and PUCT on a `spellbench-prep` branch. *Our read:*
  - Our generation is 86% of an iteration (big run, iteration 137: gen 4,254 s, train 720 s for 480 games). Kryptic's is ≈ 62% (gen ≈ 2,500 s, train ≈ 1,550 s). Engine speed is a large lever for us, capped by the split between Forge time and inference / search time *inside* gen, which we have not profiled.
  - Search is where the speed compounds. With-lookahead is worth +3.0pp on `iter-099`'s trunk, and its leaf copies go through `GameCopier`. A µs clone moves the search budget by orders of magnitude, not by a constant factor.
  - Because gorge compiles Forge's own scripts, the ability-table vocabulary (Forge script text → embeddings) carries over. That is the cheapest part of a port.
  - The cost is everything Anvil owns on the fork: the option scan and its masks (cast-mask, ADR-0122 union), the bridged surfaces, the payment path, forkcheck, the store schema, the shuffle mark. A switch is a dataset boundary (invariant 7, never compare across eras) and a re-certification of every gate.
  - Its parity disclaimer collides with invariant 1 (the engine adjudicates every claim). The research path stays on Forge. The useful experiments are a profile of our gen split, then gorge as a *search-leaf* or rollout accelerator checked against Forge on agreement, or Anvil as an HTTP seat in gorge (the Spellbench route already noted 10-01).
  - **dama's "cross-engine validation", read from the repo 10-16 (`docs/site/support/sets.md`, snapshot 10-12; `cmd/oraclediff`):** it is **per-card scenario compliance against XMage**, not whole-game parity. Level A: a generated cast-and-resolve (or play-land / counter) scenario per card agrees with XMage's snapshot. All 20 Standard sets pass, 5,331 / 5,331. Level B adds one XMage-compared scenario per activated ability, trigger, static and combat keyword; it stands at 93.8%, with Duskmourn the weakest at 76.8% (Rooms). The verdict inventory is 12,789: 12,512 agree, 164 diverge, 87 harness, 26 xmage_wrong. Forge is being added as a third oracle that "only corroborates; it never writes verdicts": gorge's decisions are exported and replayed through a Forge driver, and the snapshots are compared. Outside Standard, support is an *estimate* (primitives implemented), with corpus-wide `forgec report` at 94.2% playable of 34,074. *What it does not certify, for our use:* multi-card interactions, whole games, Commander-specific rules, and the eternal sets most of our DC pool comes from, which have estimates only. Our forkcheck is a whole-game identity check. The question for dama narrows to whole-game comparisons. A coverage count for our pool (`forgec report` over the 1,701 cards) would need Go and their toolchain; not done.
  - **Routed: after the big run**, beside the Spellbench entry; the gen-split profile first. It is a read on the existing logs plus one JFR sample, and it decides whether the question is worth more.
- **Fuzz** (64 GB Surface on the way): nothing for us.

**The target-mask thread (Kryptic).**
- **10-13 07:55:** his masked run (his `legal-plans` design) removes `no_shape_fit` vetoes entirely, with no win-rate change (ours: −38% and flat). The unmasked four-deck run reached ≈ 56% at iteration 60, then went unstable at 60–64 and collapsed with a veto spike. He asked whether the vetoes were cause or symptom. The user replied 10-13 08:32 (the big run's first segment; 0.5725 on a 400-game arm).
- **10-16 07:57: the masked run also went unstable near iteration 60, with no veto spike, and partly recovered.** So the vetoes were a symptom. Both runs: `--heur-frac 1.0` (all games vs the heuristic), search off, every guard relaxed so a halt cannot waste a night. Monitors (images 1–2 of the paste):
  - **Unmasked (`constructed-four-rl-current`, 68 iterations):** entropy slides 0.28 → 0.20 (iteration 56), then jumps to 0.32. kl_mu goes ≈ 0.02 → 0.06 (65) → 0.56 → 0.90 (67); veto 0.30, casts/game 14 → 21, rejected/traj 4.3, reward 0.58 → 0.47. **The scheduled decode CE on live rows climbs from iteration 57 (4.47 → 5.08), eight iterations before the kl break**, the only clean leading indicator on the sheet.
  - **Masked (`constructed-four-rl-targetmask-20261010`, 79 iterations):** entropy slides to 0.155 by iteration 68. Two kl events: 0.15 at 60 and 0.47 at 69–72. Each comes with a casts/game spike (18.6 at 60, 24.8 at 69) and a reward dip (0.495, 0.405), and reward recovers to 0.56 by 76. Veto rate stays ≈ 1e-4 throughout. Rejected/traj climbs steadily 0.03 → 0.10, which is a different counter from the veto rate. The decode CE *drops* at 70 (3.7), which we don't understand.
  - **Common shape:** an entropy floor, then a kl break that comes with a burst of extra casts. That reads as a step-size event on a sharpened policy, not as a mask or veto problem. The casts burst is worth a per-card census at the spike iterations: one card in a loop and a general shift are different diagnoses.
  - **Our record on the same mechanism:** settings-pass3 (rung 2) went kl_mu 0.007 → 0.068 in four iterations because the value gradient left the trunk and AdamW handed its whole step to the policy; `--trunk-lr 3e-6` restored 0.0020 vs the control's 0.0024. **He says he is now running "similar settings" without the anchor.** If that includes `--value-stopgrad-trunk` without `--trunk-lr`, he will hit exactly this, so the reply leads with it. Our guard halt rejects the checkpoint (`REJECTED`, loop_state unchanged, `--kl-abort` at 5× in the trainer), so a halt costs idle hours, never a bad checkpoint. **A convenience item for us (proposed, not built): a guard action that rolls back and continues at reduced lr instead of exiting.** Kryptic's reason for relaxing guards is the same cost.
  - Without the anchor, our no-anchor control kept the Spearman flat at 0.25 (no recovery). The stop-grad + trunk lr pair sets the policy step; the anchor sets the ranking. The Build 1 banks are ours, so he would need his own (pre-action states with K=8 rollout labels).
- **10-16 14:52: the masked run learned Brave the Elements; the unmasked one never cast it.** BTE is the one card in the four decks the heuristic cannot play. The masked run made 20–260 cast attempts per checkpoint, every one successful, and its colour choice was right 15.8% at iteration 4 and 30–37% from 49 on, through a colour-choice head he added. The unmasked run made one attempt in 69 iterations. With protection, the model swung for lethal. monoWhite WR in the masked run: 59.6% → 68.0% (49), a 53.5% outlier at 59, 66.5% at 69. Unmasked: 60.1% → 66.3% (64). *Our read:* this is the first external evidence for the capability thesis behind ADR-0122. The mask made a new card *learnable*, where the aggregate win rate saw nothing. Our paired read measured only strength and vetoes, so the claim is one a per-card read would have to make on our side: a census of cards the heuristic never plays (the 07-16 never-cast audit), cast rates by checkpoint. The colour choice is a single-of-five decision; 1-in-5 chance is 20%, so 30–37% is above chance but far from learned. Worth asking whether the choice is conditioned on the opponent's colour in the encoding.

**#contribution-questions (10-06 → 10-16): nothing for us to answer.** Madwand / TRT on the sound PRs (#11137 vs #11798; TRT reviews #11798 first); allentiak's regression-test ask; VigilantSera's red CI was the fork's push run, not the PR's (friarsol: "finicky tests … fixed recently"); **TRT on what a merge needs (#12086): "no merge conflicts (and time)"** — consistent with our one-engine-one-GUI pacing; MostCromulent (10-16): the channel is for code contributors, not developer Q&A. No reply yet to the user's 10-05 block-cache offer to MostCromulent (Tier 1.1 stays queued behind #12180's slot).

### Replies (10-16; both posted by the user; the drafts kept beneath them)

*To Kryptic — the instability and BTE, **posted by the user 10-16** (supersedes the rewrite below;
dropped from it: the early-warning line, the per-card cast count, the rolling-back guard):*

> That's neat that you've got such a clear instance of the mask enabling it to learn a spell it wouldn't otherwise cast! Is the color head conditioned on the opponent's colors directly, or does it read them off the board?
>
> As a heads-up for the new run, if your similar settings include stopping the value gradient at the trunk, you probably want to lower the trunk's learning rate too. With the value gradient gone, AdamW scales the trunk's step to the policy gradient alone, so the same lr becomes a much bigger policy step. We had good results with --trunk-lr 3e-6 against a base of 1e-5, with the value head at 1e-4, which kept the kl_mu level from running away.
>
> And on those two runs, they look like the same event to me. Entropy drifts down, then kl breaks together with a burst of extra casts. In the unmasked run the burst came with the veto spike and in the masked run it came without one, so I'd say the vetoes are a symptom.

*To Kryptic — the instability and BTE (one message; rewritten 10-16 with the two caveats: the stop-grad
warning is for the new run, not a diagnosis of the posted ones; the early warning shows in one run of two):*

> That BTE result is really cool! Going from never cast to cast every time, with the color choice climbing well above chance, is exactly what I'd hope a mask unlocks, and an aggregate winrate read would never show it. Is the color head given the opponent's colors directly, or does it have to read them off the board?
>
> One heads-up for the new run: if your "similar settings" includes stopping the value gradient at the trunk, lower the trunk's learning rate too. With the value gradient gone, AdamW scales the trunk's step to the policy gradient alone, so the same lr becomes a much bigger policy step. When we first turned it on, kl_mu went 0.007 → 0.068 in four iterations. --trunk-lr 3e-6 (with the value head at 1e-4) put it back at the control's level. That won't explain the runs you posted, since they predate it, but it would bite this one.
>
> On those two runs, they look like the same event to me: entropy drifts down to a floor, then kl breaks together with a burst of extra casts. In the unmasked run the burst came with the veto spike and in the masked run it came without one, so I'd read the vetoes as a symptom. In the unmasked run, at least, the sched decode CE on live rows starts climbing about eight iterations before the break, so it might work as an early warning, though it doesn't do that in the masked run. A per-card cast count at the spike iterations would tell you whether it's one card being cast in a loop or the policy shifting across the board.
>
> Also, for what it's worth, our guard halt rejects the checkpoint rather than accepting it, so a halt overnight only costs the idle time. A guard that rolls back and continues at a lower lr would get you both, and I'm thinking about adding one.

*To dama and Kryptic — gorge, **posted by the user 10-16** (supersedes the draft below):*

> @dama, I had a look at the compliance pipeline, and the per-card scenarios against XMage with Forge as a third oracle are a nice setup. Have you done any whole-game comparisons, like one game's decisions replayed through both engines?
>
> @kryptic, I'm definitely bottlenecked on compute right now, so I'm very happy to consider faster engines. The speed and the ability to preserve the card vocabulary here both look very promising, though of course verifying that the two engines play the same game could be tricky. I'll look into it after my current big training run. Speeding up search would open up a lot of additional options.

*To Kryptic — gorge:*

> I'd love a faster engine, and gorge looks like a good one: compiling Forge's own scripts means our card vocabulary would carry over, and a 10µs clone would change what search can afford by orders of magnitude. For us generation is 86% of an iteration, so the engine matters more than for your setup, though I haven't profiled how much of that is Forge vs inference and search.
>
> The cost is everything Anvil keeps on the Forge fork (the option scan, the masks, payment, the determinism checks), and a switch would restart our comparisons from scratch. I'd want parity first too, and the README says it isn't there yet. So I'm probably not switching mid-run. After the big run, I'd like to try it as a rollout/search accelerator checked against Forge, or run Anvil as a seat over its HTTP API. @dama, I had a look at the compliance pipeline, and the per-card scenarios against XMage with Forge as a third oracle are a nice setup. Have you done any whole-game comparisons, like one game's decisions replayed through both engines? That's the check I'd want before using it for search.

(Kept out of both: the ladder's era-bound winrates and the gen-split numbers beyond the one percentage.)

### 10-16 evening → 10-17 follow-up: dama on three-way oracles and the repo split; Kryptic's stop-grad run still breaks (read 10-17 from the user's paste)

- **dama (10-16 21:01, 21:10):** the three-way comparisons needed custom hooks cut into Forge. The hard part was making the three oracles' actions, mana costs and tapping semantically comparable. He found 10–15 bugs across the two engines. The repo is being split: compliance testing and reports move to `gorge-compliance`; the main repo becomes the core with stable semver interfaces for bots / players plus the simple bots (search, redeal, heuristics, uniform, random). He is looking for the engine-as-library seams, with orchestration and multi-phase training examples to come later. **Fuzz (10-17 01:03):** part of this channel's purpose is to come up with the interfaces for Forge; dama asked whether he means a new one. *Our record:* no whole-game comparison yet, which answers our question. The Forge-side bugs among his 10–15 are worth asking about: they may be upstream-PR material or bear on our pool. The core / compliance split makes the after-the-big-run look cheaper (a stable seat interface to target). Nothing routed beyond the existing after-the-big-run item.
- **Kryptic (10-16 20:56):** the colour head reads the shared state like every other head, not the opponent's colours directly; the reward has to teach it. Codex had already caught the trunk-lr pairing from our repo. **The new run (`constructed-four-rl-targetmask-sg-from049`, 20 iterations) warm-starts from iteration 49 of the masked run with lr 1e-5, trunk lr 3e-6, value head 1e-4 and the stop-grad, and still breaks.** He wonders whether to adjust these or set up the value anchor. He agrees the two earlier runs broke the same way.
- **The monitor (image 7), read 10-17:**
  - **kl_mu climbs steadily from the first iteration:** 0.003 at 0, past our 0.05 guard at 6, 0.08 at 7, then 0.51 at 13 and 0.37 at 19. Our rung-2 rerun under the same three lrs held the control's 0.002.
  - **Entropy *rises* (0.197 → 0.258 at 14).** That rules out a collapse-then-break story for this run; the earlier entropy floor was not the trigger.
  - **Casts/game ramp with kl:** 13.7 → 17.7 at 7, then 24.2 at 14 and 21.6 at 19. Reward falls 0.577 → 0.43 at 14. v0 climbs to 0.64 at 13 while reward falls: the value head grows more optimistic as the policy gets worse.
  - **Rejected/traj and the veto rate stay low**, so the extra casts succeed. The policy is choosing to cast more, and it is losing more.
  - **The decode CE on live rows climbs 4.65 → 5.05 over 9–13 before the break**, then collapses at 14. That is the same lead as the unmasked run.
- *Our read:*
  - **The anchor is unlikely to fix the kl.** Our no-anchor control (`settings-pass6`) held kl_mu in the same band as the anchored cell; the slow trunk set the policy step and the anchor set only the ranking.
  - **The difference from our setting is the step itself.** His runs are search-off with `--heur-frac 1.0`, so mu is the previous policy and kl_mu reads the update size directly. A drift from 0.003 to 0.08 in seven iterations at a fixed lr means the step is growing. Candidates: the heads' lr (1e-5 on everything after the trunk, including his colour head), or a consistent-direction gradient AdamW compounds.
  - **The cast ramp is the specific signal:** casting more, succeeding, and losing. A per-card cast count at iterations 0 / 7 / 14 separates one card (BTE or a cheap repeatable spell) from a general shift. That is the next read, before any lr change.
  - **A 0.05 kl guard would have stopped this run at iteration 6**, seven iterations before the break, which is the case for the rolling-back guard on our boundary agenda.

### Draft reply (10-17; the user posts; nothing posted from here)

*To Kryptic:*

> Thanks for the monitor. I don't think the anchor will fix this one. When we ran without it, kl_mu sat in the same band as the anchored run; the slow trunk set the policy step and the anchor only held the value ranking.
>
> What stands out to me is that kl climbs from the very first iteration, 0.003 to 0.08 by iteration 7, while entropy goes up rather than down, and casts per game climb right along with it while reward falls. So the policy is casting more, the casts are succeeding, and it's losing more. A per-card cast count at iterations 0, 7 and 14 would show whether that's one card (BTE?) or a general shift. If it's general, I'd try halving the base lr on the heads next. Since you're running search-off against the heuristic, kl_mu is reading your update size directly, so a kl guard around 0.05 would have caught this at iteration 6.

*To Kryptic — **the user's final version (10-17), to post** (supersedes the draft above):*

> Hm, I don't think the anchor will fix this one. When we ran without an anchor, kl_mu was in the same band as on the anchored run. But you've got kl climbing right from the first iteration, while entropy is also rising, as are casts. So your model is successfully casting more, but losing strength. Might be worth checking per-card cast counts? Maybe it's a side effect of integrating in new cards that were unplayable before. Otherwise you might need a lower learning rate.

**Routed (the user, 10-17): check in on dama's GitHub after the big run** — `adams-shaun/gorge` and the new `gorge-compliance` (the core / compliance split, the semver seat interfaces, any whole-game comparison, which of his 10–15 bugs were Forge's). It rides with the gorge item and the gen-split profile.

### 10-17 → 10-18 follow-up: Fuzz on AI interfaces for Forge, dama on engine-assisted mana and search microkernels (read 10-18 from the user's paste; nothing posted from here)

- **Fuzz (10-17 15:08):** part of the channel's purpose is the AI interfaces for Forge; people have also put work into splitting the UI out (khaliostr's `forge-engine` module, the in-process GUI seam #12091). **dama (17:04):** he cannot see a quorum forming on that.
- **dama on how much of the game an agent should own:** to reach the top 10% by Elo you would probably rather rely on the engine for mana: when to tap, additional costs. Agents that own all of it face more complexity, with a large increase in training and compute cost for the return. To reach the top 1%, it may not be avoidable. *Our record:* this is design §3c's position. Engine auto-payment is the default; a payment-choice head overrides only where the engine flags the choice as consequential (payment classes with different residuals). The measured cost of getting it wrong is on record: the +2.0-init pay head deviated on 2.7% of windows for −2.56 ± 1.88pp. The recipe of record carries no `--pay-labels`. We are in his top-10% camp by design, with the consequential-payment path as the route to his top-1% one.
- **dama's search microkernels (image 8, "XMage costs about 2,000× the kernel per search simulation"; his caption: a hypothetical lineup, different machines, search methods and card pools):** µs per simulation, log scale. XMage (MageZero v0.2) 52,000 µs, including waiting on its network server. Forge 33,000 µs, with no network. gorge c6 805. mtg-kernel (Rust) 125, playing an eighth of the pool. His new kernel 27 µs: L1-cache-sized, single-thread, side-effect-free. He thinks search looks like the primary bottleneck in deeper learning. *Our read:* the bars are not comparable to one another, as his own caption says, and we have no per-simulation Forge number of our own to set beside his 33 ms. The gen-split profile on the after-the-big-run list would give us one, from the search leaf's copy-and-rollout wall. His thesis matches ours: search is worth +3.0pp on `iter-099` and is the part a faster engine would multiply. The question that decides a kernel's use is still whole-game fidelity on our pool. A side-effect-free microkernel over a pool slice is the opposite end of that trade from Forge.

### 10-19 follow-up: Lad's ChatGPT adviser handoff, the heuristic-on-gorge question, manabrew vs Spellbench, dama's search-saturation row (read 10-19 from the user's paste; nothing posted from here)

- **Lad (10-19 00:40): a hybrid Forge + ChatGPT AI in his personal NeoForge build, built with Codex**, offered upstream after NeoForge's author declined (AI belongs in Forge). A 19-page technical handoff, saved in `discord-attachments/2026-10-19-lad/`. **What it is:**
  - Forge captures a player-visible JSON projection (`VisibleGameState`), enumerates a bounded legal catalogue (`LegalActionCatalogue`, ≤ 48 priority entries), and the model picks one ID or `pass` / `fallback` and returns a 240-character plan. Forge revalidates (config epoch, unchanged visible state, still legal) and executes; anything unsupported falls back to native AI.
  - Coverage: priority, mulligan and London bottoms, duel-only attacks (≤ 6 candidates), resolution card choices. Blocks, modal / X / divided / most additional costs, and multiplayer attacks stay native.
  - It has "post-game learning" as episodic memory: up to 144 conditional notes from sampled reviews, keyed by a deck fingerprint, with at most three injected per request. There is also human post-game review and an order-equivalence helper.
  - It authenticates through OpenAI's "Sign in with ChatGPT" plan-usage route (no API key). Its proposed upstream interface is `DecisionRequest` / `DecisionService.choose()` / `AdviserReply`, plus a `StrategyContextProvider`.
  - **Evidence limit, stated by the document:** no controlled win-rate study; one recorded live test (a Mimeoplasm resolution). Its evaluation protocol (paired duels, seat rotation, ≈ 400 games for ± 5pp) is proposed, not run.
  - **One native fix inside it:** `PlayerControllerAi.confirmReplacementEffect` refused The Mimeoplasm's optional ChooseCard replacement, so the AI cast it for nothing. His correction is a named guard (accept when ≥ 2 creature cards are in graveyards). The Mimeoplasm is not in our pool (`cf2ca6ba`).
  - **TRT (01:36):** any LLM player should use a generic API so models can be swapped, not tight coupling to one provider. Lad: the ChatGPT login is easy for users with no API key.
  - *Our record:* the architecture is TBSTeun's `forge-llm` shape (engine-enumerated IDs, native fallback) and the shape of our own bridge (the option scan, the realizer's revalidation, the heuristic fallback). The proposed `DecisionService` is a third candidate for the "AI interfaces" Fuzz described, next to TBSTeun's `PlayerControllerLlm` and our bridge. TRT's provider-agnostic objection is the same one TBSTeun's OpenAI-compatible endpoint already meets. Nothing routed. If an interface discussion forms, the three designs agree on the part that matters (Forge enumerates, revalidates and executes), and #12180's decision log is the native half of the comparison each of them wants.
- **Kryptic (07:46) to dama: how hard would a rough port of the Forge heuristic to gorge be?** For Anvil users it would carry the baseline across and make switching easier. **khaliostr (07:48):** build the training harness engine-agnostic on manabrew's protocol (Forge, XMage, gorge → manabrew protocol → AI harness); they ported part of the Forge AI to a Rust worker and it is not 1:1, and a Go port would have the same drawbacks. **dama:** he has not looked at it. He preferred Spellbench over manabrew: he had already written Spellbench v1/v2 codecs, and a rigid API contract prevents unintended breakages. He half-remembers a design difference (engine-presented valid actions vs client-sends-and-engine-validates); khaliostr clarified manabrew also has the engine present legal actions selected by ID. itemfive: manabrew is open to suggestions on computer-vs-computer play; he has criticised it as too generic and human-centric. *Our read:* a ported heuristic is a different opponent. Every read we have is against Forge's heuristic on Forge (the era reference, the bar, the arms rows), so a port would start a new baseline on gorge rather than carry ours, and its distance from the original would need its own measurement (manabrew's Rust port is already "not 1:1"). Kryptic's point stands for training-opponent use: an RL loop needs *some* competent scripted opponent on the new engine.
- **dama's row:** `i3-s6400-vs-i3-s400 | 0.540 ± 0.056 | 16× search is worth ~+4 pp; search nearly saturated` ("6400 sims/step"). *Our read:* ± 5.6pp makes +4pp a read inside its own noise (≈ 0.7 SE), so "nearly saturated" is not established by that row. The shape matches what we would expect: our with-lookahead read is +3.0pp at one budget, and we have no budget sweep of our own.

### 10-19 evening follow-up: Kryptic's low-lr run (read 10-20 from the user's paste; nothing posted from here)

- **Kryptic (10-19 20:17):** BTE is one card (4 copies in mono-white), so it cannot be the cast burst. He reran from the same iteration-49 start with **lr 3e-6, trunk lr 1e-6** (`constructed-four-rl-targetmask-sg-lowpol-from049`, 34 iterations): "definitely less bouncing around but still not sure if it's good".
- **The monitor (image 9), read 10-20:**
  - **Stable.** kl_mu 0.0002 → 0.002–0.004, two orders below the breaking run. Entropy holds at 0.195–0.213, casts/game at 13.2–14.0, vetoes ≈ 1e-4.
  - **Flat.** Reward starts at 0.576 and moves around 0.555–0.592 with no trend (last 0.573). v0 wanders 0.56–0.62. On the training signal, 34 iterations produced no gain over the warm start.
  - **The same growth, slowed.** kl_mu still climbs ≈ 10× over the first ten iterations at a fixed lr (0.0002 → 0.002), the same multiple as the breaking run's 0.003 → 0.07 over nine, starting ≈ 15× lower. That ratio is about what a 3.3× smaller step predicts if kl scales with the step squared. Something compounds the update at a fixed lr. The candidates are Adam's second-moment estimate shrinking as gradients shrink, or the advantage scale growing; a per-iteration gradient-norm row (our `gn_pg`) would separate them.
- *Our read:* the low lr removed the break, not the cause, and the run is no longer learning. Two readings fit: the lr is now too low to move, or iteration 49 sits at this recipe's ceiling against the heuristic (his original masked run plateaued at ≈ 0.56 reward from about iteration 50). His monoWhite WR table on two or three of these checkpoints would decide between them better than the reward line. A kl-targeted lr (scale the step to hold kl_mu near a set value) would answer both: the step stays as large as stability allows.

### Draft reply (10-20; the user posts; nothing posted from here)

*To Kryptic:*

> Fair point on BTE, four copies can't account for a burst that size. The new monitor looks stable to me, but also flat: reward starts at 0.576 and is still around there after 34 iterations. kl_mu also still climbs about tenfold over the first ten iterations at a fixed lr, the same multiple as the run that broke, just starting much lower, so something is still growing the step and the lower lr mostly bought time. Logging the policy gradient norm per iteration would show whether it's the gradients or Adam's scaling. And a WR read on a couple of these checkpoints would tell you whether it's too slow to learn or whether iteration 49 is already near the ceiling for this setup.

### 10-19 → 10-20 follow-up: the manabrew protocol explained to Kryptic, Spellbench interop (read 10-20 from the user's paste; nothing posted from here)

- **khaliostr (10-19 15:00):** manabrew's engine also presents the legal actions and the client selects one by ID, which answers dama's half-memory. gorge already carries much of a manabrew adapter. **dama (18:48):** khaliostr is welcome to open a PR; after this weekend's engine v2 work he is "running on credit fumes". **Fuzz (20:18):** someone said a consensus on the spec needs arranging.
- **Kryptic (16:11) checked his understanding, and khaliostr confirmed it (10-20 02:45):** the engine owns rules, state and legal decisions; a bridge translates them into the manabrew protocol; the consumer (human or AI) picks an action; the bridge translates it back; neither the client nor the AI knows which engine runs underneath. khaliostr is looking at adding Spellbench v2 support to the Forge-WASM npm package, for interop in both directions, and offers to review the gorge adapter after engine v2.
- *Our read:* Kryptic is weighing a protocol layer as the way to make Anvil engine-portable. Two things decide whether that carries for Anvil, both from our record:
  - **The decomposition is the model's action space.** Our decoder is not a flat pick-by-ID. It chooses an option, then points into structured sub-decisions: per-option target unions (ADR-0122), modes, order, damage division, X, plus the engine's consequential-payment flags. A protocol that presents only flat action IDs either flattens those (an action-space change, so a new era) or has to carry the structure. The 10-01 Spellbench note applies: the same agent through two decompositions is two players, and a cross-engine number measures the adapter as much as the agent.
  - **The Python side is already game-agnostic by convention** (design §1). So the port would land in the bridge, the option scan and the store schema, not in the model. That is the same cost list as for gorge, now with a shared middle layer.
  - Nothing routed beyond the after-the-big-run gorge item. If Anvil ever targets a protocol, the deciding check is whether that protocol carries structured sub-decisions with their legal sets, not just action IDs.

### 10-20 → 10-21 follow-up: protocol overhead measured, Forge-WASM turnaround, in-process vs network (read 10-21 from the user's paste; nothing posted from here)

- **Kryptic (10-20 13:00):** how much time does the protocol add relative to engine time? Small for Forge, but maybe large for a fast engine like gorge. **dama (18:55):** minimal if it lives in the client or server binary, ≈ 1/100th the cost of a network transport or a Python client.
- **khaliostr (10-21 03:02–08:06), with their turnaround dashboard (images 10–11).** Turnaround is everything a player feels between decisions.
  - Forge-WASM p50 ≈ 100–120 ms (the daily median 89–134 ms over 10-14 → 10-21; 118 ms on the tile). Of that, ≈ 30 ms is Forge checkpointing (for rollback), ≈ 30 ms state handling, and the rest engine execution.
  - Their native Rust engine ≈ 60–63 ms; hosted Forge ≈ 346–350 ms. The floor for Forge-WASM without checkpointing is ≈ 50–60 ms per decision.
  - Measured on an M1: Gson state encoding 0.37–0.40 ms median (p95 0.9); client codec ≈ 0.18 ms; the WASM→JS transfer ≈ 4 ms (p95 7.4–8.8); codec + bridge combined 4.7–4.8 ms median (p95 8.4–10.2). In-process, the protocol costs ≈ 1 ms or less, excluding engine-specific state translation. The open number is the cost of building the protocol's typed representations from gorge's state.
  - His extrapolation for a headless Forge-WASM / GraalVM harness: ≈ 40–60 ms per decision, 3–8 games/min/core at 200–300 decisions per game. A native GraalVM `.so` called from Go via FFI would have the least overhead.
- **dama (04:23, 04:40):** in-process heuristics run 100–1,000 games/s per core; a network hop "will crater your throughput", I/O-bound rather than CPU-bound. Running Forge AI over a network bridge he saw ≈ 2 games/min, most of it on the client end. He would embed in-process, or at least stay on one machine, and points at non-CUDA network implementations that beat non-batched GPU dispatch.
- *Our read:*
  - Anvil is the architecture they warn about: Forge JVM workers with a per-decision socket hop to Python inference servers. It survives by batching: 24 workers share 2 GPU servers, so a decision's wait is amortised across a batch.
  - **A back-of-envelope from the big run's monitor (iteration 137):** 480 games, 782,332 bridged decisions, gen 4,254 s at 24 workers ≈ **0.13 s of worker wall per bridged decision**, ≈ 1,630 bridged decisions per Commander game. That includes the search leaves, the model round-trip and Forge's own AI for unbridged seats. So it is not comparable to khaliostr's 40–60 ms engine-only figure, though it sits in the same order of magnitude.
  - **Their checkpointing figure matters to us:** ≈ 30 ms of a ≈ 110 ms decision is the Forge snapshot. Our search pays a `GameCopier` copy per leaf, the cost dama's µs clone attacks.
  - The gen-split profile on the after-the-big-run list is the read that turns this into numbers for our own loop: Forge execution vs copy vs bridge round-trip vs inference vs search per decision. Nothing new routed.

**Kryptic (10-21 15:21): his throughput** on a 16-core CPU + AMD GPU (ROCm): ≈ 3,000–4,000 games/h model vs heuristic on Forge, ≈ 6,000 games/h heuristic vs heuristic. He believes ours is "a fair bit faster", same order of magnitude. **Ours, read from the logs 10-21** (Ryzen 9 7950X, 16 cores / 32 threads, RTX 4090; 24 workers × 2 servers; Commander, 40 life, the 1,701-card pool, median ≈ 21 turns vs his 12–13):
- model vs heuristic, network-alone (the 2,000-game reads): **3,306–3,422 g/h** (`big-run/ref.na`, `seg1.na`);
- the same with search on (the with-lookahead reads): **651 g/h** (`seg1.la`);
- the training loop's generation (search on): ≈ 400 g/h (iteration 137: 480 games / 4,254 s), ≈ 350 g/h with training included;
- heuristic seats with the option scan recording (the ADR-0122 agreement corpus, `-b local-random`): **≈ 2,900 g/h**. That is not a clean heuristic-vs-heuristic number: the recording does work his doesn't.
So per game we are level with him. Per turn we are ≈ 1.7× faster, on longer Commander games.
- **Measured 10-21 (`heur-throughput`, the user's ask; the box idle after segment 2's close):** heuristic vs heuristic, no search (`final_read.py --heuristic-control`, 2 × 400 games, 24 workers, `forge-tgtmask3.jar`, seed base 20261021): **≈ 2,240 g/h in-session** (≈ 2,130 g/h wall, 800 games in 22.7 min including server start), median 22 turns, 6 draws per arm. **The all-heuristic mirror is slower than model vs heuristic (3,306–3,422 g/h)**, because the heuristic is the slow seat in Commander: replacing one heuristic seat with a batched GPU model *raises* throughput. Kryptic's ordering is the reverse (6,000 heuristic-only vs 3,000–4,000 with the model): on his 12-turn 60-card decks the heuristic is cheap and his model seat costs more.

### 10-21 afternoon follow-up: throughput comparisons, gorge docs, dama's interface offer (read 10-21 from the user's paste; nothing posted from here)

- **dama (15:41):** gorge docs at <https://adams-shaun.github.io/gorge/>; "blink and it'll all be different next week". If someone carves out an interface it can go on the "should work … probably" list. **(16:36):** anyone who wants to try common interface implementations can borrow an environment from him. **(16:29) "can you drive 6000g/s"** — Kryptic: no, we are ≈ 1000× slower.
- **khaliostr (15:49):** Kryptic's numbers are faster than he expected. Are they full games with the standard Forge heuristic, or a modified engine / AI path, and how much overhead is the harness? Kryptic (16:13): full games, standard heuristic, aggregate over parallel cores; he believes the engine is unmodified but defers to us.
- *The facts for that question, from our record:*
  - **The rules engine is upstream's** (`97535e047f`, the 09-16 sync). The fork adds the recording / bridge hooks, the determinism hooks (#11285) and the option scan, and one AI-side performance change: talor's block-legality cache (fork `8044e36366` + `6f5e1643b2`; −15.6% CPU over 500 Commander games, play unchanged in all 500). Kryptic's forge fork synced to ours on 10-03, so he likely has the cache too.
  - **Per core:** Kryptic's 6,000 g/h on 16 cores is ≈ 6 games/min/core on 12-turn 60-card games, inside khaliostr's 3–8 estimate. Ours, measured today, is ≈ 2,240 g/h over 24 workers on a 16-core / 32-thread 7950X: ≈ 1.6 games/min/worker on 22-turn Commander games at 40 life.
  - **Harness overhead** is unmeasured on our side: the store recording and the per-window option scan run in every game. The gen-split profile on the after-the-big-run list would price it.

### Draft reply (10-21; the user posts; nothing posted from here)

*To khaliostr (and Kryptic):*

> The rules engine in my fork is stock upstream. What's added is the recording and bridge hooks, the determinism hooks, and one AI-side performance change: talor's block-legality cache, which cut CPU by about 15% on our Commander games without changing play. I believe Kryptic's fork has it too since he synced to mine. For comparison, I measured heuristic vs heuristic today at about 2,200 games/h over 24 workers on a 7950X, but those are 40-life Commander games running about 22 turns, so it's slower per game. I haven't measured how much of that is the harness's recording overhead yet.
- **Posted by the user 10-21 (to khaliostr), as revised:** the only performance change from upstream is talor's block-legality cache; otherwise a 09-16 fork with plumbing (recording, bridge hooks, determinism hooks, the option scan); ≈ 2,200 g/h heuristic vs heuristic and ≈ 3,350 heuristic vs the Anvil model, so the model seat is noticeably faster; per turn our model games run ≈ 1.6× faster than Kryptic's; 24 workers on a 7950X + 4090; harness overhead unmeasured. (The 1.6× is scoped to model games: per turn, Kryptic's heuristic mirror is ≈ 1.5× faster than ours, 75k vs 49k turns/h.)

### 10-21 DM: Kryptic on model size and warm starts (the user replied; recorded 10-21)

- **Kryptic asked whether we have experimented with model size** (smaller and faster vs larger and more capable). **The user (18:34):** no, aside from adding heads. The size was picked to have room for the game's cards and rules while still running quantized on a phone, and is probably a little oversized. The plan is to push through to a solid recipe, then trim it from scratch, with model size one of those tests.
- **His follow-up:** what does "not retraining from scratch" mean, and is the "solid recipe" just the best win rate on one pool? **The user's reply (posted):** the playing model was trained from uninitialized weights once (the M1 behaviour clone); every later stage warm-started from a previous checkpoint, with rollbacks when a run failed, so the current best has been through roughly ten updates and runs without a cold start. A solid recipe is a pipeline that improves reliably (behaviour cloning, an RL loop with search, the value anchor, the decision heads); once it holds, test each piece for reliability and work back to the simplest recipe that consistently performs, and train a new model from scratch only once it is known to go the distance. *Record check before posting:* no second cold start of the pilot was found in the milestone record; the full-vis critic is a separate network; `d5-combat`'s init was not confirmed, and it is not in the current lineage. **Routed: model-size ablations join the from-scratch recipe-trimming stage** (after the recipe is settled), beside the format-scope direction (recipe first).
- **Kryptic's next DM questions (20:17, 20:38):** is the training on Commander decks built from the card pool (the user: yes; more cards wait until the model is stronger, and card and rule additions are basically supported now); and are the decks fixed or generated, and how many? **The user's reply (posted):** all fixed: 120 Duel Commander decklists from mtgtop8 tournament results, minus the currently illegal ones, leaving 113 decks and ≈ 6,300 possible pairings; each run uses a seeded pair schedule with five games per pairing; deckbuilding by the model comes later. *Record:* the pool manifest's `excluded` list (`data/pool/pool-cf2ca6ba.json`) holds the seven: six from mtgtop8 event 87370 that break the current DC banlist (Edgar Markov ×2 and Urza, Lord High Artificer as commanders; Back to Basics / Capture of Jingzhou / Temporal Manipulation / Time Warp; Price of Progress; Cavern of Souls), and one with two copies of Minamo, School at Water's Edge (a singleton violation). The schedule is `anvil/bridge/harness/pairs.py` (seeded shuffle passes, consecutive pairing).

### 10-22 → 10-23 follow-up: Dhraz's goldfishing fork, LordOfThePigs's effect model gen-2 (read 10-23 from the user's paste; nothing posted from here)

- **The user's throughput reply was posted 10-21 18:47** as recorded above.
- **Dhraz [TNM] (10-23 01:22–01:37):** a personal Forge fork, built with Claude, for automatic goldfishing. It makes performance improvements, fixes AI bugs, and runs a game in ≈ 0.85 s without a custom AI policy. PRs and a public fork are expected in a day or two. A standalone prototype script for one deck gave flood / screw rates and a turns-to-kill distribution; Forge's default AI scored much lower because of bugs and baked-in misplays, and his fixes bring it within ≈ 5% of the script. **MostCromulent:** read recent performance PRs for the maintainers' usual feedback; performance upstreaming is welcome if it fits Forge's architecture and causes no regressions; #contribution-questions for early feedback. *Our record:* two things to watch when his PRs land. (1) Overlap with our upstream queue: Tier 1.1 (talor's block-legality cache, waiting on the `AiCache` rebuild) and Tier 0.6 (the `canRegenerate` recursion) are the same class as "performance improvements and AI bug fixes". (2) Any merged AI fix changes the heuristic we read against. That is already scheduled as a boundary: upstream merges at the big run's close, not mid-run.
- **LordOfThePigs (10-23 08:58–10:22): effect model gen-2**, a transformer that learns what a card's abilities do. Five images (12–16); the write-up is `npiguet/price-predictor` `experiments/2026-09-18-effect-model-gen2-improvements-design.md` (read 10-23, first 100k of 119k characters).
  - **Architecture (image 12):** an ability encoder (transformer, 4 layers, width 256, pooled at [CLS]) reads one ability's Forge script tokens (word, role, number) and emits one vector `e` per ability line, at width 64, 128 or 256. The trunk (6 layers, width 256) reads one token per slot: [GLOBAL], [ACT] (the acting line's `e` plus X, targets, modes), two [PLAYER] slots, and a block per object ([CARD] then the `e` of each spell or activated line it prints). Statics, triggers and replacements never get a slot; the model sees them only through their effects on the board. Heads: created objects, a verdict (can play, affordable, legal target, cost paid, trigger fired), and per-entity outcomes (died or moved, damage, P/T, counters, keywords, life, cards drawn, legal target, may attack / block). Training-only extras: an MLM head on the encoder, Gaussian noise on `e`, and heads that must read amounts, API type and parameter keys from `e` alone. 9.8M parameters, a few ms per forward pass.
  - **Data:** Forge AI-vs-AI sealed games, one record per event (the board before and what changed), over all MTG cards minus a held-out set. Gen-2 adds off-policy games (random actions at half the decisions in about one match in four) and "lethality copies" (real damage records with damage and toughness redrawn, labelled by the rule; ≈ 2% of each epoch).
  - **Results:**
    - Damage-spell lethality (image 13): without copies the model does not compare damage with toughness (error 0.372 at width 64); with them the boundary lands near the rule, softly (best 0.141, B256 last). Combat death grids (image 14, B64 last) follow the staircase, soft near the diagonal.
    - Keywords (image 15, share of the rule's change produced): indestructible ≈ 1.0 on every checkpoint; deathtouch 0.5–0.95; double strike's second hit 0.1–0.85, unstable across checkpoints; **first strike ≈ 0 for both attacker and blocker**, because a collector bug dropped the first-strike damage step from the corpus.
    - Gate 2, direction agreement (image 16, bar 70%): lifelink and indestructible ≈ 98–100%, trample ≈ 87–96%, first strike 70–93%, deathtouch 77–90%, infect 68–82%, double strike 44–85% (wider than sampling noise).
    - No width wins every measure. Validation loss and the probes disagree on the best checkpoint, so gen-3 will select by probes.
  - **His next steps:** fix the collector / label defects, add inputs (day / night, initiative, dungeons) and targets, rebalance the training set per rule so rare rules get learned, then hand the model to a game-playing agent once it predicts every outcome. khaliostr asked the decision time: one forward pass, answering every board question at once.
  - *Our read:*
    - **This is a candidate replacement for our ability representation.** Our ability table (`abil-cf2ca6ba-b4s-qwen3`, ADR-0105) embeds ability text with a frozen Qwen3 model. His `e` is trained on what the script *does* in Forge, from the same Forge scripts our pool uses, so the vocabulary lines up. A swap is an input change: a new era, a refit of every surface, and only worth it if a read shows the current table is a binding constraint. M6's verdict (ADR-0049) was that representation was not the bottleneck at that era, and nothing since has reopened it.
    - **His read-out ladder is a method we lack.** Rung 1w swaps each `e` for a fixed random vector of the same width. That isolates what the embedding contributes beyond being a distinct per-ability ID. The same probe on our Qwen3 table would answer whether our ability vectors carry effect information or only identity. A cheap exploratory read after the big run.
    - **Limits for our use:** statics, triggers and replacements are not encoded, and first strike was not learned (a data bug, which he names). No license is stated in the part read, and publication of the checkpoints is unclear. Using his weights would need both.
    - **Routed: after the big run**, beside the gorge item: (1) the random-vector rung on our ability table (exploratory); (2) a look at `e` as an ability-table source once his license and checkpoints are clear. Neither touches the running loop.
- **Reported in #general (relayed by the user 10-23, not read directly):** a multiplayer heuristic bug, where the AI evaluates only one opponent when deciding whether to cast a board wipe. *Our read:* no effect on our games, because 1v1 Commander has exactly one opponent. Two things to keep: (1) an upstream fix may restructure the board-wipe evaluation so it touches the 1v1 path too; that lands inside the upstream merge already scheduled at the big run's close, and the forkcheck at that merge would show it; (2) it is a data point for multiplayer scope later: the stock heuristic's multiplayer reasoning is weaker than its duel reasoning, so a multiplayer reference opponent would need its own audit.

### 10-23 → 10-24 follow-up: LordOfThePigs's benchmark, two throughput tips (GC, forced-pass skip), Dhraz's first PR (read 10-24 from the user's paste; nothing posted from here)

- **LordOfThePigs's effect-model benchmark (image 17; RTX 3060 Ti, 16-thread 5950X, fp32, forward only):** the ability encoder on a 56-token ability (the corpus median) takes 2.0 ms on GPU for one item (0.08 ms each in a batch of 64) and 1.9 ms on CPU (0.58 ms batched). Trunk + heads on a 61-slot state takes 3.2 ms on GPU (0.14 ms batched) and 3.5 ms on CPU (1.1 ms batched). khaliostr: Forge can take a second or two per decision on large boards; this could drive an opponent through WASM / WebGPU. Fuzz: inference is usually the cheapest part, and phones accelerate it. **LordOfThePigs:** it is not a playing AI. It answers "how does the state change when this resolves", "who can block", "who dies in this combat" and "what are the legal moves". He trains it separately because learning the rules and how to play well at once seems harder than either. *Our record:* the opposite split from ours by design. Anvil never learns legality: the engine enumerates the options and adjudicates every claim (invariants 1 and 5), and the policy learns rules only as far as outcomes reward them. His model's natural place for us is as a source of ability vectors or an auxiliary pre-training target (the 10-23 routed item), not as a legality oracle.
- **WalnutBoat (#contribution-questions, 10-23 03:14):** G1 garbage collection took 27–42% of CPU in his Forge simulations; **ParallelGC played identical games ≈ 25–30% cheaper.** *Ours:* worker JVMs run the default collector (G1 on JDK 26) with `-XX:ActiveProcessorCount=2`, a 2 GB heap and `-XX:+ExitOnOutOfMemoryError` (`anvil/bridge/harness/orchestrator.py`). Trying ParallelGC needs no code change (`ANVIL_EXTRA_JVM_OPTS=-XX:+UseParallelGC`). It is a candidate free throughput win. A collector change should be behaviour-identical, but the proof is empirical (ADR-0025): a forkcheck on the same seeds, then a timed A/B on a quiet box. **Routed to the segment-3 boundary.**
- **Kryptic (DM, 10-23 15:02): skip the model call when the only legal action is pass.** His generation went 3,000–3,500 → 5,000–5,500 g/h with decisions essentially unchanged. *Ours, read in the fork 10-24:* the natural bridged priority path in `PlayerControllerAnvil.chooseSpellAbilityToPlayInner` does **not** short-circuit an empty option list. It builds the labels `["pass"]`, records the observation (`Obs.decPriority`) and asks the server (`bridge.priorityCastPlan`). Only the forced / sequence directives return early on empty options. Passes are 65% of bridged priority decisions (iteration 137's census: 508,920 of 782,332), so the zero-option share is likely large, though it is not counted yet. Three things to settle before it serves:
  - **Training:** the windows still need recording as forced steps (one option, log-prob 0, ρ = 1) so V-trace's value targets keep their states. Only the server round-trip is dropped.
  - **Serving RNG:** if the sampled server draws from one stream per request, skipping requests shifts every later draw. That is a trajectory change, not a rules change; a forkcheck on the BC ckpt would pass and the loop's games would still differ.
  - **The count:** the zero-option share of bridged priority windows on an existing store, read under a memory cap, prices the change before it is built.
  **Routed (the user, 10-24): after the big run closes** — not behaviour-neutral here: the turn-plan and schedule carries make a skipped first-of-turn window change the turn (running record 10-24). The GC A/B alone goes to the segment-3 boundary.
- **Dhraz's first PR, [Card-Forge/forge#12394](https://github.com/Card-Forge/forge/pull/12394) (open):** `ComputerUtil.handlePlayingSpellAbility` freezes the stack before paying and never unfreezes it when the payment fails. Everything the AI plays afterwards lands on a frozen stack, activation counts stop moving, and a planeswalker can activate the same loyalty ability until the 999-loop guard (his Jace, Multiverse Architect +1 fired ≈ 1,000 times and decked the table). The fix unfreezes as `PlaySpellAbility` does for a human. *Our record:* this path is live in our games. Every heuristic seat plays through it, and our failed-payment classes reach it: King T'Challa's phantom cast (the payment fails and strands the card), ADR-0005's late-payability singles, and his filter-land / Signet chains (our pool has Signets and filter lands). It is a candidate cause for some of our draw-clock hits and runaway games. When it merges it changes the heuristic, which lands at the scheduled upstream merge. Worth a census before then: games in our stores with a failed AI payment followed by repeated activations of one ability in one turn. MostCromulent on Dhraz's mana-chaining follow-up: the payment solver is a hot path, so profile any change over varied decks.
- **Dhraz (10-23, #contribution-questions):** his goldfisher runs ≈ 1,000 games in ≈ 60 s on his fork (all-land opponent). It is a seeded, parallel, metric-rich wrapper over the CLI headless matches, with card-swap experiments on fixed seeds. That is the same shape as our harness at a smaller scope.

### 10-25 → 10-26 follow-up: the learned-rules debate (dama, LordOfThePigs, Kryptic); dev mode and puzzles (read 10-26 from the user's paste; nothing posted from here)

- **dama (10-26 01:31):** if it takes many contributors years to get an engine's rules mostly right, putting faith in a derived model is a fool's errand. **LordOfThePigs (03:41):** a transformer that plays needs an intuitive understanding of what each card does, or it cannot evaluate moves. Learning to play without it is far harder, because rules, timing and tactics are learned at once. Imitation inherits the teacher's blind spots (rules the engine's AI cannot use well, options the teacher never takes). His embeddings need not be perfect and are not meant to replace the engine. **Kryptic (08:34):** it resembles MuZero's model-based RL, except his model is trained to get the actual resulting state right, where MuZero's only has to serve search and value.
- *Our position, which sits between the two:*
  - **dama's point is invariant 1.** The engine adjudicates every claim. Our search runs on real Forge copies, not a learned dynamics model, so no derived rules model is trusted to say what is legal or what happens.
  - **LordOfThePigs's point holds for evaluation.** The policy and value still need an implicit sense of what cards do. We get it from text embeddings as a warm start plus RL experience (routed 10-23: a learned in-model encoder, and his random-vector check).
  - **His imitation critique is why the recipe leaves BC behind.** BC is the warm start; the RL loop with search explores options the teacher never takes. Brave the Elements in Kryptic's masked run is the cleanest example.
  - **Kryptic's MuZero framing:** his model is a supervised world model. Ours has no learned dynamics at all; Forge is the model.
- **#contribution-questions:** Dhraz opened his filter-chaining work as a PR against MostCromulent's fork (#12357's branch) until that merges. jonatas_abreu proposed a sandbox / scenario mode; monky640 and friarsol pointed to dev mode (add cards, change state, save / load state) and Fuzz to Puzzles. Nothing for us.
- **Asked by the user 10-26: does Forge already track win rates or goldfish a deck?** From the fork's source (upstream 09-16):
  - **Results are kept per game, in memory.** `GameOutcome` and `PlayerStatistics` hold the winner, turns played, opening hand size and mulligans.
  - **Persistent records exist only inside modes:** Quest stats, Gauntlet, Planar Conquest records, Adventure's `PlayerStatistic`, limited win / lose, achievements.
  - **No cross-game win-rate ledger for ordinary constructed matches.** The CLI `sim` prints one "Game Result: Game N ended in X ms. P has won!" line per game to stdout, with no tally and no file.
  - **No goldfish or mana-probability tool.** The deck editor's Statistics panel counts card types, colours and mana values with percentages. Its Probabilities panel is a shuffled sample order ("SAMPLE HAND"); the per-card percentage calculation is commented out in `CProbabilities`.
  - Dhraz's goldfisher would be the first. It is also a natural Mentor / Tutor-side product: our stores already hold mana-by-turn and per-deck results for every game played.

### 10-26 → 10-30 follow-up: relation-aware attention, the results post, khaliostr's WASM ask, TBSTeun's LLM-seat update (read 10-31 from the user's paste; the user posted the khaliostr reply 10-30)

- **dama (10-27 18:40):** a learned card understanding is worth exploring when the card set is unknown. Dama had assumed most actions could be explored by search, but where to search and how to value a line still look like voodoo. *Ours:* that is the split between the policy's prior (where to search) and the value head (how to value a line). ADR-0118 and ADR-0124 are our record of how hard the second half is.
- **The user's results post (10-30 11:14; facts checked first, running record 10-30):** ≈ 60% against the stock heuristic over 2,000-game reads, Commander only, ~115 DC decks / ~1,700 cards, Kryptic's Constructed runs, ≈ 100 MB quantized, difficulty tuning later with human play data. LordOfThePigs and the user agreed that CPU inference at this size is fast.
- **LordOfThePigs (10-30 11:50): relation-aware attention.** He plans a trainable vector per relation type (targets, blocks, attacks, attached_to, …) added at attention time between the two entities in each relation. That covers multiple blockers, anthems, banding and mutate. Noted; nothing routed.
- **khaliostr (10-30 14:05):** "let us know when it's ready", manabrew would like to serve Anvil through WASM. *The assessment (10-30):*
  - **Running the net is the easy part.** 76M parameters, ≈ 80–100 MB int8, ONNX into onnxruntime-web. The 09-21 estimate of 50–150 ms per forward was made at 45M and needs re-measuring at the current size.
  - **The glue is the work.** The fork's bridge controller (the options, host rows, per-option target unions, history) would build into forge-wasm, which is Java Forge. The Python featurizer is the train/serve skew boundary and needs a JS port with golden-vector parity tests. The turn-plan and schedule carries are per-game, per-seat state the host must keep.
  - **Card coverage:** the model knows only the 1,701-card pool. Other cards can be embedded offline from their text, but nothing measures how well it plays them.
  - **Search is not needed to serve.** Network-alone is the strength of record; lookahead adds ≈ 1.7pp and needs state forking.
- *The reply, posted by the user 10-30 16:58:* doable in principle, but Anvil has never been served even in standard Forge (headless only, a limited pool). Should manabrew wait for comprehensive card / format support or try sooner? The main glue is porting the featurizer to JS. Can forge-wasm take a custom PlayerController, or does everything go through the protocol? After the big run: the support infrastructure, the ONNX export and quantization. **Open: khaliostr's answer.** If forge-wasm takes a custom controller, the integration is mostly a build job. If not, it needs a protocol adapter, which reopens the 09-10 call (Anvil stays on Forge's controller, not the manabrew protocol). **Routed by name to the big run's closeout scoping**, together with fork H's export (one ONNX graph, two runtimes).
- **TBSTeun (10-30 19:51 → 22:19): the LLM-seat update** (not yet in his public fork; he plans to push it within days):
  - The public fork still leaves much to the heuristic: targets, mana tapping, X costs, "choose one or more" modes.
  - Long-game context management was costing both money and play quality. He has added an OpenAI-compatible API path and a pi-harness consumer beside opencode. An MCP serves comprehensive-rules, card and ruling lookups (pi harness only).
  - **Intelligence tiers:** five model / effort settings, chosen per situation either by a free math rule or by a fast "system one" model.
  - **Forge-agreement stats** (≈ 500 AI-vs-AI games, split between 4-player Commander and 2-player Constructed, every decision put to both the LLM and Forge's AI): tier 1 (Haiku 5.5) agrees with Forge 47% of the time, tiers 2–3 ≈ 44%, tiers 4–5 ≈ 64%. He plans to route to Forge's AI when agreement can be predicted. For now he assumes a disagreement means the LLM is better, and plans to benchmark that later.
  - **Decision chains with breakpoints:** one response queues a sequence of actions plus the events that should return priority (a counter on a key spell, declare attackers). He calls it his biggest cost and latency saver.
  - **The prompt is front-loaded with computed facts** (lethal action combinations under the reachable mana, for example). He finds a 30k-token prompt cheaper than a 5k one that leaves the model to work things out.
  - **Distillation next:** about 100 logged games, then a first attempt at a model that runs on a gaming-laptop GPU; he publishes if it is promising.
  - On reading the thread: our approach "should be a major cost saver" for him. He would like to benchmark every AI system in the community and build a router that picks the best one for each game state. Any model that runs on MLX in ≤ 48 GB can go on his Mac.
- **Hanmac (21:37):** DrawAi already uses Sign in Blood as burn when the life loss is lethal. TBSTeun's prompt lists every lethal combination, so it covers that case. **Hanmac (22:09):** the AI should know the format's likely cards ("two untapped Islands smells like Counterspell"). TBSTeun plans a store of "unexpected situation" notes, mined into injected memories per format, and expects them to help cheap models more than strong ones.
- *Our record:*
  - **Agreement is not strength.** His 44–64% is the right instrument to start a router with, but the open half is whether the disagreements are better. That needs paired games with the router on and off, the shape of our paired reads (standing rules, reads). A route to Forge's AI on predicted agreement is also a heuristic fallback, which our own default keeps out of the model's decisions.
  - **The benchmark-across-systems idea needs one harness.** Every system that plays through a Forge `PlayerController` can meet in the same seeded matches. Our model at 76M fits his Mac trivially, but serving it needs the fork's controller and featurizer, the same glue as khaliostr's ask, so it waits on the same post-run export.
  - **Hanmac's format prior:** our model has no explicit card-probability input for the opponent. In a fixed pool it can only pick up such priors implicitly from the games it plays.
- **The user's question to TBSTeun (posted 10-31):** has he checked the win rate after the decisions where the LLM and
  the heuristic disagree? Fork the game at the decision and let the heuristic finish both branches. That undersells LLM
  plays the heuristic cannot follow up on, but costs no LLM calls after the fork.
- **TBSTeun's answer (10-31):**
  - In his AI-vs-AI setup a valid fork means heuristic vs LLM after the fork, which is expensive. He will do it once he
    has a fine-tuned, purpose-built forge-llm model, letting his laptop generate games for days; perhaps a month out.
  - He knows Forge's AI forks game state in some cases but found the code very complex; his coding agents broke it when
    he tried memory and CPU optimisations there a year ago. He would like guidance, and named the user as the
    collaborator for it "when I have something ready".
  - The heuristic may make more good decisions in isolation, but it does not reliably beat his system on win rate. His
    three ways to split the load: route to the LLM when cards Forge's AI misreads are in context; let an LLM-written
    game plan set weights the heuristic plays by (he does not know whether the heuristic allows it); or detect when the
    game plan matters and route those spots to the LLM, the arithmetic ones to Forge's AI.
  - He now suspects it is built the wrong way round: Forge's AI should decide when to call the LLM.
- *Our record (read in the fork 10-31):*
  - **The default AI never forks.** Copies come from `GameCopier` (a full copy into a new `Game`), driven by
    `GameSimulator`. Only the opt-in simulation profiles use it: the full simulation AI (`SpellAbilityPicker`) and the
    hybrid mode, where `AiController.saSideEffects` asks `OnePlaySafetyChecker` to simulate one play and reject it if the
    evaluated score drops. Anvil's search copies through the same `GameCopier`. Our known failures there are token
    mapping (`GameCopier.find`, the 10-03 baseline reads); forkcheck is how we trust it.
  - **His second idea maps onto the AI profiles.** `forge-gui/res/ai/` holds four profiles (Default, Cautious,
    Reckless, Experimental) of ≈ 120 `AiProps` knobs each (`PLAY_AGGRO`, `MIN_SPELL_CMC_TO_COUNTER`, …). An LLM choosing
    or editing a profile per deck needs no engine change.
  - **His "Forge's AI decides when to call the LLM" is what #12180 exposes.** The AI decision log
    ([Card-Forge/forge#12180](https://github.com/Card-Forge/forge/pull/12180), open) records each candidate play's
    rating and `AiPlayDecision` reason code, which is the signal for "the heuristic is unsure or refused for a weak
    reason".
- *The user's reply, posted 10-31:* happy to help with forking. As far as the user knows, Forge's AI forks only in
  the experimental Hybrid and Simulation modes, which may not be fully maintained, and both use `GameCopier`, the copier
  Anvil's search runs on. An LLM game plan could rebias the heuristic through generated AI profiles, retuned per deck
  or per matchup. Letting the heuristic call the LLM when needed makes sense, and #12180's logging may show when the
  heuristic is on shaky ground. Heuristic-vs-heuristic rollouts from the fork are still worth running: they understate
  the LLM's plans but show whether its positions are generically stronger. **Open: forking guidance when TBSTeun has
  his fine-tuned model (≈ a month out).**
- **TBSTeun (11-01):** the plan is to tune the heuristic's knobs from a natural-language game plan before the game
  starts, then let the heuristic decide when to hand back to the LLM. `GameCopier` is what he tried to optimise a year
  ago. He asked how well the custom AI profiles are documented.
- *Our record (read in the fork 11-01):* the comments in `forge-gui/res/ai/Default.ai` are the only documentation
  (≈ 174 comment lines over 121 settings); the other profiles mostly override its keys. `AiProps.java` lists keys and
  defaults with almost no comments, and `docs/AI.md` does not mention profiles. `AiProfileUtil.loadAllProfiles` reads
  every `.ai` file in the folder once at startup, and each AI lobby player carries its own profile; missing keys fall
  back to the enum defaults. The knobs are mostly tactical (trades, trade blocks, holding tricks, counterspell
  thresholds, mulligans), and many are random chances. A game plan can steer them only in broad strokes.
- *The user's reply, posted 11-01:* the profiles are commented rather than documented. Read `Default.ai`, then search
  for where each knob is read. They are mostly tactical options and probability weights, not mode toggles. Whether a
  per-deck tuned profile lifts the win rate would still be interesting to see.

### 10-30 → 10-31 `#ai-dumb-not-cheating`: Senji's self-updating AI scripts, the "true AI" objections, does Forge look ahead (read 10-31 from the user's paste; nothing posted from here)

Recorded for the perspectives, not for anything routed. Most of it talks past what anyone would seriously put in
Forge: no developer is going to let an LLM rewrite the AI with no human review, ship one bot per deck or bundle a local
LLM as an opponent. That is presumably why the developers have mostly let the thread run.

- **The opening (10-30 03:49 → 06:02):** Senji (not a programmer) asked why Forge scripts its AI instead of
  using "true AI". Senji's brother built one for his own MTG game that learns fast, takes player reports and fixes most
  mistakes on its own. **MostCromulent:** then the brother should submit it to Forge, but it is surely not that simple;
  `#ai-plotting` has a whole thread on the problem and it is not solved. Senji: the brother might, if Forge's
  developers shared how they make so many varied decks (his game has few). friarsol: "...".
- **The "true AI" objections (10-30):** Ducky: it would raise the system requirements and make the game less
  accessible. VigilantSera: the processing cost alone makes it infeasible, and an AI that is not the best player is a
  feature. **Lowjohn (22:24), the long form:** LLMs are expensive and bad at this task, a decent one adds hundreds of
  gigabytes to the download and runs out of reach of many devices, and the licences (Java, Forge, the model) forbid
  it. An LLM trained on Forge's card scripting could write new scripts, but LLMs churn rather than patch, so every fix
  brings new bugs.
- **Senji (13:39):** not a bot. Senji means an AI that rewrites and updates the AI script after playing people or
  reading bug-report comments. **monky640 (14:08):** there is no per-deck AI; Forge plays from general rules and card
  tags. tranquilwalkofpeace: people here build decks because building decks is fun.
- **galoomba (10-31 09:11): does Forge's AI look ahead or simulate?** monky640: not that he knows of. It has checks
  (an attack that leaves it exposed, whether a board wipe is good value) but does not save cards for later. Hanmac:
  rare special cases such as Sign in Blood used as burn. Lowjohn: sometimes not even that. It will kill itself with
  Reanimate, or sacrifice a creature to Phyrexian Tower to cast a spell that targets it or equip it.
- *Our record:*
  - **The objections are aimed at LLM opponents, and Anvil is not one.** It is a 76M-parameter policy network,
    ≈ 100 MB quantized, with millisecond-scale CPU inference. Nothing in it is an LLM at play time (the card-text
    embeddings are computed offline). The size and hardware objections do not carry over. The accessibility one does in
    a weaker form: a bundled model still adds download size and per-decision compute.
  - **VigilantSera's point is the difficulty-tuning item:** a shipped network needs strength settings, which the
    user's 10-30 post already promises (later, with human play data).
  - **The licence claim is wrong for Anvil.** It is GPL-aligned and built to go back into Forge; weights trained from
    our own self-play carry no third-party model licence.
  - **galoomba's question has a fuller answer than the thread gave.** The default AI profile does no game-tree search,
    but Forge does have an opt-in simulation AI (the AI profile's simulation setting) built on `GameCopier`. Hanmac
    told the channel in January that it is rarely used. Our 10-03 baseline reads found the full simulation AI cannot run
    on our pool at all (`GameCopier.find` mapping failures), and the hybrid probe played 48 games at 0.458 ± 0.072 at
    1.4× the heuristic's time per window. Anvil's own lookahead is one-roll search over real Forge copies.
  - **Lowjohn's Reanimate and Phyrexian Tower examples** are the self-harm class the engine allows and a learned policy
    has to learn not to do. Self-play outcomes punish them directly. **The Phyrexian Tower half is not ground truth:**
    the user recalls a recent upstream patch that flipped the heuristic from sacrificing anything to the Tower to never
    sacrificing (unverified here; check at the next upstream merge before citing either behaviour).

### 11-01 → 11-15 follow-up: the Chaos Warp suspicion, flat Monte Carlo in Forge's AI, LordOfThePigs's rule corpus (read 11-16 from the user's paste and two images; nothing posted from here)

- **Correction to the 10-31 and 11-01 entries.** They said Forge's AI forks the game only in the opt-in Hybrid and
  Simulation modes. That was true of our 09-16 engine, but not of upstream master. kevlahnota added flat Monte Carlo
  on top of the heuristic AI on 10-24 ([Card-Forge/forge#12308](https://github.com/Card-Forge/forge/pull/12308)).
  On master it is on by default: `FLAT_MC_ENABLED=true` in `Default.ai`, and the match preference
  `MATCH_AI_FLAT_MONTE_CARLO` defaults to true. The user's posted 11-01 reply to TBSTeun carries the older picture.
- **Senji (11-01):** the AI cast Chaos Warp on Senji's only attacker, which had vigilance. It flipped into Sunblast
  Angel, which destroyed Senji's other attackers. Senji suspects the AI sees the library: 43 creatures in the deck,
  Senji has never seen the AI cast the card, and the same thing seemed to happen in Duels of the Planeswalkers.
  LordOfThePigs pointed Senji to `#ai-dumb-not-cheating`; Senji answered that the AI was too smart this time.
  dama: Forge's AI is straight heuristics with no clairvoyant mode. **kevlahnota (11-02):** it was plain heuristics
  until he added flat Monte Carlo on top.
- *Our record, read on upstream master `0f82b4f469`:* the rollouts do not see hidden cards. Each sample copies the
  game with `GameCopier`, and `HiddenInfoShuffler` then pools and re-deals every hand and library card the AI cannot
  see, keeping zone sizes. Cards it may see (its own hand, revealed cards) stay where they are. Chaos Warp's reveal is
  random in every rollout, so the Sunblast Angel flip was luck, not a read library.
- *Routed by name to the next upstream merge (the research fork's engine bump):* the stock opponent changes there.
  Every winrate we quote is against Forge's AI on the 09-16 engine, with no Monte Carlo. On a merged engine the
  default AI rolls out plays, so it is presumably stronger and certainly slower per decision. The merge must decide
  which opponent our reads use: the heuristic alone (the match preference off) to stay comparable within the era, or
  the new default as the baseline players actually meet. It is a boundary either way.
- **LordOfThePigs (11-02):** offered TBSTeun a file of per-card win rates from his Forge-vs-Forge games
  (`cards-win-rates.7z` on his Google Drive; not downloaded). He suggests it as a proxy for which cards Forge's AI
  understands: cards it never plays, and cards it tends to lose with. TBSTeun will look over the next couple of weeks.
- **dama (11-04), "draft targets!" (image):** a card-value table for a Star Trek set, ranking 291 cards with a 95%
  interval on each value. At the top are Sheoldred, the Apocalypse at 0.700 and Georgiou, Terran Emperor at 0.659; at
  the bottom are Kobayashi Maru Scenario at 0.375 and Isolinear Processor at 0.401. The method is not stated. dama is
  not sure how Sheoldred got into the set.
- **Hardware (11-05 → 11-07):** Fuzz plans to try local models on a laptop with an NVIDIA RTX Spark N1X (a 6,144-core
  Blackwell GPU; photo posted). TRT found the touchpad too large.
- **LordOfThePigs (11-15): building the corpus is the hard part, not training.** No base rule of Magic is without
  exceptions. He has gone through the bullets of the comprehensive rules and written a detector for each one: does
  this board state show the rule in action? That yields positive and counter-examples, such as a deathtouch blocker
  killing an attacker and doing nothing to an indestructible one. His Forge instrumentation captures full board
  states at three moments:
  - right after a play is chosen, before it is cast: the costs paid, and which targets are legal and which are not;
  - right before it resolves, plus every event Forge fires until it has: damage, life changes, counters, destructions;
  - at each combat step: legal attackers, legal targets per attacker, legal blockers per attacker, who damages whom,
    and who survives.

  He keeps finding bugs in his data but feels close.
- *Our record:* his capture points are the same three our fork records: the decision window, resolution, and
  combat. We record them as decision labels and store frames for the policy, not as per-rule examples. A rule-tagged
  corpus like his would make a sharp probe set for our encoder (does the trunk separate the deathtouch case from the
  indestructible one?). Noted, not routed.

### 11-18 → 11-29 `#contribution-questions`: the public lobby proposal (Viti, [Card-Forge/forge#13115](https://github.com/Card-Forge/forge/pull/13115)), manabrew's relay, jake's four-player GUI (read 11-29 from the user's paste and three images; the user posted once, 11-18; the draft below is the user's to post)

- **Verdict.** Nothing here touches the research track. One thread matters to the playable fork and to our multiplayer
  security record: Forge is about to gain a public game directory, and the trust model in
  [multiplayer-hardening.md](multiplayer-hardening.md) was accepted upstream on the stated ground that no global lobby
  exists.
- **The user (11-18 17:24):** announced [#12949](https://github.com/Card-Forge/forge/pull/12949), the cast-payoff
  crash fix. Nobody replied in the channel. It merged the same evening.
- **Rogue Commander is merged (11-20).** MostCromulent congratulated VelociRapstar; cora is waiting to play it. The
  follow-ups landed through 11-27: the mobile port (#13023, 128 files), a cleanup of duplicated client logic (#13085),
  card script fixes (#13045) and a free first mulligan (#13102). *Ours:* a new game mode arrives with the playable
  fork's next upstream sync. All of it postdates the research pin's engine (upstream 11-18).
- **NOONECOPYME (11-21):** asked whether anyone is working on multiplayer for adventure mode. MostCromulent linked two
  earlier threads. Nothing for us.
- **Viti (11-27 08:17), Forge Lobby.** A web directory of open Forge multiplayer games (`forge-lobby.pages.dev`,
  Cloudflare Pages Functions with a D1 database), integrated into his fork (`Vitigoose/forge`) on desktop and Android.
  He asked whether an official build could carry it.
  - **It is a directory, not a relay.** The host runs the game in their own Forge and opts in to listing it. Forge
    posts the room (name, format, language, capacity, occupied seats, address, port, version) and gets back an id and
    a token. It patches the listing when the lobby changes and every 60 seconds, and deletes it when hosting stops. A
    listing that stops refreshing expires. A joining player gets the address from the directory and connects straight
    to the host over Forge's existing netplay. No game traffic passes through the service.
  - **Snoops (10:48):** not sure Forge wants to rely on external services; asked MostCromulent to look.
    **Snoops (11:01),** when Viti offered to take it to DMs: keep it in the channel so the core devs can follow.
  - **MostCromulent (11-27 → 11-28) set the seam.** Forge should not embed a dependency on one privately hosted
    service. Forge ships the client support and a generic, documented API; the player picks the directory by URL;
    pods, clubs or Viti run the services. Forge itself will host nothing. "Preferred lobbies will emerge naturally from
    community."
  - **Jetz (11-28 12:20):** matchmaking and master servers bring moderation: names, chat, cheating, attacks. Policing
    that is a headache and so is not policing it. MostCromulent: less of a concern if Forge hosts nothing and users
    opt in to a community service. Jetz: the security angle still concerns him, "but only so much we can do about
    that."
  - **Fuzz (11-28):** a Discord integration might have worked too. Later: letting anyone run a list server is the
    right design, and the ability to choose the master server is what should ship.
  - **UI (11-28).** Viti posted videos; MostCromulent found the nested dialogs clunky. Viti's second pass is one
    dialog, "Publish to a room directory" (image 2): host, format, players and port are filled from the lobby, and the
    host types the directory URL, a public address and a language. MostCromulent asked for the name "Public lobby"
    and a description field ("Bracket 3 commander, 2 players needed"). Posting should need no trip to the web form
    (image 3), since the lobby knows its own format and capacity. His sketch (image 1) puts publishing on the host's
    lobby page beside "Server URL".
  - **The draft PR (#13115, opened 11-28 18:34).** MostCromulent posted a Claude first-pass review and his own notes
    on the PR that night. The review asked for five fixes: language sent as Spanish display words, not codes; the
    directory logic written once per platform, where it belongs in `forge-gui` with `FServerManager` owning the
    listing; a malformed response that kills the browse button until restart; `PATCH` failing on desktop Java's
    `HttpURLConnection`; the Spanish copy of the guide.
  - **khaliostr and Anacleto (11-29), manabrew.** They are building public rooms too, on a small self-hostable relay
    that holds the lobby and the identity (each relay its own community today; federation is an idea). They asked for
    an optional client identifier in the room metadata, so several clients can share one directory and filter for
    rooms they can join. MostCromulent agreed, and wants the API shape settled now. Cross-play between apps is a
    separate and much larger question; the start is walled gardens. Anacleto (`JacopoMadaluni` on GitHub) posted the
    relay's contract on the PR: the same calls at `relay.manabrew.app/api/v1/rooms` plus `client: "forge"`, updates by
    `PUT`, listings expiring after five minutes. **Anacleto (04:52): "Do you guys have any concerns about malicious
    hosts?"** Nobody has answered.
  - **Viti's update (11-29 11:08).** The networking logic is shared between desktop and mobile. The public lobby is
    part of Join a Game. Hosts have a Publish button and can see that they are listed. Forge sends `client: "forge"`
    and browses with `?client=forge`. **New: a lobby catalog**, an API that lists directories by name and URL and
    fills Forge's picker; reading is public and editing needs authentication. It holds three test entries (Forge
    Lobby, Manabrew, a dummy). His request to Manabrew returned 502; Anacleto deploys the endpoints tonight.
    MostCromulent will open a tidy-up PR against Viti's branch.
- **jake (11-29 09:06):** found Forge's UX poor for four-player Commander and built a new desktop GUI that extends
  `GuiDesktop`, toggled from the old one, with no change to the core. He wrote it largely with Claude, said so, and
  asked whether so large a change is welcome. No reply yet. *Ours:* four-player Commander is the second track of the
  format direction decided 11-16, and the playable fork is desktop-first. Worth a look when he publishes a branch;
  nothing is public yet.

*Our record, read on the PR's diff at its 11-29 18:55 UTC head:*

- **The catalog puts the fixed dependency back.** `ForgeLobbyDirectoryService` holds
  `REGISTRY = https://forge-lobby.pages.dev/api/v1/lobbies` as a constant. Forge fetches it when the player opens
  browse or publish, before any directory is chosen, and prefills the URL field with the catalog's first entry. The
  first review's finding that "Forge contacts nothing until the user enters a directory URL" no longer holds. Who is
  listed, and who is first, is decided by whoever holds that one service's admin password. That is the dependency
  MostCromulent's seam was drawn to avoid, moved up one level. The agnostic shape is a catalog URL that is itself a
  preference, blank by default, or a list shipped in a Forge resource file and changed by PR.
- **The security record applies in full, and one upstream decision rested on there being no lobby.** Our 07-26 → 07-30
  track ([multiplayer-hardening.md](multiplayer-hardening.md)) left three properties in place by upstream's choice.
  The host is not a referee: a modified client's answers are applied. There is no transport security. A disconnected
  seat can be reclaimed by anyone who knows the username, and the maintainer's reason for keeping that was "given
  that we don't even have any global lobby." A public listing shows the host's name, address and port to strangers,
  and every player in the room sees every other's name. The merged fixes (the deserialization allowlist, lobby slot
  authorization, connection caps and text escaping) are what make a listed host defensible at all. Our chat rate
  limit, [#11457](https://github.com/Card-Forge/forge/pull/11457), has been open since July and matters more for a
  listed host than for a private one.
- **Malicious hosts, Anacleto's question.** The allowlist sits inside `CObjectInputStream`, which both directions
  use, so a joining client is covered against a hostile host's payloads as a host is against a client's. What a
  client is not protected from is a host that cheats (it runs the game) or reads its deck (it must). A listing's
  `version` field is display text; nothing checks that host and client run compatible builds before the connect.
- **Routed by name: the playable fork's upstream sync that carries #13115.** Decide there whether the release ships
  the feature as upstream does. If the catalog constant survives review, the playable build contacts a third party's
  service from the Join screen, which the release notes must say. The hosting notes in
  [playable-fork-worklist.md](playable-fork-worklist.md) (UPnP, the forwarded port) apply to any listed game.
- **Not recorded:** image 3 shows a real address in the web form's connection field. It is left out of this file.

### Draft reply (11-29; the user posts; nothing posted from here)

To Anacleto and Jetz (#contribution-questions, malicious hosts and the security angle), with a note for Viti:

> On malicious hosts and the security side, since I did the multiplayer hardening pass in July: the wire is in
> decent shape for this. Deserialization is allowlisted in both directions, so a hostile host can't do more to a
> joining client than a hostile client can do to a host, and there are connection caps and a login deadline on the
> host side. What a public list changes is who shows up. Three things were left as they are because games were
> assumed to be among friends: the host applies a client's answers without checking them (a modified client can
> cheat), nothing is encrypted, and a disconnected seat can be taken over by anyone who types the same username.
> That last one is worth another look now. It was kept specifically because Forge had no global lobby, and a listed
> game shows names to strangers. A host-set room password would cover it and would also help with moderation. I
> still have the chat rate limit open as #11457 if that is useful here.
>
> One thing on the catalog, @Viti: the catalog address is a constant in `ForgeLobbyDirectoryService`, so Forge calls
> forge-lobby.pages.dev whenever someone opens browse or publish, before they have picked a directory, and the first
> entry fills in the URL. That brings back the single fixed service the configurable URL was meant to remove. Could
> the catalog URL be a setting that starts blank, or a list shipped with Forge that changes by PR?

### 11-23 → 11-25 `#ai-plotting`: LordOfThePigs on attributing state to its cause (read 11-29 from the user's paste; nothing posted from here)

- The paste opens with LordOfThePigs's 11-15 post, recorded in the entry above the lobby one.
- **TBSTeun (11-23):** still running games for his gameplay fine-tune, Modern and Commander only. He offered to record
  game-state progressions for LordOfThePigs.
- **LordOfThePigs (11-24): recording is not the problem; attribution is.** He needs each element of a state tied to
  the ability that caused it. This creature is +2/+2 because an aura gives +1/+1 and a lord gives another. This spell
  was countered by the Counterspell that just resolved. This blocker died because it blocked deathtouch. This
  Treasure left because it paid its own activation cost. After that comes balance: picking a similar number of
  examples of every case out of the mass of records. All of it is mixed with refactoring, "so that my agent stops
  drowning in its own previous slop."
- **Fuzz (11-25):** encouragement.
- *Our record, read on the pin's engine:* Forge already carries most of this attribution at the rules layer, not at
  the GUI events he may be listening to.
  - Zone changes, counters, destruction and countering pass the causing `SpellAbility` as `AbilityKey.Cause` on the
    trigger run parameters (102 uses in `forge-game`; `TriggerChangesZone` and `TriggerCountered` match on it as
    `ValidCause`). The `GameEvent` records are thinner: `GameEventCardDestroyed` has no fields and
    `GameEventCardSacrificed` carries only the card.
  - Power and toughness boosts sit in `Card.boostPT`, a table keyed by timestamp and static ability id, so each
    +1/+1 can be traced to the static ability that grants it.
  - Damage events name their source (`GameEventCardDamaged(card, source, amount, type)`).
- *Ours:* we record none of this. Our frames hold the state and the decision, not why a value is what it is. A
  causal layer is what Mentor's explanations would need (design §11). Noted, not routed. The pointer above would be
  a useful reply to him if the user wants to post one.

### 11-29 repo read: what LordOfThePigs's rule corpus checks (`npiguet/price-predictor`, `npiguet/forge` branch `effect-record-hooks`; skim of docs and file lists, no code run)

- **Correction to the entry above.** He does not listen to GUI events. He patches the engine: branch
  `effect-record-hooks` on his fork (162 commits ahead of upstream, 144 files) adds an `EffectRecordHook` in
  `forge-game`, an `AttributionScope`, and three new `AbilityKey`s, so each event names the clause that produced it.
  His connector probes for the patch at startup and stamps every record `patched` or `degraded`. The pointer to
  `AbilityKey.Cause` would tell him nothing new.
- **What is checked** (`rules/` in price-predictor; `README.md`, `STATUS.md`, `FINDINGS.md`):
  - The Comprehensive Rules are split into 410 units and 3,166 numbered rules. Each rule is triaged: mechanical
    1,422, definitional 775, out of scope 608 (multiplayer and casual variants), legality 226, decision 135.
  - **Only the engine's outcome is in scope; player decisions are not.** A scenario takes every choice as made and
    records what the engine then does.
  - 1,778 scenarios cover 359 units. Each has a setup, the decisions, and contrasting variants where one changed
    fact flips the outcome. Deathtouch (702.2b-1): Hill Giant blocked by Typhoid Rats, both die; swap the blocker
    for Mons's Goblin Raiders and the Giant lives. Agents wrote them and a second agent verified each file.
  - **No scenario has been played in Forge yet.** The expected outcomes are readings of the rules and of Forge's
    code. The later phases, not started per the README: per-rule detectors that count each pattern and its near miss
    in the self-play corpus; directed forks that wait for a matching live board and apply one variant's change;
    puzzle states for rules neither reaches. `forge-connector` already holds a directed-rule registry and 139
    detector requests.
  - Detectors run on his gen-2 records now. 669 records sit on the wrong side of a state-based rule (toughness 0,
    lethal damage, deathtouch, the legend rule, Auras, battles). Samples found no Forge departure; every case was a
    gap in his detector or collector. That is the "I keep finding bugs in my data."
- **Forge departures he confirmed by reading the code, all unpatched upstream:** a stolen card anted to its owner's
  zone with no owner check (407.4); `Card.setSuspected(true)` reporting success on an already suspected card
  (701.60d); `ConniveEffect` running the trigger on connive 0 (701.50e); haunt's dies trigger not firing for a
  haunted object that is no longer a creature (702.55b). Six other suspicions were ruled out.
- **Overlap with our upstream queue.** The same branch rewrites `GameCopier` into parts (`CardCopy`, `TriggerCopy`,
  `AbilityMapper`, `Counterparts`, a fidelity test split into eleven classes), with fixes dated through 11-28. Our
  queue holds three copier fixes (Tier 0.12), the copier's mana and prompt leak (Tier 0.13) and the open
  token-mapping failure. *Routed by name: before the next copier PR leaves `../forge-upstream`,* read his branch for
  the same defects, and ask him whether he means to upstream it. Two parallel copier rewrites would collide in
  review.

### 11-29 comparison: LordOfThePigs's `GameCopier` rewrite against our queued copier fixes (`npiguet/forge` `effect-record-hooks` at `ea80769`, read in source; nothing built or run)

- **Verdict.** His branch covers everything in Tier 0.12 and Tier 0.13, by a rewrite and not by our patches. It does
  not cover the departed-player skips. It has no upstream PR; his only one is #9546 from January (Jumpstart packs).
- **Size and base.** The copier is now nine classes in `forge.ai.simulation` (`GameCopier` 720 lines, `CardCopy` 590,
  `AbilityMapper` 503, `AbilityBinder` 435, `Counterparts` 427, `TriggerCopy`, `CardFaces`, `CardLinks`,
  `GameCommandCopier`), with twenty `GameCopier*Test` classes. The branch is 1,650 commits behind upstream master.

| Our item | His branch |
|---|---|
| 0.12: an effect card's copy loses its replacement effects and triggers | Covered. `CardFaces` copies triggers and replacement effects per face; `CardCopy.rebindTraitStates` rebinds them and their overriding abilities; `GameCopierEffectCardTest` |
| 0.12: every copied card "entered this turn" | Covered. `CardCopy` sets `turnInZone` from the original |
| 0.12: exile links dropped (hideaway) | Covered. `CardLinks` copies `exiledWith`, `exiledBy` and the exiled cards |
| 0.13: the copy's pool holds the original's `Mana` | Covered, and further. `copyManaPools` rebuilds each `Mana` with the copy's source card, ability part and player. Mana whose source cannot be mapped and acts through it fails the copy |
| 0.13: abilities keep the original's activating player | Covered for card abilities (`bindActivatingPlayers`) and bound abilities (`AbilityBinder`). Our specific case, the optional replacement's decider on an effect card, was not traced |
| ADR-0131: a player who has left | **Not covered.** Players are copied from the live list, `copyCommandersToSnapshot` gets a mapper that calls `find`, and `find` still throws "Couldn't map". He collects two-player games only |
| The open token "Couldn't map" class | Partly. A remembered token that has ceased to exist, a dead blocked attacker and a command holding a departed card are skipped or kept as last-known and counted in `NoCounterpartTally`. `find` itself still throws |

- **What it means for the queue.**
  - Tier 0.12 and 0.13 stay worth filing as they are: two small forge-ai PRs with tests, which is the shape upstream
    merges. His rewrite is about 3,500 lines on an old base and would be hard to review whole.
  - Ask him first. If he means to upstream the rewrite, ours should land before it as a subset, or be dropped in its
    favour. Filing without asking risks two contributors fixing one class in parallel.
  - The departed-player skips are ours alone and can go on their own.
- **What we can take.** `NoCounterpartTally` is the pattern for our token class: skip the object, count it by kind,
  and report the counts, where ours prints the asking site once per JVM. His `GameCopierOriginalUntouchedTest` checks
  the property our copy-leak guard enforces. Both are worth reading before Build 4's fork-point work.

### Draft message (11-29; the user posts; nothing posted from here)

To LordOfThePigs (#ai-plotting or a DM):

> I was reading your effect-record-hooks branch and saw how far you have taken GameCopier. We hit the same class
> from the search side: a copy of an effect card loses its replacement effects and triggers, every copied card
> counts as entered this turn, the exile links are dropped, and the copy's pool shares the original's Mana objects,
> so a rolled-back payment refunds into the real game. I have small fixes with tests queued for upstream for those.
> Your rewrite covers all of them. Are you planning to upstream it? If so I would hold mine or send them first as a
> small subset, whichever you prefer. One case I did not see covered: a multiplayer copy after a player has left
> still throws "Couldn't map" on their commander damage entry.

### 12-13 → 12-18 `#ai-plotting`: enzie's Ariadne (Limited, on a restructured Forge), the engine-speed thread, mtg-kernel and a Rust port (read 12-18 from the user's paste and two images; the user posted three times)

- The paste opens with the 11-23 to 11-25 messages recorded two entries above.
- **slipstrider (12-13 19:55)** asked what "AI plotting" is. **The user (20:15)** answered: the channel is about
  designing bots that play Magic, mostly training neural nets to play, and it is "plotting" because nobody quite
  knows how yet.
- **Cole (12-16 10:22)** asked whether anyone shares game logs or recordings; they work from 17lands replay data
  and would take simulated ones. **paul.edouard (10:33):** there is no public database of action-by-action logs, and
  17lands is the closest. They built one of Forge's AI playing itself and find it "not very valuable". **Cole
  (10:40)** has done the same and uses theirs to compare with what people do in the 17lands replays.
- **itemfive (12-17 11:21)** pointed Cole to the Cantrip ([cantrip-rs](https://github.com/cantrip-rs/cantrip-rs))
  and MageZero ([WillWroble/MageZero](https://github.com/WillWroble/MageZero)) servers, and to mipo's
  [mtg-kernel](https://github.com/mtg-kernel/mtg-kernel) ([demo](https://mtg-kernel.github.io/mtg-kernel/)), which
  generates training data fast. The figure itemfive quoted for it: random self-play at 76 games a second on one
  thread and 988 a second on 14 threads, about 3.6 million games an hour on a pod that rents for $0.22 an hour.
- **enzie (12-17 13:10) introduced Ariadne, a bot for Limited built on Forge, with a paper in progress.** It plays
  M10 to M15 for now. The engine underneath had "substantial changes to how games are processed" for speed and
  runs at about 6 games a second. They posted the paper's latest figure, from human testers (first image below),
  and asked whether mtg-kernel is worth a look for more speed. **The user (13:16)** asked for a repo. **enzie
  (13:16):** nothing publishable yet, but anyone can play it at <https://ariadne.hubris.nz/>. They added that XMage's
  AI "is... not strong" and Forge's is definitely stronger.
- **enzie (12-18 03:51)** asked whether the Forge team wants their speedups, external controller and random
  seeding as pull requests, "so Forge could be used as a better base for NN development". **Fuzz (04:04):** send
  them. **TRT (04:51):** not all lumped together. **enzie (09:06):** all of it is generated by Claude Code. **TRT
  (10:35):** it depends; terrible vibe code has come their way this year, and many Claude PRs were merged too.
  **MostCromulent (12:00)** linked the contributing guide's section on AI coding agents.
- **enzie (12:50, 14:14, 14:24): the speedup is a restructuring of Forge's state model.** Forge re-checks state at
  every pass of priority: statics, triggers, state-based actions, last-known information, replacement effects. Their
  engine keeps that state incrementally, so it does not walk the card graph each time. In their words it is faster at
  runtime "in exchange for being much harder to maintain", and "miss something and it's gone". It has no
  regression on M10 to M15 with Foundations, or on FRF Standard; beyond those, "who knows", and they doubt it handles
  Chains of Mephistopheles. It is not compatible with the existing architecture, and they suggested it live behind a
  switch like the experimental snapshot. There is also allocation work (lazy copying), which matters only under
  heavy load, when memory bandwidth is the limit.
- **MostCromulent (12:51, 14:03)** asked how large the diff is and what was measured. A switch does not help in
  their view: two state systems would live in the codebase at once, and maintainers must review it all the same. They asked
  for a reviewable proof of concept or a design overview in place of a whole-engine overhaul, and whether the gain
  is confirmed to have no behavioural regression. **enzie (13:57, 14:14):** on raw Forge it is "12x or more", from
  hazy memory, and less with networks in the loop. The diff is enormous. It could merge piece by piece (the static
  check alone, then triggers, then state-based actions), and not in smaller pieces than those.
- **enzie (14:46) posted clean numbers** (second image below): M10 to M15 draft decks, equal wall time, Forge's AI
  on both sides. **The user (14:47)** asked whether 6 games a second is on one thread and asked to see
  the patches or the fork. **enzie (14:48):** one thread. The pull requests come after the paper is on arXiv,
  for which they are seeking an endorsement. On their machine the L3 cache is the bottleneck and not the CPU, so they
  run 12 threads, where "the curve bends sharply with allocation pressure".
- **paul.edouard (15:00)** asked whether the time is engine and bot or engine alone. **enzie (15:04):** engine
  alone. With the bot it is about 1 game a second on a thread and 8 at 12 threads. The site runs on a free-tier
  Oracle Cloud VM with 4 vCPUs and no GPU, and could host 64 games at once at under a second of latency.
- **paul.edouard (15:08, 15:15):** they optimised the Java engine to one or two games a second, slowly, and are now
  porting to Rust, where the engine runs near 300 games a second with not every card supported yet. They want deep
  graph search, which needs a very fast engine. **enzie (15:11):** the cost is in how replacement effects and
  checks are enforced more than in the language. The engine was fast enough to get the agent to human level, and
  they are "not entirely sure data is the bottleneck at this point".

**The two images, transcribed.** The first is the paper's figure, "Skill per game (random play = 0)". The values
are read off the axis by eye and the unit is not stated.

| Player | Skill per game | Pods |
|---|---|---|
| Mythic | about 5,730 (bar about 5,510 to 5,940) | 42 |
| Ariadne ("Our agent") | about 5,430 (a narrow bar) | |
| Platinum to Diamond | about 5,350 (about 5,220 to 5,470) | 110 |
| Bronze to Gold | about 5,200 (about 5,050 to 5,350) | 84 |
| Declined to say | about 5,000 (about 4,790 to 5,210) | 53 |
| Forge's AI | about 4,580 (about 4,470 to 4,700) | |
| XMage's AI | about 4,240 | |
| Random play | 0 | |

The second is enzie's timing table, in seconds a game, exactly as posted.

| | Stock 2.0.14 (303 games) | enzie's engine (4,950 games) | Speedup |
|---|---|---|---|
| Median | 0.60 | 0.090 | about 7× |
| p90 | 2.17 | 0.193 | about 11× |
| p99 | 70.8 | 0.85 | about 80× |
| Mean | 3.50 | 0.129 | about 27× |

- *Our record, the site, read 12-18.* It is an invite-only playtest. A tester drafts a core set in a pod with seven
  Ariadne drafters, builds a 40-card deck and plays best-of-three matches against the pod's seven decks. The about
  page calls it a research project and names its author, and says the games measure the bot against people and are
  never used to train it. A tester may give an Arena rank when taking a code, which is where the figure's rows come
  from. The page's one script says the server holds "Forge's draft and match, our agent" and the page only draws
  what it is sent; it links no repository. A Foundations server is mounted beside the core-set one and hidden. No
  public repository turned up under the project's name, the handle or the author's name on GitHub.
- *Ours, the speed.* **The 12× is not the gap between enzie's engine and ours, and the formats differ too much to read
  one from the other.** Our last figure is 8,891 ms a game in play on one worker, median 6,904 ms, for a
  heuristic Commander game on the pool `cf2ca6ba` with frames written (12-17, 240 games on 12 workers, the box not
  quiet; [record](m14-running-record.md), 12-17). enzie's engine plays a Limited game in 0.129 s by the mean and 0.090 s
  by the median. That is about 69 times ours by the mean and 77 by the median, on another machine. enzie's own table
  puts 27 of the mean's factor and 7 of the median's on the engine. The rest is the format: a stock Limited game
  takes 0.60 s at the median where our Commander game takes 6.9 s. The stock arm is the heuristic alone, as ours
  is: 2.0.14 was tagged 08-08 and the flat Monte Carlo came 10-24.
- *Ours, the tail.* enzie's mean is carried by stock Forge's tail: a p99 of 70.8 s against a median of 0.60 s. Our
  Commander games show no tail like it, with a mean 1.29 times the median. So the 27× of that mean would not be ours;
  the median's 7× is the nearer guide to what an incremental state could give a typical game.
- *Ours, with a network.* With the bot enzie reports 8 games a second at 12 threads, about 28,800 games an hour on
  CPUs. Our old search-off loop made about 1,090 Commander games an hour ([plan](m14-plan.md)). The games are not
  the same length, so this is a rough factor of 26 and no more than that.
- *Ours, what transfers.* The design trades the engine's re-checking for bookkeeping that is right only where it
  was tested: six core sets, Foundations and one Standard. Our pool is 1,701 Commander cards and the precon pool is
  178 decks, with far more static and replacement effects in play at once. Taken whole it would be a dataset
  boundary, and "the engine adjudicates every claim" would rest on that bookkeeping. Taken as upstream
  merges it, piece by piece with the static check first, each piece can be put through our forkcheck: the same 500 seeds on both
  jars, and identical trace hashes or a named difference (ADR-0025). That is also an answer to MostCromulent's
  question about regressions that nobody in the thread has, on a format wider than Limited.
- *Ours, the overlaps.* Two of enzie's three offers are ours as well. Random seeding is the determinism work of our
  upstream stream ([worklist](upstream-worklist.md), Tier 2 and the 12-17 candidates), and an external controller
  is what v2's controller builds in the fork now (`O-096`). The pull requests come after the arXiv posting, and are
  read for both when they appear (`O-164`).
- *Ours, the playable line.* Ariadne is the nearest thing in the channel to our next step: a bot that players
  reach in a browser, on a 4-vCPU machine with no GPU, with testers' own ranks giving the scale it is read on. The
  consent statement, the invite codes and the rank question are worth reading again when a v2 seat for players is
  scoped (`O-148`).
- *Not checked.* The figure's unit and how a pod becomes a skill value; what machine the timings are from; whether
  the 6 games a second and the table's 7.8 by the mean are the same measurement; mtg-kernel's and the Rust port's
  card coverage. None of enzie's code was read, since none is public.

#### 12-18, the thread opened on the speed exchange: where Forge's time goes, by paul.edouard's reading (read 12-18 from the user's paste; nothing posted from here)

- The thread opens on enzie's 15:11 message, recorded above.
- **paul.edouard (15:20)** posted a reading of the Java and Rust codebases side by side, "in case there is something
  useful there to change on the java side". It is quoted text, and it says of itself that the order is a reading
  and "not a measure". Its five points, in its order:
  1. **The screen's copy.** Forge keeps a copy of the game for the screen even with no screen. Every change to a
     card updates its view object (`CardView`, `PlayerView`): property maps, events, the game log, card text
     rebuilt. The Rust engine has none of it. "I'd bet this is the biggest share."
  2. **Strings.** Card types, keywords and conditions are text. A rule like `Creature.YouCtrl+powerGE3` is parsed
     again at each check, and amounts like `Count$...` are recomputed from text. Rust turns them into numbers and
     bitsets once, when the cards load.
  3. **Static effects.** At each check of the board Forge takes every continuous effect off every card and puts
     them all back. An earlier Java profile of paul.edouard's put the walk over replacement effects at 20% and the
     static checks at 8%. Rust does the same rule work on a compact state.
  4. **Memory.** A Forge card is a heavy object of maps and lists. Copying a game takes 10 ms in Java against
     0.001 ms in Rust, and Java's collector runs all the time. Rust allocates about 8 MB for a whole game.
  5. **The plumbing.** Forge runs the game on its own thread, synchronised with the deciders, with an event bus
     and logging.
- **enzie (15:23):** "It's the card representation and the static effects."
- *Our record, against our own profile.* We measured four of the five on 09-14, on one worker of search self-play
  on the old engine, where 92% of samples sat under the search's copies
  ([M12 record](m12-running-record.md), 09-14 19:00). The shares are inclusive and overlap.

  | Point | paul.edouard | Ours, 09-14 (idle box / fleet) |
  |---|---|---|
  | View objects | "the biggest share", a bet | 19.9% / 18.2% |
  | Replacement-effect walk | 20% | 22.9% / 26.7% |
  | Static checks | 8% | 23.6% / 11.7% |
  | The game copy | 10 ms a copy | 17.5% / 22.0% of samples |
  | Collector | "runs all the time" | 0.5% / 1.4% of CPU |

  - **The views are not free to drop in Java.** We surveyed a views-off switch the same night and dropped it
    unbuilt: the engine reads card views as state outside the GUI (the state name, zone and controller, two
    compares of card text, the transform marker, the copier's hidden-info prune), so a blanket switch changes
    rules outcomes. The subset safe to skip was about a third of the 20%
    ([M12 record](m12-running-record.md), 09-14 20:50). Over half of the share was last-known copies recomputing a
    full view at each event. That is worth saying to paul.edouard before anyone spends a week on it.
  - **Replacement effects and statics are the measured centre, as enzie says.** Three quarters of our replacement
    share was `cantHappenCheck`, which walks every card in the game at each event. That is the class enzie's
    incremental state removes, and the piece of that work most worth reading when it is sent (`O-164`).
  - **The collector is not our cost.** It was about 1% of CPU. WalnutBoat's 27 to 42% (10-23) was under G1 on
    another workload.
  - **The copy is no longer on our path.** A copy took 37 to 77 ms in the pin's forkcheck rows, against the 10 ms
    quoted here. The first v2 run plays no copy: it marks and undoes in the mainline, at a median of 27 ms and
    13 ms (12-17). The view share that sat on copier-built cards goes with the copies; the share on last-known
    copies stays.
  - **Not measured by us:** the string parsing and the thread plumbing as shares of their own, and any profile of
    plain heuristic play on the pin. The 09-14 profile is of search play on an engine three merges old.

#### Reply (12-18; the user posts in the thread; nothing posted from here)

> Just so you know, I looked into dropping views a while back, and it isn't as simple as it looks. Despite the
> name, they aren't purely UI. The engine reads them for things like the zone and controller. It looks like the LKI
> copies rebuilding a full view at every event cost more CPU than the skippable UI components, so having those
> copies reuse the existing view might be the more impactful change.

- The figures behind it are the 09-14 profile's: the view layer at about 20% of CPU in search play, last-known
  copies over half of that, and the subset safe to skip about a third. The reply gives no figure.

### 12-19 → 12-23 `#ai-plotting`: the Rust engines counted, the active projects, enzie's results in words, candy's four-player simulations (read 12-23 from the user's paste and one image; the user posted once, 12-21, and once in the speed thread, 12-18)

- The paste opens with enzie's 15:11 message of 12-18, recorded above, and paul.edouard's 15:15 answer to it.
- **Cole (12-19 10:00)** pointed to phase-rs as a rules engine already in Rust, less complete than Forge. **enzie
  (10:22)** counts at least five Rust engines less complete than Forge.
- **paul.edouard (12-19 11:14)** is at 73% of cards and gains a few percent every day. The tail is long, about 1,000
  features to reach 95%, so matching Forge "seems unlikely". They posted a table of the coverage each next feature
  buys (transcribed below). **itemfive (23:43)** asked how a feature is counted. **paul.edouard (12-20 00:21):** from
  Forge's card scripts, one for each distinct piece, such as "keyword Dash", "static CastWithFlash", "trigger
  SpellCast TargetsValid" or "filter IsCommander".
- **Fuzz (12-20 23:11)** asked which projects are active in this space.
- **khaliostr (12-21 02:20, 02:21)** offered paul.edouard notes on manabrew's own port of Forge to Rust, which they
  stopped in favour of running Forge directly through WASM, and asked whether paul.edouard ports or rewrites. That
  question's thread is recorded below.
- **khaliostr (02:25)** listed the engines they follow. The right-hand columns are GitHub's, read 12-23.

  | Repository | khaliostr's words, in short | Language | Stars | Last push (UTC) |
  |---|---|---|---|---|
  | [Chiplis/ironsmith](https://github.com/Chiplis/ironsmith) | probably the most complete engine in Rust | Rust | 20 | 12-21 |
  | [phase-rs/phase](https://github.com/phase-rs/phase) | similar, with a long tail ahead | Rust | 364 | 12-24 |
  | [witchesofthehill/manabrew](https://github.com/witchesofthehill/manabrew) | Forge through WASM in the browser; Commander against the AI, and PvP | Rust | 120 | 12-24 |
  | [wingedsheep/argentum-engine](https://github.com/wingedsheep/argentum-engine) | inspired by Forge | Kotlin | 93 | 12-24 |
  | [adams-shaun/gorge](https://github.com/adams-shaun/gorge) | a port of Forge to Go, then to Rust | Go | 6 | 12-13 |
  | [mtg-by-numbers/gaussian](https://github.com/mtg-by-numbers/gaussian) | named beside gorge | Rust | 4 | 12-24 |
  | [parun-mtg/parun](https://github.com/parun-mtg/parun) | "for the haskell fans" | Haskell | 12 | 12-24 |

- **Fuzz (03:05, 04:38):** engine rewrites are not exactly AI, and the channel is for expanding the current AI
  system. **paul.edouard (04:13)** calls a fast engine a big enabler. **khaliostr (04:22)** adds that a few of these
  engines are written with AI workloads in mind.
- **The user (06:46)** answered Fuzz: Anvil is active, a neural bot for constructed formats for now. It got above a
  60% winrate against the default heuristic at the price of a lot of training time, and is being rebuilt.
- **enzie (07:24, 07:50)** gave Ariadne's results in words. In Limited it wins about 80% of its matches and about 93%
  of its pods against the heuristic. It wins about 55% of pods against ranked humans in general: it loses to
  mythic players and beats nearly everyone else, by more as their skill falls. It also plays FRF constructed, can
  sideboard, and wins about 70% of its games there against the heuristic. It is very good with aggro and midrange and
  much worse with control. That format has not been tried against people. **Fuzz (12:38):** "If it plays games,
  it's doing good."
- **candy (12-23 17:40) introduced themselves**, sent by MostCromulent. They wrote a Monte Carlo simulator in Rust to
  tune Commander decks, at roughly 50,000 simplified games a second over a MacBook and an M4 Mac Mini. Its opponents
  were terrible, so they brought in Forge. Four-player Commander simulations take from 17 seconds to 10 minutes, and
  the goal is to be under a minute consistently, spread over 18 CPU cores. They prefer improving Forge to a
  rewrite. With tens of thousands of games a week they would try training a small model. They have over seven
  years as a programmer and no machine learning experience. Their deck is mono-blue control, and they want Forge to
  pilot control better.
- **candy (18:13)** asked paul.edouard and enzie for updates, and suspects there is plenty of speed to win in the
  Java code. **enzie (18:15): the updated Forge goes up as a fork soon, once the paper is on arXiv.** Control is
  a persistent weak spot. Nothing has been tested outside M10 to M15 and Foundations, so Commander's cards or
  multiplayer may break it. Much of Forge's cost is memory allocation and not only CPU: they have 24 cores and
  flatten out at 12, from evictions in the L3 cache. A different data model might fix that, as a much larger project.
- **candy (18:34)** is finding unnecessary checks that use CPU and has not met a memory limit yet. The rest, to
  19:43, is hardware and subscriptions: their Mac Mini has 16 GB, which they think too small for a useful coding
  model, and Fuzz agrees it is small for unified memory.
- **In the 12-18 speed thread, the user posted the reply on the views drafted above (12-18 17:38).** **enzie (12-19
  04:53)** agreed: views are game rules despite their name, and Claude keeps coming back to dropping them. Last-known
  information can be cached, in their words, because it matters only when an object changes zones and for nearly
  every state it is the current state. "A version is in my fork." **candy (12-23 18:07)** had suspected that much
  besides Java makes Forge slow, and would like to improve its headless mode.

**The image, transcribed.** Each cell is the percentage of all cards, then of staples, that the Rust engine would
support after porting that many more features. The three columns are three orders of porting; paul.edouard uses the last.

| Features ported | By cards | By staples | Half each (the order used) |
|---|---|---|---|
| today | 72.8 / 89.0 | 72.8 / 89.0 | 72.8 / 89.0 |
| +20 | 75.8 / 90.3 | 74.3 / 92.9 | 75.3 / 92.2 |
| +50 | 78.3 / 91.5 | 75.7 / 95.0 | 77.2 / 94.4 |
| +100 | 81.1 / 92.9 | 77.2 / 96.9 | 80.3 / 95.7 |
| +200 | 84.9 / 94.1 | 79.5 / 98.5 | 83.9 / 97.3 |
| +500 | 90.7 / 96.6 | 85.5 / 99.8 | 90.3 / 99.1 |
| +1000 | 94.6 / 98.6 | 90.6 / 100.0 | 94.3 / 99.8 |

- *Ours, enzie's figures beside ours.* They do not compare: Limited or FRF constructed against Commander, and matches
  against games. If a match is best of three with independent games, 80% of matches is about 71% of games, which
  agrees with their 70% in constructed. Our checkpoint of record reads 0.6116 ± 0.0069 of single games on the pool
  ([state of record](../generated/state-of-record.md)).
- *Ours, enzie's code.* It is now to appear as a fork, where on 12-18 it was to be pull requests. The three reads of
  `O-164` stand and can start from the fork, before any pull request. Their warning about Commander's cards is
  the case our forkcheck covers.
- *Ours, the last-known copies.* enzie's cache is aimed at the cost our reply named: over half of the view share in
  the 09-14 profile was last-known copies recomputing a full view at each event. The same fix is the first of the 09-14
  perf trio on the [upstream worklist](upstream-worklist.md), so enzie's version is read before we write one
  (`O-164`). Their claim that it matters only at a change of zone was not checked in the engine.
- *Ours, the control weakness.* enzie's bot is weak with control and candy finds Forge's AI weak with it. That is two
  reports and no measurement of ours. It sits beside the question of one tactic for every deck, raised from Kryptic's
  run of 09-19, and a read of our winrate by deck type would say whether we share it. Not scheduled.
- *Ours, for candy.* Three things we have measured bear on their goal.
  - The profile of 09-14, above, puts the cost in the replacement-effect walk and the static checks, which agrees with
    the "unnecessary checks" they are finding. It is of two-player search play.
  - The parallel collector (`-XX:+UseParallelGC`) needs no code change. WalnutBoat measured 25 to 30% off a game. We
    measured 4% on network play and 2% with lookahead ([M12 record](m12-running-record.md), 10-29 23:33).
  - Under a minute a game is already enough for their volume. At one minute, 10,000 games are 167 core-hours, or about
    9 hours on 18 cores if one game a core scales, which enzie's cache limit says it may not.
- *Ours, the Rust engines.* The table prices the tail: the first 20 features add 2.5 points of all cards, and the last
  500 add 4.0. Staples are nearly done at 500. It is a count of features and not a test that the cards play
  correctly. Nothing here changes our choice of engine.
- *Not checked.* What paul.edouard counts as a staple; any engine's own claim of coverage (ironsmith's page claims all
  legal cards); whether enzie's pods are won by best record or by beating every deck. No code was read.

#### 12-21 → 12-23, the thread "are you porting directly or rewriting": paul.edouard's three design documents (read 12-23 from the user's paste, three PDFs and one image; nothing posted from here)

- **paul.edouard (12-21 04:07):** the port is heavily inspired by Forge and is not a copy; its internal design differs,
  to run faster. The interface between engine and bot is new, and the current one is kept alive so that Java bots
  can play Rust bots. They offered their design files.
- **khaliostr (04:23):** gorge and gaussian are the nearest to Forge besides manabrew. Manabrew's own port kept as close
  to Forge's architecture as it could, which "quickly gives bottlenecks", and it is deprecated in favour of forge-wasm.
  They pointed to the [Manabrew protocol](https://docs.manabrew.app/protocol/) for play across engines.
- **paul.edouard (04:45)** posted three PDFs and a picture of their explorer's ladder page, as work in progress. They
  expect very good support of Pauper soon and will design bots for that format alone while the port goes on. **khaliostr
  (06:31)** will read them.
- **candy (12-23 17:47)** asked why manabrew's port stopped when its repository still gets commits, whether to build
  their simulator on it, where forge-wasm is discussed, and whether it runs multiplayer games between AIs with no
  screen at a good speed. No answer is in the paste.
- **The files** are at `data/discord-attachments/2026-12-21-paul-edouard/`, outside git: this repository is public and
  the documents are paul.edouard's. They are three of a set of six, dated 12-21. The figures below are theirs.

**01 Engines.** Forge stays the judge, and the port is right when it does exactly what Forge does.

- *The port* is about 100,000 lines of Rust. 70.3% of card scripts have no gap, after 837 cards were set aside for a
  mismatch with Forge. The rules are done and the card features are what is left. A feature not ported stops
  the game with its name and never plays on without it.
- *Speed.* Random-bot games run at 210 to 220 a second on one thread, against 2.1 to 3.4 in Java. A game copy takes about
  0.001 ms against 10 ms.
- *The proof is lockstep.* Forge records a game's decisions, options, random draws and a hash of each state, and Rust
  replays it. The gauntlet plays each supported card in three games, and random seats find the rare rules, since they
  pick what Forge's AI never picks. In the last four pre-merge runs 3 to 12 games in about 1,000 disagreed.
- *Its price* is 11% of the code. Of about 45 fixes sorted by hand, 21 were rules bugs in Rust, 14 were bookkeeping
  and 10 were on Forge's side.
- *Their Java work* kept every game the same and cut allocation by 57%, from 703 to 305 MB a game. One warm worker plays
  126 games a minute and 12 play 734. A step they list is splitting methods over 8,000 bytes of bytecode, which HotSpot
  never compiles. The rest of the time is the replacement walk at 20%, the AI's combat prediction at 16%, the listing of
  plays at 14%, last-known copies at 9% and static checks at 8%.

**02 Engine interface.** Two formats of the decision between an engine and a bot.

- *Format 2* lists whole plays, with targets and X inside the option, and Forge's payer pays. *Format 3* asks in
  stages: the play, X, modes, targets, the payment, other costs. The bot may cancel until something is paid. A
  payment is one answer that names its sources, and the engine checks it and does not list the sets.
- 85% of decisions have one legal answer. Merging options that are exactly equivalent removes 28.5% of decisions that
  had a choice.
- *The weaknesses they name* include a lockstep that depends on Java's random draws, answers by index, a state hash that
  misses granted abilities and delayed triggers, and hidden cards that a bot is trusted not to read.

**06 Ladder.** An entrant is a deck with a bot, and one Bradley-Terry fit over all games rates them on the Elo scale.

- *The bots,* on 73 decks and about 75,000 games: Forge's AI with Monte Carlo is 35 ± 8 above Forge's AI on the same
  decks, and the Rust turn planner is 34 ± 14 below it.
- *By deck,* the planner's gap to Forge's AI on the same decks, with 95% intervals over the decks:

  | Decks | Gap | Decks | Gap |
  |---|---|---|---|
  | Red (30) | -1 ± 18 | No counterspell (58) | -20 ± 13 |
  | Black (23) | -23 ± 25 | 1 to 3 (3) | -54 ± 113 |
  | Green (31) | -44 ± 21 | 4 to 7 (5) | -67 ± 54 |
  | White (16) | -48 ± 34 | 8 or more (7) | -109 ± 84 |
  | Blue (23) | -60 ± 34 | Aggro (17) | +12 ± 28 |
  | | | Tempo (8) | -61 ± 90 |
  | | | Combo (5) | -90 ± 80 |
  | | | No clear style (39) | -35 ± 14 |

- *Their cause:* the planner always passes in the opponent's turn. On five replays of a control deck with 12
  counterspells it acted in 0 of 88 chances there, and Forge's AI in 41 of 574.
- *The picture* is of the ladder's page, filtered to Pauper, at 17,802 games and 314 entrants. Its top entrant is
  Red Rally with Forge's AI and Monte Carlo, at 1450. The games are scheduled where they tell the most: close ratings,
  wide intervals, few games together.

**Our reading.**

- *The ladder's table by deck is the read `O-214` asks for,* done on another bot. A gap on the same deck takes the
  deck's strength out, and the count of counterspells said more than the style label, which left 39 of 73 decks with no
  clear style. That supports counts from the list beside the tags. Its intervals are wide with 5 to 8 decks in a
  group, so a group of ours needs more decks than that or a caution.
- *It is the third report of weakness with control,* after enzie's and candy's, and the first with a cause: a seat that
  does not act in the opponent's turn. A count of our own seat's actions there, by deck, is a cheap thing to put in
  the same read. v2's fixed stops skip a step where the seat acts under 1% of the time over all decks
  ([contracts](v2-contracts.md), 2.10). That average can hide a deck that acts there often, so the stops are worth
  reading by deck too.
- *Methods too large to compile are in our jar as well.* Read from the class files of `forge-b1-v6t.jar`, five on the
  game's side are over the 8,000 bytes: `CardProperty.cardHasProperty` (14,231), `AbilityUtils.xCount` (10,697),
  `AnvilRun.run` (10,394) and `CardFactoryUtil`'s `addTriggerAbility` (9,091) and `addSpellAbility` (8,396). By HotSpot's
  default these run in the interpreter for ever, and the first two are asked at nearly every filter and count. What it
  costs us was not measured. `-XX:-DontCompileHugeMethods` tries it with no code change (`O-215`).
- *Format 3 and v2's interface agree on the shape:* plays in stages, X before modes, and the seat pays its own mana.
  They differ on the payment, where ours asks for one source at a time
  ([v2-interface.md](v2-interface.md)), and on a mistake, where theirs repairs the answer and ours undoes the action.
- *An independent finding of a bug we hold.* Their open item on `Card.copyFrom` sharing hidden-keyword lists is our Tier
  0.15 ([worklist](upstream-worklist.md)), fixed in our fork by `f3f123279f` and queued for upstream. Two reports
  strengthen that request.
- *Not checked.* None of the code was read, and no link to it is in the paste. The Java speed figures are for 20-life
  Constructed games on their machine and do not compare with ours.

### 12-23 → 12-24 `#ai-plotting`: paul.edouard at 83% of cards with a graph-search bot, Spellbench's board today, gaussian, candy's first performance requests to Forge (read 12-24 from the user's paste, the linked pages and GitHub; nothing posted from here)

- **Hardware, the end of the talk above (12-23 19:43, 19:49).** Fuzz thinks 24 GB of unified memory would have been
  comfortable. candy cannot reliably get 8 GB free on their 16 GB machine.
- **paul.edouard (12-24 00:18), the port.** They found their check of correctness was weak and changed it, which took
  the count from 73% to 70%. It is now 83% (28,578 of 34,482 cards), with three agents running in parallel, and the
  evidence that the two engines behave the same is much stronger. They expect very solid support by the end of next
  week and think 100% is likely out of reach. They stay close to Forge's main branch, because the port might be offered
  to it one day, but such a request would be "absurdly big". A step takes a few microseconds, and copying and
  restoring a game is very cheap.
- **paul.edouard (00:25, 00:36), the bots.** The ladder runs all the time on an old laptop, on 30 staple Pauper decks,
  between Forge's AI (Monte Carlo off) and a graph search on the Rust engine. A game voided by a rules mismatch goes back
  to be investigated. The graph search beats Forge's AI in 67% of games on average. They would not take that at face
  value: Claude designed much of it, the decks are fixed so it may be overfitted, and it is slow with some decks. Next
  they will stabilise it, then move to a shallower search with a learned evaluation, and widen the decks and formats.
- **khaliostr (04:23)** pointed candy to [Spellbench](https://jackmaiorino.github.io/spellbench/index.html) for the state
  of bots. In their experience Forge runs headless at a decent speed that is still too slow. It is also the most
  correct engine, and any port or new engine will take a good while to conform to it and the rules. For candy's use they
  suggest [gaussian](https://github.com/mtg-by-numbers/gaussian), which is not complete, and credit dama for it.
- **candy (07:52)** thinks Forge can be improved by small, readable requests over a thorough test suite. They suspect
  that screen code runs in headless games and that the data structures use too much memory. They would first draw the
  architecture as diagrams. They sent a small request for the "training" keyword check, 21 microseconds to 1.
- **In candy's thread. TRT (13:26)** wonders about an annotation for hot AI methods, since an order chosen for speed
  cannot be seen in the code afterwards. **khaliostr (15:49)** would profile representative headless games before mapping
  anything, with JFR and async-profiler for CPU and allocation. Manabrew has worked on separating the engine from the
  screen and on serializing less state, and sees room without a rewrite. A shared, reproducible benchmark suite would
  be valuable to everyone.
- **dama (17:37):** day 25 of a "1 month zero to hero buildout", with credit to vish for the grammar engine.

**The linked sources, read 12-24.**

- *gaussian* is dama's new engine in Rust: nearly all of its commits are by `adams-shaun`, the author of gorge. It was
  created 11-29, is under Apache 2.0, and says it plays four-seat Commander in active buildout. Cards are not scripted by
  hand. They come from [oracle-grammar](https://github.com/vishvananda/oracle-grammar), which parses Oracle text and
  refuses a card it finds ambiguous. A rule counts as followed only when a passing scenario fails on an engine made
  wrong on purpose. By its own bench page, trying a move and undoing it costs 118 times fewer instructions than in
  gorge, on gorge figures of 11-30 that the page marks stale.
- *Spellbench* has grown since 09-28. Its current board is Pauper on mtg-kernel, eight decks, 13 bots and 4,224 games,
  last run 12-23. Elo above the random bot, by the site:

  | Bot | Elo | Bot | Elo |
  |---|---|---|---|
  | Basilisk 5 with search | +710 | Archon 3 | +362 |
  | Basilisk 5 | +658 | MageZero P1 | +299 |
  | Basilisk 3 | +619 | gorge ar8 | +288 |
  | Basilisk 2 | +547 | Archon 2 | +243 |
  | Basilisk 1 | +442 | heuristic | +163 |

  Basilisk and Archon are by mipo, trained by self-play. The heuristic is Spellbench's own and not Forge's. The site
  calls the scale the board's own. The engine and the checkpoints are private, so the ratings can be recomputed and the
  games cannot be replayed. No board plays on Forge in what was read; the page was cut off near its end.
- *candy's requests.* Both were open on 12-24.
  [#13480](https://github.com/Card-Forge/forge/pull/13480) checks whether an attack trigger concerns this attacker before
  it scans the battlefield. [#13484](https://github.com/Card-Forge/forge/pull/13484) skips a flying-like restriction for
  an attacker that is not its owner. MostCromulent's review timed the AI's assignment of blockers in the second at 68.5
  to 44.8 ms with 48 creatures and four players. Neither claims a faster whole game, and candy's five matched
  Commander games on #13484 showed none. On #13484 tool4ever would prefer a general fix to a copied shortcut, and points to
  khaliostr's open #11933.
- *Two requests by hdfdsg20-byte touch our queue.* Both are to `GameCopier` and were open on 12-24.
  [#13483](https://github.com/Card-Forge/forge/pull/13483) keeps the turn a card entered its zone and some exile links.
  [#13487](https://github.com/Card-Forge/forge/pull/13487) ends "until end of turn" pumps in a copy and returns cards
  exiled until a permanent leaves.

**Our reading.**

- *The request to read first is #13483, since it overlaps our Tier 0.12.* Our fork has carried the entry turn and
  the exile links since `09133a7ad4`, and ours restores the links in general where theirs covers simple cases. What stays
  ours alone is the effect cards' lost replacement effects and triggers ([worklist](upstream-worklist.md)).
- *#13487 may bear on `O-100`,* the copies that play differently from their mainline. One untested candidate there is a
  duration whose end is not copied, and this is that kind of gap. Our copier has no code for it by a search of the
  file; no test was run. It touches lookahead and Monte Carlo games only.
- *Our fork has the check that #13480 moves,* `ComputerUtilCombat.combatTriggerWillTrigger`, in the slow order, and
  the file #13484 changes is upstream's unchanged. Both are the kind of speedup the user wants, since they are meant to
  change no decision. The gain needs wide boards with such cards, so the profile in `O-215` says whether they matter to us.
- *khaliostr's order is ours:* profile first, then decide. A shared benchmark needs what we already have, fixed seeds with
  a trace hash a game.
- *paul.edouard's 67% and the ladder of 12-21 disagree on their face.* There the Rust turn planner read 34 ± 14 below
  Forge's AI; 67% is about 123 Elo above it. The bot, the decks or both differ, and the post does not say which.
- *Their drop from 73% to 70% after a better check* is a caution for any engine's coverage claim, and it supports
  staying on Forge.
- *Not checked.* None of the code of gaussian, Spellbench or the port was read, and none of the four requests was run here.

### 12-25: enzie's engine is public, and its code was read (from the link the user gave; nothing was built or run, and nothing posted)

**Verdict: this is a serious piece of work that keeps Forge's rules, and it is not a drop-in for us.** It is the branch
[`azperf-july`](https://github.com/nzselata/forge/tree/azperf-july) of `nzselata/forge`: 13 commits dated 12-18, about
17,900 lines added over 137 files, on upstream of 07-28 (`fdc720c6ff`). Its design note is `docs/Engine-Performance.md`. The
commits are marked as written with Claude.

**What it does.** Forge answers most rules questions by walking the board. The series keeps the answers and updates them
from what changed.

- *Change events.* The setters a rule can read (zone, controller, tapped, counters, types, keywords and so on) name the
  card and what changed. Everything below reads those events.
- *Indexes.* Each zone keeps lists of its cards with triggers, replacement effects and static abilities.
- *Statics and state-based actions.* A continuous effect is tested again only for the cards that changed. Where a form is
  not covered, Forge's own code answers.
- *Triggers.* The list of active triggers is kept and not rebuilt.
- *Last-known information.* It is a position in a log of moves, where Forge copies every card at each resolution.
- *Copies.* A card is copied by structure and not from its script, and a copied game leaves its libraries unbuilt.
- *Smaller parts.* View updates are skipped with no screen, the property chain has a fast path, several games can run in
  one process, and one crash is fixed.

**What its author claims and does not.** The note is candid. Play is byte-identical to the base on 66 of 66 games of 12
M10 to M15 Limited decks, compared by full log. Multiplayer was never run, and other card pools are untested. Most kept
answers have an audit switch that runs Forge's own walk beside them and prints any difference. No test class is added, and
the note gives no speed figure.

**The three reads of `O-164`.**

- *Seeding: nothing to reconcile.* Its one commit makes `MyRandom` one generator a thread, which upstream has had since our
  [#11285](https://github.com/Card-Forge/forge/pull/11285) merged on 11-11. Theirs falls away on a rebase.
- *The external controller is not in the branch.* The note also leaves out their legal-move and mana code and several
  AI memos, to be offered separately.
- *Speed: read, not measured.* What it would take for us:
  - *A merge by hand.* Against our pin 21 files conflict, 20 places in `Card.java` alone, and 22 against upstream of today,
    which is 2,321 commits past its base. The six central commits (indexes to copies) go together: the note says 6 to 9
    build only with 10.
  - *A table to generate again.* The fast path skips the chain by a list of its words, and a branch missing from the
    list "is silently skipped". The chain has changed upstream since. The generator is not in the branch.
  - *Our undo.* It saves the state it reaches from the game, so most of the kept state would be carried, at the cost of more
    to save at each mark. At least two things lie outside it: the trigger id counter kept by thread, and the hidden-zone
    gate's table. The gate trusts any card id up to the highest it has scored. An undo hands ids out again, so a card
    made in a hand or library after an undo could pass as scored when it was not. This is by reading and is narrow; the
    audit `zonegateaudit` is the check.
  - *Order.* Its lists are in the order cards became carriers and not in zone order. The note in the code says results
    can differ from Forge's where the order shows. It is legal play, and it can fail our forkcheck, which would make the
    change a dataset boundary.
  - *Views.* The headless switch must stay off or be checked, since our observation reads card and player views.

**Our reading.**

- *It fits the user's rule better than any other speedup in the channel.* The rules stay Forge's, and the audits are the
  kind of check we would write. The rule's proof is still ours to make on Commander decks.
- *The gain for recorded games is capped.* In our profile of 12-24 the undo's marks take about 15% of a recorded game,
  the undos 20% and the listing of options 14%. The engine and the start of the JVM are the rest, about half. An engine
  that cost nothing would thus make a recorded game at most about twice as fast, apart from what it saves inside the
  listing and the undos. Games with no recording could gain more.
- *Two of its parts are already priced here.* The property chain is 4.1% of our samples, and #11933, aimed at the same place,
  gave no gain we could measure.
- *A cheap test comes before any port:* the branch against its own base, unmodified, in Forge's `sim` on two-player precon
  Commander games with the same seeds. It says whether play stays identical on our kind of cards, which nobody has shown,
  and how much faster those games are. It needs no merge. It waits for the label games to finish, since they load the box
  and a timing beside them means little.
- *If a port follows, it belongs with an upstream merge,* which is a boundary already.
- *The crash fix stands alone.* `TriggerChangesZone` sorts the list of cards that entered this turn, and an empty one
  cannot be sorted, so the game's thread dies. The code is the same in our pin and on upstream of today. A search of the text
  logs of the era's proof, reference and label runs found no such trace, and it was not reproduced here.
- *Not checked.* The correctness of the statics' code (2,606 lines, read in part), the effect on memory, and whether
  enzie means to send this as pull requests.
