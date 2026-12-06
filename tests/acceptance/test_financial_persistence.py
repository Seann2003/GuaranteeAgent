"""Read the UI-created loans on a fresh API process and verify committed SQL records."""
import json
import os
from pathlib import Path

import httpx
import psycopg
import pytest

from uuid import uuid4

from test_api import call, demo


@pytest.mark.parametrize("state", ["repaid", "defaulted"])
def test_browser_financial_records_survive_restart(state):
    evidence = Path(os.environ["AGN_EVIDENCE_DIR"])
    data = json.loads((evidence / f"{state}.json").read_text(encoding="utf-8"))
    with httpx.Client(base_url=os.environ["AGN_API_URL"], timeout=15) as client:
        org = data["organizationId"]
        action = data["payment"]
        other_org, other_auth = demo(client, "financial-outsider-" + uuid4().hex[:12])
        assert other_org != org and action["chainId"] == 31337
        call(client, "GET", f"/v1/loans/{data['loanId']}", headers=other_auth, code=404)
        if state == "repaid":
            call(client, "GET", f"/v1/simulations/{data['runId']}", headers=other_auth, code=404)

    with psycopg.connect(os.environ["DATABASE_URL"]) as connection:
        row = connection.execute(
            "SELECT status, outstanding_amount, funded_amount FROM loans WHERE id = %s AND org_id = %s",
            (data["loanId"], org),
        ).fetchone()
        assert row == (state, 0, int(data["funded"]))
        guarantees = connection.execute(
            "SELECT max_amount, remaining_amount FROM guarantees WHERE loan_id = %s", (data["loanId"],)
        ).fetchall()
        assert len(guarantees) == len(data["caps"]) > 0
        assert sorted(cap for cap, _ in guarantees) == sorted(map(int, data["caps"]))
        assert all(remaining == 0 for _, remaining in guarantees)
        row = connection.execute(
            "SELECT chain_id, log_index, finality_status FROM payments WHERE loan_id = %s AND tx_hash = %s",
            (data["loanId"], action["transactionHash"]),
        ).fetchall()
        assert row == [(31337, action["logIndex"], "confirmed")]
        if state == "repaid":
            rows = connection.execute(
                "SELECT e.seq FROM replay_events e JOIN simulation_runs r ON r.id = e.run_id "
                "JOIN scenarios s ON s.id = r.scenario_id "
                "WHERE s.org_id = %s AND r.id = %s AND r.status = 'completed' ORDER BY e.seq",
                (org, data["runId"]),
            ).fetchall()
            assert rows == [(seq,) for seq in range(1, data["eventCount"] + 1)]
