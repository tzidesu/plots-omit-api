# PLOTS Backend API Contract

- **Base URL (Local):** `[http://127.0.0.1:8000](http://127.0.0.1:8000)`
- **Interactive Swagger UI:** `GET /docs`
- **OpenAPI Spec:** `GET /openapi.json`
- **Content-Type:** `application/json`

---

## Authentication & Role-Based Access Control (RBAC)

All `/api/v1/schedule/*` endpoints require a valid **Supabase Auth JWT** in the request header:

```http
Authorization: Bearer <supabase_access_token>
```

| Role (`user_account.role`) | Access to `/api/v1/schedule/*` | Supabase `schedule_entry` RLS |
| :--- | :--- | :--- |
| `superadmin`, `admin`, `dept_head` | Allowed | Full access (`draft`, `published`, etc.) |
| `faculty`, `user` | Denied (`403 Forbidden`) | Read-only access to `published` rows |

### Standard Auth & Validation Errors
- `401 Unauthorized` — Invalid or expired Supabase JWT.
- `403 Forbidden` — Missing Bearer token, user missing in `user_account`, or non-admin role.
- `422 Unprocessable Entity` — Request body failed Pydantic schema validation.

---

## Shared Data Types

### `DayOfWeek`
`"Monday" | "Tuesday" | "Wednesday" | "Thursday" | "Friday" | "Saturday"`

### `ScheduleEntryOut`
```json
{
  "entry_id": 1,
  "term_id": 1,
  "subject_id": 1,
  "section_id": 1,
  "faculty_id": 1,
  "room_id": 1,
  "day_of_week": "Monday",
  "start_time": "07:00:00",
  "end_time": "09:00:00",
  "status": "draft",
  "is_pinned": true
}
```

---

## Endpoints

### 1. Health Check
- **Method & Path:** `GET /`
- **Auth:** Public
- **Response (`200 OK`):**
```json
{
  "status": "online",
  "message": "PLOTS FastAPI backend is running"
}
```

---

### 2. Auto-Plot Schedule (OR-Tools CP-SAT)
Generates a conflict-free timetable for a term while preserving `is_pinned = true` and already-`published` blocks.

- **Method & Path:** `POST /api/v1/schedule/auto-plot`
- **Auth:** Bearer Token (`superadmin`, `admin`, `dept_head`)

**Request Body:**
```json
{
  "term_id": 1,
  "assignments": [
    { "section_id": 1, "subject_id": 1 },
    { "section_id": 1, "subject_id": 2 }
  ],
  "save_draft": true,
  "time_limit_seconds": 10.0
}
```
- `term_id` (`int`, required, `> 0`)
- `assignments` (`array`, required, min 1 item) — list of `(section_id, subject_id)` pairs to plot.
- `save_draft` (`bool`, default `true`) — if `true`, deletes old unpinned `draft` rows for `term_id` and inserts the newly solved `draft` rows.
- `time_limit_seconds` (`float`, default `10.0`, range `(0, 60]`)

**Response (`200 OK`):**
```json
{
  "status": "OPTIMAL",
  "objective_score": 50,
  "pinned_count": 1,
  "generated_count": 7,
  "saved": true,
  "reason": null,
  "entries": [
    {
      "entry_id": 1,
      "term_id": 1,
      "subject_id": 1,
      "section_id": 1,
      "faculty_id": 1,
      "room_id": 1,
      "day_of_week": "Monday",
      "start_time": "07:00:00",
      "end_time": "09:00:00",
      "status": "draft",
      "is_pinned": true
    }
  ]
}
```
- `status`: `"OPTIMAL"`, `"FEASIBLE"`, or `"INFEASIBLE"` (when infeasible, `saved` is `false` and `reason` explains why).

**Error Codes:** `400` (invalid `section_id`/`subject_id`), `401`, `403`, `404` (term not found), `422`.

---

### 3. Validate Schedule Block
Validates a single proposed or manually dragged schedule block against all hard constraints before saving.

- **Method & Path:** `POST /api/v1/schedule/validate`
- **Auth:** Bearer Token (`superadmin`, `admin`, `dept_head`)

**Request Body:**
```json
{
  "entry_id": null,
  "term_id": 1,
  "subject_id": 1,
  "section_id": 1,
  "faculty_id": 1,
  "room_id": 1,
  "day_of_week": "Monday",
  "start_time": "07:00:00",
  "end_time": "09:00:00"
}
```
- `entry_id` (`int | null`, optional) — pass the existing ID when validating an edit/drag so the block does not conflict with itself.
- `end_time` must be strictly greater than `start_time` (otherwise `422`).

**Response (`200 OK`):**
```json
{
  "is_valid": false,
  "conflicts": [
    {
      "type": "room_clash",
      "message": "Room RM-101 is already booked on Monday (07:00:00-09:00:00).",
      "conflicting_entry_id": 1
    }
  ]
}
```
- Possible `conflicts[].type` values:
  - `room_clash`
  - `faculty_clash`
  - `section_clash`
  - `room_type_mismatch`
  - `faculty_unavailable`
  - `faculty_load_exceeded`

**Error Codes:** `401`, `403`, `404` (room, subject, or faculty not found), `422`.

---

### 4. Publish Draft Schedule
Transitions all `draft` rows in `schedule_entry` for a given `term_id` to `published`, making them visible to faculty accounts via RLS.

- **Method & Path:** `POST /api/v1/schedule/publish`
- **Auth:** Bearer Token (`superadmin`, `admin`, `dept_head`)

**Request Body:**
```json
{
  "term_id": 1
}
```

**Response (`200 OK`):**
```json
{
  "term_id": 1,
  "published_count": 8,
  "status": "published",
  "message": "Published 8 schedule entries for term 1."
}
```

**Error Codes:** `401`, `403`, `404` (term not found), `422`.