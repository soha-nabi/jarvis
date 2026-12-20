# n8n action contract — POST /api/v1/jarvis/action

The n8n workflow **JARVIS - Master Action Engine** posts one action per request and
branches on the JSON that comes back. This is the whole contract.

## Auth

| Header | Value |
| --- | --- |
| `X-Jarvis-Key` | the backend's `JARVIS_ACTION_KEY` (falls back to `N8N_WEBHOOK_SECRET`) |

`X-N8N-Secret` is accepted as an alias. A wrong or missing key returns HTTP 401
with `{"error": {"code": "unauthorized", ...}}`.

## Request envelope

```json
{
  "action": "create_task",
  "phone": "+918522951729",
  "timezone": "Asia/Kolkata",
  "arguments": { "title": "Send the Kipps submission video", "priority": "high" },
  "idempotency_key": "optional-anything-unique"
}
```

* `phone` or `user_id` is required: every action runs for one JARVIS user. `phone`
  is the WhatsApp number linked to the account; it is normalised to digits, so
  `+91 85229 51729`, `+918522951729` and `918522951729` all resolve.
* Arguments may also be sent **flat** next to `action`/`phone` instead of inside
  `arguments`. Both shapes work, so a plain n8n field mapping is enough.
* `idempotency_key` (or an `X-Idempotency-Key` header) makes a retry safe for 5
  minutes; a repeat returns `status: "duplicate"`.

## Response envelope

```json
{
  "ok": true,
  "action": "create_task",
  "status": "succeeded",
  "message": "Created commitment 'Send the Kipps submission video' (high).",
  "data": { "task": { "id": "…", "title": "…", "status": "planned" }, "tool": "task.create" },
  "approval_id": null,
  "execution_id": "3f0c…",
  "available_actions": null
}
```

Branch on `ok` first, then `status`. HTTP is 200 for everything except auth
failures (401) and rate limiting (429).

| status | meaning | what n8n should do |
| --- | --- | --- |
| `succeeded` | the action ran and wrote/read real data | send `message` back to the customer |
| `pending_approval` | queued for the user's explicit approval (email send) | tell them to approve in the dashboard or reply `APPROVE <approval_id>` on WhatsApp |
| `google_not_connected` | the action needs Google Calendar/Gmail and the account has not connected it | ask them to connect Google in the dashboard |
| `web_search_not_configured` | no Tavily or Linkup key on the backend | tell the operator |
| `owner_required` | no `phone` or `user_id` in the request | fix the workflow |
| `owner_not_linked` | that number never linked to an account | ask them to send `LINK <code>` from WhatsApp once |
| `invalid_arguments` | argument validation failed; the reason is in `message` | fix the mapping |
| `unsupported_action` | unknown action; `available_actions` lists the valid ones | use the fallback branch |
| `duplicate` | idempotency key already used | ignore, already handled |
| `failed` | the action itself failed; reason in `message` | show the reason |

## Actions

### health_check
Aliases: `health`, `healthcheck`, `ping`, `status`. No owner needed.

In: `{}`
Out `data`: `backend`, `environment`, `version`, `server_time`,
`supported_actions` (all ten), `chat_planner`, `web_search_provider`.

### create_task
Aliases: `task_create`, `add_task`, `create_commitment`.

In: `title` (required, ≤300), `details`, `priority` (`low|normal|high`),
`due_at` (ISO datetime), `source` (`manual|whatsapp|voice|screenshot|calendar|jarvis`).
Out `data.task`: the full `personal_commitments` row.

### get_agenda
Aliases: `agenda`, `daily_agenda`, `get_daily_agenda`.

In: `{}` or `{"date": "2026-12-20"}`.
Out `data`: `date`, `timezone`, `active_commitments[]`, `calendar_events[]`, counts.

### check_availability
Aliases: `availability`, `check_calendar_availability`. Needs Google.

In: `start_at`, `end_at` (ISO), `timezone`, `max_suggestions` (1–10).
Out `data`: `available`, `conflicts[]`, `suggestions[]`.

### create_event
Aliases: `create_calendar_event`, `add_event`. Needs Google.

In: `title`, `start_at`, `end_at`, `timezone`, `description`.
Out `data.event`: the `calendar_events` row.

### reschedule_event
Aliases: `reschedule`, `calendar_reschedule`, `reschedule_calendar_event`, `move_event`.
Needs Google.

In: `event_id` (uuid), `start_at`, `end_at`, `timezone`.
Out `data.event`: the updated row.

### draft_email
Aliases: `email_draft`, `create_email_draft`. Needs Google.

In: `to_email`, `subject`, `body`, `thread_id` (optional).
Out `data.draft`: the `email_drafts` row, `status: "draft"`.

### send_email
Aliases: `email_send`, `send_draft`. Needs Google, then always needs approval.

In: `draft_id` (uuid), `idempotency_key` (optional).
Out: `status: "pending_approval"`, `approval_id` set. Nothing is sent until the
user approves in the dashboard or replies `APPROVE <approval_id>` on WhatsApp.

### search_web
Aliases: `web_search`, `find_opportunities`, `discover_opportunities`.

In: `query` (required), `max_results` (1–15), `search_depth` (`basic|advanced`).
Out `data`: `query`, `provider_used`, `results[]` (`title`, `url`, `snippet`, `score`),
`summary`.

### save_memory
Aliases: `memory_create`, `create_memory`, `remember`.

In: `title`, `content`, `memory_category`
(`fact|preference|goal|long_term|episodic|conversation_context`), `note_type` (optional).
Out `data.memory`: the `personal_memories`/`personal_notes` row.

## Trying it locally

`backend/scripts/local_e2e/run_e2e.py` starts a stub Supabase/Gemini/Tavily stack
and the real backend, then exercises every action above, the unsupported
fallback, the wrong key and an unlinked number. It needs no credentials.
