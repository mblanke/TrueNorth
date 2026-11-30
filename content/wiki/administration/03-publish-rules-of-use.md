---
title: Publish the Rules of use
parent: first-day
tags: administration,first-day,rules-of-use
---

# Publish the Rules of use

Everyone signs the **Rules of use** before doing anything else: on first sign-in, after every new version, and every 365 days. Until they sign, the API refuses everything except reading and signing them. The rules include the notice that sessions may be observed, including live screens and consoles.

## Publish

1. **Admin → Rules of use**.
2. In the **Versions** card, a fresh site already lists one unpublished draft holding the shipped default text: select it. **New draft** starts another one from the current version's text.
3. Edit the text in **Text (Markdown)**; the preview is beside it. Press **Save draft**.
   - Keep the **"Sessions may be observed"** section. The platform's design decisions require it, but the editor will not stop you deleting it.
4. Press **Publish** and confirm in **Publish the rules of use**.
   - A published version never changes. A correction is a new version, and everyone signs again.
5. You are taken to the signing page yourself. Read to the end, then press **I agree**.

Only the platform administrator sees the Versions card. Other admins see: "Only the platform administrator edits and publishes the rules of use."

## Signatures

**Admin → Rules of use → Signatures → Export signatures** downloads a CSV: your tenant's signatures, or everyone's for the platform administrator. Each export is audited.

## If everyone is stuck on the signing page

The API refuses texts that render blank, and **I agree** enables once the text has rendered, so this should not happen. If it does (a text nobody can agree to, or the platform administrator cannot reach the admin page), use the recovery described in [Break-glass](wiki:administration/break-glass). It lets one person through, or supersedes the bad version with the shipped default text. Both actions are audited.
