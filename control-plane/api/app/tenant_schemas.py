# Author: Marc-Andre Blanke
# Created: 2026-11-30T00:00:00Z
"""Tenant request/response schemas (moved out of schemas.py, ADR 0003)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class TenantIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    slug: str = Field(..., min_length=1, max_length=100, pattern=r"^[a-z0-9-]+$")


class TenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    slug: str
    created_at: datetime
    # An inactive organisation cannot be given a new price (#560); the rate-card page
    # leaves it out of "Applies to".
    is_active: bool = True
