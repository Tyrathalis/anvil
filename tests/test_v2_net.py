"""V2Net (contracts 4.1) on the contract's fixture and on hand-made asks, at a small size.

The two tests the charter owes (decision 3) are here: two answers that differ only in order, and
agreement on whole answers. So are the stop-gradient test (4.1.8) and the families' cover (4.6).
The payment, cost-part and target asks are the fixture's alone (`O-119`).
"""

from __future__ import annotations

import json

import numpy as np
import pytest
import torch

from anvil.v2 import batch as B
from anvil.v2 import contract as C
from anvil.v2 import decode, encode, store
from anvil.v2.net import D_NUM, NEG, STOP, NetConfig, V2Net, number_features
from tests._v2_runs import frame, tables

SPAN = 8


def small_net(seed: int = 0, **kw) -> V2Net:
    torch.manual_seed(seed)
    cfg = NetConfig(d_model=32, n_heads=4, n_layers=2, d_id=8, d_ptr=16, n_cards=3, d_card_text=12,
                    n_abil=2, d_abil=12, **kw)
    return V2Net(cfg, torch.randn(3, 12), torch.randn(2, 12)).double().eval()


def fixture_positions() -> list[store.Position]:
    # an ask that came to a fault with no answer the ask could hold has nothing to fit
    return [p for seat in (0, 1) for p in store.read_seat(frame(), seat).positions
            if "obs" in p.ask and p.answer is not None and "ans" in p.answer]


def encoded(positions):
    enc = encode.Encoder(tables())
    return [enc.encode(p) for p in positions]


def forced(positions, span: int = SPAN):
    return [B.answer_steps(p.ask, p.answer["ans"], span) for p in positions]


def hand_ask(form: str, n: int, **more) -> store.Position:
    """A position with n card options on an empty table, for a form's own tests."""
    ents = [{"e": i, "n": f"card {i}", "z": "battlefield", "c": 0} for i in range(n)]
    ask = {"t": 1, "ph": "MAIN1", "p": 0, "form": form, "min": more.pop("min", n),
           "max": more.pop("max", n), "cb": more.pop("cb", "orderSimultaneousSa(List)"),
           "opts": [{"id": {"e": i}} for i in range(n)],
           "obs": {"glob": {"turn": 1, "ph": "MAIN1", "ap": 0},
                   "players": [{"life": 40, "hand": 0, "lib": 9, "cmdcast": [0]} for _ in range(2)],
                   "ents": ents, "stack": []}, **more}
    header = {"fmt": "x", "seats": 2, "knows_list": True, "cmd": [[], []],
              "caps": {"turn": 5}, "stops": None}
    return store.Position(0, 0, header, ask, [], [])


def number_ask(lo: int, hi: int) -> store.Position:
    pos = hand_ask("number", 0, cb="chooseNumber(SpellAbility,String,int,int)", lo=lo, hi=hi)
    del pos.ask["opts"], pos.ask["min"], pos.ask["max"]
    return pos


def logp_of(net: V2Net, pos: store.Position, ans: dict, span: int = SPAN) -> torch.Tensor:
    """The log probability the network gives a whole answer, teacher-forced."""
    (e,) = encoded([pos])
    b = B.collate([e], [B.answer_steps(pos.ask, ans, span)])
    with torch.no_grad():
        lp = torch.log_softmax(net(b)["scores"], -1)
    return lp.gather(1, b.step_label[:, None]).sum()


def test_the_batch_and_the_network_make_the_same_features_of_a_number():
    """The formula is written once in numpy, for a number that is a candidate, and once in torch, for a number of
    the observation. The network's is in single precision, so the largest scales differ in their last digits."""
    v = [0, 1, -1, 2, 7, 20, 40, -40, 99, 400]
    ours = B._feat(np.asarray(v))
    theirs = number_features(torch.tensor(v)).numpy()
    assert ours.shape == theirs.shape == (len(v), D_NUM)
    assert np.allclose(ours, theirs, atol=2e-4)


# --- a forward pass and a loss ---------------------------------------------------------


def test_forward_and_backward_on_every_ask_of_the_fixture():
    """Every pick form, the payment, cost-part and target asks included, gives finite scores over
    its open candidates and a gradient to the trunk."""
    net = small_net()
    pos = fixture_positions()
    forms = {p.ask["form"] for p in pos}
    assert forms == set(C.FORMS)
    tasks = {p.task for p in pos}
    assert {"pay", "cost", "target", "mode", "priority", "trigger_order", "name"} <= tasks
    b = B.collate(encoded(pos), forced(pos))
    out = net(b)
    assert out["scores"].shape[0] == b.step_label.shape[0] == sum(
        1 if p.ask["form"] == "number" else C.decoder_steps(p.ask, p.answer["ans"]["picks"])
        for p in pos)
    assert out["value"].shape == out["alloc"].shape == (len(pos),)
    taken = out["scores"].gather(1, b.step_label[:, None])
    assert (taken > NEG / 2).all()                     # a stored answer's picks are open
    assert ((out["scores"] > NEG / 2) == b.step_open).all()
    loss = torch.nn.functional.cross_entropy(out["scores"], b.step_label)
    loss.backward()
    assert torch.isfinite(loss)
    for name in ("leaves", "trunk", "scorer"):
        assert any(p.grad is not None and p.grad.abs().sum() > 0 for p in net.families()[name]), name


def test_a_batch_gives_each_position_what_it_gets_alone():
    """Padding and the other positions of a batch change nothing of a position's scores."""
    net = small_net()
    pos = fixture_positions()
    enc, steps = encoded(pos), forced(pos)
    whole = net(B.collate(enc, steps))
    at = 0
    for e, s in zip(enc, steps):
        alone = net(B.collate([e], [s]))["scores"]
        n, c = alone.shape
        assert torch.allclose(whole["scores"][at:at + n, :c], alone, atol=1e-9)
        at += n


def test_no_answer_has_a_fixed_width():
    """Contracts 4.1.2: an order of 40, a set from 300 options and a number in a range of two
    thousand million are answered whole, with the widths the old model cut at far behind."""
    net = small_net()
    order = hand_ask("order", 40)
    wide = hand_ask("set", 300, min=0, max=300, cb="chooseCardsForEffect(CardCollectionView,"
                    "SpellAbility,String,int,int,boolean,Map)")
    number = number_ask(0, 2**31 - 1)
    pos = [order, wide, number]
    replies = decode.act(net, encoded(pos), [p.ask for p in pos], span=SPAN)
    assert sorted(replies[0].ans["picks"]) == list(range(40))
    assert C.check_answer(wide.ask, replies[1].ans) == []
    assert C.check_answer(number.ask, replies[2].ans) == [] and len(replies[2].logp) == 1
    for p, r in zip(pos[:2], replies):
        assert len(r.logp) == C.decoder_steps(p.ask, r.ans["picks"])


def test_served_answers_carry_the_log_probabilities_the_trainer_recomputes():
    """The acting path and the teacher-forced path are one function: the log probability `act`
    writes for each step is the one `forward` gives the same answer."""
    net = small_net(3)
    pos = fixture_positions() + [hand_ask("order", 5), number_ask(0, 500)]
    enc = encoded(pos)
    seeds = list(range(len(pos)))
    replies = decode.act(net, enc, [p.ask for p in pos], span=SPAN, greedy=False, seeds=seeds)
    for p, r in zip(pos, replies):
        assert C.check_answer(p.ask, r.ans) == []
        assert abs(sum(r.logp) - logp_of(net, p, r.ans).item()) < 1e-8
        assert all(x <= 0 for x in r.logp)


def test_a_sampled_answer_depends_on_its_seed_and_not_on_its_batch():
    net = small_net(1)
    pos = [hand_ask("order", 6), hand_ask("order", 6), number_ask(0, 99)]
    enc = encoded(pos)
    asks = [p.ask for p in pos]
    a = decode.act(net, enc, asks, span=SPAN, greedy=False, seeds=[7, 8, 9])
    b = decode.act(net, enc, asks, span=SPAN, greedy=False, seeds=[7, 8, 9])
    alone = decode.act(net, enc[:1], asks[:1], span=SPAN, greedy=False, seeds=[7])
    assert [r.ans for r in a] == [r.ans for r in b]
    assert alone[0].ans == a[0].ans
    assert a[0].ans != a[1].ans                        # the same position under another seed
    with pytest.raises(ValueError):
        decode.act(net, enc, asks, span=SPAN, greedy=False)


def name_ask(n: int, form: str = "one", **more) -> store.Position:
    """A position whose options are card names: one of the table's three, the rest outside it."""
    pos = hand_ask(form, 3, cb="chooseCardName(SpellAbility,Predicate,String,String)", **more)
    names = ["Counterspell", *(f"name {i}" for i in range(n - 1))]
    pos.ask["opts"] = [{"id": {"sy": x, "sp": "card"}} for x in names]
    return pos


def test_a_menu_of_every_name_of_the_precon_pool_is_answered_whole():
    """Interface version 7, point 16: 6,864 names against a limit of 2,048 tokens. A name is a loose token, so
    the trunk reads the position and not the menu, and the served and the recomputed log probability are one."""
    net = small_net(3)
    pos = [name_ask(6864, min=1, max=1), hand_ask("order", 5), name_ask(3, "set", min=0, max=3), number_ask(0, 500)]
    enc = encoded(pos)
    assert enc[0].n_loose == 6864 and enc[0].n_tok < 20 and enc[1].n_loose == 0
    b = B.collate(enc)
    assert b.pad.shape[1] == max(e.n_tok for e in enc) and int(b.n_loose) == 6867
    replies = decode.act(net, enc, [p.ask for p in pos], span=SPAN, greedy=False, seeds=[1, 2, 3, 4])
    for p, r in zip(pos, replies):
        assert C.check_answer(p.ask, r.ans) == []
        assert abs(sum(r.logp) - logp_of(net, p, r.ans).item()) < 1e-8


def test_a_batch_marks_the_first_step_of_each_answer_beside_a_number_ask():
    pos = [hand_ask("order", 3), number_ask(0, 9), name_ask(3, min=1, max=1)]
    b = B.collate(encoded(pos), [B.answer_steps(p.ask, a, SPAN) for p, a in
                                 zip(pos, ({"picks": [2, 0, 1]}, {"num": 4}, {"picks": [1]}))])
    assert b.step_first.tolist() == [True, False, False, True, False, True]     # a number is given coarse, then fine


def test_a_name_beside_another_option_is_scored_at_its_own_place():
    """The names are encoded after the other options, and each score stands at its option's place."""
    net = small_net(4)
    mixed = name_ask(4, min=1, max=1)
    mixed.ask["opts"].insert(1, {"id": {"lit": "none"}})
    (e,) = encoded([mixed])
    assert e.n_loose == 4 and e.opt_tok[1] == e.n_tok - 1
    turned = name_ask(4, min=1, max=1)
    turned.ask["opts"] = [mixed.ask["opts"][i] for i in (1, 4, 0, 3, 2)]
    for place, old in enumerate((1, 4, 0, 3, 2)):
        assert abs(logp_of(net, mixed, {"picks": [old]}) - logp_of(net, turned, {"picks": [place]})) < 1e-9


def test_a_loose_option_and_its_pick_give_the_leaves_a_gradient():
    net = small_net()
    pos = [name_ask(3, "set", min=2, max=2)]
    b = B.collate(encoded(pos), [B.answer_steps(pos[0].ask, {"picks": [0, 2]}, SPAN)])
    torch.nn.functional.cross_entropy(net(b)["scores"], b.step_label).backward()
    grad = dict(net.loose.named_parameters())[f"{len(net.loose) - 1}.weight"].grad
    assert grad is not None and float(grad.abs().sum()) > 0


# --- the charter's two tests -------------------------------------------------------------


def test_two_answers_that_differ_only_in_order_are_two_answers():
    """The charter's decision 3 and contracts 4.1.6: a reorder of the same picks is another
    memory, so the two orders are scored apart and what follows them is scored apart."""
    net = small_net(2)
    pos = hand_ask("order", 4)
    (e,) = encoded([pos])
    one, two = [0, 1, 2, 3], [1, 0, 2, 3]
    b = B.collate([e, e], [B.pick_steps(pos.ask, one), B.pick_steps(pos.ask, two)])
    scores = net(b)["scores"]
    third = b.step_place == 2                          # after {0, 1} taken in each order
    assert int(third.sum()) == 2
    assert (b.step_open[third][0] == b.step_open[third][1]).all()
    assert not torch.allclose(scores[third][0], scores[third][1], atol=1e-6)
    gap = logp_of(net, pos, {"picks": one}) - logp_of(net, pos, {"picks": two})
    assert abs(gap.item()) > 1e-6
    # And the memory itself: the same picks at other places leave another sum.
    cand = torch.randn(2, net.d, dtype=torch.float64)
    place = torch.tensor([0, 1])
    fwd = net.memory(cand, place).sum(0)
    rev = net.memory(cand.flip(0), place).sum(0)
    assert not torch.allclose(fwd, rev, atol=1e-6)


def test_a_swap_between_two_asks_of_one_declaration_is_another_state():
    """Contracts 4.1.6's other half: two blockers that swap attackers. The earlier asks' answers
    are tokens, each holding its ask's subject with its pick, so the swap moves the trunk."""
    net = small_net(2)

    def third_ask(first: int, second: int) -> store.Position:
        pos = hand_ask("set", 4, min=0, max=1, cb="declareBlockers(Player,Combat)", step="blocker",
                       subj={"e": 3})
        pos.pending = [
            {"cb": pos.ask["cb"], "step": "blocker", "form": "set", "subj": {"e": 0},
             "picks": [{"id": {"e": first}}]},
            {"cb": pos.ask["cb"], "step": "blocker", "form": "set", "subj": {"e": 1},
             "picks": [{"id": {"e": second}}]},
        ]
        return pos

    a, b = third_ask(2, 3), third_ask(3, 2)
    ea, eb = encoded([a, b])
    out = net(B.collate([ea, eb], [B.pick_steps(a.ask, [0])] * 2))
    assert not torch.allclose(out["feats"][0, 0], out["feats"][1, 0], atol=1e-6)
    assert out["scores"].shape[0] == 2                 # one step each: the pick, and no stop
    assert not torch.allclose(out["scores"][0], out["scores"][1], atol=1e-6)


def test_agreement_is_counted_on_whole_answers():
    """The charter's second test. An answer agrees only when the whole of it does: a network
    fitted to one order agrees with it, and with no order that shares all but two of its picks."""
    net = small_net(4).train()
    pos = hand_ask("order", 5)
    target = {"picks": [3, 1, 4, 0, 2]}
    near = {"picks": [3, 1, 4, 2, 0]}
    (e,) = encoded([pos])
    b = B.collate([e], [B.answer_steps(pos.ask, target, SPAN)])
    opt = torch.optim.Adam(net.parameters(), lr=3e-3)
    for _ in range(200):
        loss = torch.nn.functional.cross_entropy(net(b)["scores"], b.step_label)
        opt.zero_grad()
        loss.backward()
        opt.step()
    net.eval()
    agree = decode.whole_answer_agreement(net, [e, e], [pos.ask] * 2, [target, near], span=SPAN)
    assert agree == [True, False]
    assert decode.same_answer("set", {"picks": [2, 0]}, {"picks": [0, 2]})
    assert not decode.same_answer("order", {"picks": [2, 0]}, {"picks": [0, 2]})
    assert not decode.same_answer("set", {"picks": [0, 0]}, {"picks": [0]})
    assert decode.same_answer("number", {"num": 3}, {"num": 3})


def test_a_network_fits_whole_answers_of_every_form():
    """Imitation on the fixture's asks and three hand-made ones reaches every whole answer."""
    net = small_net(5).train()
    extra = [(hand_ask("order", 4), {"picks": [2, 0, 3, 1]}),
             (hand_ask("set", 6, min=0, max=6, cb="tuckCardsViaMulligan(CardCollectionView,int)"),
              {"picks": [1, 4]}),
             (number_ask(0, 300), {"num": 217})]
    pos = fixture_positions() + [p for p, _ in extra]
    answers = [p.answer["ans"] for p in fixture_positions()] + [a for _, a in extra]
    enc = encoded(pos)
    b = B.collate(enc, [B.answer_steps(p.ask, a, SPAN) for p, a in zip(pos, answers)])
    opt = torch.optim.Adam(net.parameters(), lr=3e-3)
    for _ in range(300):
        loss = torch.nn.functional.cross_entropy(net(b)["scores"], b.step_label)
        opt.zero_grad()
        loss.backward()
        opt.step()
    net.eval()
    agree = decode.whole_answer_agreement(net, enc, [p.ask for p in pos], answers, span=SPAN)
    assert all(agree), [p.task for p, ok in zip(pos, agree) if not ok]


# --- three outputs, and the switches -----------------------------------------------------


def test_the_families_name_every_parameter_once():
    net = small_net()
    fam = net.families()
    ids = [id(p) for ps in fam.values() for p in ps]
    assert len(ids) == len(set(ids))
    assert set(ids) == {id(p) for p in net.parameters()}
    assert set(fam) == {"leaves", "trunk", "scorer", "value", "alloc"}


def test_a_state_from_before_the_branch_reads_with_its_old_head():
    old = small_net(value_layers=0)
    cfg = {k: v for k, v in old.cfg.to_json().items() if k != "value_layers"}
    assert NetConfig.read(cfg).value_layers == 0 and NetConfig().value_layers == 2
    V2Net.from_config(cfg).load_state_dict(old.state_dict())
    pos = fixture_positions()
    b = B.collate(encoded(pos), forced(pos))
    new = small_net()
    kept = {k: v for k, v in old.state_dict().items() if not k.startswith("value_head.")}
    assert set(new.load_state_dict(kept, strict=False).missing_keys) == {f"value_head.{k}" for k in new.value_head.state_dict()}
    new.card_text, new.abil_text = old.card_text, old.abil_text
    a, z = old(b), new(b)
    assert torch.equal(a["scores"], z["scores"]) and torch.equal(a["alloc"], z["alloc"]) and not torch.equal(a["value"], z["value"])


def _grads(net: V2Net, loss: torch.Tensor) -> dict[str, float]:
    net.zero_grad()
    loss.backward()
    return {name: sum(float(p.grad.abs().sum()) for p in ps if p.grad is not None)
            for name, ps in net.families().items()}


@pytest.mark.parametrize("head,switch", [("value", "value_stopgrad"), ("alloc", "alloc_stopgrad")])
def test_a_stop_gradient_switch_cuts_its_head_from_everything_else(head: str, switch: str):
    """Contracts 4.1.8: with the switch set, the head's loss gives every parameter outside the
    head a gradient of exactly zero; with it clear the gradient is not zero."""
    net = small_net()
    pos = fixture_positions()
    b = B.collate(encoded(pos), forced(pos))
    target = torch.ones(len(pos), dtype=torch.float64)

    def loss() -> torch.Tensor:
        return torch.nn.functional.binary_cross_entropy_with_logits(net(b)[head], target)

    setattr(net, switch, True)
    cut = _grads(net, loss())
    assert cut[head] > 0
    assert all(v == 0.0 for name, v in cut.items() if name != head), cut
    outside = [p for name, ps in net.families().items() if name != head for p in ps]
    assert all(p.grad is None or not p.grad.any() for p in outside)
    setattr(net, switch, False)
    through = _grads(net, loss())
    assert through[head] > 0 and through["trunk"] > 0 and through["leaves"] > 0
    other = "alloc" if head == "value" else "value"
    assert through[other] == 0.0 and through["scorer"] == 0.0


def test_the_scorers_loss_reaches_no_other_head():
    net = small_net()
    pos = fixture_positions()
    b = B.collate(encoded(pos), forced(pos))
    g = _grads(net, torch.nn.functional.cross_entropy(net(b)["scores"], b.step_label))
    assert g["scorer"] > 0 and g["trunk"] > 0 and g["value"] == 0.0 and g["alloc"] == 0.0


def test_every_kind_of_leaf_gets_a_gradient():
    """The plan's bar for a new input: a nonzero gradient into each (Build 3, item 3)."""
    net = small_net()
    pos = fixture_positions()
    enc = encoded(pos)
    kinds = {int(k) for e in enc for k in e.leaf_kind}
    assert kinds == {encode.SYM, encode.NUM, encode.CARD, encode.PTR, encode.ABIL}
    b = B.collate(enc, forced(pos))
    net.zero_grad()
    torch.nn.functional.cross_entropy(net(b)["scores"], b.step_label).backward()
    for mod in (net.sym, net.card_id, net.card_fuse, net.abil_proj, net.num_proj, net.ptr_proj,
                net.bind, net.num_cand, net.pick_mem):
        assert any(p.grad is not None and p.grad.abs().sum() > 0 for p in mod.parameters()), mod


def test_a_checkpoints_config_rebuilds_the_network():
    net = small_net()
    cfg = json.loads(json.dumps(net.cfg.to_json()))
    twin = V2Net.from_config(cfg).double()
    missing = twin.load_state_dict(net.state_dict(), strict=True)
    assert not missing.missing_keys and not missing.unexpected_keys
    assert "card_text" not in net.state_dict()         # the tables are named, not stored
    with pytest.raises(ValueError):
        V2Net.from_config({**cfg, "arch": "scorer"})


def test_the_stop_is_open_only_where_an_answer_may_end_and_could_go_on():
    ask = {"form": "set", "opts": [{"id": {"e": i}} for i in range(3)], "min": 1, "max": 2}
    assert B.open_candidates(ask, []) == [1, 2, 3]
    assert B.open_candidates(ask, [0]) == [STOP, 2, 3]
    assert B.open_candidates(ask, [0, 2]) == []
