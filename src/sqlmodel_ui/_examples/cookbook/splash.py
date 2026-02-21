"""
splash.py — Root splash page for the sqlmodel-ui Cookbook Explorer.

Mounts a FastAPI route at GET / that serves a styled HTML index page with:
  - Live record counts for each model (queried on every page load)
  - Navigation cards linking to all Panel views and the composite dashboard
  - Quick-start tips and links to the REST API and OpenAPI docs
"""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

_ACCENT = "#1a73e8"

_HTML_TEMPLATE = """\
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>sqlmodel-ui Cookbook Explorer</title>
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}

    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
                   "Helvetica Neue", Arial, sans-serif;
      background: #f8f9fa;
      color: #212529;
      min-height: 100vh;
    }}

    /* ── Header ─────────────────────────────────────────────── */
    header {{
      background: {accent};
      color: #fff;
      padding: 2rem 2.5rem;
    }}
    header h1 {{
      font-size: 1.9rem;
      font-weight: 700;
      letter-spacing: -.5px;
    }}
    header p {{
      margin-top: .5rem;
      opacity: .88;
      font-size: .98rem;
      max-width: 640px;
    }}
    header .badge {{
      display: inline-block;
      margin-top: .8rem;
      background: rgba(255,255,255,.18);
      border: 1px solid rgba(255,255,255,.3);
      border-radius: 20px;
      padding: .25rem .85rem;
      font-size: .8rem;
      font-weight: 600;
      letter-spacing: .3px;
    }}

    /* ── Main layout ─────────────────────────────────────────── */
    main {{
      max-width: 1100px;
      margin: 0 auto;
      padding: 2rem 1.5rem 3rem;
    }}

    h2 {{
      font-size: 1.1rem;
      font-weight: 600;
      color: #495057;
      text-transform: uppercase;
      letter-spacing: .6px;
      margin: 2rem 0 1rem;
    }}
    h2:first-child {{ margin-top: 0; }}

    /* ── Dashboard card (full-width) ─────────────────────────── */
    .dashboard-card {{
      display: flex;
      align-items: center;
      gap: 1.5rem;
      background: {accent};
      color: #fff;
      border-radius: 10px;
      padding: 1.4rem 1.8rem;
      text-decoration: none;
      box-shadow: 0 2px 8px rgba(26,115,232,.25);
      transition: filter .15s, box-shadow .15s;
    }}
    .dashboard-card:hover {{
      filter: brightness(1.08);
      box-shadow: 0 4px 16px rgba(26,115,232,.35);
    }}
    .dashboard-card .icon {{ font-size: 2.2rem; line-height: 1; }}
    .dashboard-card .text h3 {{ font-size: 1.15rem; font-weight: 700; }}
    .dashboard-card .text p  {{ opacity: .88; font-size: .88rem; margin-top: .2rem; }}

    /* ── Model grid ──────────────────────────────────────────── */
    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
      gap: 1rem;
    }}

    .card {{
      background: #fff;
      border: 1px solid #dee2e6;
      border-radius: 8px;
      padding: 1.2rem 1.4rem 1rem;
      text-decoration: none;
      color: inherit;
      transition: border-color .15s, box-shadow .15s, transform .1s;
      position: relative;
    }}
    .card:hover {{
      border-color: {accent};
      box-shadow: 0 2px 10px rgba(26,115,232,.12);
      transform: translateY(-2px);
    }}
    .card .model-name {{
      font-size: 1rem;
      font-weight: 600;
      color: #212529;
    }}
    .card .count {{
      font-size: 2rem;
      font-weight: 700;
      color: {accent};
      line-height: 1.15;
      margin: .35rem 0 .2rem;
    }}
    .card .label {{
      font-size: .78rem;
      color: #6c757d;
      text-transform: uppercase;
      letter-spacing: .5px;
    }}
    .card .tags {{
      display: flex;
      flex-wrap: wrap;
      gap: .3rem;
      margin-top: .75rem;
    }}
    .tag {{
      font-size: .7rem;
      padding: .15rem .5rem;
      border-radius: 10px;
      background: #e9ecef;
      color: #495057;
      font-weight: 500;
    }}
    .tag.blue  {{ background: #cfe2ff; color: #084298; }}
    .tag.green {{ background: #d1e7dd; color: #0a3622; }}
    .tag.amber {{ background: #fff3cd; color: #664d03; }}

    /* ── API / info section ──────────────────────────────────── */
    .link-list {{
      display: flex;
      flex-wrap: wrap;
      gap: .75rem;
    }}
    .link-pill {{
      display: inline-flex;
      align-items: center;
      gap: .4rem;
      background: #fff;
      border: 1px solid #dee2e6;
      border-radius: 6px;
      padding: .5rem 1rem;
      font-size: .88rem;
      text-decoration: none;
      color: {accent};
      font-weight: 500;
      transition: background .12s, border-color .12s;
    }}
    .link-pill:hover {{
      background: #e8f0fe;
      border-color: {accent};
    }}
    .link-pill .mono {{
      font-family: "SFMono-Regular", Consolas, monospace;
      font-size: .82rem;
      color: #495057;
    }}

    /* ── Tips box ────────────────────────────────────────────── */
    .tips {{
      background: #fff;
      border: 1px solid #dee2e6;
      border-left: 4px solid {accent};
      border-radius: 8px;
      padding: 1.1rem 1.4rem;
    }}
    .tips h3 {{
      font-size: .88rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: .5px;
      color: {accent};
      margin-bottom: .6rem;
    }}
    .tips ol {{
      padding-left: 1.3rem;
    }}
    .tips li {{
      font-size: .88rem;
      color: #495057;
      line-height: 1.6;
      margin-bottom: .25rem;
    }}
    code {{
      font-family: "SFMono-Regular", Consolas, monospace;
      font-size: .83em;
      background: #f1f3f5;
      border-radius: 3px;
      padding: .1em .35em;
    }}

    /* ── Footer ──────────────────────────────────────────────── */
    footer {{
      text-align: center;
      padding: 1.5rem;
      font-size: .8rem;
      color: #adb5bd;
      border-top: 1px solid #e9ecef;
      margin-top: 2rem;
    }}
  </style>
</head>
<body>

<header>
  <h1>sqlmodel-ui Cookbook Explorer</h1>
  <p>Live demo of sqlmodel-ui patterns — five models with real-time sync, charts,
     bulk actions, conflict detection, event hooks, and a composite dashboard.</p>
  <span class="badge">sqlmodel-ui v0.1 &nbsp;·&nbsp; FastAPI + SQLModel + Panel</span>
</header>

<main>

  <!-- Dashboard link -->
  <h2>Composite Dashboard</h2>
  <a href="/ui/dashboard" class="dashboard-card">
    <div class="icon">&#9707;</div>
    <div class="text">
      <h3>Ops Dashboard</h3>
      <p>Incidents + Deployments table &nbsp;·&nbsp; Metric time-series &amp; bar charts</p>
    </div>
  </a>

  <!-- Model cards -->
  <h2>Models</h2>
  <div class="grid">

    <a href="/ui/incident" class="card">
      <div class="model-name">Incident</div>
      <div class="count">{count_incident}</div>
      <div class="label">records</div>
      <div class="tags">
        <span class="tag blue">REJECT_STALE</span>
        <span class="tag amber">bulk-resolve</span>
        <span class="tag">event hooks</span>
      </div>
    </a>

    <a href="/ui/deployment" class="card">
      <div class="model-name">Deployment</div>
      <div class="count">{count_deployment}</div>
      <div class="label">records</div>
      <div class="tags">
        <span class="tag">live sync</span>
        <span class="tag">event hooks</span>
      </div>
    </a>

    <a href="/ui/metric" class="card">
      <div class="model-name">Metric</div>
      <div class="count">{count_metric}</div>
      <div class="label">records</div>
      <div class="tags">
        <span class="tag blue">line chart</span>
        <span class="tag blue">bar chart</span>
      </div>
    </a>

    <a href="/ui/configentry" class="card">
      <div class="model-name">ConfigEntry</div>
      <div class="count">{count_configentry}</div>
      <div class="label">records</div>
      <div class="tags">
        <span class="tag blue">REJECT_STALE</span>
        <span class="tag green">guard delete</span>
      </div>
    </a>

    <a href="/ui/auditlog" class="card">
      <div class="model-name">AuditLog</div>
      <div class="count">{count_auditlog}</div>
      <div class="label">records</div>
      <div class="tags">
        <span class="tag">read-only</span>
        <span class="tag">auto-written</span>
      </div>
    </a>

  </div>

  <!-- API links -->
  <h2>REST API &amp; Docs</h2>
  <div class="link-list">
    <a href="/docs" class="link-pill">&#128196; OpenAPI / Swagger UI</a>
    <a href="/api/ui/incident" class="link-pill">
      <span class="mono">GET /api/ui/incident</span>
    </a>
    <a href="/api/ui/deployment" class="link-pill">
      <span class="mono">GET /api/ui/deployment</span>
    </a>
    <a href="/api/ui/metric" class="link-pill">
      <span class="mono">GET /api/ui/metric</span>
    </a>
    <a href="/api/ui/metric?name=cpu_pct" class="link-pill">
      <span class="mono">?name=cpu_pct</span>
    </a>
    <a href="/api/ui/incident?status=open" class="link-pill">
      <span class="mono">?status=open</span>
    </a>
  </div>

  <!-- Tips -->
  <h2>Patterns to try</h2>
  <div class="tips">
    <h3>Quick-start</h3>
    <ol>
      <li>
        <strong>Conflict detection</strong> — open
        <a href="/ui/incident">Incident</a> in two tabs, edit the same row,
        submit the second edit. <code>REJECT_STALE</code> returns a 409 with the
        current server state.
      </li>
      <li>
        <strong>Bulk actions</strong> — select several open incidents in
        <a href="/ui/incident">Incident</a> and click <em>Resolve</em>.
      </li>
      <li>
        <strong>Guard delete</strong> — try to delete an active row in
        <a href="/ui/configentry">ConfigEntry</a>. The
        <code>on_before_delete</code> hook rejects it with a clear error.
      </li>
      <li>
        <strong>Live charts</strong> — open <a href="/ui/metric">Metric</a>
        and POST a new row via the REST API; the chart updates automatically.
        <br><code>curl -X POST /api/ui/metric -d '{{"name":"cpu_pct","value":88,"server":"web-01"}}'</code>
      </li>
      <li>
        <strong>Audit trail</strong> — every create/update/delete fires an event hook
        that appends a row to <a href="/ui/auditlog">AuditLog</a>.
      </li>
    </ol>
  </div>

</main>

<footer>
  sqlmodel-ui Cookbook Explorer &nbsp;·&nbsp; delete <code>cookbook_demo.db</code> to reset seed data
</footer>

</body>
</html>
"""


def _count(session, model_class: type) -> int:
    """Return the total row count for *model_class*."""
    try:
        import sqlmodel
        return len(session.exec(sqlmodel.select(model_class)).all())
    except Exception:
        return 0


def make_splash_route(app, engine, models: dict[str, type]) -> None:
    """
    Register GET / on *app* that serves the cookbook splash page.

    Parameters
    ----------
    app:     FastAPI application instance.
    engine:  SQLAlchemy engine used to query live record counts.
    models:  Mapping of lowercase model name -> model class.
             Expected keys: incident, deployment, metric, configentry, auditlog.
    """
    from sqlmodel import Session

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def splash(request: Request) -> HTMLResponse:  # noqa: ARG001
        with Session(engine) as session:
            counts = {name: _count(session, cls) for name, cls in models.items()}

        html = _HTML_TEMPLATE.format(
            accent=_ACCENT,
            count_incident=counts.get("incident", "—"),
            count_deployment=counts.get("deployment", "—"),
            count_metric=counts.get("metric", "—"),
            count_configentry=counts.get("configentry", "—"),
            count_auditlog=counts.get("auditlog", "—"),
        )
        return HTMLResponse(content=html)
