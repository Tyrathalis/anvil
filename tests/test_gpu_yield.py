"""The GPU yield (the crude autoscaler, 09-14): pmon parsing, the foreign
rule (outside our session AND actually using the card), the hysteresis."""

from anvil.bridge.harness import gpu_yield as gy

PMON = """\
# gpu         pid   type     sm    mem    enc    dec    jpg    ofa     fb   ccpm    command
# Idx           #    C/G      %      %      %      %      %      %     MB     MB    name
    0       1750     C      -      -      -      -      -      -    386      0    python
    0       2390   C+G      -      -      -      -      -      -    137      0    kwin_wayland
    0       2498     G      -      -      -      -      -      -    113      0    plasmashell
    0       9001     C     85     40      -      -      -      -   9120      0    python
    0       9002     C      3      1      -      -      -      -   1400      0    python
"""


def test_parse_pmon_by_header():
    ps = {p.pid: p for p in gy.parse_pmon(PMON)}
    assert ps[1750].fb_mb == 386 and ps[1750].sm == 0 and ps[1750].kind == "C"
    assert ps[9001].fb_mb == 9120 and ps[9001].sm == 85
    assert ps[2498].kind == "G"
    assert ps[9001].name == "python"


def test_foreign_rule(monkeypatch):
    procs = gy.parse_pmon(PMON)
    # 9001 is ours (same sid); 9002 uses 1.4 GB from another session; 1750 idle
    monkeypatch.setattr(gy, "_sid", lambda pid: 77 if pid == 9001 else 5)
    monkeypatch.setattr(gy, "_is_anvil_server", lambda pid: False)
    f = gy.foreign_procs(procs, own_sid=77)
    assert [p.pid for p in f] == [9002]
    # an Anvil model server from another session is still ours
    monkeypatch.setattr(gy, "_is_anvil_server", lambda pid: pid == 9002)
    assert gy.foreign_procs(procs, own_sid=77) == []
    # everything foreign: the graphics-only and the idle context still do not count
    monkeypatch.setattr(gy, "_sid", lambda pid: 5)
    monkeypatch.setattr(gy, "_is_anvil_server", lambda pid: False)
    assert sorted(p.pid for p in gy.foreign_procs(procs, own_sid=77)) == [9001, 9002]


def test_hysteresis(monkeypatch):
    monkeypatch.setattr(gy, "_sid", lambda pid: 5)
    monkeypatch.setattr(gy, "_is_anvil_server", lambda pid: False)
    now = {"t": 0.0}
    state = {"procs": []}
    y = gy.GpuYield(own_sid=77, on_s=60, off_s=120, sample_s=30,
                    sampler=lambda: state["procs"], clock=lambda: now["t"])
    busy = [gy.GpuProc(9001, "C", 85, 9120, "python")]

    def step(dt, procs):
        now["t"] += dt
        state["procs"] = procs
        return y.poll()

    assert step(0, []) is False
    assert step(30, busy) is False       # present since t=30
    assert step(30, busy) is False       # held 30 s < 60
    assert step(30, busy) is True        # held 60 s -> yielding
    assert step(30, []) is True          # absent since t=120
    assert step(60, []) is True          # 60 s absent < 120
    assert step(60, []) is False         # 120 s absent -> resumed
    # a sample within sample_s is skipped (state unchanged)
    state["procs"] = busy
    now["t"] += 10
    assert y.poll() is False
    assert y.describe() == ""


def test_no_nvidia_smi_never_yields():
    y = gy.GpuYield(own_sid=1, sampler=lambda: None, clock=lambda: 1e6)
    assert y.poll() is False


def test_graphics_client_counts_by_memory_only_at_the_training_gate(monkeypatch):
    # the compositor at 20% utilization and 206 MB tripped the training gate once (11-27);
    # a pure compute process ramping up at the same figures still counts
    monkeypatch.setattr(gy, "_sid", lambda pid: 5)
    monkeypatch.setattr(gy, "_is_anvil_server", lambda pid: False)
    procs = [
        gy.GpuProc(pid=1, kind="C+G", sm=20.0, fb_mb=206.0, name="kwin_wayland"),
        gy.GpuProc(pid=2, kind="C", sm=29.0, fb_mb=620.0, name="python"),
        gy.GpuProc(pid=3, kind="C+G", sm=0.0, fb_mb=3189.0, name="Wow.exe"),
    ]
    assert [p.pid for p in gy.foreign_procs(procs, own_sid=77)] == [1, 2, 3]
    assert [p.pid for p in gy.foreign_procs(procs, own_sid=77, graphics_by_memory=True)] == [2, 3]
    y = gy.GpuYield(own_sid=77, on_s=0.0, graphics_by_memory=True, sampler=lambda: procs[:1], clock=lambda: 0.0)
    assert y.poll() is False


def test_a_program_that_only_draws_counts_from_its_own_floor(monkeypatch):
    monkeypatch.setattr(gy, "_sid", lambda pid: 5)
    monkeypatch.setattr(gy, "_is_anvil_server", lambda pid: False)
    game, desktop = gy.GpuProc(1, "G", 60, 5000, "game"), gy.GpuProc(2, "G", 60, 900, "browser")
    assert gy.foreign_procs([game, desktop], own_sid=77) == []
    assert gy.foreign_procs([game, desktop], own_sid=77, graphics_mb=2048) == [game]
