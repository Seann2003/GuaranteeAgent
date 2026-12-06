"""Credit comparison, finite demo execution, and confirmed receipt reconciliation."""
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from psycopg.types.json import Jsonb

from . import chain
from .models import Comparison, Credit, Repayment
from .planner import Donor, METHODS, allocate
from .storage import as_agent_map, credit, db, deployment, require_agent, scope

router = APIRouter()


@router.post("/credit-requests")
def request_credit(body: Credit, idempotency_key: str = Header(min_length=1, max_length=128),
                   org=Depends(scope), connection=Depends(db)):
    require_agent(as_agent_map(connection, org), body.borrowerId)
    payload = body.model_dump(mode="json")
    row = connection.execute(
        "SELECT id, payload FROM credit_requests WHERE org_id = %s AND idempotency_key = %s",
        (org["id"], idempotency_key),
    ).fetchone()
    if row:
        if row["payload"] != payload:
            raise HTTPException(409, "Request differs from the existing idempotency key")
        return {"id": row["id"], **payload}
    identifier = uuid4()
    connection.execute("INSERT INTO credit_requests VALUES (%s, %s, %s, %s)",
                       (identifier, org["id"], idempotency_key, Jsonb(payload)))
    return {"id": identifier, **payload}


@router.get("/credit-requests/{identifier}")
def get_credit(identifier: UUID, org=Depends(scope), connection=Depends(db)):
    row = credit(connection, org, identifier)
    return {"id": row["id"], **row["payload"]}


def live_plans(connection, org, request, options):
    addresses = deployment(org)
    index = as_agent_map(connection, org)
    token = chain.instance("MockUSDC", addresses["token"])
    vault = chain.instance("CollateralVault", addresses["collateralVault"])
    block = chain.client().eth.block_number
    cash = token.functions.balanceOf(addresses["liquidityVault"]).call(block_identifier=block)
    borrower = require_agent(index, request["borrowerId"])
    limits = options.limits

    def free_for(agent):
        return vault.functions.collateral(agent["wallet"]).call(block_identifier=block)[0]

    if limits.lenderCashBaseUnits is not None:
        cash = min(cash, int(limits.lenderCashBaseUnits))
    own = free_for(borrower)
    if limits.borrowerEligibleBaseUnits is not None:
        own = min(own, int(limits.borrowerEligibleBaseUnits))
    overrides = None if limits.guarantors is None else {str(item.agentId): item for item in limits.guarantors}
    if overrides is not None and len(overrides) != len(limits.guarantors):
        raise HTTPException(422, "Duplicate guarantor limit")
    if overrides is not None and not overrides.keys() <= index.keys():
        raise HTTPException(404, "Agent not found")
    donors = []
    for identifier, agent in index.items():
        if identifier == request["borrowerId"] or agent["role"] not in {"guarantor-alpha", "guarantor-beta"}:
            continue
        if overrides is not None and identifier not in overrides:
            continue
        free = free_for(agent)
        reserve = max(agent["reserve"], (free * org["reserve_floor_bps"] + 9999) // 10000)
        cap = 350_000_000
        if overrides is not None:
            limit = overrides[identifier]
            free = min(free, int(limit.eligibleBaseUnits))
            reserve = max(reserve, int(limit.reserveBaseUnits))
            cap = min(cap, int(limit.capBaseUnits))
        donors.append(Donor(identifier, free, reserve, cap))
    matched = options.matchedCreditBaseUnits
    return [allocate(int(request["amountBaseUnits"]), own, cash, donors, method,
                     int(matched) if matched is not None else None, options.allowPartial) for method in METHODS]


@router.post("/credit-requests/{identifier}/compare")
def compare(identifier: UUID, body: Comparison, org=Depends(scope), connection=Depends(db)):
    request = credit(connection, org, identifier)["payload"]
    plans = live_plans(connection, org, request, body)
    for plan in plans:
        plan["id"] = str(uuid4())
        connection.execute("INSERT INTO plans (id, request_id, payload, constraints) VALUES (%s, %s, %s, %s)",
                           (plan["id"], identifier, Jsonb(plan), Jsonb(body.model_dump(mode="json"))))
    return {"plans": plans}


def plan_row(connection, org, identifier):
    row = connection.execute(
        "SELECT p.*, r.payload AS request FROM plans p JOIN credit_requests r ON r.id = p.request_id "
        "WHERE p.id = %s AND r.org_id = %s", (identifier, org["id"]),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Plan or loan not found")
    return row


def plan_context(connection, org, row):
    index = as_agent_map(connection, org)
    plan, request = row["payload"], row["request"]
    borrower = index[request["borrowerId"]]
    pledges = [(index[item["guarantorId"]], int(item["maxClaimBaseUnits"])) for item in plan["commitments"]]
    manager = chain.instance("LoanManager", deployment(org)["loanManager"])
    return manager, chain.loan_key(row["id"]), borrower, pledges


def validate_plan(connection, org, row):
    plan = row["payload"]
    current = next(item for item in live_plans(connection, org, row["request"],
                                              Comparison.model_validate(row["constraints"]))
                   if item["method"] == plan["method"])
    if current != {key: value for key, value in plan.items() if key != "id"} or plan["status"] == "rejected":
        raise HTTPException(409, "Plan is unavailable. Compare again using current balances and policy.")


@router.post("/plans/{identifier}/accept")
def accept(identifier: UUID, org=Depends(scope), connection=Depends(db)):
    row = plan_row(connection, org, identifier)
    validate_plan(connection, org, row)
    manager, key, borrower, pledges = plan_context(connection, org, row)
    maturity = row["maturity"] or chain.now() + row["request"]["durationSeconds"]
    if maturity <= chain.now():
        raise HTTPException(409, "Approval expired. Compare again.")
    plan = row["payload"]
    funded, own = int(plan["fundedBaseUnits"]), int(plan["borrowerCollateralBaseUnits"])
    wallet_pledges = [(agent["wallet"], cap) for agent, cap in pledges]
    # Store the approved terms. Funding requests reuse these terms across retries.
    connection.execute("UPDATE plans SET maturity = %s WHERE id = %s", (maturity, identifier))
    return {"intents": [{
        "action": "fund", "planId": str(identifier), "loanId": chain.client().to_hex(key),
        "manager": manager.address, "borrower": borrower["wallet"], "amountBaseUnits": str(funded),
        "maturityTimestamp": maturity, "ownBaseUnits": str(own),
        "pledges": [{"wallet": wallet, "capBaseUnits": str(cap)} for wallet, cap in wallet_pledges],
    }]}


def reconcile(connection, org, row):
    manager, key, borrower, pledges = plan_context(connection, org, row)
    chain_loan = manager.functions.loans(key).call()
    if not chain_loan[5]:
        return None
    _, principal, outstanding, maturity, own, state = chain_loan
    events = chain.confirmed_events(manager, key)
    if not events or events[0][3] != "LOAN_FUNDED":
        raise HTTPException(503, "Funding confirmation unavailable")
    status = ("active", "repaid", "defaulted")[state - 1]
    transactions, claims = [], {}
    recovery = loss = 0
    for block, index, tx, kind, args in events:
        if kind == "GUARANTEE_CLAIMED":
            claims[args["guarantor"]] = args["amount"]
        if kind == "DEFAULT_SETTLED":
            recovery, loss = args["recovery"], args["loss"]
        transactions.append({
            "type": kind, "mode": "local-chain", "confirmationStatus": "confirmed", "chainId": chain.CHAIN_ID,
            "transactionHash": tx, "blockNumber": str(block), "logIndex": index,
            "amountBaseUnits": str(args.get("amount", recovery if kind == "DEFAULT_SETTLED" else 0)),
            "fromAgentId": str(borrower["id"]) if kind == "REPAYMENT_RECEIVED" else (
                next((str(agent["id"]) for agent, _ in pledges if agent["wallet"] == args.get("guarantor")), None)
            ),
            "toAgentId": str(borrower["id"]) if kind in {"LOAN_FUNDED", "GUARANTEE_CLAIMED"} else None,
        })
    connection.execute(
        "INSERT INTO loans VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (id) DO UPDATE SET (status, outstanding_amount, recovery, loss) = "
        "(excluded.status, excluded.outstanding_amount, excluded.recovery, excluded.loss)",
        (row["id"], org["id"], borrower["id"], status, outstanding, principal, own, maturity, recovery, loss),
    )
    guarantees = []
    for agent, cap in pledges:
        claimed = claims.get(agent["wallet"], 0)
        remaining = cap if state == 1 else 0
        connection.execute(
            "INSERT INTO guarantees (loan_id, guarantor_id, max_amount, remaining_amount, claimed) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (loan_id, guarantor_id) DO UPDATE SET "
            "(remaining_amount, claimed) = (excluded.remaining_amount, excluded.claimed)",
            (row["id"], agent["id"], cap, remaining, claimed),
        )
        guarantees.append({"guarantorId": agent["id"], "maxClaimBaseUnits": str(cap),
                           "claimedBaseUnits": str(claimed), "remainingBaseUnits": str(remaining)})
    for event in transactions:
        if event["type"] == "GUARANTEE_CLAIMED":
            continue  # Claims are components of the canonical default settlement payment.
        connection.execute("INSERT INTO payments VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                           (row["id"], chain.CHAIN_ID, event["transactionHash"], event["logIndex"], "confirmed",
                            int(event["blockNumber"]), event["type"], int(event["amountBaseUnits"])))
    return {
        "id": row["id"], "chainLoanId": chain.client().to_hex(key), "borrowerId": borrower["id"], "status": status,
        "maturityTimestamp": maturity, "canSettle": state == 1 and chain.now() > maturity,
        "fundedAmountBaseUnits": str(principal), "outstandingAmountBaseUnits": str(outstanding),
        "borrowerCollateralBaseUnits": str(own), "recoveryBaseUnits": str(recovery),
        "lossBaseUnits": str(loss), "guarantees": guarantees, "transactions": transactions,
        "releasedCollateralBaseUnits": str(principal - recovery if state != 1 else 0),
    }


@router.post("/plans/{identifier}/fund")
def fund(identifier: UUID, org=Depends(scope), connection=Depends(db)):
    row = plan_row(connection, org, identifier)
    existing = reconcile(connection, org, row)
    if existing:
        return existing
    if row["maturity"] is None or row["maturity"] <= chain.now():
        raise HTTPException(409, "Accept a current plan before funding")
    validate_plan(connection, org, row)
    duplicate = connection.execute(
        "SELECT 1 FROM loans JOIN plans ON plans.id = loans.id WHERE plans.request_id = %s", (row["request_id"],),
    ).fetchone()
    if duplicate:
        raise HTTPException(409, "A loan was already funded for this request")
    manager, key, borrower, pledges = plan_context(connection, org, row)
    plan, maturity = row["payload"], row["maturity"]
    amount, own = int(plan["fundedBaseUnits"]), int(plan["borrowerCollateralBaseUnits"])
    for agent, cap in [(borrower, own), *pledges]:
        wallet = agent["wallet"]
        terms, _ = manager.functions.approvals(key, wallet).call()
        if not any(terms):
            chain.send(manager.functions.authorize(key, borrower["wallet"], amount, maturity, cap, maturity), wallet)
    chain.send(manager.functions.fund(key, borrower["wallet"], amount, maturity, own,
                                     [(agent["wallet"], cap) for agent, cap in pledges]),
               manager.functions.lender().call())
    return reconcile(connection, org, row)


@router.get("/loans/{identifier}")
def get_loan(identifier: UUID, org=Depends(scope), connection=Depends(db)):
    row = plan_row(connection, org, identifier)
    result = reconcile(connection, org, row)
    if result is None:
        raise HTTPException(404, "Loan not funded")
    return result


@router.get("/loans")
def list_loans(org=Depends(scope), connection=Depends(db)):
    rows = connection.execute("SELECT id FROM loans WHERE org_id = %s ORDER BY maturity DESC", (org["id"],))
    return {"loans": [get_loan(row["id"], org, connection) for row in rows]}


@router.post("/loans/{identifier}/repay")
def repay(identifier: UUID, body: Repayment, org=Depends(scope), connection=Depends(db)):
    row = plan_row(connection, org, identifier)
    loan = get_loan(identifier, org, connection)
    manager, key, borrower, _ = plan_context(connection, org, row)
    operation = chain.loan_key(body.operationId)
    if manager.functions.paymentUsed(key, operation).call():
        return loan
    amount = int(body.amountBaseUnits)
    if loan["status"] != "active" or not 0 < amount <= int(loan["outstandingAmountBaseUnits"]):
        raise HTTPException(409, "Repayment exceeds the active outstanding principal")
    wallet = borrower["wallet"]
    token = chain.instance("MockUSDC", deployment(org)["token"])
    chain.send(token.functions.approve(manager.address, amount), wallet)
    chain.send(manager.functions.repay(key, amount, operation), wallet)
    return reconcile(connection, org, row)


@router.post("/loans/{identifier}/settle")
def settle(identifier: UUID, org=Depends(scope), connection=Depends(db)):
    row = plan_row(connection, org, identifier)
    loan = get_loan(identifier, org, connection)
    if loan["status"] == "defaulted":
        return loan
    if not loan["canSettle"]:
        raise HTTPException(409, "Only a matured unpaid loan can be settled")
    manager, key, _, _ = plan_context(connection, org, row)
    chain.send(manager.functions.settle(key), manager.functions.lender().call())
    return reconcile(connection, org, row)



@router.post("/loans/{identifier}/advance-demo-clock")
def advance_demo_clock(identifier: UUID, org=Depends(scope), connection=Depends(db)):
    row = plan_row(connection, org, identifier)
    loan = get_loan(identifier, org, connection)
    if loan["status"] != "active":
        raise HTTPException(409, "Only an active loan has a pending maturity")
    connection.execute("SELECT pg_advisory_xact_lock(31337)")
    chain.advance_to(loan["maturityTimestamp"] + 1)
    return reconcile(connection, org, row)