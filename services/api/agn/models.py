"""Validated public request shapes."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Amount = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,14})$")]
Strategy = Literal["isolated", "fixed", "guarded_proportional", "risk_scored"]
Bps = Annotated[int, Field(ge=0, le=10_000)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Demo(Request):
    slug: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,80}$")


class AgentRegistration(Request):
    name: str = Field(min_length=1, max_length=80)


class Credit(Request):
    borrowerId: UUID
    amountBaseUnits: Amount
    purpose: str = Field(min_length=1, max_length=240)
    durationSeconds: int = Field(ge=1, le=604800)


class DonorLimit(Request):
    agentId: UUID
    eligibleBaseUnits: Amount
    reserveBaseUnits: Amount
    capBaseUnits: Amount


class Limits(Request):
    lenderCashBaseUnits: Amount | None = None
    borrowerEligibleBaseUnits: Amount | None = None
    guarantors: list[DonorLimit] | None = Field(default=None, max_length=8)


class Comparison(Request):
    limits: Limits = Field(default_factory=Limits)
    matchedCreditBaseUnits: Amount | None = None
    allowPartial: bool = True


class Policy(Request):
    reserveFloorBps: Bps


class Repayment(Request):
    amountBaseUnits: Amount
    operationId: UUID


class Dependency(Request):
    providerId: UUID
    dependentId: UUID
    costBaseUnits: Amount


class Simulation(Request):
    seed: int = Field(ge=0, le=4_294_967_295)
    strategy: Strategy
    initialDefaultAgentIds: list[UUID] = Field(min_length=1, max_length=8)
    priceShocksBps: dict[Literal["mockUSDC"], Bps]
    dependencies: list[Dependency] = Field(default_factory=list, max_length=56)
    guaranteeCapBps: Bps = 10000
    marketReferenceBlock: Annotated[str, Field(pattern=r"^[1-9][0-9]{0,10}$")] | None = None
