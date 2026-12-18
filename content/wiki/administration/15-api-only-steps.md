---
title: API-only steps
parent: first-day
tags: administration,first-day,api
---

# Using the API for the API-only steps

A few administration steps have no screen yet. You do them with a bearer token.

## Get a token

Run this from a terminal, one step at a time. The device grant uses the `truenorth-cli` client; a browser signed in as yourself approves it. `<issuer>` is the site's Keycloak issuer (the setting `KEYCLOAK_ISSUER`, which the installer renders as `https://<your-site>/auth/realms/truenorth`).

```bash
ISSUER=https://<your-site>/auth/realms/truenorth

# 1. Ask for a device code. Open verification_uri_complete from the reply in a browser
#    signed in as yourself and approve.
curl -s -X POST "$ISSUER/protocol/openid-connect/auth/device" \
  -d "client_id=truenorth-cli"

# 2. Poll with the device_code from that reply (it answers authorization_pending until
#    you approve). Copy the access_token it prints:
curl -s -X POST "$ISSUER/protocol/openid-connect/token" \
  -d "grant_type=urn:ietf:params:oauth:grant-type:device_code" \
  -d "client_id=truenorth-cli" \
  -d "device_code=<device_code>" | jq -r .access_token

export TOKEN=<the printed token>
```

The last step needs `jq` or a similar JSON tool. Tokens last **5 minutes** (`expires_in: 300`). When calls start answering 401, run the flow again from step 1: a new device code each time.

## Call the API

Call `https://<your-site>/api/<path>` with `-H "Authorization: Bearer $TOKEN"`. Both `https://<your-site>/api/<path>` and `https://<your-site>/api/v1/<path>` reach the same route (`/api/v1/...` is the versioned alias).

Every change is audited under your name.

## The API-only steps

| Step | Where it is described |
|---|---|
| Trust keys (result transfer) | [Enclave and result-transfer registry](wiki:administration/result-transfer-registry) |
| Golden-image catalogue import, enable and disable | [Golden images](wiki:administration/golden-images) |
| Content review cycles and themes, item owners | [Content calendar and review](wiki:administration/content-calendar-and-review) |
| Bulk CSV roster; approving into a different tenant | [Tenants, units, instructors and observers](wiki:administration/tenants-units-people) |

The full list is in [Known gaps](wiki:administration/known-gaps).
