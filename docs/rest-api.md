# REST API Reference

Every registered model automatically gets a full JSON REST API at
`/api/ui/{model}`. No additional configuration is required.

---

## Base URL

```text
http://localhost:8000/api/ui
```

All endpoints share the prefix `/api/ui`. The prefix can be changed via the
`prefix` argument to `mount()`:

```python
mount(app, prefix="/admin")
# → endpoints at /admin/api/ui/{model}
```

---

## Endpoints

### `GET /api/ui/{model}`

Return a paginated, optionally filtered list of records.

**Path parameter:** `model` — lowercase model name (e.g. `server`, `mediaasset`)

**Query parameters:**

| Parameter          | Type    | Default | Description                          |
|--------------------|---------|---------|--------------------------------------|
| `page`             | integer | `1`     | Page number (1-indexed)              |
| `page_size`        | integer | `50`    | Records per page (max 500)           |
| `{field_name}=val` | string  | —       | Server-side field filter (see below) |

#### Server-side field filters

Any query parameter other than `page` and `page_size` is treated as a field
filter. The matching rule depends on the field's Python type:

| Field type    | Match rule                                              |
|---------------|---------------------------------------------------------|
| `str`         | Case-insensitive substring (`LIKE %val%`)               |
| `bool`        | `true`/`1`/`yes` = True; anything else = False          |
| `int`/`float` | Exact match (value coerced to the field type)           |

Unknown field names are silently ignored. Multiple filters are combined with
`AND`.

```bash
# All active production servers
curl "http://localhost:8000/api/ui/server?status=active&environment=production"

# All assets whose title contains "promo"
curl "http://localhost:8000/api/ui/mediaasset?title=promo"

# In-stock products, page 2
curl "http://localhost:8000/api/ui/product?in_stock=true&page=2"
```

**Response `200 OK`:**

```json
{
  "total": 42,
  "page": 1,
  "page_size": 50,
  "pages": 1,
  "data": [
    {"id": 1, "hostname": "web-01", "status": "active", ...},
    {"id": 2, "hostname": "db-01",  "status": "maintenance", ...}
  ]
}
```

`hidden_fields` from the model's `ViewSpec` are excluded from every record in
`data`.

---

### `GET /api/ui/{model}/{id}`

Return a single record by primary key.

**Path parameters:**

- `model` — lowercase model name
- `id` — primary key value (string; coerced to the field's Python type)

**Response `200 OK`:**

```json
{"id": 1, "hostname": "web-01", "ip_address": "10.0.0.1", "status": "active"}
```

**Response `404 Not Found`:**

```json
{"detail": "Server with id=99 not found."}
```

**Response `422 Unprocessable Entity`:**

```json
{"detail": "Invalid id: 'abc'"}
```

---

### `POST /api/ui/{model}`

Create a new record.

**Request body:** JSON object of field values. `readonly_fields` in the
model's `ViewSpec` are silently stripped. The primary key field is ignored
(auto-generated).

```json
{"hostname": "new-host", "ip_address": "10.0.0.5", "status": "active"}
```

**Response `201 Created`:**

```json
{"id": 6, "status": "created"}
```

**Response `422 Unprocessable Entity`:** validation error from SQLModel.

**Lifecycle hooks fired:** `on_after_create`

---

### `PUT /api/ui/{model}/{id}`

Update an existing record.

**Path parameter:** `id` — primary key value

**Request body:** JSON object with the fields to change. Only supplied fields
are modified; omitted fields are left unchanged. The PK field and any
`readonly_fields` are stripped before writing.

```json
{"status": "maintenance"}
```

**Response `200 OK`:**

```json
{"id": 1, "status": "updated"}
```

**Response `404 Not Found`:** record does not exist.

**Response `409 Conflict`:** only when `ConflictPolicy.REJECT_STALE` is
configured and the record was modified since the client last loaded it:

```json
{
  "detail": {
    "error": "stale_write",
    "message": "Record was modified since you last loaded it.",
    "current": {"id": 1, "hostname": "web-01", "status": "maintenance", ...}
  }
}
```

**Lifecycle hooks fired:** `on_after_update`

---

### `DELETE /api/ui/{model}/{id}`

Delete a record.

**Response `204 No Content`:** record deleted.

**Response `404 Not Found`:** record does not exist.

**Lifecycle hooks fired:** `on_before_delete`, `on_after_delete`

If an `on_before_delete` hook raises an exception, the delete is aborted and
the exception message is returned as a `500` error.

---

### `POST /api/ui/{model}/notify`

Signal that records were externally modified (e.g. by a background job that
wrote directly to the database). Connected WebSocket clients will receive a
diff patch within the next poll interval.

**Request body:**

```json
{"ids": [1, 2, 3]}
```

**Response `200 OK`:**

```json
{"status": "notified", "ids": [1, 2, 3]}
```

---

## OpenAPI / Swagger UI

All endpoints are documented in the auto-generated OpenAPI spec. Open
`http://localhost:8000/docs` in your browser for the interactive Swagger UI.

---

## Pagination

Responses always include pagination metadata:

```json
{
  "total": 150,
  "page": 2,
  "page_size": 50,
  "pages": 3,
  "data": [...]
}
```

Fetch subsequent pages:

```bash
curl "http://localhost:8000/api/ui/metric?page=2&page_size=100"
```

---

## Field filtering (hidden fields)

Fields listed in `ViewSpec.hidden_fields` are excluded from all API responses.
This is controlled server-side and cannot be bypassed by the client.

```python
register(Server, engine=engine, view=ViewSpec(
    hidden_fields=["internal_token", "secret_hash"]
))
# → GET /api/ui/server returns records without internal_token or secret_hash
```

---

## Conflict detection (`REJECT_STALE`)

When `ConflictPolicy.REJECT_STALE` is configured, the PUT endpoint checks
whether the record's `updated_at` field has changed since the client loaded
the record. To enable this:

1. Add an `updated_at: datetime` field to your model.
2. Include `updated_at` in the PUT request body.
3. Configure the conflict policy:

```python
from sqlmodel_ui.viewspec import ConflictPolicy, ViewSpec

register(MyModel, engine=engine, view=ViewSpec(
    conflict_policy=ConflictPolicy.REJECT_STALE
))
```

If the server's `updated_at` differs from the client's, a `409 Conflict` is
returned with the current server-side record in the response body so the
client can present a merge UI.

---

## Error responses

All endpoints return standard FastAPI error responses:

| Status | Meaning                                                   |
|--------|-----------------------------------------------------------|
| `404`  | Model or record not found                                 |
| `409`  | Conflict (stale write, `REJECT_STALE` policy)             |
| `422`  | Validation error (invalid field values or ID type)        |
| `500`  | Unhandled exception (e.g. rejected by `on_before_*` hook) |

---

## Python client example

```python
import httpx

BASE = "http://localhost:8000/api/ui"

# List
resp = httpx.get(f"{BASE}/server", params={"page": 1, "page_size": 10})
print(resp.json()["data"])

# Create
resp = httpx.post(f"{BASE}/server",
    json={"hostname": "new-host", "ip_address": "10.1.0.1"})
new_id = resp.json()["id"]

# Update
httpx.put(f"{BASE}/server/{new_id}", json={"status": "maintenance"})

# Delete
httpx.delete(f"{BASE}/server/{new_id}")

# Notify (after an external write)
httpx.post(f"{BASE}/server/notify", json={"ids": [new_id]})
```

---

## See also

- [Two-way sync engine](two-way-sync.md) — WebSocket API (`/ws/ui/{model}`)
- [Events reference](events-reference.md) — lifecycle hooks
- [ViewSpec reference](viewspec-reference.md) — `hidden_fields`, `readonly_fields`, `conflict_policy`
