---
title: Integrations
tags: administration,integrations,lti,moodle,xapi
---

# Integrations

**Admin → Integrations** (administrators only) is where TrueNorth is connected to external learning platforms. It has two tabs: **Connected Platforms** and **LTI 1.3 Config**. Registering, editing, testing or removing a platform needs the integration write right, which only administrators hold.

## Connected Platforms

Each registered platform is a card with its name, base URL, **auth type**, **platform type**, **Active** or **Inactive**, and the time of its last sync.

**Add Platform** opens **Register External Platform**:

| Field | Choices |
|---|---|
| **Name**, **Slug** | Free text; the slug is the platform's short identifier |
| **Base URL** | The platform's address |
| **Auth Type** | **LTI 1.3**, **OAuth 2.0**, **API Key**, **SAML** |
| **Platform Type** | **Moodle**, **Immersive Labs**, **OffSec**, **Custom** |

Buttons on a card:

| Button | What it does |
|---|---|
| **Results** (Moodle only) | Opens the results panel, below |
| **Test** | Checks that the platform's address answers. Only `http` and `https` addresses are tried, internal addresses are refused unless the platform is one of TrueNorth's own Moodle nodes or the site has allowed private addresses (`INTEGRATION_ALLOW_PRIVATE_URLS`), and failures give one fixed message: "The platform URL must be http(s) and point at an allowed address" or "The platform could not be reached" |
| **Edit** | Changes the fields above |
| **Remove** | Asks first. LTI launches and syncs from that platform stop working |

### What this form does not set

The form sends only the fields above. For an LTI 1.3 platform the trust settings (**issuer**, **client id**, **deployment id** and the platform's login, token and key-set URLs) are API-only, set with the registration call. They matter: the key-set URL decides who may sign users in over LTI, a launch is refused unless both the client id and the deployment id are registered, and one issuer can belong to only one organisation (409 if another has it). See [API-only steps](wiki:administration/api-only-steps) and [Moodle (optional)](wiki:administration/moodle-optional).

## LTI 1.3 Config

**TrueNorth LTI 1.3 Tool Configuration** lists the values you type into the other platform when registering TrueNorth as a tool:

- **Tool URL**
- **Initiate login URL**
- **Redirection URI(s)**
- **Public keyset URL**
- **Deep Linking**: supported, at the tool URL (the platform sends the deep-linking request to the launch address, which shows the content picker)

The addresses come from the site's configuration (`LTI_TOOL_BASE_URL`), not from the screen, so they are the real ones for this site. Grades go back to the platform through its own Assignment and Grade Services; the other platform registers no TrueNorth grade address.

## Moodle results

For a Moodle platform, **Results** shows how far TrueNorth is in pulling results back (course completions and quiz grades): **Up to date**, **Stale** (with the reason) or **Pull running**; **Last successful pull**, **Last attempt**, the **Schedule**, **Rows read / recorded** and any **Last error**.

- The pull runs on a schedule (`MOODLE_RESULTS_PULL_SECONDS`, 600 seconds by default; `0` turns it off and the panel then says **off (pull by hand)**).
- An administrator can press **Pull now**. Ticking **Read from the beginning** reads everything again; rows already recorded are only re-checked. The answer must be signed by the Moodle's registered key or nothing is recorded, and the pull is audited.
- A lower grade never undoes a pass.

Results are recorded on the Students' course records in TrueNorth. Grades TrueNorth sends to Moodle and results TrueNorth pulls from it are two separate directions and are never mixed. For operating Moodle, see [Moodle runbook](wiki:administration/moodle-runbook).

## xAPI and the learning record store

Nothing on this screen configures a learning record store. TrueNorth sends xAPI statements through a learning-record backend chosen by the site's environment: `LMS_BACKEND` (the default sends statements to a record store; `null` sends nothing), with `LRS_URL` and `LRS_AUTH` naming the store and how to reach it. Ask the person who runs the installation for these; never put the credentials in a ticket or this wiki.

## Related

- [Moodle (optional)](wiki:administration/moodle-optional)
- [Roles](wiki:start-here/roles)
