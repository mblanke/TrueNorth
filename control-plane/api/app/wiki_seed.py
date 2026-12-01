# Author: Marc-Andre Blanke
# Created: 2026-11-30T14:54:17Z
"""The wiki's built-in documentation: how to use the app, written once, loaded into every tenant (#571).

The pages are Markdown files in the repository's ``content/wiki/<space>/``, shipped in the API
image beside ``catalogue`` and ``mitre``. Each space has a ``_space.yaml`` (name, description,
icon, visibility, order); each page has front matter (``title``, optional ``parent``, ``tags``,
``order``) and a body. A link to another built-in page is written ``wiki:<space>/<page>`` and is
rewritten here to the real ``/wiki/<space-slug>/<page-id>`` of the tenant it is loaded into.

Loading is idempotent and never takes a person's work away:

* **Ids are fixed per tenant** (a name-based UUID of the tenant, the space and the page), so a
  second load finds the same rows, and every link can be resolved before anything is written.
* **A page is only ever updated while nobody has edited it**: its last editor is still the
  documentation loader. An editor's save changes that, and from then on the page is theirs.
* **A page or space a person deleted is not brought back.** An archived space is left alone.
* **A space slug a person already uses is not taken over.** The documentation goes to
  ``<slug>-docs`` instead.
* An update is a new revision (history keeps the older text), made through the same
  compare-and-set as an editor's save.
* Four API workers start together, so each tenant is loaded under a Postgres advisory lock.

``seed_all_tenants`` runs when the API starts (``WIKI_DOCS_SEED=false`` turns it off) and
``POST /wiki/docs/load`` (WIKI_ADMIN) loads the caller's own tenant, for one created since.
"""

from __future__ import annotations

import logging
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml
from sqlalchemy import text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import safe_yaml, wiki_search
from .models import Tenant
from .models_wiki import WikiPage, WikiRevision, WikiSpace

logger = logging.getLogger("truenorth.api.wiki_seed")

NAMESPACE = uuid.UUID("0d7e1c52-6a4b-4f0e-9a3d-7b2f5c8e1a64")
# Not a person: the author and editor of every page this module writes. A page whose last
# editor is anyone else has been edited, and is left alone.
LOADER = uuid.uuid5(NAMESPACE, "documentation-loader")
SUMMARY = "Built-in documentation"

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
FRONT = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.S)
LINK = re.compile(r"\]\(wiki:([a-z0-9-]+)(?:/([a-z0-9-]+))?(#[^)\s]*)?\)")
MAX_BODY = 200_000


class DocsError(ValueError):
    """The content directory is malformed (a mistake in the repository, caught by its test)."""


@dataclass
class DocPage:
    slug: str
    title: str
    body: str
    parent: str | None = None
    tags: str = ""
    order: int = 0


@dataclass
class DocSpace:
    slug: str
    name: str
    description: str = ""
    icon: str = "folder"
    visibility: str = "all"
    order: int = 0
    pages: list[DocPage] = field(default_factory=list)


@dataclass
class Counts:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: int = 0  # a person's edit, deletion or archive, or a slug a person already uses
    # "space/page" of each page a person edited that no longer matches the shipped text, so an
    # administrator can see where the built-in pages and their wiki have parted.
    kept: list[str] = field(default_factory=list)

    def add(self, other: Counts) -> None:
        self.created += other.created
        self.updated += other.updated
        self.unchanged += other.unchanged
        self.skipped += other.skipped
        self.kept += other.kept


def content_dir() -> Path | None:
    """Where the pages are: TN_WIKI_DOCS_DIR, the image's /app/content/wiki, or the checkout."""
    candidates = [os.getenv("TN_WIKI_DOCS_DIR", "").strip(), "/app/content/wiki"]
    candidates += [str(p / "content" / "wiki") for p in Path(__file__).resolve().parents]
    for c in candidates:
        if c and Path(c).is_dir() and (Path(c) / "_index.yaml").is_file():
            return Path(c)
    return None


def _yaml(path: Path) -> dict:
    try:
        data = safe_yaml.load(path.read_text(encoding="utf-8").replace("\r\n", "\n")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise DocsError(f"{path}: {exc}") from exc
    if not isinstance(data, dict):
        raise DocsError(f"{path}: expected a mapping")
    return data


def _page(path: Path, space: str) -> DocPage:
    raw = path.read_text(encoding="utf-8").replace("\r\n", "\n")  # a Windows checkout must not disable the load
    m = FRONT.match(raw)
    if not m:
        raise DocsError(f"{path}: no front matter")
    try:
        meta = safe_yaml.load(m.group(1)) or {}
    except yaml.YAMLError as exc:
        raise DocsError(f"{path}: {exc}") from exc
    stem = re.sub(r"^\d+-", "", path.stem)
    order = re.match(r"^(\d+)-", path.stem)
    slug = str(meta.get("slug") or stem)
    title = str(meta.get("title") or "").strip()
    tags = meta.get("tags") or ""
    if isinstance(tags, list):
        tags = ",".join(str(t) for t in tags)
    page = DocPage(
        slug=slug,
        title=title,
        body=m.group(2).strip("\n") + "\n",
        parent=(str(meta["parent"]) if meta.get("parent") else None),
        tags=str(tags),
        order=int(meta.get("order", order.group(1) if order else 0)),
    )
    if not SLUG.match(slug) or len(slug) > 200:
        raise DocsError(f"{path}: bad slug {slug!r}")
    if not title or len(title) > 500:
        raise DocsError(f"{path}: the title is missing or over 500 characters")
    if len(page.tags) > 500:
        raise DocsError(f"{path}: tags over 500 characters")
    if len(page.body) > MAX_BODY:
        raise DocsError(f"{path}: body over {MAX_BODY} characters")
    return page


def load(root: Path | None = None) -> list[DocSpace]:
    """Every space and page under `root`, checked: slugs, parents and ``wiki:`` links all resolve."""
    root = root or content_dir()
    if root is None:
        return []
    index = _yaml(root / "_index.yaml")
    order = [str(s) for s in index.get("spaces", [])]
    spaces: list[DocSpace] = []
    for position, slug in enumerate(order):
        folder = root / slug
        meta = _yaml(folder / "_space.yaml")
        if not SLUG.match(slug) or len(slug) > 100:
            raise DocsError(f"bad space slug {slug!r}")
        if meta.get("visibility", "all") not in ("all", "staff"):
            raise DocsError(f"{slug}: visibility must be all or staff")
        space = DocSpace(
            slug=slug,
            name=str(meta.get("name") or "").strip(),
            description=str(meta.get("description") or "").strip(),
            icon=str(meta.get("icon") or "folder"),
            visibility=str(meta.get("visibility", "all")),
            order=position,
        )
        if not space.name:
            raise DocsError(f"{slug}: _space.yaml needs a name")
        seen: set[str] = set()
        for path in sorted(folder.glob("*.md")):
            page = _page(path, slug)
            if page.slug in seen:
                raise DocsError(f"{slug}: two pages are called {page.slug!r}")
            seen.add(page.slug)
            space.pages.append(page)
        space.pages.sort(key=lambda p: (p.order, p.slug))
        spaces.append(space)
    _check_references(spaces)
    return spaces


def _check_references(spaces: list[DocSpace]) -> None:
    known = {s.slug: {p.slug for p in s.pages} for s in spaces}
    for s in spaces:
        for p in s.pages:
            if p.parent is not None and p.parent not in known[s.slug]:
                raise DocsError(f"{s.slug}/{p.slug}: parent {p.parent!r} is not a page of this space")
            if p.parent == p.slug:
                raise DocsError(f"{s.slug}/{p.slug}: a page cannot be its own parent")
            for target_space, target_page, _anchor in LINK.findall(p.body):
                if target_space not in known or (target_page and target_page not in known[target_space]):
                    raise DocsError(f"{s.slug}/{p.slug}: link to wiki:{target_space}/{target_page} goes nowhere")
    for s in spaces:  # no parent loop
        by_slug = {p.slug: p for p in s.pages}
        for p in s.pages:
            hops, cursor = 0, p
            while cursor.parent is not None:
                cursor = by_slug[cursor.parent]
                hops += 1
                if hops > len(by_slug):
                    raise DocsError(f"{s.slug}/{p.slug}: the parents loop")


# ── Ids ──────────────────────────────────────────────────────────────────
def space_id(tenant_id: uuid.UUID, slug: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"{tenant_id}/space/{slug}")


def page_id(tenant_id: uuid.UUID, space_slug: str, slug: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"{tenant_id}/page/{space_slug}/{slug}")


# ── Loading one tenant ───────────────────────────────────────────────────
def _lock(db: Session, tenant_id: uuid.UUID) -> None:
    """Only one worker loads a tenant at a time (the others wait, then find it done)."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"wiki-docs:{tenant_id}"})


def _resolve_space(db: Session, tenant_id: uuid.UUID, doc: DocSpace) -> tuple[WikiSpace | None, str | None]:
    """(the space row if it exists, the slug to create it under or None when it cannot be placed)."""
    existing = (
        db.query(WikiSpace)
        .filter(WikiSpace.id == space_id(tenant_id, doc.slug), WikiSpace.tenant_id == tenant_id)
        .first()  # deleted ones too: a person's deletion is respected
    )
    if existing is not None:
        return existing, existing.slug
    for slug in (doc.slug, f"{doc.slug}-docs"):
        taken = (
            db.query(WikiSpace.id)
            # deleted ones too: the unique (tenant, slug) constraint counts them
            .filter(WikiSpace.tenant_id == tenant_id, WikiSpace.slug == slug)
            .first()
        )
        if taken is None:
            return None, slug
    return None, None


def _link_rewriter(tenant_id: uuid.UUID, slugs: dict[str, str]):
    """Turn ``](wiki:space/page)`` into the tenant's real link.

    A ``#heading`` on the link is dropped: the wiki's viewer strips ``id`` attributes (so a page
    cannot borrow the app's own element ids), which leaves no anchor to jump to."""

    def rewrite(body: str) -> str:
        def one(m: re.Match) -> str:
            space, page = m.group(1), m.group(2)
            actual = slugs.get(space)
            if actual is None:  # that space could not be placed here: point at the wiki home
                return "](/wiki)"
            if not page:
                return f"](/wiki/{actual})"
            return f"](/wiki/{actual}/{page_id(tenant_id, space, page)})"

        return LINK.sub(one, body)

    return rewrite


def seed_tenant(db: Session, tenant_id: uuid.UUID, spaces: list[DocSpace] | None = None) -> Counts:
    """Load the documentation into one tenant. The caller commits (or rolls back)."""
    spaces = load() if spaces is None else spaces
    counts = Counts()
    if not spaces:
        return counts
    _lock(db, tenant_id)

    placed: dict[str, WikiSpace | None] = {}
    slugs: dict[str, str] = {}
    for doc in spaces:
        row, slug = _resolve_space(db, tenant_id, doc)
        if row is None and slug is not None:
            row = WikiSpace(
                id=space_id(tenant_id, doc.slug),
                tenant_id=tenant_id,
                name=doc.name,
                slug=slug,
                description=doc.description,
                icon=doc.icon,
                visibility=doc.visibility,
                created_by=LOADER,
                # In the order the content lists them: the spaces are listed oldest first
                created_at=datetime.now(UTC) + timedelta(milliseconds=doc.order),
            )
            db.add(row)
            db.flush()
        placed[doc.slug] = row
        if row is not None and row.deleted_at is None and not row.is_archived:
            slugs[doc.slug] = row.slug  # links never point into a space a person deleted or archived

    rewrite = _link_rewriter(tenant_id, slugs)
    wanted = [page_id(tenant_id, d.slug, p.slug) for d in spaces for p in d.pages]
    known = {  # one query for the tenant's built-in pages (deleted ones too), not one per page
        r.id: r for r in db.query(WikiPage).filter(WikiPage.tenant_id == tenant_id, WikiPage.id.in_(wanted)).all()
    }
    for doc in spaces:
        space = placed[doc.slug]
        if space is None or space.deleted_at is not None or space.is_archived:
            counts.skipped += len(doc.pages)
            continue
        for page in _parents_first(doc.pages):
            counts.add(_seed_page(db, tenant_id, space, doc, page, rewrite, known))
    return counts


def _parents_first(pages: list[DocPage]) -> list[DocPage]:
    by_slug = {p.slug: p for p in pages}

    def depth(p: DocPage) -> int:
        return 0 if p.parent is None else 1 + depth(by_slug[p.parent])

    return sorted(pages, key=lambda p: (depth(p), p.order, p.slug))


def _seed_page(
    db: Session,
    tenant_id: uuid.UUID,
    space: WikiSpace,
    doc: DocSpace,
    page: DocPage,
    rewrite,
    known: dict[uuid.UUID, WikiPage],
) -> Counts:
    pid = page_id(tenant_id, doc.slug, page.slug)
    parent_id = page_id(tenant_id, doc.slug, page.parent) if page.parent else None
    parent_row = known.get(parent_id) if parent_id else None
    if parent_row is not None and parent_row.deleted_at is not None:
        parent_id = None  # a parent a person deleted: the page goes to the top level, not into a hole
    body = rewrite(page.body)
    row = known.get(pid)  # deleted ones included: a person's deletion is respected
    if row is None:
        row = WikiPage(
            id=pid,
            tenant_id=tenant_id,
            space_id=space.id,
            parent_id=parent_id,
            title=page.title,
            slug=page.slug,
            body=body,
            tags=page.tags,
            ordinal=page.order,
            is_published=True,
            author_id=LOADER,
            last_editor_id=LOADER,
            revision_number=1,
        )
        db.add(row)
        db.flush()
        known[pid] = row
        _revision(db, row)
        return Counts(created=1)
    if row.deleted_at is not None:
        return Counts(skipped=1)  # a person deleted it: it stays deleted
    if row.last_editor_id != LOADER:  # a person has edited it: theirs now
        parted = (row.title, row.body, row.tags) != (page.title, body, page.tags)
        return Counts(skipped=1, kept=[f"{doc.slug}/{page.slug}"] if parted else [])
    if (row.title, row.body, row.tags, row.parent_id, row.ordinal) == (
        page.title,
        body,
        page.tags,
        parent_id,
        page.order,
    ):
        return Counts(unchanged=1)
    seen = row.revision_number
    moved = db.execute(
        update(WikiPage)
        .where(WikiPage.id == pid, WikiPage.revision_number == seen, WikiPage.last_editor_id == LOADER)
        .values(
            revision_number=seen + 1,
            title=page.title,
            body=body,
            tags=page.tags,
            parent_id=parent_id,
            ordinal=page.order,
        )
        .execution_options(synchronize_session=False)
    ).rowcount
    if moved != 1:
        return Counts(skipped=1)  # someone saved it between our read and our write
    db.refresh(row)
    wiki_search.record(db, row)  # a Core UPDATE: tell the search index
    _revision(db, row)
    return Counts(updated=1)


def _revision(db: Session, page: WikiPage) -> None:
    db.add(
        WikiRevision(
            tenant_id=page.tenant_id,
            page_id=page.id,
            revision_number=page.revision_number,
            title=page.title,
            body=page.body,
            editor_id=LOADER,
            edit_summary=SUMMARY,
        )
    )


def seed_all_tenants(db: Session) -> Counts:
    """Every tenant, one transaction each. A failure in one leaves the others loaded."""
    spaces = load()
    total = Counts()
    if not spaces:
        logger.warning("No built-in wiki documentation found; set TN_WIKI_DOCS_DIR or check the image")
        return total
    for (tenant_id,) in db.query(Tenant.id).filter(Tenant.is_active.is_(True)).all():
        try:
            total.add(seed_tenant(db, tenant_id, spaces))
            db.commit()
        except IntegrityError:  # a race the lock did not cover (SQLite), or a clash this load could not foresee
            db.rollback()
            logger.warning(
                "Wiki documentation for tenant %s hit a conflict and was not loaded", tenant_id, exc_info=True
            )
        except Exception:  # noqa: BLE001 — one tenant must not stop the rest, or the API starting
            db.rollback()
            logger.warning("Could not load the wiki documentation for tenant %s", tenant_id, exc_info=True)
    if total.created or total.updated:
        logger.info("Wiki documentation: %s created, %s updated", total.created, total.updated)
    if total.kept:
        logger.info("Wiki documentation: %s edited page(s) differ from the shipped text and were kept", len(total.kept))
    return total
