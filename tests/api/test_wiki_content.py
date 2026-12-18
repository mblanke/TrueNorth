# Author: Marc-Andre Blanke
# Created: 2026-11-30T14:54:17Z
"""The built-in wiki pages themselves (#571): well formed, safe to show, and reachable by the right people.

The Students' spaces are read by every signed-in user, so they must carry nothing about this
platform's infrastructure and no credential of any kind. The staff spaces are read by instructors
and range operators too, so no page anywhere names a real host or address or states a secret.
"""

import re
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from app import wiki_seed
from app.auth import CurrentUser, get_current_user
from app.main import app as fastapi_app
from app.models import User, UserRole

DEV_TENANT = "00000000-0000-0000-0000-000000000001"
DEV = uuid.UUID(DEV_TENANT)
ROOT = Path(__file__).resolve().parents[2] / "content" / "wiki"

IPV4 = re.compile(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b")
# A credential given as a value: password: hunter2, token=abc123. Prose ("token: the token is checked"),
# placeholders (<...>, {...}, `...`) and empty values are not.
CREDENTIAL = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|token|api[ _-]?key)\b\s*[:=]\s*(?![<{\[`*(_.\s])(?=\S*[\d!@#$%^&*])\S{6,}"
)
SEALED = re.compile(r"tnsec:|-----BEGIN|AKIA[0-9A-Z]{12,}")
ENV_NAME = re.compile(r"\b[A-Z][A-Z0-9]{1,}_[A-Z0-9_]{2,}\b")
# example.* names are placeholders (RFC 2606), not hosts
HOSTNAME = re.compile(r"\b(?:TN-[A-Z]+\d+|esx\d{2}|(?!example\.)[a-z0-9-]+\.(?:local|internal|corp|lan|mil)\b)", re.I)
URL = re.compile(r"https?://[^\s)\]]+")
# Host-level material belongs in the repository's runbooks, which the platform's operators hold: this wiki is
# read by every instructor and range operator, and has no administrator-only space.
SERVER_PATH = re.compile(r"(?:^|[\s`(=])/(?:srv|etc|opt|var|root|home|usr|run|tmp)(?:/|\b)", re.M)
HOST_COMMAND = re.compile(
    r"ansible-playbook|ansible-vault|--ask-vault|--vault|\bsudo\b|docker compose|docker exec|\bpsql\b|\bopenssl\b|"
    r"scripts/(?:backup|restore)|\bsystemctl\b|\bcrontab\b"
)
INSTALLER_FILE = re.compile(
    r"vault_[a-z0-9_]+|inventory/|site\.yml|backup\.env|\.env\.production|breakglass-|AD_STATUS_SYNC_BREAK_GLASS"
)
PEOPLE_TERMS = re.compile(r"(?i)\b(?:learners?|members?)\b")
# Where "member" is not a Student: staff members, and the Teams screen's own labels and role name.
MEMBER_OK = re.compile(r"(?i)staff members?|\*\*Max Members\*\*|`member`|Team membership")
REPO_PATH = re.compile(r"(?:\b|`)(?:docs|control-plane|infra|install|scripts)/[\w./-]+")


@pytest.mark.parametrize(
    "text", ["password: hunter2!", "token=abc123def", "API key: sk-live-1234567", "secret = P@ssw0rd"]
)
def test_the_credential_check_catches_a_real_looking_secret(text):
    assert CREDENTIAL.search(text)


@pytest.mark.parametrize(
    "text",
    [
        "An open console outlives its sign-in token: the token is checked",
        "password: <the one shown>",
        "token: `value`",
        "Show password: press the eye",
        "secret: {name}",
    ],
)
def test_and_ignores_prose_and_placeholders(text):
    assert not CREDENTIAL.search(text)


@pytest.fixture(scope="module")
def spaces():
    return wiki_seed.load(ROOT)


def pages(spaces, visibility=None):
    for s in spaces:
        if visibility is None or s.visibility == visibility:
            for p in s.pages:
                yield s, p


def test_the_documentation_loads_and_every_link_resolves(spaces):
    assert [s.slug for s in spaces] == ["start-here", "students", "instructors", "administration", "authoring"]
    assert {s.slug: s.visibility for s in spaces} == {
        "start-here": "all",
        "students": "all",
        "instructors": "staff",
        "administration": "staff",
        "authoring": "staff",
    }
    for s in spaces:
        assert len(s.pages) >= 5, f"{s.slug} is nearly empty"


def test_every_page_says_something(spaces):
    for s, p in pages(spaces):
        assert len(p.body.split()) >= 60, f"{s.slug}/{p.slug} is a stub ({len(p.body.split())} words)"


def test_titles_are_unique_within_a_space(spaces):
    for s in spaces:
        titles = [p.title for p in s.pages]
        assert len(titles) == len(set(titles)), f"{s.slug} repeats a title"


def test_the_students_spaces_hold_nothing_about_the_infrastructure(spaces):
    for s, p in pages(spaces, "all"):
        where = f"{s.slug}/{p.slug}"
        assert not IPV4.search(p.body), f"{where}: an IP address"
        assert not HOSTNAME.search(p.body), f"{where}: a hostname: {HOSTNAME.search(p.body).group(0)}"
        assert not ENV_NAME.search(p.body), f"{where}: an environment or vault name: {ENV_NAME.search(p.body).group(0)}"
        assert not REPO_PATH.search(p.body), f"{where}: a repository path: {REPO_PATH.search(p.body).group(0)}"
        for url in URL.findall(p.body):
            assert "<your-site>" in url or "example." in url, f"{where}: a real address: {url}"


@pytest.mark.parametrize("kind", ["all", "staff"])
def test_no_page_states_a_credential_a_key_or_a_real_address(spaces, kind):
    for s, p in pages(spaces, kind):
        where = f"{s.slug}/{p.slug}"
        assert not IPV4.search(p.body), f"{where}: an IP address"
        assert not SEALED.search(p.body), f"{where}: a sealed secret or key"
        assert not CREDENTIAL.search(p.body), f"{where}: a credential: {CREDENTIAL.search(p.body).group(0)}"
        assert not HOSTNAME.search(p.body), f"{where}: a hostname"


def test_no_page_carries_host_level_operating_detail(spaces):
    """Server paths, shell and installer commands, vault names: those live in docs/runbooks, not the wiki."""
    for s, p in pages(spaces):
        where = f"{s.slug}/{p.slug}"
        for name, rx in (
            ("a server path", SERVER_PATH),
            ("a host command", HOST_COMMAND),
            ("an installer or vault name", INSTALLER_FILE),
        ):
            hit = rx.search(p.body)
            assert not hit, f"{where}: {name}: {hit.group(0).strip()!r}: point to docs/runbooks instead"


_BLOCK_START = re.compile(r"^\s*(#{1,6}\s|[-*+]\s|\d+[.)]\s|>|\||```|<!--|---\s*$)")
_NOT_A_PARAGRAPH = re.compile(r"^(?:\s*(?:#{1,6}\s|\||```|<!--)|    |\t)")  # incl. an indented code block


def test_paragraphs_are_not_hard_wrapped(spaces):
    """The wiki viewer turns every newline into a line break, so a source line wrapped at 100 columns
    shows as a ragged paragraph. One paragraph, one line."""
    for s, p in pages(spaces):
        previous, in_code = "", False
        for line in p.body.splitlines():
            if line.strip().startswith("```"):
                in_code = not in_code
                previous = line
                continue
            indented_code = line.startswith("    ") or line.startswith("\t")
            if not in_code and line.strip() and not indented_code and not _BLOCK_START.match(line):
                assert not (previous.strip() and not _NOT_A_PARAGRAPH.match(previous)), (
                    f"{s.slug}/{p.slug}: a wrapped line: {line.strip()[:60]!r}"
                )
            previous = line


def test_a_page_for_everyone_never_links_to_a_page_only_staff_can_open(spaces):
    staff = {s.slug for s in spaces if s.visibility == "staff"}
    for s, p in pages(spaces, "all"):
        for target_space, _page, _anchor in wiki_seed.LINK.findall(p.body):
            assert target_space not in staff, f"{s.slug}/{p.slug} links to wiki:{target_space}: a Student gets an error"


def test_nobody_is_called_a_member_or_a_learner(spaces):
    for s, p in pages(spaces):
        hit = PEOPLE_TERMS.search(MEMBER_OK.sub("", p.title + "\n" + p.body))
        assert not hit, f"{s.slug}/{p.slug}: {hit.group(0)!r}: say Student"


def test_markdown_that_the_viewer_would_strip_is_not_relied_on(spaces):
    for s, p in pages(spaces):
        assert not re.search(r"<(?:script|iframe|style|form|input|button)\b", p.body, re.I), (
            f"{s.slug}/{p.slug}: raw HTML"
        )


@contextmanager
def acting_as(who: CurrentUser):
    fastapi_app.dependency_overrides[get_current_user] = lambda: who
    try:
        yield who
    finally:
        fastapi_app.dependency_overrides.pop(get_current_user, None)


def person(db, role: UserRole) -> CurrentUser:
    uid = uuid.uuid4()
    db.add(
        User(
            id=uid,
            keycloak_id=f"kc-{uid.hex}",
            email=f"{uid.hex[:8]}@example.test",
            display_name=role.value,
            role=role,
            tenant_id=DEV,
        )
    )
    db.commit()
    return CurrentUser(
        id=str(uid), email="x", display_name=role.value, role=role, tenant_id=DEV_TENANT, keycloak_id=f"kc-{uid.hex}"
    )


def test_a_student_reads_exactly_their_spaces_and_staff_read_all_of_them(client, db_session, spaces):
    wiki_seed.seed_tenant(db_session, DEV, spaces)
    db_session.commit()
    student, observer = person(db_session, UserRole.student), person(db_session, UserRole.observer)
    instructor, admin = person(db_session, UserRole.instructor), person(db_session, UserRole.admin)
    everyone = {s.slug for s in spaces if s.visibility == "all"}
    for who in (student, observer):
        with acting_as(who):
            assert {s["slug"] for s in client.get("/wiki/spaces").json()} == everyone
            for s, p in pages(spaces):
                r = client.get(f"/wiki/pages/{wiki_seed.page_id(DEV, s.slug, p.slug)}")
                assert r.status_code == (200 if s.visibility == "all" else 404), f"{s.slug}/{p.slug}"
    for who in (instructor, admin):
        with acting_as(who):
            assert {s["slug"] for s in client.get("/wiki/spaces").json()} == {s.slug for s in spaces}
            r = client.get(f"/wiki/pages/{wiki_seed.page_id(DEV, 'instructors', spaces[2].pages[0].slug)}")
            assert r.status_code == 200


def test_search_never_finds_a_staff_page_for_a_student(client, db_session, spaces):
    wiki_seed.seed_tenant(db_session, DEV, spaces)
    db_session.commit()
    student = person(db_session, UserRole.student)
    staff_only = {wiki_seed.page_id(DEV, s.slug, p.slug) for s, p in pages(spaces, "staff")}
    with acting_as(student):
        for word in ("class", "range", "backup", "template", "roll call", "runbook", "ticket"):
            hits = client.get("/wiki/search", params={"q": word}).json()
            assert not ({uuid.UUID(h["page_id"]) for h in hits} & staff_only), word
        assert client.get("/wiki/search", params={"q": "roll call"}).json() != []  # and the public pages are found


def tree_ids(nodes) -> set[str]:
    out: set[str] = set()
    for n in nodes:
        out.add(n["id"])
        out |= tree_ids(n.get("children", []))
    return out


def test_a_page_is_reachable_from_its_space_landing_page(client, db_session, spaces):
    """Every page hangs off the tree, so no page is orphaned in the sidebar."""
    wiki_seed.seed_tenant(db_session, DEV, spaces)
    db_session.commit()
    admin = person(db_session, UserRole.admin)
    with acting_as(admin):
        for s in spaces:
            nodes = client.get(f"/wiki/spaces/{s.slug}/tree").json()
            seen = tree_ids(nodes)
            assert seen == {str(wiki_seed.page_id(DEV, s.slug, p.slug)) for p in s.pages}, s.slug
