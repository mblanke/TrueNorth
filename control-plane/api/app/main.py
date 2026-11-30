# Author: Marc-Andre Blanke
# Created: 2026-03-04T22:24:49Z
"""TrueNorth Range - Control-Plane API.

Production FastAPI application with:
  - Router-based decomposition (fine-grained RBAC)
  - Security middleware (rate limiting, headers, request ID, logging, sanitization)
  - Production WebSocket manager (Redis pub/sub, heartbeat, connection caps)
  - Internal event bus (Redis-backed domain events)
  - Telemetry proxy to OpenSearch
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import Depends, FastAPI, HTTPException, Query, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import (  # noqa: F401 — every module here but ws_auth only registers its tables
    infra_discovery,
    network_inventory,
    noise,
    range_leases,
    range_ops,
    scenario_runs,
    ws_auth,
    xapi_identity,
)
from .auth import CurrentUser, get_current_user
from .auth_backends import get_auth_backend
from .db import Base, engine, get_db
from .detections.redaction import sees_answer_key
from .greyspace import models as _greyspace_models  # noqa: F401 — registers range_greyspace
from .log_format import configure_logging
from .models import Range, Tenant, User, UserRole
from .rbac import Permission, require_permission
from .scheduler import clock as scheduler_clock
from .schemas import HealthOut
from .search_backends import get_search_backend
from .search_backends.detection_query import hide_labels, is_label
from .search_backends.query import MAX_QUERY_LENGTH, QueryError, parse_query
from .settings import app_version, check_startup, docs_urls, env_flag
from .telemetry_access import readable_telemetry_range
from .telemetry_mitre import tag_event
from .tenancy import get_owned
from .versioning import SERVER_PREFIX, VersionPrefixMiddleware

logger = logging.getLogger("truenorth.api")
configure_logging()  # LOG_FORMAT=json for JSON lines; default text, as before

# The running build (TN_VERSION, set by the release pipeline; "dev" otherwise). The OpenAPI
# document carries the contract version instead, so a release build does not drift it.
APP_VERSION = app_version()
API_CONTRACT_VERSION = "0.1.0"


# -- Lifecycle -------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown.

    DB tables are created eagerly.  The event bus and WebSocket manager
    are *not* started here to avoid Redis connection issues in non-Redis
    environments (tests, CI).  They start lazily on first use, or call
    ``/admin/startup`` in production bootstrap scripts.
    """
    # TN_ENV=production refuses to start on unsafe or missing settings (app/settings.py).
    logger.info("Starting TrueNorth Range API v%s (TN_ENV=%s)", APP_VERSION, check_startup())
    # The realm must ask for the second factor this API enforces, or staff are locked out.
    from .auth_backends.keycloak_mfa_check import enforce_at_startup as _mfa_realm_check

    _mfa_realm_check()
    # A malformed TN_RANGE_RESERVED_CIDRS stops the API here, not every template save later.
    from .network_inventory.reserved import check_at_startup as _reserved_networks_check

    _reserved_networks_check()
    # Production sets both false (compose.prod.yml, the installer): Alembic owns the
    # schema there, and the hardcoded dev admin must not exist. Until 2026-09-27
    # neither flag was read, so both ran in production regardless of the setting.
    # Unset, both default off under TN_ENV=production and on otherwise.
    if env_flag("DB_AUTO_CREATE"):
        Base.metadata.create_all(bind=engine)
    _seed_dev_data(dev_account=env_flag("SEED_DEV_DATA"))
    _warn_platform_tenant()
    # Build the auth backend now so a bad AUTH_BACKEND / OIDC_* setting stops the
    # process at boot instead of turning every authenticated request into a 500.
    logger.info("Auth backend: %s", type(get_auth_backend()).__name__)
    from .scheduler.feed import warn_if_unconfigured

    warn_if_unconfigured()  # calendar-feed URLs need a fixed public origin in production
    # Templates whose typed-in passwords ADR 0013 no longer accepts: their ranges (and the
    # bookings that build them) cannot be provisioned until fixed. Said at every start.
    # In line, before requests are served: from a thread it shared the database (SQLite in
    # tests and the journeys lane) with the first requests, which crashed the driver.
    from .range_credentials.service import warn_template_issues_on_start

    warn_template_issues_on_start()
    # Course publications a previous process left mid-way resume in the background
    # (app/course_publishing); a Moodle that is down only delays them.
    if os.getenv("COURSE_PUBLISH_RESUME", "true").lower() == "true":
        from .course_publishing.runner import resume_on_start

        asyncio.get_running_loop().run_in_executor(None, resume_on_start)
    # Lab sessions advance (readiness, expiry, teardown) without anyone asking.
    lab_sweep = None
    if os.getenv("LAB_SESSIONS_SWEEP", "true").lower() == "true":
        from .lab_sessions.runner import loop as lab_loop

        lab_sweep = asyncio.create_task(lab_loop())
    # Completions and quiz grades come back from each tenant's Moodle (app/moodle_results).
    from .moodle_results.runner import loop as results_loop

    results_pull = asyncio.create_task(results_loop())
    # cmi5 results an LMS gradebook did not take yet are re-sent (app/cmi5/ags.py).
    from .cmi5.ags import loop as cmi5_ags_loop

    cmi5_ags = asyncio.create_task(cmi5_ags_loop())
    # Hypervisor inventory is rediscovered on a schedule (INFRA_DISCOVERY_SECONDS; app/infra_discovery).
    from .infra_discovery.runner import loop as infra_discovery_loop

    infra_discovery_task = asyncio.create_task(infra_discovery_loop())
    # Archived certification records past RANGE_CERT_RETENTION_MONTHS are purged (app/range_certification).
    from .range_certification.retention import loop as cert_retention_loop

    cert_retention = asyncio.create_task(cert_retention_loop())
    # Real-backend exercises end when their scenario's duration runs out (ADR 0005 §6).
    exercise_clock = None
    if os.getenv("EXERCISE_CLOCK", "true").lower() == "true":
        from .exercise_completion import loop as exercise_loop

        exercise_clock = asyncio.create_task(exercise_loop())

    # Range operations the broker did not take (down, or a process that died between
    # the commit and the send) are re-sent (app/range_ops). One sender per operation.
    from .db import SessionLocal
    from .range_ops.service import redispatch_interval, redispatch_loop

    interval = redispatch_interval()
    range_resend = asyncio.create_task(redispatch_loop(SessionLocal, interval)) if interval > 0 else None
    # Moves bookings along as time passes (docs/adr/0004-scheduler-module.md).
    clock_task = asyncio.create_task(scheduler_clock.run_forever()) if _env_flag("SCHEDULER_CLOCK_ENABLED") else None
    # The day-before reminder to roll-call Students not yet signed in (ADR 0014 §2).
    from .classes import clock as class_clock

    class_reminders = asyncio.create_task(class_clock.run_forever()) if _env_flag("SCHEDULER_CLOCK_ENABLED") else None
    # Seats of roll-call Students not signed in by 2 hours after the start (ADR 0014 §4).
    from .classes import forfeit as class_forfeit

    seat_forfeit = asyncio.create_task(class_forfeit.run_forever()) if _env_flag("SCHEDULER_CLOCK_ENABLED") else None
    # Nightly: deactivate accounts AD disabled or removed, and unused local ones (ADR 0014 §6).
    from .ad_status_sync import clock as ad_status_clock

    ad_status_sync = asyncio.create_task(ad_status_clock.run_forever()) if _env_flag("AD_STATUS_SYNC_ENABLED") else None
    # Attendance of each class session, recorded after it ends (ADR 0014 §12).
    from .classes import attendance as class_attendance

    attendance_clock = (
        asyncio.create_task(class_attendance.run_forever()) if _env_flag("SCHEDULER_CLOCK_ENABLED") else None
    )

    # WebSocket heartbeat (no Redis): drops dead sockets and closes those whose token has
    # expired (app/ws_auth.py). Nothing started it before, so a socket outlived its user.
    # Redis relay between API workers (production runs several; a user's socket is on one):
    # broadcasts, including notification pushes, reach sockets on the others. Needs
    # REDIS_URL; an unreachable Redis falls back to this worker only (the bell polls).
    if _env_flag("WS_REDIS_RELAY") and os.getenv("REDIS_URL"):
        await app.state.ws_manager.start(heartbeat=_env_flag("WS_HEARTBEAT"))
    elif _env_flag("WS_HEARTBEAT"):
        await app.state.ws_manager.start_local()

    yield

    for sweep in (range_resend, lab_sweep, exercise_clock, clock_task, class_reminders, seat_forfeit, attendance_clock,
                  results_pull, cmi5_ags, infra_discovery_task, cert_retention, ad_status_sync):
        if sweep is not None:
            sweep.cancel()

    # Graceful shutdown of any started subsystems
    ws_mgr = getattr(app.state, "ws_manager", None)
    bus = getattr(app.state, "event_bus", None)
    for subsystem in (ws_mgr, bus):
        if subsystem and hasattr(subsystem, "shutdown"):
            try:
                await subsystem.shutdown()
            except Exception:
                logger.debug("Subsystem shutdown error (non-fatal)", exc_info=True)
    logger.info("Shutting down TrueNorth Range API")


def _env_flag(name: str) -> bool:
    """On unless set to a false-ish value, so development keeps its defaults."""
    return os.getenv(name, "true").strip().lower() not in ("0", "false", "no", "off")


def _warn_platform_tenant() -> None:
    """Say so at boot when several tenants exist and PLATFORM_TENANT_ID is unset.

    Not a refusal: app/rbac.py already fails closed (no admin is the platform
    administrator then), and refusing to start would take a running multi-tenant install
    down on upgrade. A single-tenant install needs no setting and gets no warning.
    """
    from .db import SessionLocal
    from .rbac import platform_tenant_problem

    db = SessionLocal()
    try:
        if problem := platform_tenant_problem(db):
            logger.error(problem)
    except Exception:
        logger.debug("Platform tenant check skipped", exc_info=True)  # e.g. no schema yet
    finally:
        db.close()


def _seed_dev_data(dev_account: bool = True) -> None:
    """Seed reference data, and with ``dev_account`` the dev tenant and admin if DB is empty.

    The reference seeders run either way; the installer relies on them. Only the
    hardcoded admin@truenorth.local is development-only: in production the first
    administrator comes from app.bootstrap_admin.
    """
    from .db import SessionLocal

    db = SessionLocal()
    try:
        # Use deterministic UUIDs that match the AUTH_DISABLED dev stub in auth.py
        _dev_uuid = "00000000-0000-0000-0000-000000000001"
        if not dev_account and db.query(User).filter(User.email == "admin@truenorth.local").first():
            # Starts before SEED_DEV_DATA was honoured created this account wherever the
            # tenants table was empty, production included. Say so rather than delete a
            # user row other tables may reference.
            logger.warning(
                "SEED_DEV_DATA is off but the development admin admin@truenorth.local exists "
                "(id %s). Deactivate or remove it: it is not a real person.",
                _dev_uuid,
            )
        if dev_account and db.query(Tenant).count() == 0:
            tenant = Tenant(id=_dev_uuid, name="Default Org", slug="default")
            db.add(tenant)
            db.flush()
            admin = User(
                id=_dev_uuid,
                email="admin@truenorth.local",
                display_name="Dev Admin",
                role=UserRole.admin,
                tenant_id=_dev_uuid,
                keycloak_id="dev-admin",
            )
            db.add(admin)
            db.commit()
            logger.info("Seeded default tenant and admin user")
        # Seed reference data
        from .seed import (
            seed_ai_backends,
            seed_auth_zones,
            seed_infrastructure,
            seed_nations_and_coalitions,
        )

        seed_nations_and_coalitions(db)
        seed_auth_zones(db)
        seed_infrastructure(db)
        seed_ai_backends(db)
    except Exception as e:
        db.rollback()
        logger.warning("Seed failed (may already exist): %s", e)
    # The content clock's default themes, once, where the schema came from create_all
    # (DB_AUTO_CREATE) rather than the migration that adds them (ADR 0014 §22). Its own
    # try: a failure here neither hides nor is hidden by the reference seeds above.
    try:
        from .content_review.service import seed_default_themes

        seed_default_themes(db)
        db.commit()
    except Exception as e:
        db.rollback()
        logger.warning("Content review theme seed failed: %s", e)
    # The draft rules of use, unpublished, likewise (ADR 0014 §3): nobody signs until an
    # administrator publishes a version. Only when there is no version at all.
    try:
        from .acknowledgement.service import seed_default_draft

        seed_default_draft(db)
        db.commit()
    except Exception as e:
        db.rollback()
        logger.warning("Acknowledgement draft seed failed: %s", e)
    # The wiki's built-in documentation, for every tenant (#571). Idempotent and never touches a
    # page a person has edited or deleted; WIKI_DOCS_SEED=false turns it off.
    try:
        if _env_flag("WIKI_DOCS_SEED"):
            from .wiki_seed import seed_all_tenants

            seed_all_tenants(db)
    except Exception as e:
        db.rollback()
        logger.warning("Wiki documentation seed failed: %s", e)
    finally:
        db.close()


# -- App creation ----------------------------------------------------------
app = FastAPI(
    title="TrueNorth Range API",
    version=API_CONTRACT_VERSION,
    # Off in production unless DOCS_ENABLED=true (app/settings.py).
    **docs_urls(),
    description="Control-plane API for the TrueNorth Range cyber training platform",
    lifespan=lifespan,
    # The published base path. Unversioned paths remain as aliases (app/versioning.py).
    servers=[{"url": SERVER_PREFIX}],
)

# -- 422s that survive NaN/Infinity input (app/validation_errors.py) --------
from .validation_errors import install as install_validation_errors  # noqa: E402

install_validation_errors(app)

# -- Stored credentials (app/secretbox.py) ----------------------------------
# No key, or a key that does not open what is stored: a clear 503 naming the setting, never
# a credential stored as typed or a login attempted with ciphertext.
from fastapi.responses import JSONResponse  # noqa: E402

from .secretbox import SecretKeyMissingError, SecretUnreadableError  # noqa: E402


@app.exception_handler(SecretKeyMissingError)
@app.exception_handler(SecretUnreadableError)
async def _credentials_unavailable(_request, exc):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


# -- CORS ------------------------------------------------------------------
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:4200,http://localhost:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Request-ID",
        "X-CSRF-Token",
        "Accept",
        "Origin",
    ],
    expose_headers=["X-Request-ID", "X-RateLimit-Remaining", "X-RateLimit-Reset"],
    max_age=86400,
)

# -- Security middleware (rate limit, headers, request ID, logging) ---------
from .middleware import setup_middleware

setup_middleware(app, redis_url=os.getenv("REDIS_URL"))

# -- Distributed tracing (OpenTelemetry) ------------------------------------
from .tracing import setup_tracing

setup_tracing(app, db_engine=engine)

# -- Prometheus metrics -----------------------------------------------------
from .metrics import PrometheusMiddleware
from .metrics import router as metrics_router

app.add_middleware(PrometheusMiddleware)
app.include_router(metrics_router)

# -- Event bus (registered but NOT started) ---------------------------------
from .events import setup_event_bus

event_bus = setup_event_bus(app, redis_url=os.getenv("REDIS_URL"))

# -- WebSocket manager (registered but NOT started) -------------------------
from .websocket_manager import WebSocketManager

ws_manager = WebSocketManager(redis_url=os.getenv("REDIS_URL"))
app.state.ws_manager = ws_manager

from .notifications import push as notification_push  # noqa: E402

notification_push.set_manager(ws_manager)  # a committed notification reaches its recipient's sockets

# -- Routers (fine-grained RBAC via require_permission) --------------------
from .acknowledgement.router import router as acknowledgement_router  # noqa: E402 (ADR 0014 §3; + its tables)
from .ad_status_sync.router import router as ad_status_sync_router  # noqa: E402 (ADR 0014 §6; + its tables)
from .class_setup.router import router as class_setup_router  # noqa: E402 (#200)
from .classes.closeout_router import router as class_closeout_router  # noqa: E402 (#283)
from .classes.console_router import router as class_consoles_router  # noqa: E402 (#313, #321)
from .classes.my_classes import router as my_classes_router  # noqa: E402 (#284)
from .classes.range_router import router as class_ranges_router  # noqa: E402 (#282)
from .classes.readiness_router import router as readiness_router  # noqa: E402 (#289)
from .classes.router import router as classes_router  # noqa: E402 (ADR 0014, + its tables)
from .classes.student_progress_router import router as student_progress_router  # noqa: E402
from .cmi5.router import router as cmi5_router  # noqa: E402 (also registers the cmi5 tables)
from .console_relay.router import router as console_relay_router  # noqa: E402 (#366; + its table)
from .content_feeds.router import router as content_feeds_router  # noqa: E402 (ADR 0014 §25; + tables)
from .content_port.router import router as content_port_router  # noqa: E402 (proven content port; + tables)
from .content_review.router import router as content_review_router  # noqa: E402 (ADR 0014 §22-24; + tables)
from .email_status.router import router as email_status_router  # noqa: E402 (#306)
from .exercise_templates.router import router as exercise_templates_router  # noqa: E402 (ADR 0017; + tables)
from .golden_image_builds.router import router as golden_image_builds_router  # noqa: E402 (ADR 0013; + its table)
from .live_class.router import router as live_class_router  # noqa: E402 (issue #199)
from .maintenance_windows.router import emergency_router as emergency_teardown_router  # noqa: E402 (ADR 0013 §7)
from .maintenance_windows.router import router as maintenance_windows_router  # noqa: E402 (+ its table)
from .range_certification.router import keys_router as range_certification_keys_router  # noqa: E402
from .range_certification.router import router as range_certification_router  # noqa: E402 (ADR 0013 §6; + tables)
from .range_credentials.issues_router import router as range_credential_issues_router  # noqa: E402 (ADR 0013)
from .range_credentials.router import router as range_credentials_router  # noqa: E402 (ADR 0012; + its table)
from .range_inventory.router import router as range_inventory_router  # noqa: E402 (ADR 0013 §5; + its table)
from .routers import (
    ad_sync_router,
    adaptive_learning_router,
    admin_router,
    ai_authoring_router,
    ai_config_router,
    arc2_status_router,
    arc2_studio_router,
    auth_zones_router,
    certifications_router,
    collective_exercises_router,
    competency_router,
    course_publications_router,
    course_releases_router,
    courses_router,
    curriculum_router,
    detection_rules_router,
    detections_router,
    directory_router,
    exercise_forge_router,
    exercises_router,
    golden_images_router,
    greyspace_router,
    hypervisors_router,
    injectors_router,
    integrations_router,
    kit_router,
    lab_sessions_router,
    learning_paths_router,
    lti_router,
    network_devices_router,
    noise_router,
    notifications_router,
    onboarding_router,
    ops_center_router,
    proxmox_router,
    qsp_router,
    quizzes_router,
    ranges_router,
    registration_router,
    result_transfer_router,
    scenario_executions_router,
    scenarios_router,
    software_catalogue_router,
    storage_router,
    templates_router,
    threat_intel_router,
    ticket_triage_router,
    tickets_router,
    transcript_router,
    wiki_docs_router,
    wiki_images_router,
    wiki_router,
)
from .scheduler.approval_router import router as scheduling_approval_router  # noqa: E402
from .scheduler.router import feed_router as scheduling_feed_router  # noqa: E402
from .scheduler.router import me_router as scheduling_me_router  # noqa: E402
from .scheduler.router import router as scheduling_router  # noqa: E402
from .usage.router import router as usage_router  # noqa: E402 (usage and cost; + its table)

# Identity intake. Registration is mounted first because /auth/me is the one
# endpoint reachable without a users row — it is how the SPA learns whether the
# caller needs to register, is awaiting approval, or is a full user.
app.include_router(registration_router)
app.include_router(onboarding_router)
app.include_router(result_transfer_router)

# Core routers
app.include_router(ranges_router)
app.include_router(range_credentials_router)  # GET /ranges/{id}/credentials (app/range_credentials)
app.include_router(range_certification_router)  # GET /ranges/{id}/certification (app/range_certification)
app.include_router(range_certification_keys_router)  # GET /range-certification/signing-keys
app.include_router(range_credential_issues_router)  # GET /range-credentials/template-issues (ADR 0013)
app.include_router(emergency_teardown_router)  # POST /ranges/{id}/emergency-teardown (app/maintenance_windows)
app.include_router(range_inventory_router)  # GET /ranges/{id}/inventory-checks, confirm unidentified (S5)
app.include_router(exercises_router)
app.include_router(detections_router)
app.include_router(collective_exercises_router)
app.include_router(templates_router)
app.include_router(scenarios_router)
app.include_router(scenario_executions_router)
app.include_router(injectors_router)
app.include_router(noise_router)
app.include_router(ai_authoring_router)
app.include_router(admin_router)
app.include_router(proxmox_router)
app.include_router(scheduling_router)  # app/scheduler (ADR 0004)
app.include_router(scheduling_approval_router)  # class-session approval (ADR 0014 §14-16)
app.include_router(scheduling_feed_router)  # token-authenticated .ics feed
app.include_router(scheduling_me_router)  # your own sessions and feed link
app.include_router(maintenance_windows_router)  # app/maintenance_windows (ADR 0013 §7)
app.include_router(usage_router)  # app/usage: cost per Student, rate cards
app.include_router(console_relay_router)  # /ws/console/{grant}, app/console_relay (#366)
app.include_router(content_review_router)  # the content clock, app/content_review (ADR 0014 §22-24)
app.include_router(content_feeds_router)  # release and vulnerability feeds, app/content_feeds (ADR 0014 §25)
app.include_router(exercise_templates_router)  # reusable exercises, app/exercise_templates (ADR 0017)
app.include_router(content_port_router)  # proven content between sites, app/content_port (docs/content-port.md)
# LMS & Integration routers
app.include_router(courses_router)
app.include_router(course_releases_router)
app.include_router(course_publications_router)
app.include_router(class_setup_router)  # an instructor's own class (#200)
app.include_router(my_classes_router)  # app/classes: a Student's My classes (#284); before /{class_id}
app.include_router(class_closeout_router)  # app/classes: attendance and close-out (#283)
app.include_router(class_ranges_router)  # app/classes: ranges, modes and teams (#282); before /{class_id}
app.include_router(class_consoles_router)  # app/classes: consoles and the live view (#313, #321); before /{class_id}
app.include_router(classes_router)  # app/classes: Class records and roll call (ADR 0014)
app.include_router(readiness_router)  # app/classes: the unit readiness page (ADR 0014 decision 7, #289)
app.include_router(student_progress_router)  # app/classes: the Students page (instructors, admins)
app.include_router(acknowledgement_router)  # app/acknowledgement: the rules of use (ADR 0014 §3)
app.include_router(ad_status_sync_router)  # app/ad_status_sync: nightly AD status sync (ADR 0014 §6)
app.include_router(email_status_router)  # GET /email/status, POST /email/test (app/email_status, #306)
app.include_router(cmi5_router)  # app/cmi5 (docs/cmi5.md)
app.include_router(lab_sessions_router)
app.include_router(learning_paths_router)
app.include_router(transcript_router)
app.include_router(competency_router)
app.include_router(certifications_router)
app.include_router(integrations_router)
app.include_router(lti_router)
# Infrastructure & Directory routers
app.include_router(hypervisors_router)
app.include_router(golden_images_router)
app.include_router(golden_image_builds_router)  # builds + promote (app/golden_image_builds, ADR 0013)
app.include_router(ai_config_router)
# ARC² Course Studio; answers 404 unless ARC2_STUDIO_ENABLED is set. GET /arc2/status
# always answers, so the web app can hide the Studio rather than show it failing.
app.include_router(arc2_status_router)
app.include_router(arc2_studio_router)
app.include_router(directory_router)
app.include_router(ad_sync_router)
app.include_router(auth_zones_router)
app.include_router(storage_router)
app.include_router(network_devices_router)
app.include_router(kit_router)
# Deploy-time software names for the Range Designer's services autocomplete
app.include_router(software_catalogue_router)
# Threat Intelligence
app.include_router(threat_intel_router)
app.include_router(detection_rules_router)
# AI Exercise Forge (EPIC 1)
app.include_router(exercise_forge_router)
# CFITES / QSP qualification spine (crosswalk -> qualifications/POs/EOs)
app.include_router(qsp_router)
# Curriculum Forge (EPIC: LLM curriculum ingestion -> content/quizzes/ranges)
app.include_router(curriculum_router)
app.include_router(quizzes_router)
# Adaptive Learning (EPIC 3)
app.include_router(adaptive_learning_router)
app.include_router(ops_center_router)
app.include_router(live_class_router)  # GET /ops/exercises/{id}/class (app/live_class)
# Greyspace: a simulated internet attached to a range (ADR 0007)
app.include_router(greyspace_router)
# Knowledge base, trouble tickets ("Support") and the in-app notification bell
app.include_router(wiki_router)
app.include_router(wiki_images_router)
app.include_router(wiki_docs_router)
app.include_router(ticket_triage_router)  # before tickets: /tickets/ai-triage/status is not a ticket id
app.include_router(tickets_router)
app.include_router(notifications_router)

# -- API versioning: /api/v1/... -> canonical route (docs/adr/0002) ---------
# Added last so it is the outermost middleware: rate limiting, metrics and tracing all
# see the canonical path, not one per version alias.
app.add_middleware(VersionPrefixMiddleware)


# -- Health check (backwards-compatible format) ----------------------------
@app.get(
    "/health",
    response_model=HealthOut,
    tags=["health"],
    responses={503: {"model": HealthOut, "description": "The database is unreachable"}},
)
def health_check(response: Response, db: Session = Depends(get_db)):
    """Health with dependency flags. 503 (``status: "unavailable"``) when the database is down.

    Redis is reported but does not fail this check; ``/health/ready`` fails on either.
    Probes: ``/health/live`` for liveness, ``/health/ready`` for readiness.
    """
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    redis_ok = False
    try:
        import redis as sync_redis

        r = sync_redis.from_url(
            os.getenv("REDIS_URL", "redis://localhost:6379/15"),
            socket_connect_timeout=1,
        )
        redis_ok = bool(r.ping())
        r.close()
    except Exception:
        pass

    if not db_ok:
        response.status_code = 503
    return HealthOut(
        status="ok" if db_ok else "unavailable",
        version=APP_VERSION,
        app="truenorth-range",
        db=db_ok,
        redis=redis_ok,
    )


# -- Deep health checks (readiness + full dependency audit) ----------------
from .health import HealthChecker, HealthStatus

_checker = HealthChecker()


@app.get("/health/live", tags=["health"], summary="Liveness probe")
async def liveness():
    """Liveness probe: 200 while the process serves requests. Touches no dependency."""
    return await _checker.liveness()


@app.get("/health/ready", tags=["health"], summary="Readiness probe")
async def readiness(response: Response):
    """Readiness probe: DB and Redis (and OpenSearch when OPENSEARCH_URL is set). 503 if any is down."""
    from dataclasses import asdict

    result = await _checker.readiness()
    if result.status == HealthStatus.UNHEALTHY:
        response.status_code = 503
    return asdict(result)


@app.get("/health/deep", tags=["health"], summary="Deep health check")
async def deep_health():
    """Full dependency audit of all backing services."""
    from dataclasses import asdict

    result = await _checker.deep_check()
    return asdict(result)


# -- WebSocket endpoint ----------------------------------------------------
@app.websocket("/ws/{channel}")
async def websocket_endpoint(ws: WebSocket, channel: str):
    """Real-time event stream for a signed-in user, on a channel of their tenant
    (app/ws_auth.py: ``range.<id>``, ``exercise.<id>``, ``tenant.<id>``; the platform
    administrator ``system.*``).

    The access token is the second subprotocol: ``new WebSocket(url, ["bearer", token])``.
    No valid token, or a channel the user may not open: closed with 1008. Reply
    ``{"type": "pong"}`` to each ``{"type": "ping"}`` or the socket is dropped.
    """
    db_gen = app.dependency_overrides.get(get_db, get_db)()  # a session only for the handshake
    db = next(db_gen)
    try:
        who = await ws_auth.ws_user(ws, db)
        allowed = who is not None and ws_auth.authorize(channel, who.user, db)
    finally:
        db_gen.close()
    if not allowed:
        await ws.close(code=1008)
        return
    user = who.user
    conn_id = await ws_manager.connect(
        ws,
        channel,
        user_id=user.id,
        tenant_id=user.tenant_id,
        subprotocol=ws_auth.SUBPROTOCOL if ws_auth.bearer_token(ws) else None,
        expires_at=who.expires_at,
    )

    def room_ok(room_id: str, *, joined: bool) -> bool:
        """A room of the user's tenant; for leaving, sending or listing, one this socket joined."""
        if ws_auth.canonical_id(room_id) is None:
            return False
        conn = ws_manager.connections.get(conn_id)
        if joined and (conn is None or f"room.{room_id}" not in conn.channels):
            return False
        db_gen = app.dependency_overrides.get(get_db, get_db)()
        try:
            return ws_auth.room_allowed(room_id, user, next(db_gen))
        finally:
            db_gen.close()

    try:
        while True:
            data = await ws.receive_text()
            if len(data) > ws_auth.MAX_FRAME_BYTES:
                await ws_manager.send_to_connection(conn_id, {"type": "error", "detail": "frame too large"})
                continue
            try:
                msg = json.loads(data)
            except (json.JSONDecodeError, TypeError):
                await ws_manager.send_to_connection(conn_id, {"type": "ack", "data": data})
                continue

            if isinstance(msg, dict) and msg.get("type") == "pong":
                ws_manager.handle_pong(conn_id)
                continue
            action = msg.get("action") if isinstance(msg, dict) else None
            room_id = str(msg.get("room_id", "")) if isinstance(msg, dict) else ""
            if action in ("join_room", "leave_room", "room_message", "room_members") and not room_ok(
                room_id, joined=action != "join_room"
            ):
                await ws_manager.send_to_connection(conn_id, {"type": "error", "detail": "room not allowed"})
                continue
            if action == "join_room":
                await ws_manager.join_room(conn_id, room_id, ws_auth.display_name(msg.get("display_name")))
            elif action == "leave_room":
                await ws_manager.leave_room(conn_id, room_id)
            elif action == "room_message":
                payload = msg.get("data") if isinstance(msg.get("data"), dict) else {}
                await ws_manager.broadcast_to_room(
                    room_id,
                    conn_id,
                    ws_auth.room_message_type(msg.get("type")),
                    {**payload, "sender_user_id": user.id},  # stamped here: a client cannot speak for another
                )
            elif action == "room_members":
                members = ws_manager.get_room_members(room_id)
                await ws_manager.send_to_connection(conn_id, {"type": "room_members", "members": members})
            else:
                await ws_manager.send_to_connection(conn_id, {"type": "ack", "data": data})
    except WebSocketDisconnect:
        await ws_manager.disconnect(conn_id)
    except Exception:
        await ws_manager.disconnect(conn_id)


# -- Telemetry proxy (OpenSearch) ------------------------------------------
@app.post("/telemetry/{range_id}/events", tags=["telemetry"], status_code=202)
async def ingest_telemetry(
    range_id: uuid.UUID,
    events: list[dict],
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_permission(Permission.TELEMETRY_WRITE)),
):
    """Ingest telemetry events into a range's index.  **Permission: telemetry:write**

    The range must belong to the caller's tenant (404 otherwise). Students cannot write:
    detection objectives are scored against this index. Each event is stored with a
    ``mitre_technique`` list when one is known: its own ``mitre_technique`` /
    ``technique_id`` if that is an ATT&CK ID, else one mapped from ``event_type``.
    """
    get_owned(db, Range, range_id, user, not_found="Range not found")
    index = f"range-{range_id}"
    for event in events:
        event["range_id"] = str(range_id)
        event["tenant_id"] = user.tenant_id
        if "@timestamp" not in event:
            event["@timestamp"] = datetime.now(UTC).isoformat()
        tag_event(event)  # mitre_technique, from the event or its event_type
    accepted = await get_search_backend().ingest(index, events)
    return {"accepted": accepted}


@app.get("/telemetry/{range_id}/search", tags=["telemetry"])
async def search_telemetry(
    range_id: uuid.UUID,
    q: str = Query(
        "*",
        max_length=MAX_QUERY_LENGTH,
        description="field:value, field:\"a phrase\", field:prefix*, field:* (exists) and free text, ANDed",
    ),
    size: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(get_current_user),
):
    """Search a range's telemetry (404 for a range the caller may not read).

    Staff (telemetry:read) read their tenant's ranges; a Student reads only their own lab
    session's range and the range of a running exercise they take part in
    (app/telemetry_access.py).

    A Student's free text searches an allow-list of observation fields
    (search_backends/query.py ``VISIBLE_TEXT_FIELDS``), never the platform labels; staff's
    searches the whole document. ``field:value`` terms are unchanged.

    ``q`` is a small closed grammar (app/search_backends/query.py), never OpenSearch
    ``query_string``: no regex, fuzzy, leading wildcards or ``_``-prefixed fields.
    A query outside it is a 422.
    """
    readable_telemetry_range(db, range_id, user)
    try:
        parsed = parse_query(q)
    except QueryError as exc:
        raise HTTPException(422, f"Invalid search query: {exc}") from exc
    staff = sees_answer_key(user)
    if not staff and any(is_label(t.field, t.value) for t in parsed.terms):
        # Inject labels say which events are the attack (ADR 0005, sweep H4).
        raise HTTPException(422, "Invalid search query: platform label fields are not searchable")
    index = f"range-{range_id}"
    result = await get_search_backend().search(index, q, size, visible_only=not staff)
    return result if staff else hide_labels(result)
