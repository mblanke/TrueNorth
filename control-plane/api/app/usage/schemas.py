# Author: Marc-Andre Blanke
# Created: 2026-11-28T02:58:11Z
"""Request and response shapes for usage and cost."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, field_serializer, model_validator


def _utc(v: datetime) -> datetime:
    return v.astimezone(UTC)


# A rate's start must carry its zone: a price guessed into the wrong zone starts hours off.
ZonedDateTime = Annotated[AwareDatetime, AfterValidator(_utc)]
Rate = Annotated[Decimal, Field(ge=0, le=Decimal("100000"), max_digits=14, decimal_places=6)]
# Disk is entered per GB-month and stored per GB-hour (/730): six places would lose over 1%
# of a common rate and turn a small one into 0.
DiskRate = Annotated[Decimal, Field(ge=0, le=Decimal("100000"), max_digits=18, decimal_places=10)]


class RateCardIn(BaseModel):
    effective_from: ZonedDateTime = Field(
        ...,
        description="With a time zone offset; the card prices time from here on. "
        "In the past: the platform administrator only",
    )
    currency: str = Field("CAD", pattern=r"^[A-Z]{3}$")
    per_vcpu_hour: Rate = Decimal(0)
    per_gb_ram_hour: Rate = Decimal(0)
    per_gb_disk_hour: DiskRate = Field(Decimal(0), description="Per GB-hour; the page shows it per GB-month (x730)")
    per_vm_hour: Rate = Field(Decimal(0), description="Per running VM-hour, e.g. guest OS licences")
    notes: str = Field("", max_length=1000)
    platform_wide: bool = Field(False, description="The default for every tenant (platform administrator only)")
    tenant_id: uuid.UUID | None = Field(
        None,
        description="The tenant the card is for. Default: the caller's. Another tenant: platform administrator only",
    )
    use_default: bool = Field(
        False,
        description="No rates of its own: from effective_from on the tenant pays the platform default again",
    )

    @model_validator(mode="after")
    def _one_scope(self) -> RateCardIn:
        if self.platform_wide and self.tenant_id is not None:
            raise ValueError("a card is the platform default or one tenant's, not both")
        if self.platform_wide and self.use_default:
            raise ValueError("the platform default cannot return to itself")
        return self


class RateCardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID | None
    effective_from: datetime
    currency: str
    per_vcpu_hour: Decimal
    per_gb_ram_hour: Decimal
    per_gb_disk_hour: Decimal
    per_vm_hour: Decimal
    notes: str
    use_default: bool = False
    created_at: datetime | None = None

    @field_serializer("per_gb_disk_hour", when_used="json")
    def _plain(self, v: Decimal) -> str:
        # Ten places of a small number print as an exponent ("0E-10"): write it out.
        return f"{v:.10f}"


class Figures(BaseModel):
    vcpu_hours: float
    ram_gb_hours: float
    disk_gb_hours: float
    vm_hours: float
    cost_vcpu: float
    cost_ram: float
    cost_disk: float
    cost_vm: float
    cost_total: float
    currency: str = Field(..., description="Empty: nothing priced; 'mixed': cards in more than one currency")
    unpriced_hours: float = Field(..., description="Hours with no rate card in force: counted, not costed")


class CostRow(Figures):
    key: str = Field(..., description="The Student, course, class or tenant id; or e.g. 'unattributed:<tenant>'")
    label: str
    tenant_id: uuid.UUID | None
    intervals: int
    open: int = Field(..., description="Intervals still holding resources")
    approximate: bool = Field(..., description="Charged for the whole time held: no power history yet")
    size_unknown: bool = Field(False, description="A range whose template declares no size: its cost is not known")


class CardRef(BaseModel):
    """A rate card named by whose it is and when it starts."""

    effective_from: datetime
    tenant_id: uuid.UUID | None = Field(None, description="None: the platform default")
    use_default: bool = Field(False, description="A return to the platform default: prices nothing itself")


class MonthTenant(Figures):
    tenant_id: uuid.UUID | None = Field(..., description="None: ranges with no organisation")
    label: str


class MonthOut(BaseModel):
    period_from: datetime
    period_to: datetime
    totals: Figures
    tenants: list[MonthTenant] = Field(..., description="Each organisation's cost with a Student behind it")
    unattributed: Figures = Field(..., description="Ranges with no Student; with tenants, adds up to totals")
    students: int = Field(..., description="Students with any usage in the month")


class CostReportOut(BaseModel):
    period_from: datetime
    period_to: datetime
    group_by: str
    rows: list[CostRow]
    totals: Figures
    students: int | None = Field(None, description="Students with any usage in the period (with month_start)")
    months: list[MonthOut] | None = Field(None, description="The period month by month (with month_start)")
    card_changes: list[CardRef] = Field(
        default_factory=list, description="Rate cards in the caller's scope that start inside the period"
    )


class UsageIntervalOut(Figures):
    source: str = Field(..., description="lab, class_seat, class_shared or unattributed")
    source_id: uuid.UUID
    range_id: uuid.UUID | None
    course_id: uuid.UUID | None
    class_id: uuid.UUID | None
    start: datetime
    end: datetime
    vcpu: float
    ram_gb: float
    disk_gb: float
    vms: float
    approximate: bool
    open: bool
    compute: bool = Field(..., description="False: the VMs were off (stopped), disk only")
    size_unknown: bool = Field(False, description="The template declares no size: this cost is not known")
    range_name: str | None = Field(None, description="None once the range row is gone")
    course_name: str | None = None
    class_name: str | None = None
    priced_by: list[CardRef] = Field(
        default_factory=list, description="The rate cards that priced it: two or more when a card changed inside it"
    )


class StudentCostOut(BaseModel):
    user_id: uuid.UUID
    period_from: datetime
    period_to: datetime
    intervals: list[UsageIntervalOut]
    totals: Figures
