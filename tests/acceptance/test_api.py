"""Black-box API assertions and a PostgreSQL persistence oracle."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import sys
from uuid import uuid4

import httpx
import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from local import api, fresh_api_endpoint

REQUESTED = 1_000_000_000
METHODS = {"isolated", "fixed", "guarded_proportional", "risk_scored"}


def call(client, method, path, *, code=200, **kwargs):
    response = client.request(method, path, **kwargs)
    assert response.status_code == code, response.text
    return response.json()


def demo(client, slug, auth=None):
    result = call(client, "POST", "/v1/organizations/demo", json={"slug": slug}, headers=auth)
    assert result["id"] and result["demoToken"]
    auth = {"Authorization": f"Bearer {result['demoToken']}"}
    return result["id"], auth


def network(client, org, auth):
    value = call(client, "GET", f"/v1/organizations/{org}/network", headers=auth)
    assert value["organizationId"] == org and value["snapshotVersion"]
    return value


def amount(value):
    assert isinstance(value, str) and re.fullmatch(r"0|[1-9][0-9]*", value), value
    return int(value)


def request_body(borrower, value=REQUESTED):
    return {
        "borrowerId": borrower, "amountBaseUnits": str(value),
        "purpose": "Independent acceptance", "durationSeconds": 600,
    }


def create_credit(client, headers, borrower, key, value=REQUESTED):
    return call(client, "POST", "/v1/credit-requests",
                headers={**headers, "Idempotency-Key": key}, json=request_body(borrower, value))


def roles(value):
    return {agent["roleLabel"]: agent for agent in value["agents"]}


def test_registry_and_scoped_restart():
    env = fresh_api_endpoint(os.environ)
    logs = Path(env["AGN_EVIDENCE_DIR"])
    suffix = uuid4().hex[:10]
    with httpx.Client(base_url=env["AGN_API_URL"], timeout=10) as client:
        with api(env, logs, "persist-before") as first:
            org, auth = demo(client, "registry-" + suffix)
            assert demo(client, "registry-" + suffix, auth)[0] == org
            outsider, other_auth = demo(client, "outsider-" + suffix)
            assert org != outsider
            original = network(client, org, auth)
            agents = roles(original)
            assert len(agents) == len(original["agents"]) >= 6
            borrower = agents["undersupplied-borrower"]["id"]
            fields = ("ownDebtBaseUnits", "collateralFreeBaseUnits", "collateralLockedBaseUnits", "reserveBaseUnits")
            for agent in agents.values():
                assert agent["id"] and agent["name"] and isinstance(agent["activeGuarantees"], list)
                for field in fields:
                    amount(agent[field])
            assert len({tuple(agent[field] for field in fields) for agent in agents.values()}) > 1
            call(client, "GET", f"/v1/organizations/{org}/network", headers=other_auth, code=404)
            call(client, "POST", "/v1/organizations/demo", headers=other_auth,
                 json={"slug": "registry-" + suffix}, code=409)
            call(client, "POST", "/v1/agents", json={"name": "Unauthenticated"}, code=401)
            call(client, "POST", "/v1/credit-requests", headers={**other_auth, "Idempotency-Key": suffix},
                 json=request_body(borrower), code=404)
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(create_credit, client, auth, borrower, suffix) for _ in range(2)]
                first_request, second_request = [future.result() for future in futures]
            assert first_request["id"] == second_request["id"]
            request_id = first_request["id"]
            call(client, "POST", "/v1/credit-requests", headers={**auth, "Idempotency-Key": suffix},
                 json=request_body(borrower, REQUESTED + 1), code=409)
            compared = call(client, "POST", f"/v1/credit-requests/{request_id}/compare", headers=auth, json={})
            plans = {plan["id"] for plan in compared["plans"]}
        restart_env = fresh_api_endpoint(env)
        client.base_url = restart_env["AGN_API_URL"]
        with api(restart_env, logs, "persist-after") as restarted:
            assert restarted.pid != first.pid
            assert roles(network(client, org, auth)) == agents
            assert create_credit(client, auth, borrower, suffix)["id"] == request_id
            assert call(client, "GET", f"/v1/credit-requests/{request_id}", headers=auth)["id"] == request_id

    with psycopg.connect(env["DATABASE_URL"]) as connection:
        assert connection.execute(
            "SELECT id::text FROM credit_requests WHERE org_id = %s AND idempotency_key = %s",
            (org, suffix),
        ).fetchall() == [(request_id,)]
        assert {row[0] for row in connection.execute(
            "SELECT id::text FROM plans WHERE request_id = %s", (request_id,)
        )} == plans
        assert {row[0] for row in connection.execute(
            "SELECT id::text FROM agents WHERE org_id = %s", (org,)
        )} == {agent["id"] for agent in agents.values()}


def compare(client, auth, request_id, body):
    result = call(client, "POST", f"/v1/credit-requests/{request_id}/compare", headers=auth, json=body)
    plans = {p["method"]: p for p in result["plans"]}
    assert len(plans) == len(result["plans"]) == 4 and set(plans) == METHODS
    return plans


def test_integer_reference_planner():
    with httpx.Client(base_url=os.environ["AGN_API_URL"], timeout=10) as client:
        org, auth = demo(client, "planner-" + uuid4().hex[:12])
        seeded = roles(network(client, org, auth))
        borrower = seeded["undersupplied-borrower"]["id"]
        request = create_credit(client, auth, borrower, uuid4().hex)
        assert request["borrowerId"] == borrower and amount(request["amountBaseUnits"]) == REQUESTED
        donors = {
            seeded["guarantor-alpha"]["id"]: {
                "eligibleBaseUnits": "450000000", "reserveBaseUnits": "250000000", "capBaseUnits": "180000000",
            },
            seeded["guarantor-beta"]["id"]: {
                "eligibleBaseUnits": "400000000", "reserveBaseUnits": "200000000", "capBaseUnits": "290000000",
            },
        }
        limits = {
            "lenderCashBaseUnits": "650000000", "borrowerEligibleBaseUnits": "300000000",
            "guarantors": [{"agentId": person, **data} for person, data in donors.items()],
        }
        plans = compare(client, auth, request["id"], {"limits": limits})
        assert amount(plans["isolated"]["fundedBaseUnits"]) == 300_000_000
        assert plans["isolated"]["commitments"] == []
        assert amount(plans["risk_scored"]["fundedBaseUnits"]) == 650_000_000
        for plan in plans.values():
            assert amount(plan["requestedBaseUnits"]) == REQUESTED
            funded = amount(plan["fundedBaseUnits"])
            own = amount(plan["borrowerCollateralBaseUnits"])
            assert 0 <= own <= 300_000_000 and funded <= 650_000_000
            assert amount(plan["shortfallBaseUnits"]) == REQUESTED - funded
            assert plan["status"] in {"partial", "rejected"}
            assert plan["assumptions"] and plan["claimRisk"]["hypothetical"] is True
            commitments = plan["commitments"]
            assert len({pledge["guarantorId"] for pledge in commitments}) == len(commitments)
            total = 0
            for pledge in commitments:
                donor = donors[pledge["guarantorId"]]
                cap = min(amount(donor["capBaseUnits"]),
                          amount(donor["eligibleBaseUnits"]) - amount(donor["reserveBaseUnits"]))
                pledged = amount(pledge["maxClaimBaseUnits"])
                assert 0 < pledged <= cap
                total += pledged
            assert own + total == funded
            assert amount(plan["claimRisk"]["worstCaseClaimBaseUnits"]) == total
        matched = compare(client, auth, request["id"], {"limits": limits, "matchedCreditBaseUnits": "250000000"})
        assert {amount(plan["fundedBaseUnits"]) for plan in matched.values()} == {250_000_000}
        constrained = compare(client, auth, request["id"], {
            "limits": {**limits, "lenderCashBaseUnits": "0"}, "allowPartial": False,
        })
        for plan in constrained.values():
            assert (plan["status"], plan["fundedBaseUnits"], plan["shortfallBaseUnits"], plan["commitments"]) == (
                "rejected", "0", str(REQUESTED), [],
            )


def events(client, run_id, auth, after=None):
    headers = {**auth, "Accept": "text/event-stream"}
    if after is not None:
        headers["Last-Event-ID"] = str(after)
    import json

    with client.stream("GET", f"/v1/simulations/{run_id}/events", headers=headers) as response:
        assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
        previous_id = None
        result = []
        for line in response.iter_lines():
            if line.startswith("id:"):
                previous_id = int(line.split(":", 1)[1])
            if line.startswith("data:"):
                event = json.loads(line.split(":", 1)[1])
                assert event["seq"] == previous_id
                result.append(event)
        return result


def assert_simulation(client, auth, inputs):
    import time

    run_id = call(client, "POST", "/v1/simulations", headers=auth, json=inputs, code=202)["id"]
    deadline = time.monotonic() + 15
    while True:
        result = call(client, "GET", f"/v1/simulations/{run_id}", headers=auth)
        if result["status"] == "completed":
            break
        assert result["status"] in {"queued", "running"} and time.monotonic() < deadline, result
        time.sleep(0.1)
    assert result["mode"] == "simulation"
    assert result["assumptions"]["probabilities"] == "hypothetical"
    assert result["assumptions"]["historicalPriceAnchor"] == "2024-08-05"
    trace = events(client, run_id, auth)
    assert [event["seq"] for event in trace] == list(range(1, len(trace) + 1))
    assert all(event["mode"] == "simulation" and event["runId"] == run_id and
               not event.get("transactionHash") and not event.get("confirmationStatus") for event in trace)
    assert all(amount(event["amountBaseUnits"]) >= 0 for event in trace)
    principal, recovery, loss = (amount(result["metrics"][key])
                                 for key in ("defaultedPrincipalBaseUnits", "recoveryBaseUnits", "lossBaseUnits"))
    assert principal > 0 and recovery + loss == principal
    assert sum(amount(event["amountBaseUnits"]) for event in trace if event["type"] == "LOSS_RECORDED") == loss
    return result, trace


def test_repeatable_cascade():
    with httpx.Client(base_url=os.environ["AGN_API_URL"], timeout=20) as client:
        org, auth = demo(client, "cascade-" + uuid4().hex[:12])
        seeded = roles(network(client, org, auth))
        borrower, alpha, beta = (seeded[role]["id"] for role in
                                 ("undersupplied-borrower", "guarantor-alpha", "guarantor-beta"))
        inputs = {
            "seed": 713, "strategy": "risk_scored", "initialDefaultAgentIds": [borrower],
            "priceShocksBps": {"mockUSDC": 2000},
            "dependencies": [
                {"providerId": borrower, "dependentId": alpha, "costBaseUnits": "900000000"},
                {"providerId": alpha, "dependentId": beta, "costBaseUnits": "900000000"},
            ],
        }
        before = call(client, "GET", f"/v1/organizations/{org}/network", headers=auth)
        first, trace = assert_simulation(client, auth, inputs)
        second, second_trace = assert_simulation(client, auth, inputs)
        normalize = lambda items: [{key: value for key, value in event.items() if key != "runId"} for event in items]
        assert first["id"] != second["id"] and first["metrics"] == second["metrics"]
        assert normalize(trace) == normalize(second_trace)
        defaults = {event["fromAgentId"]: event["round"] for event in trace if event["type"] == "AGENT_DEFAULTED"}
        assert defaults[borrower] == 0 and 0 < defaults[alpha] < defaults[beta]
        assert first["metrics"]["propagationRounds"] >= 2
        claims = [event for event in trace if event["type"] == "GUARANTEE_CLAIMED"]
        assert claims and all(amount(event["amountBaseUnits"]) > 0 for event in claims)
        costs = {(event["fromAgentId"], event["toAgentId"], event["amountBaseUnits"])
                 for event in trace if event["type"] == "DEPENDENCY_COST"}
        assert (borrower, alpha, "900000000") in costs and (alpha, beta, "900000000") in costs
        after = trace[len(trace) // 2]["seq"]
        assert events(client, first["id"], auth, after) == trace[after:]
        different, different_trace = assert_simulation(client, auth, {**inputs, "seed": 714, "dependencies": []})
        assert first["metrics"] != different["metrics"] and normalize(trace) != normalize(different_trace)
        assert call(client, "GET", f"/v1/organizations/{org}/network", headers=auth) == before

    with psycopg.connect(os.environ["DATABASE_URL"]) as connection:
        count = connection.execute(
            "SELECT count(*) FROM scenarios s JOIN simulation_runs r ON r.scenario_id = s.id "
            "WHERE s.org_id = %s AND r.id IN (%s, %s, %s)",
            (org, first["id"], second["id"], different["id"]),
        ).fetchone()
        assert count == (3,)
        persisted = connection.execute(
            "SELECT seq, type FROM replay_events WHERE run_id = %s ORDER BY seq", (first["id"],)
        ).fetchall()
        assert persisted == [(event["seq"], event["type"]) for event in trace]
