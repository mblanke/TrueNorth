# Built-in wiki documentation

These Markdown files are the wiki's starting content. `app/wiki_seed.py` loads them into every
tenant when the API starts (and `POST /wiki/docs/load` loads one tenant's), and ships them in the
API image. Edit them here; a page nobody has edited in the app is updated to match on the next
start, and a page someone has edited in the app is left alone.

## Layout

```
content/wiki/
  _index.yaml            the spaces, in order
  <space>/_space.yaml    name, description, icon (a Material icon name), visibility: all | staff
  <space>/NN-slug.md     one page; NN orders it among its siblings
```

A page starts with front matter:

```
---
title: Joining a session
parent: quick-start        # optional: the slug of a page in the same space
tags: student,class        # optional, comma separated
---
```

The slug is the file name without its number (`03-join-a-session.md` is `join-a-session`).

## Links between built-in pages

Write `[text](wiki:<space>/<page-slug>)`, or `wiki:<space>` for a space's landing page. The loader turns
them into the tenant's real links and refuses a link that goes nowhere (`tests/api/test_wiki_seed.py`).
Do not link to a heading (`#...`): the viewer strips heading ids, so there is nothing to jump to, and the
loader drops the anchor. Use ordinary `https://` links for anything outside the wiki, and a repository path in
backticks (for example `docs/runbooks/backup-restore.md`) when the full procedure lives in the repository.

## Rules

- Call the people taking classes **Students**, never "members" or "learners".
- Say what the app says: a button or menu entry is written as it appears (**Learn → My classes**).
  Check it against `control-plane/web/src/app/app.component.ts` (the menu) and the screen's
  component.
- **Students' spaces** (`visibility: all`) contain no hostnames, IP addresses, internal URLs,
  environment-variable or vault names, and no credentials. The test checks this.
- No page states a password, key, token or any real credential, for a range or anything else.
  Say where a person gets theirs.
- **No host-level operating detail**, in any space: no server paths, shell or installer commands, vault
  or inventory names, no break-glass or recovery procedure. Every instructor and range operator can read
  the staff spaces (there is no administrator-only space), and the platform operators' runbooks live in the
  repository (`docs/runbooks/`, `docs/guides/`). Say what the operator does in words and point there.
- A page for everyone (`visibility: all`) never links to a staff space: the reader would get an error.
- Keep a page to one job. Short sections, numbered steps for procedures, tables for lists.
