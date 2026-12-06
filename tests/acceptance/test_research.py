"""Reproduce the supplied full-size synthetic benchmark and validate its outputs."""
import csv
from decimal import Decimal
from pathlib import Path
import math
import os
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
REFERENCE = {
    123456: (25588.59, 28212.33, 1.192, 1.190, 1.125, 1.117),
    987654: (25738.46, 28257.48, 1.157, 1.153, 1.103, 1.098),
}


@pytest.mark.parametrize("seed", list(REFERENCE))
def test_frozen_research_reference(seed):
    env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
    result = subprocess.run(
        [sys.executable, str(ROOT / "research/guarantee_network_sim.py"), str(seed), "240", "160"],
        cwd=ROOT, env=env, text=True, capture_output=True, check=True, timeout=105,
    )
    evidence = Path(os.environ.get("AGN_EVIDENCE_DIR", ROOT / "test-results"))
    evidence.mkdir(exist_ok=True)
    (evidence / f"research-{seed}.csv.txt").write_text(result.stdout, encoding="utf-8")
    header, *lines = result.stdout.splitlines()
    assert header.startswith(f"seed {seed} organizations 240 paths per org 160 demand ")
    assert lines[-1].startswith("PASS: no double pledging")
    methods = {row.pop("method"): row for row in csv.DictReader(lines[:-1])}
    assert len(methods) == 21
    for metrics in methods.values():
        assert all(math.isfinite(float(value)) and float(value) >= 0 for value in metrics.values())
        assert 0 < Decimal(metrics["demand_pct"]) <= 100
        assert Decimal(metrics["loss_pct"]) <= Decimal(metrics["extreme_loss_pct"]) <= 100
    isolated, matched, *loss = REFERENCE[seed]
    assert float(methods["isolated"]["credit"]) == pytest.approx(isolated, abs=0.05)
    names = ["matched-0.5", "reserve-0.5", "greedy-0.5", "lp-0.5"]
    assert {row["credit"] for name, row in methods.items() if name in names} == {f"{matched:.2f}"}
    for name, expected in zip(names, loss, strict=True):
        assert float(methods[name]["loss_pct"]) == pytest.approx(expected, abs=0.004)
    assert methods["isolated"]["claim_dollars"] == "0.00"
    assert int(methods["greedy-0.5"]["max_depth"]) >= 2
    assert Decimal(methods["greedy-0.5"]["multi_round_pct"]) > 0
