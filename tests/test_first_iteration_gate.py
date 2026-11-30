"""The serve-path gate on a launch's first iteration (selfplay.py): what it
reads from the generation server's counts file, and when it halts."""

import json

from anvil.training.selfplay import first_iteration_gate, guard_decision, serve_health

# the fleet's merged counts for one iteration where Monte Carlo rollouts
# reached the live bridge: most asks declined as "nothing to decide"
MC_COUNTS = {
    "cast": 51234,
    "fallbacks": {
        "mtg.priority": 22650,
        "mtg.attack": 7724,
        "mtg.block": 2347,
        "mtg.surface.target": 262,
    },
    "model_errors": {"mtg.priority": 700, "mtg.block": 82},
    "servers": 2,
}


def _write(tmp_path, counts):
    p = tmp_path / "mu.jsonl.counts.json"
    p.write_text(json.dumps(counts))
    return p


def test_serve_health_sums_the_servers_declines_by_tag(tmp_path):
    h = serve_health(_write(tmp_path, MC_COUNTS))
    assert h["fallbacks_total"] == 22650 + 7724 + 2347 + 262
    assert h["model_errors_total"] == 782
    assert h["fallbacks"]["mtg.attack"] == 7724


def test_serve_health_of_a_clean_server_is_all_zero(tmp_path):
    h = serve_health(_write(tmp_path, {"cast": 9, "fallbacks": {}, "servers": 2}))
    assert h == {"fallbacks": {}, "fallbacks_total": 0, "model_errors": {}, "model_errors_total": 0}


def test_serve_health_reads_a_counts_file_from_before_the_model_error_count(tmp_path):
    h = serve_health(_write(tmp_path, {"fallbacks": {"mtg.priority": 3}}))
    assert h["fallbacks_total"] == 3 and h["model_errors_total"] == 0


def test_serve_health_is_none_without_a_counts_file(tmp_path):
    assert serve_health(tmp_path / "mu.jsonl.counts.json") is None


def test_the_gate_passes_a_clean_first_iteration(tmp_path):
    h = serve_health(_write(tmp_path, {"fallbacks": {}}))
    assert first_iteration_gate(h, 0) == []
    assert first_iteration_gate(h, 5) == []  # the level a sound serve path shows


def test_the_gate_halts_on_declined_asks_and_names_the_largest_tags(tmp_path):
    flags = first_iteration_gate(serve_health(_write(tmp_path, MC_COUNTS)), 0)
    assert len(flags) == 1
    assert "server fallbacks 32983 > 0" in flags[0]
    assert "mtg.priority 22650" in flags[0] and "model errors 782" in flags[0]


def test_the_gate_halts_on_a_tripwire_count_above_its_bar(tmp_path):
    h = serve_health(_write(tmp_path, {"fallbacks": {}}))
    assert first_iteration_gate(h, 11) == ["gate: tripwire_viol 11 > 10"]
    assert first_iteration_gate(h, 11, tripwire_max=20) == []


def test_the_gate_fails_closed_when_the_server_left_no_counts():
    assert first_iteration_gate(None, 0) == ["gate: the generation server left no counts file"]


def test_a_raised_fallback_bar_lets_a_known_level_through(tmp_path):
    h = serve_health(_write(tmp_path, MC_COUNTS))
    assert first_iteration_gate(h, 0, fallbacks_max=40000) == []


def test_a_gate_breach_halts_even_where_the_guards_roll_back():
    gate = ["gate: tripwire_viol 11 > 10"]
    # the loop passes "halt" for the action whenever the gate fired
    kind, _, entry = guard_decision(gate, "halt", 0, None, 3, 3e-5, 1.0, 0.5, 0.0)
    assert kind == "halt" and entry is None
