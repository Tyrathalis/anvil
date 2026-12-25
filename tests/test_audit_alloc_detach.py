"""The allocation head's stop-gradient switch (audit 11-27): when set, its loss does not reach the trunk."""

from __future__ import annotations

import torch
import torch.nn.functional as F

from tests._tiny import tiny_batch, tiny_net


def _alloc_grads(stopgrad: bool) -> tuple[float, float]:
    net = tiny_net().eval()
    net.train()
    net.alloc_stopgrad = stopgrad
    # the head is zero-initialized, and a zero weight passes no gradient upstream either way
    torch.nn.init.normal_(net.alloc_head.weight)
    batch = tiny_batch()
    out = net(batch)
    loss = F.binary_cross_entropy_with_logits(out["alloc"], torch.tensor([1.0]))
    loss.backward()
    alloc_grad = sum(
        p.grad.abs().sum().item()
        for n, p in net.named_parameters()
        if n.startswith("alloc_head.") and p.grad is not None
    )
    trunk_grad = sum(
        p.grad.abs().sum().item()
        for n, p in net.named_parameters()
        if n.startswith("trunk.") and p.grad is not None
    )
    return alloc_grad, trunk_grad


def test_alloc_head_detaches_trunk_gradient_when_switched_on():
    alloc_grad, trunk_grad = _alloc_grads(True)
    assert alloc_grad > 0.0
    assert trunk_grad == 0.0


def test_alloc_loss_reaches_the_trunk_by_default():
    alloc_grad, trunk_grad = _alloc_grads(False)
    assert alloc_grad > 0.0
    assert trunk_grad > 0.0
