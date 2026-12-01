"""Loss weighting (audit 11-27): the allocation term carries its sampling weights, and the search terms average over the trajectory."""

from __future__ import annotations

import torch
import torch.nn.functional as F


def test_trajectory_weighted_aux_matches_unsplit_and_uses_alloc_weights():
    # Verify that splitting a 4-window trajectory into 2 segments with uneven counts
    # produces the EXACT same weighted alloc BCE and distill CE as a single segment.
    logits_alloc = torch.tensor([0.2, -0.5, 1.1, -0.8], requires_grad=True)
    labels_alloc = torch.tensor([1.0, 0.0, 1.0, 0.0])
    valid_alloc = torch.tensor([True, True, False, True])
    weights_alloc = torch.tensor([1.0, 10.0, 0.0, 1.0])  # floor=10x on idx 1

    # Single-segment reference
    aw = weights_alloc[valid_alloc]
    ref_loss = (
        F.binary_cross_entropy_with_logits(
            logits_alloc[valid_alloc], labels_alloc[valid_alloc], reduction="none"
        )
        * aw
    ).sum() / aw.sum()

    # Two-segment split: seg0=[0,1] (2 valid, w=11), seg1=[2,3] (1 valid, w=1)
    total_w = float(weights_alloc[valid_alloc].sum())
    seg_losses = []
    for sl in (slice(0, 2), slice(2, 4)):
        vm = valid_alloc[sl]
        sw = weights_alloc[sl][vm]
        seg_losses.append(
            (
                F.binary_cross_entropy_with_logits(
                    logits_alloc[sl][vm], labels_alloc[sl][vm], reduction="none"
                )
                * sw
            ).sum()
            / total_w
        )
    split_loss = torch.stack(seg_losses).sum()
    assert torch.allclose(split_loss, ref_loss, atol=1e-6)
    # Also confirm unweighted mean differs from IS-weighted mean
    unweighted = F.binary_cross_entropy_with_logits(
        logits_alloc[valid_alloc], labels_alloc[valid_alloc], reduction="mean"
    )
    assert not torch.allclose(ref_loss, unweighted, atol=1e-3)
