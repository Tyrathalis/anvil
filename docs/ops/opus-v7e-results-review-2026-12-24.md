# Independent review of version 7's proof results (an Opus instance, 2026-12-24)

**Doc status:** record · written 2026-12-24 · an Opus instance, read-only, briefed to break the claim that the fork's `270ee3763d` is ready to pin (`O-209`; chain `b1-v7-proofs-v7e`). The report is condensed; findings 1 and 2 were checked again by the launching session on 1,120 games.

**Verdict.** Nothing found holds the pin or the label games. One rule of the reader must be settled before any network is fitted.

## Findings

1. **A failed replay drops the heuristic's choice to play a card, and every ask that passed the card over stays a label** (confirmed; `anvil/v2/store.py`, the `replay_failed` mark; `O-221`). It is 345 of 34,368 plays picked at priority. The ability of Chthonian Nightmare has 80 uses dropped, none kept, and 72 asks kept that passed it over. Pyrokinesis has 43 dropped and 14 kept, Comet Storm 9 and 0, Dargo 4 and 0. Lazotep Quarry's drops are nearly all illegal plays and should stay out.
2. **`chooseNewTargetsFor` is asked of served seats and never recorded** (confirmed; `O-222`). It is 19 `change` and 16 `target` asks, under the 20 at which the bar names a surface. 17 of the 19 have no `host`, and the ask does not name the copy or its present targets.
3. **The restart arm's pass does not show that `O-219` is mended** (by reading). Nothing in the commit touches that order; the case did not recur.
4. **Untap choices of the Winter Orb kind do not say what is chosen** (confirmed, low). `chooseSingleEntityForEffect` has no `host`, `ak` or `q` in 144 of 1,487 recorded asks and 58 of 109 served ones. The phase lets a reader infer it, and both seats see the same shape.
5. **The new surface pairs reach the dungeons and not Tireless Provisioner** (confirmed, low). The script's text says so now.

## Asked and found sound

- **The unasked yes after a declined search.** It needs the same ability object with no ask by either seat between. In 1,200 games no declined search was asked again, and genuine questions still are.
- **The explanation of the missed `bar` line.** Deck `dc-864561` gave 49 of the recorded asks, and v2's seat held it in none of the wire arms.
- **The frame checker's count of a targeting node's last refusal.** The old rule was wrong there, and four marks are affected.
- **The stages.** None of those read passed on nothing. Three kinds of cut were judged by no game (`set_member`, `set_none`, `set_strands`).
- **Hidden cards, by the reviewer's own program:** in 880 games each of about 1.18 million placements that name a hidden card to a seat traces to something that seat saw.
- **Spells cast this turn** match the events at all 408,456 asks checked. The known top card matched the draw in 1,973 of 2,030 cases; the other 57 follow a search or a choice the test does not track, and were not traced one by one.

## Not checked

Most of version 7's diff line by line (`V2Know`, `V2Pay`, `V2Snap`, the undo's walk into closures), the control stages beyond their logs, the fork's tests, the encoder's input, mutate and face-down cards by its own programs, and play under another player's control (`O-199`).
