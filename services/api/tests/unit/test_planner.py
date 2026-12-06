from services.api.agn.planner import Donor, METHODS, allocate


def test_integer_allocations_conserve_and_respect_caps():
    donors = [Donor("a", 450, 250, 180), Donor("b", 400, 200, 290)]
    caps = {donor.agent: donor.capacity for donor in donors}
    for method in METHODS:
        for cash in range(297, 655):
            plan = allocate(1000, 300, cash, donors, method)
            claims = plan["commitments"]
            assert all(0 < int(item["maxClaimBaseUnits"]) <= caps[item["guarantorId"]] for item in claims)
            assert int(plan["fundedBaseUnits"]) <= cash
            assert int(plan["fundedBaseUnits"]) + int(plan["shortfallBaseUnits"]) == 1000
            assert int(plan["fundedBaseUnits"]) == int(plan["borrowerCollateralBaseUnits"]) + sum(
                int(item["maxClaimBaseUnits"]) for item in claims
            )
    assert allocate(1000, 300, 0, donors, "risk_scored", allow_partial=False)["status"] == "rejected"
