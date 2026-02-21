"""
sqlmodel-ui Cookbook Explorer
=======================

A self-contained demo app showcasing the main sqlmodel-ui patterns:

  - Five models: Incident, Deployment, Metric, ConfigEntry, AuditLog
  - ConflictPolicy.REJECT_STALE on Incident and ConfigEntry
  - Live charts (line + bar) on the Metric model
  - BulkAction buttons (bulk-resolve, bulk-activate)
  - Lifecycle event hooks (audit logging, Slack-style console notification)
  - Composite ops dashboard at  /ui/dashboard
  - Read-only AuditLog (no create/edit/delete in the UI)
  - Auto-seeded demo data on first run

Run via CLI:
    sqlmodel-ui cookbook [--port 8000]

Or directly:
    uvicorn sqlmodel_ui._examples.cookbook.main:app --reload
"""
from __future__ import annotations

import datetime
import random

from fastapi import FastAPI
from sqlmodel import Field, Session, SQLModel, create_engine

from sqlmodel_ui import mount, on_event, register
from sqlmodel_ui.viewspec import (
    ChartSpec,
    ConflictPolicy,
    SyncMode,
    ViewRef,
    ViewSpec,
)
from sqlmodel_ui.views.composite import build_composite_app
from sqlmodel_ui.widgets.bulk_actions import BulkAction


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

DATABASE_URL = "sqlite:///./cookbook_demo.db"
engine = create_engine(DATABASE_URL, echo=False)


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class Incident(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    severity: str = "medium"        # low | medium | high | critical
    status: str = "open"            # open | investigating | resolved | closed
    assigned_to: str = ""
    updated_at: datetime.datetime | None = Field(default=None)


class Deployment(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    service: str
    version: str
    environment: str = "staging"    # dev | staging | production
    status: str = "pending"         # pending | running | success | failed
    deployed_by: str = ""
    deployed_at: datetime.datetime | None = Field(default=None)


class Metric(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str                       # cpu_pct | mem_pct | req_per_sec
    value: float
    unit: str = ""
    server: str = ""
    recorded_at: datetime.datetime | None = Field(default=None)


class ConfigEntry(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    key: str
    value: str
    environment: str = "production"
    active: bool = True
    updated_at: datetime.datetime | None = Field(default=None)


class AuditLog(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    model_name: str
    record_id: int
    action: str                     # create | update | delete
    changed_by: str = "system"
    changed_at: datetime.datetime | None = Field(default=None)


SQLModel.metadata.create_all(engine)


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

app = FastAPI(
    title="sqlmodel-ui Cookbook Explorer",
    description="Live demo of sqlmodel-ui patterns: incidents, deployments, metrics, config, and audit log.",
)


# ---------------------------------------------------------------------------
# Register models
# ---------------------------------------------------------------------------

register(
    Incident,
    engine=engine,
    view=ViewSpec(
        field_order=["id", "title", "severity", "status", "assigned_to", "updated_at"],
        readonly_fields=["id", "updated_at"],
        conflict_policy=ConflictPolicy.REJECT_STALE,
        sync_mode=SyncMode.WEBSOCKET,
        sync_interval=2.0,
        row_actions=["view", "edit", "delete"],
        bulk_actions=[
            BulkAction(
                label="Resolve",
                mutation={"status": "resolved"},
                confirm="{count} incident(s) marked resolved.",
            ),
            BulkAction(
                label="Investigate",
                mutation={"status": "investigating"},
                confirm="{count} incident(s) moved to investigating.",
            ),
        ],
        page_size=25,
    ),
)

register(
    Deployment,
    engine=engine,
    view=ViewSpec(
        field_order=["id", "service", "version", "environment", "status", "deployed_by", "deployed_at"],
        readonly_fields=["id"],
        sync_mode=SyncMode.WEBSOCKET,
        sync_interval=3.0,
        row_actions=["view", "edit"],
        page_size=25,
    ),
)

register(
    Metric,
    engine=engine,
    view=ViewSpec(
        field_order=["id", "name", "server", "value", "unit", "recorded_at"],
        readonly_fields=["id"],
        sync_mode=SyncMode.WEBSOCKET,
        sync_interval=5.0,
        row_actions=["view"],
        charts=[
            ChartSpec(
                x="recorded_at",
                y="value",
                kind="line",
                group_by="name",
                title="Metric values over time",
            ),
            ChartSpec(
                x="server",
                y="value",
                kind="bar",
                aggregate="mean",
                title="Avg metric value by server",
            ),
        ],
        page_size=50,
    ),
)

register(
    ConfigEntry,
    engine=engine,
    view=ViewSpec(
        field_order=["id", "key", "environment", "value", "active", "updated_at"],
        readonly_fields=["id", "updated_at"],
        conflict_policy=ConflictPolicy.REJECT_STALE,
        sync_mode=SyncMode.WEBSOCKET,
        sync_interval=2.0,
        row_actions=["view", "edit", "delete"],
        bulk_actions=[
            BulkAction(
                label="Activate",
                mutation={"active": True},
                confirm="{count} config entry/entries activated.",
            ),
            BulkAction(
                label="Deactivate",
                mutation={"active": False},
                confirm="{count} config entry/entries deactivated.",
            ),
        ],
        page_size=25,
    ),
)

register(
    AuditLog,
    engine=engine,
    view=ViewSpec(
        field_order=["id", "changed_at", "model_name", "record_id", "action", "changed_by"],
        readonly_fields=["id", "model_name", "record_id", "action", "changed_by", "changed_at"],
        editable_fields=[],          # nothing editable — pure audit trail
        row_actions=["view"],        # no edit, no delete
        sync_mode=SyncMode.WEBSOCKET,
        sync_interval=3.0,
        page_size=50,
    ),
)


# ---------------------------------------------------------------------------
# Composite dashboard
# ---------------------------------------------------------------------------

dashboard_app = build_composite_app(
    rows=[
        # ── Row 1: summary tables (side-by-side) ──────────────────────
        [
            ViewRef(Incident, view="table", limit=8),
            ViewRef(Deployment, view="table", limit=8),
        ],
        # ── Row 2: interactive time-series (full width) ───────────────
        # Area chart with date-range picker + metric-name selector
        [
            ViewRef(
                Metric,
                view="chart",
                chart=ChartSpec(
                    x="recorded_at",
                    y="value",
                    kind="area",
                    group_by="name",
                    title="Metrics over time",
                    date_range_filter=True,
                    category_filter="name",
                ),
            ),
        ],
        # ── Row 3: analytics charts (side-by-side) ────────────────────
        [
            # Stacked bar: avg metric value per server, segmented by metric name
            ViewRef(
                Metric,
                view="chart",
                chart=ChartSpec(
                    x="server",
                    y="value",
                    kind="bar",
                    aggregate="mean",
                    group_by="name",
                    title="Avg metric by server",
                    stacked=True,
                ),
            ),
            # Bar: incident count by severity
            ViewRef(
                Incident,
                view="chart",
                chart=ChartSpec(
                    x="severity",
                    y="id",
                    kind="bar",
                    aggregate="count",
                    title="Incidents by severity",
                ),
            ),
        ],
        # ── Row 4: deployment pipeline (full width) ───────────────────
        [
            ViewRef(
                Deployment,
                view="chart",
                chart=ChartSpec(
                    x="environment",
                    y="id",
                    kind="bar",
                    aggregate="count",
                    group_by="status",
                    title="Deployments by environment &amp; status",
                    stacked=True,
                ),
            ),
        ],
    ],
    title="Ops Dashboard",
    prefix="",
)

mount(
    app,
    extra_apps={"/ui/dashboard": dashboard_app},
)


# ---------------------------------------------------------------------------
# Event hooks — audit logging + console notifications
# ---------------------------------------------------------------------------

def _write_audit(model_name: str, record_id: int, action: str) -> None:
    """Append an audit log entry to the database."""
    with Session(engine) as session:
        session.add(AuditLog(
            model_name=model_name,
            record_id=record_id,
            action=action,
            changed_by="sqlmodel-ui",
            changed_at=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
        ))
        session.commit()


@on_event(Incident, "on_after_create")
def _incident_created(record: Incident, changes: dict) -> None:
    print(f"[NOTIFY] New incident #{record.id}: {record.title!r} ({record.severity})")
    _write_audit("incident", record.id, "create")


@on_event(Incident, "on_after_update")
def _incident_updated(record: Incident, changes: dict) -> None:
    print(f"[NOTIFY] Incident #{record.id} updated: {changes}")
    _write_audit("incident", record.id, "update")


@on_event(Incident, "on_after_delete")
def _incident_deleted(record: Incident, changes: dict) -> None:
    print(f"[NOTIFY] Incident #{record.id} deleted.")
    _write_audit("incident", record.id, "delete")


@on_event(Deployment, "on_after_create")
def _deploy_created(record: Deployment, changes: dict) -> None:
    env = record.environment
    print(f"[DEPLOY] {record.service} v{record.version} -> {env} ({record.status})")
    _write_audit("deployment", record.id, "create")


@on_event(Deployment, "on_after_update")
def _deploy_updated(record: Deployment, changes: dict) -> None:
    _write_audit("deployment", record.id, "update")


@on_event(ConfigEntry, "on_before_delete")
def _guard_active_config(record: ConfigEntry, changes: dict) -> None:
    """Prevent deletion of active config entries."""
    if record.active:
        raise ValueError(
            f"Cannot delete active config entry '{record.key}'. Deactivate it first."
        )


@on_event(ConfigEntry, "on_after_update")
def _config_updated(record: ConfigEntry, changes: dict) -> None:
    _write_audit("configentry", record.id, "update")


# ---------------------------------------------------------------------------
# Seed demo data on startup
# ---------------------------------------------------------------------------

def _seed_if_empty() -> None:
    """Populate the database with demo data only when tables are empty."""
    with Session(engine) as session:
        if session.exec(  # type: ignore[call-overload]
            __import__("sqlmodel").select(Incident)
        ).first():
            return  # already seeded

        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

        # Incidents
        incidents = [
            Incident(title="API latency spike on web-01", severity="high",
                     status="investigating", assigned_to="alice", updated_at=now),
            Incident(title="Disk usage > 90% on db-02", severity="critical",
                     status="open", assigned_to="bob", updated_at=now),
            Incident(title="SSL certificate expires in 7 days", severity="medium",
                     status="open", assigned_to="", updated_at=now),
            Incident(title="Cron job failed: nightly backup", severity="medium",
                     status="resolved", assigned_to="alice", updated_at=now),
            Incident(title="Memory leak in worker-pool", severity="high",
                     status="open", assigned_to="carol", updated_at=now),
        ]
        session.add_all(incidents)

        # Deployments
        services = ["api-gateway", "auth-service", "data-processor", "frontend", "worker"]
        envs = ["dev", "staging", "production"]
        statuses = ["success", "success", "success", "failed", "running", "pending"]
        deployments = []
        for i, svc in enumerate(services):
            for env in envs:
                deployments.append(Deployment(
                    service=svc,
                    version=f"1.{i}.{random.randint(0, 9)}",
                    environment=env,
                    status=random.choice(statuses),
                    deployed_by=random.choice(["alice", "bob", "carol", "ci-bot"]),
                    deployed_at=now - datetime.timedelta(hours=random.randint(1, 72)),
                ))
        session.add_all(deployments)

        # Metrics (last 24 h, one point per hour per server/metric)
        servers = ["web-01", "web-02", "db-01"]
        metric_names = ["cpu_pct", "mem_pct", "req_per_sec"]
        units = {"cpu_pct": "%", "mem_pct": "%", "req_per_sec": "rps"}
        metrics = []
        for h in range(24):
            ts = now - datetime.timedelta(hours=23 - h)
            for server in servers:
                for name in metric_names:
                    base = {"cpu_pct": 35, "mem_pct": 55, "req_per_sec": 120}[name]
                    jitter = random.uniform(-10, 10)
                    metrics.append(Metric(
                        name=name,
                        value=round(base + jitter, 2),
                        unit=units[name],
                        server=server,
                        recorded_at=ts,
                    ))
        session.add_all(metrics)

        # Config entries
        configs = [
            ConfigEntry(key="LOG_LEVEL", value="INFO", environment="production", active=True, updated_at=now),
            ConfigEntry(key="LOG_LEVEL", value="DEBUG", environment="staging", active=True, updated_at=now),
            ConfigEntry(key="RATE_LIMIT_RPS", value="500", environment="production", active=True, updated_at=now),
            ConfigEntry(key="FEATURE_FLAG_DARK_MODE", value="true", environment="production", active=False, updated_at=now),
            ConfigEntry(key="FEATURE_FLAG_DARK_MODE", value="true", environment="staging", active=True, updated_at=now),
            ConfigEntry(key="SESSION_TIMEOUT_SECS", value="3600", environment="production", active=True, updated_at=now),
            ConfigEntry(key="MAINTENANCE_BANNER", value="", environment="production", active=False, updated_at=now),
        ]
        session.add_all(configs)

        session.commit()
        print("[SEED] Demo data written to cookbook_demo.db")


_seed_if_empty()

# ---------------------------------------------------------------------------
# Splash page at /
# ---------------------------------------------------------------------------

from sqlmodel_ui._examples.cookbook.splash import make_splash_route  # noqa: E402

make_splash_route(
    app=app,
    engine=engine,
    models={
        "incident": Incident,
        "deployment": Deployment,
        "metric": Metric,
        "configentry": ConfigEntry,
        "auditlog": AuditLog,
    },
)
