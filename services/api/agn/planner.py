"""Deterministic allocations in mock token base units."""
from dataclasses import dataclass


METHODS = ("isolated", "fixed", "guarded_proportional", "risk_scored")
LABELS = {
    "isolated": "Borrower collateral only",
    "fixed": "Half of configured pledge caps",
    "guarded_proportional": "Proportional to reserve-guarded capacity",
    "risk_scored": "Prioritize larger retained collateral buffers",
}


@dataclass(frozen=True)
class Donor:
    agent: str
    eligible: int
    reserve: int
    cap: int

    @property
    def capacity(self):
        return min(self.cap, max(0, self.eligible - self.reserve))


def allocate(amount, own_capacity, cash, donors, method, matched=None, allow_partial=True):
    target = min(amount, matched) if matched is not None else amount
    ceiling = min(target, cash)
    own = min(ceiling, own_capacity)
    remaining = ceiling - own
    if method == "isolated" or own == 0:
        donors = []
    caps = [donor.capacity for donor in donors]
    if method == "fixed":
        caps = [min(cap, donor.cap // 2) for cap, donor in zip(caps, donors)]
    total = min(remaining, sum(caps))
    if method == "risk_scored":
        allocations = [0] * len(caps)
        for index in sorted(range(len(donors)), key=lambda i: -(donors[i].eligible - caps[i])):
            allocations[index] = min(caps[index], remaining)
            remaining -= allocations[index]
    elif total:
        capacity = sum(caps)
        allocations = [total * cap // capacity for cap in caps]
        remainder = total - sum(allocations)
        for index in sorted(range(len(caps)), key=lambda i: -(total * caps[i] % capacity)):
            if remainder and allocations[index] < caps[index]:
                allocations[index] += 1
                remainder -= 1
    else:
        allocations = [0] * len(caps)
    funded = own + total
    commitments = [{"guarantorId": donor.agent, "maxClaimBaseUnits": str(pledged)}
                   for donor, pledged in zip(donors, allocations) if pledged]
    if funded < target and not allow_partial:
        funded = own = total = 0
        commitments = []
    return {
        "method": method, "status": ("rejected" if not funded else "partial" if funded < amount else "funded"),
        "requestedBaseUnits": str(amount), "fundedBaseUnits": str(funded),
        "shortfallBaseUnits": str(amount - funded), "borrowerCollateralBaseUnits": str(own),
        "commitments": commitments,
        "assumptions": [LABELS[method], "Verified free collateral and prefunded lender cash",
                        "No fees in the local demo"],
        "claimRisk": {"hypothetical": True, "worstCaseClaimBaseUnits": str(total)},
    }
