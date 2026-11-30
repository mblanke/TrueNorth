# Author: Marc-Andre Blanke
# Created: 2026-11-30T14:54:17Z
"""TrueNorth Range — load the wiki's built-in documentation (issue #571).

==================================================  ==========================
Endpoint                                            Permission(s)
==================================================  ==========================
POST   /wiki/docs/load                              WIKI_ADMIN
==================================================  ==========================

The documentation is loaded into every tenant when the API starts (app/wiki_seed.py). This is
for a tenant created since, or after the content was changed: it loads the caller's own tenant
only, and is safe to repeat. A page someone has edited or deleted is left as it is.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import wiki_seed
from ..auth import CurrentUser
from ..db import get_db
from ..models import AuditLog
from ..rbac import Permission, require_permission
from ..tenancy import tenant_uuid

router = APIRouter(prefix="/wiki", tags=["wiki"])


class WikiDocsLoadOut(BaseModel):
    created: int
    updated: int
    unchanged: int
    skipped: int
    # "space/page" of edited pages that differ from the shipped text: kept as edited, listed so you can see them
    kept: list[str] = []


@router.post("/docs/load", response_model=WikiDocsLoadOut)
def load_docs(
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_permission(Permission.WIKI_ADMIN)),
) -> WikiDocsLoadOut:
    """Create the built-in spaces and pages this tenant lacks and refresh the ones nobody has edited."""
    try:
        spaces = wiki_seed.load()
    except wiki_seed.DocsError as exc:
        raise HTTPException(500, "The built-in documentation is malformed; see the API log.") from exc
    if not spaces:
        raise HTTPException(404, "This install carries no built-in documentation.")
    try:
        counts = wiki_seed.seed_tenant(db, tenant_uuid(user), spaces)
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            409, "Another load is running, or a space clashes with an existing one. Try again."
        ) from exc
    db.add(
        AuditLog(
            user_id=uuid.UUID(user.id),
            action="wiki_docs_load",
            resource_type="wiki_space",
            resource_id=str(tenant_uuid(user)),
        )
    )
    db.commit()
    return WikiDocsLoadOut(
        created=counts.created,
        updated=counts.updated,
        unchanged=counts.unchanged,
        skipped=counts.skipped,
        kept=counts.kept[:200],
    )
