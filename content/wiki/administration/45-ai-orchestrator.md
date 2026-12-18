---
title: AI Orchestrator
tags: administration,ai,orchestrator,backends
---

# AI Orchestrator

**Admin → AI Orchestrator** configures where TrueNorth sends its AI requests: which backend, which machines, which models, and a place to test it.

## It is platform-wide

AI configuration belongs to the **platform**, not to an organisation. There is **one primary backend for the whole platform**, shared by every organisation. Fleet nodes and model routes carry no organisation at all. So choosing or changing the primary backend is a platform decision: every organisation's AI requests go wherever it points.

For that reason every AI configuration call needs the **platform administrator**. The menu shows the screen to anyone who may read the AI configuration, but another organisation's administrator, a Range Ops user or an Instructor gets refusals when the screen tries to load or change anything. The restriction is deliberate: a backend's address decides where its stored API key is sent.

## What uses it

The one feature this wiki covers that uses the primary backend is **AI triage of support tickets**. It is **suggest-only and opt-in** (off until `TICKET_AI_TRIAGE=true`), and staff must ask for each suggestion. See [Support and wiki administration](wiki:administration/support-and-wiki-administration) for what is sent and the limits.

## Summary tiles

At the top: **Backends**, **GPU Nodes**, **Total VRAM**, **Active Requests**, **Model Routes**.

## Backends tab

The table lists each backend with a status tick, **Name**, **Type**, **URL** and a star on the primary. Buttons per row: **Edit**, **Set Primary**, **Delete**.

1. **Add Backend** (top right).
2. Fill in **Name**, **Type** (**Ollama**, **OpenAI**, **Anthropic**, **Azure OpenAI** or **Mock**), **Base URL** and, if the service needs one, **API Key**.
3. **Save**.
4. To use it, press **Set Primary** on its row. Only one backend is primary: setting a new one clears the old.

Notes:

- The **API Key** is stored sealed, never as typed. Get the key from whoever administers that service; never write it in the wiki or a ticket.
- **Delete** removes the backend together with its fleet nodes and the model routes that point at it.
- **Mock** and any unknown type only echo the prompt back: they are for testing. Features that need a real answer, such as ticket triage, refuse to use them (409).
- With no backend, the tab says "AI is not configured. Add a backend to enable AI features."

## Fleet Nodes tab

**Scan Fleet** probes the **primary** backend's registered nodes, records whether each is online and which models it serves, and shows a card per node: GPU model, VRAM, version, online or offline, and each model's size and quantisation (the loaded ones are marked). For an OpenAI-style backend with no nodes registered, the scan derives one node from the base URL, with no GPU figures. An Ollama backend with no registered nodes scans nothing: register its nodes first (the API accepts them; this screen does not add nodes).

## Model Routes tab

A **route** maps a **Model Pattern** (for example `llama3*`) to a **Backend**, with a **Priority** (a number) and optional **Tags**. **Add Route**, **Edit** and **Delete** work from this tab. **Create Route** needs a pattern and a backend.

## Playground tab

Choose a **Model** (the models found on online nodes), type a **Prompt**, press **Generate**. It sends the prompt to the **primary** backend and shows:

- the **Backend**, **Model**, **Node** and **Latency** of the answer;
- the answer text;
- any **Error**: an unreachable backend is reported in the result rather than as a failure of the page.

For an Ollama backend the request goes through an online fleet node rather than the base URL, and falls back to the base URL when no nodes are known. If no backend is primary, the playground answers from the mock engine and says so.

## Check after a change

1. Set the primary, then **Scan Fleet**: nodes should show online with their models.
2. Open **Playground** and press **Generate** with a short prompt.
3. Only then switch on features that depend on it.

## Related

- [Support and wiki administration](wiki:administration/support-and-wiki-administration)
- [Health and status](wiki:administration/health-and-status)
