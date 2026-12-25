# Survey of the tests, 2026-12-25

**Doc status:** survey · what each test file protects, whether that code is still reached, and what was kept, merged or deleted in step 3 of the [quality pass](../design/quality-pass.md) (`O-220`)

## Verdict

The tests are close to free of dead weight. Almost every file covers code that is still reached, so the survey found 17 tests to delete and about 20 to merge, and most of the lines that went were copied fixtures and helpers.

| | Before (`76de24d3`) | After |
|---|---|---|
| Tests | 1,594 | 1,571 |
| Passed, skipped, failed | 1,586, 8, 0 | 1,563, 8, 0 |
| Lines of `tests/*.py` | 31,715 | 29,917 |
| Line coverage of `anvil/` | 67.92% (18,976 of 27,940) | 67.93% (19,234 of 28,316) |
| The suite in four shards beside the label games | 234 s | 219 s |

- **No cover was lost to the changes.** The totals differ because library code moved in from `scripts/`. Two branches of the share guards are covered for the first time. The one other difference is in `v2/transport.py`, which this step does not touch: which of its waiting branches run (lines 185 to 187) differed between the two runs.
- **The suite is not faster.** The shards were dealt by measured time the second time, which is the whole gain. The 1,507 tests in both runs took 681 s and then 787 s of test time under the box's load, and the deleted tests took 1.4 s.
- The whole suite ran at 1,574 tests, before the last four deletions below. Only the files they touch ran again after them.
- The eight skips are the same tests in both runs. They want a GPU, a fork checkout beside the repository, an idle box, or `iter-405`'s checkpoint.

## How a test was deleted

A test went only where its code was gone, or where another named test failed on the same fault. For the second case the fault was planted in the source, both tests were seen to fail, and the fault was reverted. The commit names each fault and the surviving test. Where the survivor lacked one assertion, that assertion moved first.

One of the 17, `test_the_two_rounds_runs_share_no_name`, first failed in its set-up and not on its own check. Three more faults were planted for it: a pilot prefix of `l2pilot`, and a second round whose strength reads are named `lat2r` or `lard`. Each fails the deleted test on its own assertion. The first also fails `test_the_default_arm_is_the_pilot_and_its_round_is_the_constants`, and the other two fail `test_the_second_round_reads_its_own_seeds`.

## Tests that called no code of the project

No fault in the project could fail these, so with the user's word (12-25) they are deleted: `test_audit_loss_weighting.py`, `test_carry_gating_on_ckpt_params` in `test_plan_latent.py`, `test_attack_yes_odds_hold_far_from_even` in `test_scorer_net.py`, and the half of `test_pay_param_group_splits_by_name` in `test_pay_class.py` that built an optimizer of its own. The half that reads the network's payment parameters stays.

The weighting of the allocation loss in `rl.py` has no test. It is left so, since v2 replaces that trainer.

## Unclear, for the user

Neither rule fits these, so nothing was done.

1. **Code that nothing calls:** `union_stats` in `anvil/encoder/target_mask.py`, `anvil/training/pay_fit.py` with `pay_distill.py`, and `scripts/critic_read.py`. Each has a test that would go with it.
2. **Assertions that cannot fail:** `test_sched_surface.py`, the last assertion on `slots`, and two comparisons of a sorted list's first item with its minimum in `test_pay_class.py`. One in `test_batcher_mixed.py` is weaker than its comment.
3. **Untested refusals:** an unparseable line of a deck list, in both copies of `parse_mtgo`, and Pauper's limit of four on the sideboard.
4. **`anvil/pool/mana.py` finds the card scripts at `../forge` only** and ignores `$FORGE_DIR`, unlike `anvil.pool`. In a worktree under `.claude/` its table is empty and it says nothing. This is how the code behaved before its move.

## By file

`Before` and `after` are lines. A file that kept its verdict through the survey reads "keep".

| File | Before | After | What it protects | Code under test | Verdict |
|---|---|---|---|---|---|
| test_anchor_meter | 43 | 43 | anchor split and pause line | value_pretrain, selfplay | keep |
| test_ante_certify | 208 | 208 | seed-clustered errors and bootstrap | `ante/certify.py`: final_read, arms_report, ante_draw_splits | keep |
| test_ante_draw_splits | 100 | 100 | the draw-node diagnostic | `scripts/ante_draw_splits.py`, a CLI named in open-items.yaml (O-023) | keep |
| test_ante_shuffle | 153 | 153 | shuffle marks cleanse library knowledge | `ante/ledger.py`: certify, value_pretrain, plan_probe | keep |
| test_arm_close_report | 1059 | 1023 | the closeout packet's counts and rules, the strict close, read_arms, read_lib, the promo script | `scripts/arm_close_report.py` (v2_arm_close, quickstart), `read_arms.py`, `read_lib.sh`, `m13_promo_read.sh` (v2_scorer_r2/r3, v2_lookahead_reads) | deleted 1; took the round's 2 fixture tests as cases; helpers |
| test_atk_target_mask | 51 | 51 | legal attack targets | transform | keep |
| test_audit_abilities | 26 | 26 | trainer takes the ability table the servers serve | `selfplay.abilities_arg`, `rl.trainer_abilities`; the loop | keep |
| test_audit_alloc_detach | 120 | 43 | alloc head's stop-gradient | `AnvilNet.alloc_stopgrad`; served net | keep; shared network |
| test_audit_land_now | 207 | 96 | voided games leave denominators; entropy parts; path norms | h2h_read, arms_report, `_game_stats`, rl.py; all live | keep; shared network; its head-to-head test moved to test_server_seat_route |
| test_audit_loss_weighting | 47 | – | nothing in the repo (imports torch only) | none | deleted: no fault in the project could fail it |
| test_audit_model_corrections | 143 | 66 | self column masked; temperature applied once | `AnvilNet`; served | keep; shared network |
| test_audit_opt_state | 126 | 49 | optimiser moments restore under new lrs | rl.py, selfplay | keep; shared network |
| test_audit_surf_distill | 226 | 132 | online surface distillation end to end | `surface_distill`, via rl.py (`+surf` in quickstart) | keep the end-to-end test; the other deleted in part, merged in part |
| test_audit_xmask | 153 | 153 | X head only at X casts, in mu, loss, join | featurize, sampling, rl, search_join; live | keep |
| test_avg_ckpts | 273 | 273 | averaging refuses mixed inputs | avg_ckpts (open items), v2.average | keep |
| test_b1_check_read | 117 | 108 | the audit report fails on each line of its bar | `scripts/b1_check_read.py`: b1_check_read.sh, b1_check_walk.sh, b1_v7_proofs.sh | merged 4 into 2 |
| test_b1_ctl_proof_report | 93 | 93 | where aimed refusals landed | `scripts/b1_ctl_proof_report.py`: b1_ctl_proof.sh | keep |
| test_b1_wire_closures | 52 | 52 | closure on the third refusal | `scripts/b1_wire_report.py`: b1_wire_proof.sh, b1_v7_proofs.sh, v2_serve_proof | keep |
| test_batcher_mixed | 71 | 71 | one forward per noise group; sampled tasks | server, sampling | keep; line 60 is weak |
| test_battery | 158 | 106 | anomaly lines of the run battery | `evals/battery.py`: selfplay, final_read | keep; helper |
| test_cardtext | 44 | 44 | embedding text of a card | `encoder/cardtext.py`: encoder CLI, train, v2/encode | keep |
| test_castplan | 196 | 196 | label contract validator | store.castplan | keep |
| test_census_store | 25 | 25 | census found plain or compressed | `store/census.py`: arms_report, lookahead_reads, surface_served_census | keep |
| test_certify | 122 | 116 | inline certifier | server | keep |
| test_critic_data | 185 | 185 | store-set streaming, split, lazy obs | critic_data from finetune_value, selfplay | keep; one test covers `critic_read.py`, which nothing calls |
| test_critic_loop | 137 | 115 | full-vis stream aligned and separate | rl.game_trajectories | deleted 1; shared loader |
| test_critic_td | 282 | 282 | multi-step target, successors | finetune_value, dataset | keep |
| test_dataset_combat | 210 | 173 | combat labels and collate remap | dataset | keep; shared example |
| test_docs_build | 210 | 211 | generated views match their sources; registry shape | `scripts/docs_build.py`, project_map, recipe_dump, docs_index | keep |
| test_first_iteration_gate | 82 | 71 | serve-path gate | selfplay | deleted 2 |
| test_fleet | 83 | 83 | server count, child argv, output merge | `bridge/fleet.py`: server, selfplay, grindstone, orchestrator | keep |
| test_format_row | 96 | 96 | globals layout across eras | transform, model | keep |
| test_game_score | 63 | 63 | the old gate's scoring; stale serve files dropped | `evals/game_score.py`: paired_arms, arms_report; selfplay | keep |
| test_gpu_yield | 87 | 87 | pmon parse, foreign rule, hysteresis | harness | keep |
| test_grad_probe | 175 | 175 | gram bookkeeping, estimator, groups | rl.py, grad_probe_report (quickstart) | keep |
| test_grindstone_plan | 411 | 350 | `plan`, `report`, `select`, `evalset`. | anvil/grindstone/__main__.py, launched by selfplay.py. | keep; helpers |
| test_guard_rollback | 53 | 53 | guard decision function | selfplay | keep |
| test_harness_bridge_list | 41 | 41 | round-robin of servers, the 20 s bridge deadline, default chunk | `harness/orchestrator.py`, every harness run | keep |
| test_harness_queue | 305 | 305 | shared queue, caps, resume, STOP, memory hold, GPU-yield voids, port check, tail | orchestrator, `bridge/fleet.py`, `training/selfplay.py` | keep |
| test_harness_v2_names | 51 | 51 | v2's names list copied, hashed, or the run refused | orchestrator `_v2_names`, `--v2-names` | keep |
| test_jarid | 90 | 90 | a jar is its checkout's commit or the run is refused | `harness/jarid.py`: orchestrator, run_forkcheck.sh | keep |
| test_lookahead_data | 954 | 954 | The loader's streams, folds, forced asks and batch contract. | anvil/training/lookahead_data.py, used by lookahead_distill and lookahead_fit_grid. | keep |
| test_lookahead_decide | 691 | 691 | One decision path, rebuilt from evidence. | scripts/lookahead_reads.py `decide`. | keep |
| test_lookahead_distill | 1316 | 1266 | The fit's identity and freeze, the evaluator's figures, limits that fail closed, `compare` and `select`, the development cache. | anvil/training/lookahead_distill.py, used by lookahead_fit_grid.py and lookahead_reads.py. | deleted 3; shared network |
| test_lookahead_fit_grid | 465 | 454 | The grid's resume, refusals, publication and lock. | scripts/lookahead_fit_grid.py, called by two shell drivers, named in the quickstart. | deleted 1 |
| test_lookahead_join | 886 | 886 | The search row's join to its decision, by allocation and by identity. | anvil/training/lookahead_join.py, used by lookahead_data, lookahead_reads, v2_lookahead_gen.sh. | keep |
| test_lookahead_loss | 408 | 355 | The zero gradient at equality, each factor and its mask. | anvil/training/lookahead_loss.py, used by lookahead_distill. | merged 1; shared network |
| test_lookahead_pairs | 65 | 65 | The matchup draw. | scripts/lookahead_pairs.py, called by v2_lookahead_gen.sh, named in the quickstart. | keep |
| test_lookahead_reads | 942 | 950 | The first round's lines, paired reads, recall, shakedown, `verify`, and the drivers. | scripts/lookahead_reads.py, scripts/v2_lookahead_{gen,reads,shakedown}.sh. | keep; its drivers' box is shared |
| test_lookahead_resume | 209 | 209 | Quarantine, identity and live writers at a resume. | scripts/lookahead_reads.py. | keep |
| test_lookahead_round2 | 1560 | 1499 | The second round's selection, fences, lines 1 to 7, `restore-alloc`, and the chain's stop at each line. | scripts/lookahead_reads.py, called by scripts/v2_lookahead_*.sh and arm_close_report.py, named in the quickstart. | deleted 1, merged 1, 2 moved to test_arm_close_report |
| test_lookahead_target | 451 | 451 | The tilt's arithmetic and the set S. | anvil/training/lookahead_target.py, used by lookahead_data. | keep |
| test_mana | 327 | 247 | mana arithmetic: costs, sources, payability | `pool/mana.py`, by sched_targets, certify and the server | was test_veto_knowability; the deleted classifier's tests went, direct tests of `source_views` came |
| test_nan_guard | 26 | 26 | no NaN on an unlabelled batch | model, train.py | keep |
| test_outcome | 192 | 175 | one end kind and score a game (ADR-0141); no new reader of end fields | `anvil/outcome.py`: v2 store/reads/rules, v2 scripts | deleted 1 |
| test_pairs | 40 | 40 | the pair schedule is pure and even | `harness/pairs.py`: orchestrator, h2h_read, final_read | keep |
| test_pay_class | 303 | 247 | payment task's options, bias, gate | featurize, model, rl.py; its gate loss is in pay_distill, which nothing calls | keep; shared fixtures; deleted half of 1, a hand-built optimizer grouping |
| test_payment_certify | 308 | – | certification script | no: `scripts/payment_certify.py` had no caller | deleted with the script |
| test_payment_drill_score | 98 | 98 | observe-job plan, lanes, accuracy table | run by selfplay | keep |
| test_plan_latent | 245 | 196 | plan carry's identity contract | `AnvilNet`, server, rl.py | keep; shared fixtures; deleted 1 |
| test_player_target_indexing | 81 | 66 | seat to position convention | transform, server | deleted 2 |
| test_pool | 201 | 197 | DC parsing and shape, name resolution, the CURRENT pin, installed decks | `anvil/pool`, `pool/dc`, `forge_db` (`python -m anvil.pool`, default format) | deleted 1 |
| test_pool_pauper | 90 | 85 | Pauper parsing, 60/15/4 shape, banlist | `pool/pauper` (`--format pauper`, the quickstart's own-format slot) | deleted 1 |
| test_pool_precon | 236 | 236 | precon build in its own slot, hold-out draw | `pool/precon`: `anvil.pool` CLI, orchestrator, quickstart | keep |
| test_qhead | 324 | 324 | action-value targets and scoring | qhead, by scripts/qhead_gate.py (quickstart) | keep |
| test_representation_b4 | 158 | 102 | stack fields, ability text, zero-init identity | transform, stack_fields, model; live | deleted 2; shared fixtures |
| test_rl | 680 | 623 | V-trace, guards, census tallies, replay mix | rl.py, selfplay; live | deleted 1; share guards and summary keys merged; helpers |
| test_rl_schedule | 43 | 43 | epoch schedule's streams | `RlTrajectories.schedule` | keep |
| test_run_holdout_bank | 169 | 169 | The stratified draw, the fork-point join and the bank. | scripts/run_holdout_bank.py; its `state_bank_run` output is read by selfplay.py, big_run_chain.sh, m13_arms.sh. | keep |
| test_runs | 1189 | 1181 | launch, stall, sweep, relaunch, orphan, lock and watchdog behaviour of live-run supervision | `anvil/runs.py`: harness orchestrator, selfplay, vram, notify, ~20 scripts | keep all 55; helper |
| test_sampling | 310 | 229 | noise determinism, mu round trip per head | sampling, rl.py; live | keep; shared fixtures |
| test_sched_serve | 583 | 583 | schedule carry triggers and binding | `sched_serve`, from server | keep |
| test_sched_surface | 269 | 236 | schedule tokens' identity contract, decode, loader | `AnvilNet`, rl.py | keep; shared fixtures; one assertion cannot fail |
| test_scorer_drift | 502 | 503 | Drift counts, clustered errors, the mu check, coverage. | anvil/training/scorer_drift.py, used by lookahead_distill and scorer_distill. | keep |
| test_scorer_net | 283 | 235 | ScorerNet's shapes, its loss, callback coverage. | anvil/policy/scorer.py (train.py, bridge/server.py), scorer_loss.py. | keep; shared network; deleted 1 |
| test_search_join | 242 | 242 | search rows joined to windows | search_join, rl.py | keep |
| test_seeds | 31 | 31 | Java/Python seed lockstep | `harness/seeds.py`: orchestrator, paired_arms, sampling | keep |
| test_selfplay_resume | 133 | 133 | resume at the game | selfplay | keep |
| test_selfplay_sched_flags | 56 | 56 | serve regime flags, paired read | selfplay | keep |
| test_selfplay_search | 72 | 63 | search args and tau | selfplay | keep; 1 merged into test_rl |
| test_seqlabels | 169 | 169 | sequence labels, contrast loss | seqlabels, rl.py | keep |
| test_serve_parity | 268 | 193 | featurizer equals loader; act equals forward; old ckpt padding | live | keep; shared loader and walk |
| test_server_combat | 63 | 63 | attack and block map decode | server; live | keep |
| test_server_seat_route | 228 | 237 | seat routing, h2h report and resume | server, h2h_read (quickstart) | keep; took 1 |
| test_server_slow_ask | 198 | 192 | one card-table build, slow lines | server, sched_targets | keep |
| test_server_tuck_confirm | 40 | 40 | tuck fill count, flag refusal | server | keep |
| test_server_value | 71 | 71 | leaf value's units and refusals | server | keep |
| test_state_bank_run_row | 128 | 128 | The ranking meter's rows and `guard_flags`. | anvil/training/selfplay.py. | keep |
| test_store | 590 | 480 | the frame file format, ingest, quarantine, fork ingest, mu/search rows | `store/trajectories.py`, `store/castplan.validate`: training, ante, battery, encoder | keep all 13; helpers |
| test_target_mask | 242 | 212 | union target mask, both sides, validator | target_mask, dataset, model, castplan | keep; shared example; **unclear**: `union_stats` |
| test_train_wait | 151 | 113 | the GPU and memory gates before a training step | selfplay | merged from test_train_gpu_wait and test_train_mem_wait; deleted 1 |
| test_transform | 249 | 249 | the leak tests, visibility, tax, choices | transform; live | keep |
| test_value_pretrain_eval | 61 | 61 | bank widening across eras, Spearman | value_pretrain, from selfplay and rl | keep |
| test_value_stopgrad | 144 | 109 | value gradient never reaches trunk, three paths | model, value_pretrain; recipe flag | keep; shared fixtures |
| test_vram | 43 | 43 | seg tiers, park and wait | vram.py, from rl.py | keep |
| test_vram_elasticity | 164 | 164 | OOM halving, batch split, driver's seg table | rl, finetune_value, selfplay | keep |
| test_wire_hist | 16 | 16 | single-entity answer back-fills the host | `featurize.store_wire_hist`: rl, seedlabels, search_distill | keep |
| _pilot_runs | 72 | 72 | Builder: run directories. | Same users. | keep |
| _pilot_world | 330 | 330 | Builder: the pilot's evidence on disk. | Used by the round2, resume, reads and decide tests and test_arm_close_report.py. | keep |
| _round2_world | 112 | 112 | Builder: the second round's evidence. | test_lookahead_round2.py. | keep |
| _stored | – | 96 | Builder: the stored windows and checkpoints | seven test files and conftest | new |
| _tiny | – | 103 | Builder: the small network, its batch and an example | twelve test files | new |
| conftest | 24 | 20 | era-scoped store skip | test_serve_parity, test_critic_loop, test_sampling | now the shared fixtures |
| test_v2_* and _v2_runs (15 files) | 6,840 | 6,840 | v2 | `anvil/v2/` | not assessed: under review elsewhere |
