"""Local Agent Guarantee Network API."""
import os
from secrets import token_urlsafe
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
import psycopg
from psycopg.types.json import Jsonb
from web3.exceptions import ContractLogicError, Web3Exception

from . import chain, finance, simulations, uniswap
from .models import AgentRegistration, Demo, Policy
from .storage import agents, bearer, db, deployment, digest, require_org, scope

app = FastAPI(title="Agent Guarantee Network")
router = APIRouter(prefix="/v1")
SEED = (
    ("Atlas", "undersupplied-borrower", "Compute", 300, 80),
    ("Relay", "guarantor-alpha", "Data", 900, 150),
    ("Meridian", "guarantor-beta", "Research", 800, 175),
    ("Beacon", "service-provider", "Execution", 420, 130),
    ("Quartz", "research-agent", "Research", 350, 100),
    ("Vector", "operations-agent", "Compute", 250, 90),
)


@app.exception_handler(Web3Exception)
def chain_error(_, error):
    if isinstance(error, ContractLogicError):
        return JSONResponse({"detail": "Local contract rejected the transaction"}, status_code=409)
    return JSONResponse({"detail": "Local chain temporarily unavailable"}, status_code=503)


@app.get("/healthz")
def health():
    try:
        with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=2) as conn:
            conn.execute("SELECT 1")
    except (KeyError, psycopg.Error):
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ok"}


@router.post("/organizations/demo")
def create_demo(body: Demo = Demo(), connection=Depends(db),
                credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    slug = body.slug or f"demo-{uuid4().hex}"
    connection.execute("SELECT pg_advisory_xact_lock(31337)")
    existing = connection.execute("SELECT * FROM organizations WHERE slug = %s", (slug,)).fetchone()
    if existing:
        if credentials and digest(credentials.credentials) == existing["token_digest"]:
            return {"id": existing["id"], "slug": slug, "demoToken": credentials.credentials,
                    "deployment": deployment(existing)}
        raise HTTPException(409, "This demo slug already exists")
    identifier, token = uuid4(), token_urlsafe(32)
    addresses, accounts = chain.deploy([seed[3] * 1_000_000 for seed in SEED])
    connection.execute(
        "INSERT INTO organizations (id, slug, token_digest, deployment, genesis) VALUES (%s, %s, %s, %s, %s)",
        (identifier, slug, digest(token), Jsonb(addresses), chain.identity()),
    )
    for position, (name, role, sector, _, reserve) in enumerate(SEED):
        connection.execute("INSERT INTO agents VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                           (uuid4(), identifier, position, name, accounts[position], role, sector, reserve * 1_000_000))
    return {"id": identifier, "slug": slug, "demoToken": token, "deployment": addresses}


@router.post("/agents")
def register_agent(body: AgentRegistration, org=Depends(scope), connection=Depends(db)):
    deployment(org)
    position = len(agents(connection, org))
    accounts = chain.client().eth.accounts[1:]
    if position >= min(8, len(accounts)):
        raise HTTPException(409, "This demo has reached its agent limit")
    identifier = uuid4()
    connection.execute("INSERT INTO agents VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                       (identifier, org["id"], position, body.name, accounts[position],
                        f"registered-{position + 1}", "Operations", 0))
    return {"id": identifier, "wallet": accounts[position]}


@router.get("/organizations/{identifier}/network")
def network(identifier: UUID, org=Depends(scope), connection=Depends(db)):
    require_org(org, identifier)
    addresses = deployment(org)
    vault = chain.instance("CollateralVault", addresses["collateralVault"])
    token = chain.instance("MockUSDC", addresses["token"])
    block = chain.client().eth.block_number
    indebted = connection.execute(
        "SELECT borrower_id, sum(outstanding_amount) AS amount FROM loans WHERE org_id = %s GROUP BY borrower_id",
        (identifier,),
    )
    debts = {row["borrower_id"]: int(row["amount"]) for row in indebted}
    guarantees = connection.execute(
        "SELECT g.*, l.borrower_id FROM guarantees g JOIN loans l ON l.id = g.loan_id "
        "WHERE l.org_id = %s AND l.status = 'active' ORDER BY l.id, g.guarantor_id", (identifier,),
    ).fetchall()
    edges = [{"fromAgentId": row["guarantor_id"], "toAgentId": row["borrower_id"],
              "amountBaseUnits": str(row["remaining_amount"]), "type": "guarantee"} for row in guarantees]
    records = []
    for row in agents(connection, org):
        free, locked = vault.functions.collateral(row["wallet"]).call(block_identifier=block)
        records.append({
            "id": row["id"], "name": row["name"], "wallet": row["wallet"], "roleLabel": row["role"],
            "sector": row["sector"], "ownDebtBaseUnits": str(debts.get(row["id"], 0)),
            "collateralFreeBaseUnits": str(free), "collateralLockedBaseUnits": str(locked),
            "reserveBaseUnits": str(max(row["reserve"], (free * org["reserve_floor_bps"] + 9999) // 10000)),
            "activeGuarantees": [edge for edge in edges if edge["fromAgentId"] == row["id"]],
        })
    cash = token.functions.balanceOf(addresses["liquidityVault"]).call(block_identifier=block)
    snapshot = digest(repr((records, cash)))[:16]
    return {"organizationId": identifier, "snapshotVersion": snapshot, "agents": records,
            "edges": edges, "lenderCashBaseUnits": str(cash)}


@router.get("/organizations/{identifier}/policy")
def get_policy(identifier: UUID, org=Depends(scope)):
    require_org(org, identifier)
    return {"reserveFloorBps": org["reserve_floor_bps"], "asset": "mockUSDC", "modelVersion": "1"}


@router.patch("/organizations/{identifier}/policy")
def update_policy(identifier: UUID, body: Policy, org=Depends(scope), connection=Depends(db)):
    require_org(org, identifier)
    connection.execute("UPDATE organizations SET reserve_floor_bps = %s WHERE id = %s",
                       (body.reserveFloorBps, identifier))
    return body


router.include_router(finance.router)
router.include_router(simulations.router)
router.include_router(uniswap.router)
app.include_router(router)
