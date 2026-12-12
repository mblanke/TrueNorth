# Author: Marc-Andre Blanke
# Created: 2026-12-12T15:00:00Z
"""The site's generic Student login for exercise ranges (ADR 0022).

Every account a range template declares ``student_visible: true`` with ``generate: true``
gets the same site-wide password, ``RANGE_STUDENT_PASSWORD`` (installer:
``vault_range_student_password``). Each template keeps its own account names (``student``,
``student2``, ``analyst``), so course text stays valid. Staff accounts, the implicit logins
(a lab session's included) and scenario accounts are untouched: they keep ADR 0013 §3.

Unset (or one that Windows refuses for an account's name): that account falls back to a
password generated per range, as before ADR 0022. A Student may change the password in the
range and record the new one (``service.record``); a rebuild or reset puts the generic one
back. Never logged.
"""

from __future__ import annotations

import logging
import os

from . import accounts as account_rules

logger = logging.getLogger("truenorth.range_credentials.student_login")

ENV = "RANGE_STUDENT_PASSWORD"
MIN_LENGTH, MAX_LENGTH = 12, 64
# The characters of a generated password (accounts._ALPHABET): the ones the guest-side
# scripts (Sysprep, cloud-init, PowerShell, so-setup) are proven to carry unquoted.
ALLOWED = frozenset(account_rules._ALPHABET)


def password() -> str | None:
    """The site's generic Student password, or None when it is not set (or unusable)."""
    value = os.environ.get(ENV, "")
    if not value.strip():
        return None
    if not MIN_LENGTH <= len(value) <= MAX_LENGTH or not set(value) <= ALLOWED:
        logger.warning(
            "%s is set but unusable (%d-%d characters of letters, digits and %s): Student accounts "
            "get per-range passwords",
            ENV,
            MIN_LENGTH,
            MAX_LENGTH,
            account_rules._SYMBOLS,
        )
        return None
    return value


def applies(spec: account_rules.AccountSpec) -> bool:
    """Whether ``spec`` is a Student login the generic password covers (ADR 0022 §1): a
    Student-visible account the template declares and asks TrueNorth to generate."""
    return spec.student_visible and spec.generate and not spec.scenario and spec.source == "declared"


def for_account(spec: account_rules.AccountSpec) -> str | None:
    """The generic password for ``spec``, or None: it does not apply, it is not set, or
    Windows would refuse it for this account (then the account keeps a generated one)."""
    if not applies(spec):
        return None
    value = password()
    if value is None:
        return None
    if (problem := account_rules.windows_password_problem(value, spec.username)) is not None:
        logger.warning(
            "%s cannot be used for %s/%s (%s): it gets a per-range password", ENV, spec.machine, spec.username, problem
        )
        return None
    return value
