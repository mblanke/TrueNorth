# Author: Marc-Andre Blanke
# Created: 2026-03-04T22:24:49Z
"""TrueNorth Range - API Router package."""

from .ad_sync import router as ad_sync_router
from .adaptive_learning import router as adaptive_learning_router
from .admin import router as admin_router
from .ai_authoring import router as ai_authoring_router
from .ai_config import router as ai_config_router
from .arc2_studio import router as arc2_studio_router
from .arc2_studio import status_router as arc2_status_router
from .auth_zones import router as auth_zones_router
from .competency import certs_router as certifications_router
from .competency import router as competency_router
from .course_publications import router as course_publications_router
from .course_releases import router as course_releases_router
from .courses import lp_router as learning_paths_router
from .courses import router as courses_router
from .courses import transcript_router
from .curriculum import router as curriculum_router
from .detection_rules import router as detection_rules_router
from .detections import router as detections_router
from .directory import router as directory_router
from .exercise_forge import router as exercise_forge_router
from .exercises import router as exercises_router
from .exercises_collective import router as collective_exercises_router
from .golden_images import router as golden_images_router
from .greyspace import router as greyspace_router
from .hypervisors import router as hypervisors_router
from .injectors import router as injectors_router
from .integrations import lti_router
from .integrations import router as integrations_router
from .kit import router as kit_router
from .lab_sessions import router as lab_sessions_router
from .network_devices import router as network_devices_router
from .noise import router as noise_router
from .notifications import router as notifications_router
from .onboarding import router as onboarding_router
from .ops_center import router as ops_center_router
from .proxmox import router as proxmox_router
from .qsp import router as qsp_router
from .quizzes import router as quizzes_router
from .ranges import router as ranges_router
from .registration import router as registration_router
from .result_transfer import router as result_transfer_router
from .scenario_executions import router as scenario_executions_router
from .scenarios import router as scenarios_router
from .software_catalogue import router as software_catalogue_router
from .storage import router as storage_router
from .templates import router as templates_router
from .threat_intel import router as threat_intel_router
from .ticket_triage import router as ticket_triage_router
from .tickets import router as tickets_router
from .wiki import router as wiki_router
from .wiki_docs import router as wiki_docs_router
from .wiki_images import router as wiki_images_router

__all__ = [
    "registration_router",
    "result_transfer_router",
    "onboarding_router",
    "ranges_router",
    "exercises_router",
    "collective_exercises_router",
    "exercise_forge_router",
    "templates_router",
    "scenarios_router",
    "injectors_router",
    "noise_router",
    "ai_authoring_router",
    "admin_router",
    "proxmox_router",
    "courses_router",
    "learning_paths_router",
    "transcript_router",
    "competency_router",
    "certifications_router",
    "integrations_router",
    "lti_router",
    "hypervisors_router",
    "ai_config_router",
    "arc2_status_router",
    "arc2_studio_router",
    "directory_router",
    "golden_images_router",
    "ad_sync_router",
    "auth_zones_router",
    "storage_router",
    "network_devices_router",
    "kit_router",
    "software_catalogue_router",
    "threat_intel_router",
    "detection_rules_router",
    "exercise_forge_router",
    "adaptive_learning_router",
    "ops_center_router",
    "curriculum_router",
    "qsp_router",
    "quizzes_router",
    "course_releases_router",
    "course_publications_router",
    "lab_sessions_router",
    "detections_router",
    "greyspace_router",
    "scenario_executions_router",
    "wiki_router",
    "wiki_docs_router",
    "wiki_images_router",
    "ticket_triage_router",
    "tickets_router",
    "notifications_router",
]
