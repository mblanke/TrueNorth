# Author: Marc-Andre Blanke
# Created: 2026-11-30T14:54:17Z
"""The wiki's built-in documentation (#571): what the loader does, and what it must never do.

It never takes a person's work away: an edited page is theirs, a page or space they deleted stays
deleted, a slug they use is not taken, and nothing crosses tenants. The checks on the real pages
(links resolve, Student spaces carry no hostnames or credentials) are in test_wiki_content.py.
"""

import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from app import wiki_seed
from app.auth import CurrentUser, get_current_user
from app.main import app as fastapi_app
from app.models import Tenant, User, UserRole
from app.models_wiki import WikiPage, WikiRevision, WikiSpace
from sqlalchemy.exc import IntegrityError

DEV_TENANT = "00000000-0000-0000-0000-000000000001"
OTHER_TENANT = "00000000-0000-0000-0000-0000000000ff"
DEV = uuid.UUID(DEV_TENANT)
OTHER = uuid.UUID(OTHER_TENANT)


def _person(db, role: UserRole, tenant: str = DEV_TENANT) -> CurrentUser:
    uid = uuid.uuid4()
    if tenant != DEV_TENANT and not db.get(Tenant, uuid.UUID(tenant)):
        db.add(Tenant(id=uuid.UUID(tenant), name="other", slug="other"))
        db.flush()
    db.add(
        User(
            id=uid,
            keycloak_id=f"kc-{uid.hex}",
            email=f"{uid.hex[:8]}@example.test",
            display_name=role.value,
            role=role,
            tenant_id=uuid.UUID(tenant),
        )
    )
    db.commit()
    return CurrentUser(
        id=str(uid), email="x", display_name=role.value, role=role, tenant_id=tenant, keycloak_id=f"kc-{uid.hex}"
    )


@contextmanager
def acting_as(who: CurrentUser):
    fastapi_app.dependency_overrides[get_current_user] = lambda: who
    try:
        yield who
    finally:
        fastapi_app.dependency_overrides.pop(get_current_user, None)


def write_docs(root: Path, spaces: dict) -> Path:
    """spaces: {slug: {"visibility": ..., "pages": {"01-name": (front matter dict, body)}}}"""
    root.mkdir(parents=True, exist_ok=True)
    (root / "_index.yaml").write_text("spaces:\n" + "".join(f"  - {s}\n" for s in spaces), encoding="utf-8")
    for slug, spec in spaces.items():
        folder = root / slug
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "_space.yaml").write_text(
            f"name: {spec.get('name', slug.title())}\ndescription: about {slug}\nicon: folder\n"
            f"visibility: {spec.get('visibility', 'all')}\n",
            encoding="utf-8",
        )
        for old in folder.glob("*.md"):
            old.unlink()
        for fname, (meta, body) in spec["pages"].items():
            front = "".join(f"{k}: {v}\n" for k, v in meta.items())
            (folder / f"{fname}.md").write_text(f"---\n{front}---\n{body}", encoding="utf-8")
    return root


SPEC = {
    "guide": {
        "visibility": "all",
        "pages": {
            "01-welcome": (
                {"title": "Welcome"},
                "Hello. See [the checklist](wiki:guide/checklist) and [staff](wiki:ops).\n",
            ),
            "02-checklist": ({"title": "Checklist", "parent": "welcome", "tags": "a,b"}, "Step one.\n"),
        },
    },
    "ops": {
        "visibility": "staff",
        "pages": {"01-runbook": ({"title": "Runbook"}, "Secret-ish ops. Back to [welcome](wiki:guide/welcome#top).\n")},
    },
}


@pytest.fixture
def docs(tmp_path):
    root = write_docs(tmp_path / "wiki", SPEC)
    return root


def seed(db, root, tenant=DEV):
    counts = wiki_seed.seed_tenant(db, tenant, wiki_seed.load(root))
    db.commit()
    return counts


class TestLoading:
    def test_the_first_load_creates_everything_and_the_second_changes_nothing(self, db_session, docs):
        first = seed(db_session, docs)
        assert (first.created, first.updated, first.skipped) == (3, 0, 0)
        second = seed(db_session, docs)
        assert (second.created, second.updated, second.unchanged) == (0, 0, 3)
        assert db_session.query(WikiSpace).filter(WikiSpace.tenant_id == DEV).count() == 2
        assert db_session.query(WikiPage).filter(WikiPage.tenant_id == DEV).count() == 3
        assert db_session.query(WikiRevision).filter(WikiRevision.tenant_id == DEV).count() == 3

    def test_links_become_the_real_page_urls_and_the_tree_follows_parents(self, db_session, docs):
        seed(db_session, docs)
        welcome = db_session.get(WikiPage, wiki_seed.page_id(DEV, "guide", "welcome"))
        checklist = db_session.get(WikiPage, wiki_seed.page_id(DEV, "guide", "checklist"))
        runbook = db_session.get(WikiPage, wiki_seed.page_id(DEV, "ops", "runbook"))
        assert f"](/wiki/guide/{checklist.id})" in welcome.body and "](/wiki/ops)" in welcome.body
        assert (
            f"](/wiki/guide/{welcome.id})" in runbook.body
        )  # the #top anchor is dropped: ids are stripped by the viewer
        assert "wiki:" not in welcome.body + runbook.body
        assert checklist.parent_id == welcome.id and checklist.tags == "a,b"

    def test_tenants_get_their_own_rows_and_never_see_each_others(self, client, db_session, docs):
        other_admin = _person(db_session, UserRole.admin, OTHER_TENANT)
        seed(db_session, docs, DEV)
        seed(db_session, docs, OTHER)
        a = wiki_seed.page_id(DEV, "guide", "welcome")
        b = wiki_seed.page_id(OTHER, "guide", "welcome")
        assert a != b
        with acting_as(other_admin):
            assert client.get(f"/wiki/pages/{a}").status_code == 404
            assert client.get(f"/wiki/pages/{b}").status_code == 200

    def test_a_staff_space_is_invisible_to_a_student_and_a_public_one_is_readable(self, client, db_session, docs):
        seed(db_session, docs)
        student = _person(db_session, UserRole.student)
        staff = _person(db_session, UserRole.instructor)
        with acting_as(student):
            slugs = {s["slug"] for s in client.get("/wiki/spaces").json()}
            assert slugs == {"guide"}
            assert client.get(f"/wiki/pages/{wiki_seed.page_id(DEV, 'ops', 'runbook')}").status_code == 404
            assert client.get(f"/wiki/pages/{wiki_seed.page_id(DEV, 'guide', 'welcome')}").status_code == 200
        with acting_as(staff):
            assert {s["slug"] for s in client.get("/wiki/spaces").json()} == {"guide", "ops"}

    def test_the_spaces_list_in_the_order_the_content_gives_them_not_alphabetically(self, client, db_session, docs):
        seed(db_session, docs)
        admin = _person(db_session, UserRole.admin)
        with acting_as(admin):
            assert [s["slug"] for s in client.get("/wiki/spaces").json()] == ["guide", "ops"]
        plain = {"pages": {"01-a": ({"title": "A"}, "text " * 20)}}
        write_docs(docs, {"zebra": plain, "alpha": plain})  # a listing that disagrees with the alphabet
        other = uuid.UUID("00000000-0000-0000-0000-0000000000ee")
        db_session.add(Tenant(id=other, name="third", slug="third"))
        db_session.commit()
        seed(db_session, docs, other)
        third = _person(db_session, UserRole.admin, "00000000-0000-0000-0000-0000000000ee")
        with acting_as(third):
            assert [s["slug"] for s in client.get("/wiki/spaces").json()] == ["zebra", "alpha"]

    def test_the_loader_is_the_author_and_the_history_says_so(self, db_session, docs):
        seed(db_session, docs)
        page = db_session.get(WikiPage, wiki_seed.page_id(DEV, "guide", "welcome"))
        assert page.author_id == wiki_seed.LOADER == page.last_editor_id
        rev = db_session.query(WikiRevision).filter(WikiRevision.page_id == page.id).one()
        assert rev.edit_summary == wiki_seed.SUMMARY and rev.editor_id == wiki_seed.LOADER


class TestNeverTakesAwayAPersonsWork:
    def test_an_untouched_page_follows_the_content_as_a_new_revision(self, db_session, docs):
        seed(db_session, docs)
        spec = {
            **SPEC,
            "guide": {
                **SPEC["guide"],
                "pages": {
                    **SPEC["guide"]["pages"],
                    "02-checklist": ({"title": "Checklist v2", "parent": "welcome"}, "Step one, better.\n"),
                },
            },
        }
        write_docs(docs, spec)
        counts = seed(db_session, docs)
        assert (counts.updated, counts.unchanged) == (1, 2)
        page = db_session.get(WikiPage, wiki_seed.page_id(DEV, "guide", "checklist"))
        db_session.refresh(page)
        assert (page.title, page.revision_number, page.body) == ("Checklist v2", 2, "Step one, better.\n")
        revs = (
            db_session.query(WikiRevision)
            .filter(WikiRevision.page_id == page.id)
            .order_by(WikiRevision.revision_number)
            .all()
        )
        assert [r.body for r in revs] == ["Step one.\n", "Step one, better.\n"]  # history keeps the old text

    def test_a_page_someone_edited_is_left_alone_when_the_content_changes(self, client, db_session, docs):
        seed(db_session, docs)
        editor = _person(db_session, UserRole.instructor)
        pid = wiki_seed.page_id(DEV, "guide", "checklist")
        with acting_as(editor):
            r = client.put(f"/wiki/pages/{pid}", json={"base_revision": 1, "body": "Our own steps.\n"})
            assert r.status_code == 200, r.text
        write_docs(
            docs,
            {
                **SPEC,
                "guide": {
                    **SPEC["guide"],
                    "pages": {
                        **SPEC["guide"]["pages"],
                        "02-checklist": ({"title": "Checklist", "parent": "welcome"}, "Upstream changed.\n"),
                    },
                },
            },
        )
        counts = seed(db_session, docs)
        assert counts.skipped == 1
        db_session.expire_all()
        assert db_session.get(WikiPage, pid).body == "Our own steps.\n"

    def test_a_page_a_person_deleted_stays_deleted(self, client, db_session, docs):
        seed(db_session, docs)
        editor = _person(db_session, UserRole.instructor)
        pid = wiki_seed.page_id(DEV, "guide", "checklist")
        with acting_as(editor):
            assert client.delete(f"/wiki/pages/{pid}").status_code == 204
        counts = seed(db_session, docs)
        assert counts.created == 0 and counts.skipped == 1
        db_session.expire_all()
        assert db_session.get(WikiPage, pid).deleted_at is not None

    def test_a_space_a_person_archived_or_deleted_is_not_reloaded_into(self, db_session, docs):
        seed(db_session, docs)
        db_session.get(WikiSpace, wiki_seed.space_id(DEV, "ops")).is_archived = True
        db_session.get(WikiSpace, wiki_seed.space_id(DEV, "guide")).soft_delete()
        db_session.commit()
        write_docs(
            docs,
            {
                **SPEC,
                "ops": {
                    **SPEC["ops"],
                    "pages": {
                        "01-runbook": ({"title": "Runbook v2"}, "New.\n"),
                        "02-extra": ({"title": "Extra"}, "x\n"),
                    },
                },
            },
        )
        counts = seed(db_session, docs)
        assert counts.created == 0 and counts.updated == 0 and counts.skipped == 4
        assert db_session.query(WikiPage).filter(WikiPage.tenant_id == DEV).count() == 3

    def test_a_slug_a_person_already_uses_is_not_taken_over(self, client, db_session, docs):
        mine = WikiSpace(tenant_id=DEV, name="Our guide", slug="guide", created_by=uuid.uuid4())
        db_session.add(mine)
        db_session.commit()
        seed(db_session, docs)
        assert db_session.query(WikiPage).filter(WikiPage.space_id == mine.id).count() == 0
        ours = db_session.get(WikiSpace, wiki_seed.space_id(DEV, "guide"))
        assert ours.slug == "guide-docs"
        welcome = db_session.get(WikiPage, wiki_seed.page_id(DEV, "guide", "welcome"))
        assert "/wiki/guide-docs/" in welcome.body  # links follow where the pages really went
        again = seed(db_session, docs)
        assert again.created == 0 and again.unchanged == 3

    def test_a_person_who_took_both_slugs_leaves_that_space_unloaded_and_links_go_home(self, db_session, docs):
        for slug in ("guide", "guide-docs"):
            db_session.add(WikiSpace(tenant_id=DEV, name=slug, slug=slug, created_by=uuid.uuid4()))
        db_session.commit()
        counts = seed(db_session, docs)
        assert counts.skipped == 2 and counts.created == 1
        runbook = db_session.get(WikiPage, wiki_seed.page_id(DEV, "ops", "runbook"))
        assert "](/wiki)" in runbook.body

    def test_an_edit_that_lands_between_the_read_and_the_write_wins(self, db_session, docs, monkeypatch):
        seed(db_session, docs)
        pid = wiki_seed.page_id(DEV, "guide", "checklist")
        write_docs(
            docs,
            {
                **SPEC,
                "guide": {
                    **SPEC["guide"],
                    "pages": {
                        **SPEC["guide"]["pages"],
                        "02-checklist": ({"title": "Checklist", "parent": "welcome"}, "New text.\n"),
                    },
                },
            },
        )
        real_execute = db_session.execute
        raced = []

        def racing(statement, *args, **kwargs):
            # the loader's compare-and-set: a person's save lands just before it
            if (
                getattr(statement, "is_update", False)
                and getattr(statement.table, "name", "") == "wiki_pages"
                and not raced
            ):
                raced.append(True)
                real_execute(
                    WikiPage.__table__.update()
                    .where(WikiPage.id == pid)
                    .values(revision_number=2, last_editor_id=uuid.uuid4(), body="Their words.\n")
                )
            return real_execute(statement, *args, **kwargs)

        monkeypatch.setattr(db_session, "execute", racing)
        counts = seed(db_session, docs)
        monkeypatch.undo()
        assert raced and counts.skipped == 1 and counts.updated == 0
        db_session.expire_all()
        assert db_session.get(WikiPage, pid).body == "Their words.\n"


class TestReviewFindings:
    """The adversarial review of #571: each of these was a real gap."""

    def test_a_windows_checkout_with_crlf_line_endings_still_loads(self, db_session, docs):
        for path in docs.rglob("*"):
            if path.suffix in (".md", ".yaml"):
                path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        assert seed(db_session, docs).created == 3

    def test_a_soft_deleted_space_still_counts_as_a_taken_slug(self, db_session, docs):
        gone = WikiSpace(tenant_id=DEV, name="Old", slug="guide", created_by=uuid.uuid4())
        db_session.add(gone)
        db_session.commit()
        gone.soft_delete()
        db_session.commit()
        counts = seed(db_session, docs)  # the unique (tenant, slug) constraint counts deleted rows
        assert counts.created == 3
        assert db_session.get(WikiSpace, wiki_seed.space_id(DEV, "guide")).slug == "guide-docs"

    def test_links_never_point_into_a_space_a_person_deleted_or_archived(self, db_session, docs):
        seed(db_session, docs)
        db_session.get(WikiSpace, wiki_seed.space_id(DEV, "ops")).soft_delete()
        db_session.get(WikiSpace, wiki_seed.space_id(DEV, "guide")).is_archived = True
        db_session.commit()
        db_session.query(WikiPage).filter(WikiPage.tenant_id == DEV).update({"last_editor_id": wiki_seed.LOADER})
        db_session.commit()
        write_docs(
            docs,
            {
                **SPEC,
                "guide": {
                    **SPEC["guide"],
                    "pages": {
                        **SPEC["guide"]["pages"],
                        "03-new": ({"title": "New"}, "See [ops](wiki:ops/runbook) and [back](wiki:guide/welcome).\n"),
                    },
                },
            },
        )
        seed(db_session, docs)  # the archived space is skipped, so nothing is rewritten into it
        text = " ".join(p.body for p in db_session.query(WikiPage).filter(WikiPage.tenant_id == DEV))
        assert "wiki:" not in text

    def test_a_child_whose_parent_a_person_deleted_goes_to_the_top_level(self, client, db_session, docs):
        seed(db_session, docs)
        editor = _person(db_session, UserRole.instructor)
        with acting_as(editor):
            assert client.delete(f"/wiki/pages/{wiki_seed.page_id(DEV, 'guide', 'welcome')}").status_code == 204
        new = {
            **SPEC,
            "guide": {
                **SPEC["guide"],
                "pages": {**SPEC["guide"]["pages"], "03-more": ({"title": "More", "parent": "welcome"}, "More.\n")},
            },
        }
        write_docs(docs, new)
        seed(db_session, docs)
        more = db_session.get(WikiPage, wiki_seed.page_id(DEV, "guide", "more"))
        assert more is not None and more.parent_id is None

    def test_an_inactive_tenant_is_not_loaded(self, db_session, docs, monkeypatch):
        db_session.add(Tenant(id=OTHER, name="dormant", slug="dormant", is_active=False))
        db_session.commit()
        monkeypatch.setenv("TN_WIKI_DOCS_DIR", str(docs))
        wiki_seed.seed_all_tenants(db_session)
        assert db_session.query(WikiPage).filter(WikiPage.tenant_id == OTHER).count() == 0
        assert db_session.query(WikiPage).filter(WikiPage.tenant_id == DEV).count() == 3

    def test_a_repeat_load_reads_the_pages_in_one_query_not_one_per_page(self, db_session, docs):
        from sqlalchemy import event

        seed(db_session, docs)
        selects: list[str] = []

        def count(conn, cursor, statement, *a):
            if statement.lstrip().upper().startswith("SELECT") and "FROM wiki_pages" in statement:
                selects.append(statement)

        event.listen(db_session.get_bind(), "before_cursor_execute", count)
        try:
            seed(db_session, docs)
        finally:
            event.remove(db_session.get_bind(), "before_cursor_execute", count)
        assert len(selects) <= 2, len(selects)

    def test_the_pages_that_were_edited_and_now_differ_from_the_shipped_text_are_listed(self, client, db_session, docs):
        seed(db_session, docs)
        editor = _person(db_session, UserRole.instructor)
        pid = wiki_seed.page_id(DEV, "guide", "checklist")
        with acting_as(editor):
            client.put(f"/wiki/pages/{pid}", json={"base_revision": 1, "body": "Ours.\n"})
        counts = seed(db_session, docs)
        assert counts.skipped == 1 and counts.kept == ["guide/checklist"]

    def test_an_edited_page_that_still_matches_the_shipped_text_is_not_listed(self, client, db_session, docs):
        seed(db_session, docs)
        editor = _person(db_session, UserRole.instructor)
        pid = wiki_seed.page_id(DEV, "guide", "checklist")
        with acting_as(editor):  # changed, then changed back to the very same words
            page = client.get(f"/wiki/pages/{pid}").json()
            r = client.put(f"/wiki/pages/{pid}", json={"base_revision": 1, "body": "Something else.\n"})
            assert r.status_code == 200
            r = client.put(f"/wiki/pages/{pid}", json={"base_revision": 2, "body": page["body"]})
            assert r.status_code == 200
        counts = seed(db_session, docs)
        assert counts.skipped == 1 and counts.kept == []

    def test_the_endpoint_lists_them_and_answers_409_when_the_load_conflicts(
        self, client, db_session, docs, monkeypatch
    ):
        monkeypatch.setenv("TN_WIKI_DOCS_DIR", str(docs))
        admin = _person(db_session, UserRole.admin)
        with acting_as(admin):
            client.post("/wiki/docs/load")
            pid = wiki_seed.page_id(DEV, "guide", "checklist")
            client.put(f"/wiki/pages/{pid}", json={"base_revision": 1, "body": "Ours.\n"})
            assert client.post("/wiki/docs/load").json()["kept"] == ["guide/checklist"]

            def conflict(*a, **k):
                raise IntegrityError("insert", {}, Exception("race"))

            monkeypatch.setattr(wiki_seed, "seed_tenant", conflict)
            assert client.post("/wiki/docs/load").status_code == 409


class TestStartup:
    def test_one_tenant_failing_does_not_stop_the_rest_or_the_api_starting(self, db_session, docs, monkeypatch):
        db_session.add(Tenant(id=OTHER, name="other", slug="other"))
        db_session.commit()
        monkeypatch.setenv("TN_WIKI_DOCS_DIR", str(docs))
        real = wiki_seed.seed_tenant
        calls: list[uuid.UUID] = []

        def flaky(db, tenant_id, spaces=None):
            calls.append(tenant_id)
            if len(calls) == 2:  # the second tenant hits a race another worker won
                raise IntegrityError("insert", {}, Exception("another worker won"))
            return real(db, tenant_id, spaces)

        monkeypatch.setattr(wiki_seed, "seed_tenant", flaky)
        counts = wiki_seed.seed_all_tenants(db_session)
        assert len(calls) == 2 and counts.created == 3  # the first tenant is loaded; the failure did not raise
        loaded = {t for (t,) in db_session.query(WikiPage.tenant_id).distinct()}
        assert loaded == {calls[0]}

    def test_a_second_worker_finds_it_done(self, db_session, docs, monkeypatch):
        monkeypatch.setenv("TN_WIKI_DOCS_DIR", str(docs))
        wiki_seed.seed_all_tenants(db_session)
        again = wiki_seed.seed_all_tenants(db_session)
        assert again.created == 0 and again.updated == 0

    def test_no_content_directory_is_a_warning_not_a_failure(self, db_session, tmp_path, monkeypatch):
        monkeypatch.setattr(wiki_seed, "content_dir", lambda: None)
        assert wiki_seed.seed_all_tenants(db_session).created == 0


class TestMalformedContent:
    @pytest.mark.parametrize(
        ("spec", "message"),
        [
            ({"a": {"pages": {"01-x": ({"title": "X", "parent": "nope"}, "b")}}}, "parent"),
            ({"a": {"pages": {"01-x": ({"title": "X"}, "see [y](wiki:a/missing)")}}}, "goes nowhere"),
            ({"a": {"pages": {"01-x": ({"title": "X"}, "see [y](wiki:zzz/x)")}}}, "goes nowhere"),
            (
                {
                    "a": {
                        "pages": {
                            "01-x": ({"title": "X", "parent": "y"}, "b"),
                            "02-y": ({"title": "Y", "parent": "x"}, "b"),
                        }
                    }
                },
                "loop",
            ),
            ({"a": {"pages": {"01-x": ({"title": "X"}, "b"), "02-x": ({"title": "X2"}, "b")}}}, "two pages"),
            ({"a": {"visibility": "everyone", "pages": {"01-x": ({"title": "X"}, "b")}}}, "visibility"),
            ({"a": {"pages": {"01-x": ({"title": ""}, "b")}}}, "title"),
            ({"Bad_Slug": {"pages": {"01-x": ({"title": "X"}, "b")}}}, "slug"),
        ],
    )
    def test_a_mistake_in_the_content_is_refused_with_a_reason(self, tmp_path, spec, message):
        root = write_docs(tmp_path / "w", spec)
        with pytest.raises(wiki_seed.DocsError, match=message):
            wiki_seed.load(root)

    def test_a_page_without_front_matter_is_refused(self, tmp_path):
        root = write_docs(tmp_path / "w", {"a": {"pages": {"01-x": ({"title": "X"}, "b")}}})
        (root / "a" / "02-bare.md").write_text("no front matter here\n", encoding="utf-8")
        with pytest.raises(wiki_seed.DocsError, match="front matter"):
            wiki_seed.load(root)


class TestLoadEndpoint:
    def test_an_administrator_loads_their_own_tenant_and_it_is_safe_to_repeat(
        self, client, db_session, docs, monkeypatch
    ):
        monkeypatch.setenv("TN_WIKI_DOCS_DIR", str(docs))
        admin = _person(db_session, UserRole.admin)
        with acting_as(admin):
            first = client.post("/wiki/docs/load")
            assert first.status_code == 200, first.text
            assert first.json() == {"created": 3, "updated": 0, "unchanged": 0, "skipped": 0, "kept": []}
            assert client.post("/wiki/docs/load").json() == {
                "created": 0,
                "updated": 0,
                "unchanged": 3,
                "skipped": 0,
                "kept": [],
            }
        assert db_session.query(WikiPage).filter(WikiPage.tenant_id == DEV).count() == 3
        assert db_session.query(WikiPage).filter(WikiPage.tenant_id == OTHER).count() == 0

    @pytest.mark.parametrize("role", [UserRole.instructor, UserRole.range_ops, UserRole.student, UserRole.observer])
    def test_only_a_wiki_administrator_may(self, client, db_session, docs, monkeypatch, role):
        monkeypatch.setenv("TN_WIKI_DOCS_DIR", str(docs))
        with acting_as(_person(db_session, role)):
            assert client.post("/wiki/docs/load").status_code == 403
        assert db_session.query(WikiPage).count() == 0

    def test_it_says_so_when_the_install_carries_no_documentation(self, client, db_session, monkeypatch):
        monkeypatch.setattr(wiki_seed, "content_dir", lambda: None)
        with acting_as(_person(db_session, UserRole.admin)):
            assert client.post("/wiki/docs/load").status_code == 404

    def test_a_malformed_content_directory_is_a_500_that_does_not_leak_the_path(
        self, client, db_session, tmp_path, monkeypatch
    ):
        bad = write_docs(tmp_path / "w", {"a": {"pages": {"01-x": ({"title": "X", "parent": "nope"}, "b")}}})
        monkeypatch.setenv("TN_WIKI_DOCS_DIR", str(bad))
        with acting_as(_person(db_session, UserRole.admin)):
            r = client.post("/wiki/docs/load")
        assert r.status_code == 500 and str(tmp_path) not in r.text


class TestShipping:
    def test_the_api_image_copies_the_pages_to_where_the_loader_looks(self):
        root = Path(__file__).resolve().parents[2]
        dockerfile = (root / "control-plane/api/Dockerfile").read_text()
        assert "COPY --from=content wiki /app/content/wiki" in dockerfile
        source = (root / "control-plane/api/app/wiki_seed.py").read_text()
        assert '"/app/content/wiki"' in source

    def test_the_checkout_fallback_finds_the_repositorys_pages(self, monkeypatch):
        monkeypatch.delenv("TN_WIKI_DOCS_DIR", raising=False)
        found = wiki_seed.content_dir()
        assert found is not None and found.name == "wiki" and (found / "_index.yaml").is_file()
