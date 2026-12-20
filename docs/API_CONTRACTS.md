# JARVIS Backend API Contracts (Phase 2)

Base URL (local): `http://localhost:8000`
Standard Error Envelope:
```json
{
  "error": {
    "code": "string",
    "message": "string",
    "correlation_id": "string",
    "details": "optional"
  }
}
```

## Public Endpoints
- `GET /health/live` -> `200` `{"status": "alive", "service": "JARVIS Backend", "version": "0.1.0"}`
- `GET /health/startup` -> `200` / `503` `{"status": "started" | "starting", ...}`
- `GET /health/ready` -> `200` / `503` `{"status": "ready" | "not_ready", "environment": "...", "dependencies": [...]}`
- `GET /api/v1/meta` -> `200` `{"service": "JARVIS Backend", "version": "0.1.0", "api_version": "v1"}`

## Protected Auth & Resource Endpoints (Requires `Authorization: Bearer <supabase_jwt>`)
- `GET /api/v1/me` -> `200` `UserProfileResponse` (`user_id`, `email`, `role`, `roles`, `aal`), `401` if unauthenticated.
- `GET /api/v1/me/commitments` -> `200` `list[CommitmentRecord]` (RLS-scoped + ownership-verified), `401` / `403`.
- `GET /api/v1/me/commitments/{commitment_id}` -> `200` `CommitmentRecord`, `401` / `403` / `404`.
- `GET /api/v1/admin/status` -> `200` (requires `admin` or `service_role` in verified JWT / `app_metadata`), `401` / `403`.

## Webhook Security Verification Endpoints
- `POST /api/v1/webhooks/kipps/verify` — requires `x-kipps-secret` matching `KIPPS_WEBHOOK_SECRET`; supports `X-Webhook-Timestamp` & `X-Idempotency-Key` (`200`, `401`, `409`, `429`).
- `POST /api/v1/webhooks/n8n/verify` — requires `x-n8n-secret` (or `Authorization: Bearer`) matching `N8N_WEBHOOK_SECRET` (`200`, `401`, `409`, `429`).
