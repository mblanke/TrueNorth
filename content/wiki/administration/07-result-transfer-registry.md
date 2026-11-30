---
title: Enclave and result-transfer trust registry
parent: first-day
tags: administration,first-day,enclave,result-transfer
---

# Enclave and result-transfer trust registry

## Identify the deployment

Two installer settings identify this deployment. Production will not start without both.

| Installer variable | Environment variable | Rule |
|---|---|---|
| `tn_enclave_id` (default `unclass-training`) | `TN_ENCLAVE_ID` | 1 to 63 lowercase letters, digits or hyphens. Never reuse it for another enclave. |
| `tn_classification_level` | `TN_CLASSIFICATION_LEVEL` | `unclassified`, `secret` or `top_secret` |

A backup may be restored only into a deployment with the same values; see [Backup and restore](wiki:administration/backup-and-restore).

## Unclassified behaviour

Scores and grades are pass or fail only: nothing numeric is shown, exported or written to an enrolment. Free-text comments on results and notes on attendance are still allowed (an approved exception).

## The trust registry (API only, platform administrator)

These are the **public** keys of the remote enclave that a result transfer trusts. They are never private keys. Enrolling and retiring are audited, and a retired key stays in the history.

```bash
curl -H "Authorization: Bearer $TOKEN" https://<your-site>/api/result-transfer/trust-keys
curl -X POST https://<your-site>/api/result-transfer/trust-keys \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"purpose": "receipt-signing", "remote_enclave": "secret-a", "public_key": "<44-char base64>"}'
curl -X POST https://<your-site>/api/result-transfer/trust-keys/<id>/retire -H "Authorization: Bearer $TOKEN"
```

Get `$TOKEN` as described in [API-only steps](wiki:administration/api-only-steps).

- `purpose` is one of `result-signing`, `subject-signing`, `receipt-signing` or `result-recipient`. Which ones an enclave may hold depends on its classification.
- The public key itself comes from the remote enclave's custodian; compare the list against that enclave's record.

## After a restore

The registry lives in the TrueNorth database, so every backup carries it and a restore brings it back as it was at backup time. A key enrolled or retired after that backup must be enrolled or retired again. Private signing and decryption keys are never in the registry or the backups.

The transfer itself is a foundation, not a finished operator flow; the repository documents it in `docs/result-transfer.md`.
