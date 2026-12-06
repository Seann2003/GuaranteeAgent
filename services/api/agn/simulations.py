"""Synthetic portfolio stress and durable event replay, independent of the chain."""
from collections import defaultdict
import json
from random import Random
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse
from psycopg.types.json import Jsonb

from . import uniswap
from .models import Simulation
from .planner import Donor, allocate
from .storage import as_agent_map, db, scope

router = APIRouter()
ASSUMPTIONS = {
    "probabilities": "hypothetical", "historicalPriceAnchor": "2024-08-05", "modelVersion": "1",
    "notes": "Synthetic collateral, operating buffers and loan book. Shocks are hypothetical.",
}


def simulate(inputs, people):
    random = Random(inputs["seed"])
    shock = inputs["priceShocksBps"].get("mockUSDC", 0)
    strategy = inputs["strategy"]
    trace, edges = [], []
    own = {agent: random.randrange(160, 240) * 1_000_000 for agent in people}
    buffers = {agent: random.randrange(150, 230) * 1_000_000 for agent in people}
    spare = {agent: random.randrange(340, 470) * 1_000_000 for agent in people}
    portfolio = {}
    exposure = defaultdict(int)
    dependents = defaultdict(list)

    def emit(kind, round_number, source=None, target=None, amount=0):
        trace.append({"seq": len(trace) + 1, "type": kind, "round": round_number,
                      "fromAgentId": source, "toAgentId": target, "amountBaseUnits": str(amount),
                      "asset": "mockUSDC", "mode": "simulation"})

    for link in inputs["dependencies"]:
        dependents[link["providerId"]].append((link["dependentId"], int(link["costBaseUnits"])))
        edges.append({"type": "dependency", "fromAgentId": link["providerId"], "toAgentId": link["dependentId"],
                      "amountBaseUnits": link["costBaseUnits"]})
    for index, agent in enumerate(people):
        peers = [person for person in people[index + 1:] + people[:index] if exposure[person] < spare[person]][:2]
        cap = 145_000_000 * inputs["guaranteeCapBps"] // 10000
        donors = [Donor(person, spare[person] - exposure[person], buffers[person] // 2, cap) for person in peers]
        plan = allocate(own[agent] + 165_000_000, own[agent], 500_000_000, donors, strategy)
        portfolio[agent] = plan
        emit("LOAN_FUNDED", 0, target=agent, amount=int(plan["fundedBaseUnits"]))
        for pledge in plan["commitments"]:
            donor, amount = pledge["guarantorId"], int(pledge["maxClaimBaseUnits"])
            exposure[donor] += amount
            edges.append({"type": "guarantee", "fromAgentId": donor, "toAgentId": agent,
                          "amountBaseUnits": str(amount)})

    emit("MARKET_SHOCK", 0)
    recoverable = {agent: spare[agent] * (10000 - shock) // 10000 for agent in people}
    costs = defaultdict(int)
    batch = list(dict.fromkeys(inputs["initialDefaultAgentIds"]))
    defaulted = set(batch)
    principal = recovery = rounds = 0
    while batch:
        for agent in batch:
            emit("AGENT_DEFAULTED", rounds, source=agent)
            plan = portfolio[agent]
            debt = int(plan["fundedBaseUnits"])
            principal += debt
            direct = own[agent] * (10000 - shock) // 10000
            remaining = debt - direct
            for pledge in plan["commitments"]:
                donor = pledge["guarantorId"]
                claim = min(remaining, recoverable[donor], int(pledge["maxClaimBaseUnits"]))
                if claim:
                    recoverable[donor] -= claim
                    costs[donor] += claim
                    remaining -= claim
                    emit("GUARANTEE_CLAIMED", rounds, donor, agent, claim)
            recovery += debt - remaining
            emit("RECOVERY_RECORDED", rounds, source=agent, amount=debt - remaining)
            if remaining:
                emit("LOSS_RECORDED", rounds, source=agent, amount=remaining)
            for dependent, cost in dependents[agent]:
                costs[dependent] += cost
                emit("DEPENDENCY_COST", rounds, agent, dependent, cost)
        batch = [agent for agent in people if agent not in defaulted and costs[agent] > buffers[agent]]
        if batch:
            rounds += 1
            defaulted.update(batch)

    return {
        "propagationRounds": rounds, "defaultCount": len(defaulted),
        "portfolioCreditBaseUnits": str(sum(int(plan["fundedBaseUnits"]) for plan in portfolio.values())),
        "defaultedPrincipalBaseUnits": str(principal), "recoveryBaseUnits": str(recovery),
        "lossBaseUnits": str(principal - recovery),
    }, trace, edges


@router.post("/simulations", status_code=202)
def start(body: Simulation, org=Depends(scope), connection=Depends(db)):
    people = list(as_agent_map(connection, org))
    inputs = body.model_dump(mode="json", exclude_none=True)
    identifiers = set(inputs["initialDefaultAgentIds"])
    for link in inputs["dependencies"]:
        if link["providerId"] == link["dependentId"]:
            raise HTTPException(422, "Dependency endpoints must differ")
        identifiers.update((link["providerId"], link["dependentId"]))
    if not identifiers <= set(people):
        raise HTTPException(404, "Scenario agent not found")
    if body.marketReferenceBlock is not None:
        market = uniswap.reference(int(body.marketReferenceBlock))
        if inputs["priceShocksBps"].get("mockUSDC") != market["scenarioShockBps"]:
            raise HTTPException(422, "The scenario shock differs from the selected Uniswap market reference")
        inputs["marketReference"] = market
    metrics, trace, edges = simulate(inputs, people)
    comparisons = {method: simulate({**inputs, "strategy": method}, people)[0]
                   for method in ("isolated", "fixed", "guarded_proportional", "risk_scored")}
    scenario_id, run_id = uuid4(), uuid4()
    connection.execute("INSERT INTO scenarios VALUES (%s, %s, %s)", (scenario_id, org["id"], Jsonb(inputs)))
    connection.execute("INSERT INTO simulation_runs VALUES (%s, %s, 'completed', %s)",
                       (run_id, scenario_id, Jsonb({"metrics": metrics, "edges": edges, "comparisons": comparisons})))
    with connection.cursor() as cursor:
        cursor.executemany("INSERT INTO replay_events VALUES (%s, %s, %s, %s)",
                           [(run_id, event["seq"], event["type"], Jsonb(event)) for event in trace])
    return {"id": run_id, "inputs": inputs}


def get_run(connection, org, run_id):
    row = connection.execute(
        "SELECT r.status, r.metrics, s.inputs FROM simulation_runs r JOIN scenarios s ON s.id = r.scenario_id "
        "WHERE r.id = %s AND s.org_id = %s", (run_id, org["id"]),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Simulation not found")
    return row


@router.get("/simulations/{run_id}")
def read(run_id: UUID, org=Depends(scope), connection=Depends(db)):
    row = get_run(connection, org, run_id)
    return {"id": run_id, "status": row["status"], "inputs": row["inputs"], "mode": "simulation",
            "assumptions": ASSUMPTIONS, **row["metrics"]}


def replay_payloads(connection, org, run_id, after=0):
    get_run(connection, org, run_id)
    rows = connection.execute(
        "SELECT payload FROM replay_events WHERE run_id = %s AND seq > %s ORDER BY seq",
        (run_id, after),
    ).fetchall()
    return [dict(row["payload"], runId=str(run_id)) for row in rows]


@router.get("/simulations/{run_id}/trace")
def trace(run_id: UUID, org=Depends(scope), connection=Depends(db)):
    return replay_payloads(connection, org, run_id)


@router.get("/simulations/{run_id}/events")
def events(run_id: UUID, last_event_id: int = Header(default=0, ge=0),
           org=Depends(scope), connection=Depends(db)):
    payloads = replay_payloads(connection, org, run_id)
    return StreamingResponse(
        (f"id: {event['seq']}\ndata: {json.dumps(event)}\n\n" for event in payloads),
        media_type="text/event-stream",
    )
