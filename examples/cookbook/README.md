# Cookbook Explorer — sqlmodel-ui demo app

A self-contained demo that showcases the main sqlmodel-ui patterns with five models
and a composite ops dashboard.

## Quick start

```bash
# Via the sqlmodel-ui CLI (recommended)
sqlmodel-ui cookbook

# Or directly with uvicorn
uvicorn examples.cookbook.main:app --reload --port 8000
```

Then open:

| URL | Description |
|-----|-------------|
| `http://localhost:8000/ui/dashboard` | Composite ops dashboard |
| `http://localhost:8000/ui/incident` | Incident table |
| `http://localhost:8000/ui/deployment` | Deployment table |
| `http://localhost:8000/ui/metric` | Metrics table + charts |
| `http://localhost:8000/ui/configentry` | Config entry table |
| `http://localhost:8000/ui/auditlog` | Audit log (read-only) |
| `http://localhost:8000/docs` | OpenAPI / Swagger UI |

## Models

| Model | Key patterns |
|-------|-------------|
| `Incident` | `REJECT_STALE`, bulk-resolve, event hooks |
| `Deployment` | Live sync, event hooks |
| `Metric` | `ChartSpec` (line over time, bar by server) |
| `ConfigEntry` | `REJECT_STALE`, bulk-activate, guard-delete hook |
| `AuditLog` | Read-only (`editable_fields=[]`, `row_actions=["view"]`) |

## Demo data

The app seeds `cookbook_demo.db` on first run with:

- 5 incidents at various severities and statuses
- 15 deployments across 5 services and 3 environments
- 216 metric readings (24 h × 3 servers × 3 metric names)
- 7 config entries across production and staging
- Audit log entries are written automatically by the event hooks as you interact

Delete `cookbook_demo.db` to reset to a clean seed.

## Patterns to try

1. **Conflict detection** — open the incident table in two browser tabs, edit the
   same row in each tab, and submit the second edit.  The `REJECT_STALE` policy
   returns a 409 with the current server record.

2. **Bulk actions** — select several open incidents and click **Resolve**.

3. **Guard delete** — try to delete an active `ConfigEntry`.  The
   `on_before_delete` hook rejects it with a clear error message.

4. **Live charts** — open `/ui/metric` and watch the line chart update as new
   metric rows are added via the REST API:

   ```bash
   curl -X POST http://localhost:8000/api/ui/metric \
     -H "Content-Type: application/json" \
     -d '{"name":"cpu_pct","value":72.5,"unit":"%","server":"web-01"}'
   ```

5. **Audit trail** — every create/update/delete fires an event hook that appends
   a row to `/ui/auditlog`.

6. **REST filtering** — filter incidents by status:

   ```bash
   curl "http://localhost:8000/api/ui/incident?status=open"
   ```
