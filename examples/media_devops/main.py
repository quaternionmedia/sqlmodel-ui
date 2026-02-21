"""
examples/media_devops/main.py

sqlmodel-ui demo for media/multimedia and DevOps model types.

Demonstrates
------------
  - Multiple models registered in one app
  - ViewSpec: hidden_fields, readonly_fields, field_order, bulk_actions
  - Lifecycle event hooks (on_before_create, on_after_create, on_after_delete)
  - External notify() for pushing WS updates from background tasks
  - SyncMode.WEBSOCKET with a 2-second poll interval as fallback

Run with
--------
    cd examples/media_devops
    uvicorn main:app --reload

Then open any of
    http://localhost:8000/ui/server
    http://localhost:8000/ui/service
    http://localhost:8000/ui/deployment
    http://localhost:8000/ui/incident
    http://localhost:8000/ui/configentry
    http://localhost:8000/ui/metric
    http://localhost:8000/ui/storagelocation
    http://localhost:8000/ui/mediaasset
    http://localhost:8000/ui/transcription
    http://localhost:8000/ui/mediatag
"""
from __future__ import annotations

import datetime
import logging

from fastapi import FastAPI
from sqlmodel import Session, SQLModel, create_engine, select

from sqlmodel_ui import mount, notify, register
from sqlmodel_ui.viewspec import ConflictPolicy, SyncMode, ViewSpec
from sqlmodel_ui.widgets.bulk_actions import BulkAction

from models import (
    ConfigEntry,
    Deployment,
    Incident,
    MediaAsset,
    MediaTag,
    Metric,
    Server,
    Service,
    StorageLocation,
    Transcription,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

engine = create_engine("sqlite:///media_devops_demo.db", echo=False)
SQLModel.metadata.create_all(engine)
app = FastAPI(title="Media + DevOps — sqlmodel-ui demo")


# ---------------------------------------------------------------------------
# ViewSpec configurations
# ---------------------------------------------------------------------------

server_spec = ViewSpec(
    hidden_fields=[],
    readonly_fields=["id", "commissioned_on"],
    field_order=["hostname", "ip_address", "environment", "role", "status",
                 "cpu_cores", "ram_gb", "disk_gb", "os", "managed", "last_seen",
                 "commissioned_on", "id"],
    bulk_actions=[
        BulkAction(
            label="Set Active",
            mutation={"status": "active"},
            confirm="{count} server(s) set to active.",
        ),
        BulkAction(
            label="Set Maintenance",
            mutation={"status": "maintenance"},
            confirm="{count} server(s) placed in maintenance.",
        ),
        BulkAction(
            label="Decommission",
            mutation={"status": "decommissioned", "managed": False},
            confirm="{count} server(s) decommissioned.",
        ),
    ],
    sync_mode=SyncMode.WEBSOCKET,
    sync_interval=2.0,
    page_size=25,
)

service_spec = ViewSpec(
    readonly_fields=["id", "updated_at"],
    field_order=["name", "display_name", "team", "server_id", "port",
                 "version", "healthy", "critical", "replicas",
                 "health_check_url", "updated_at", "id"],
    bulk_actions=[
        BulkAction(
            label="Mark Healthy",
            mutation={"healthy": True},
            confirm="{count} service(s) marked healthy.",
        ),
        BulkAction(
            label="Mark Unhealthy",
            mutation={"healthy": False},
            confirm="{count} service(s) marked unhealthy.",
        ),
    ],
    page_size=25,
)

deployment_spec = ViewSpec(
    readonly_fields=["id", "deployed_at", "deployed_by"],
    hidden_fields=[],
    field_order=["service_id", "version", "environment", "status",
                 "deployed_by", "duration_seconds", "rollback",
                 "notes", "deployed_at", "id"],
    bulk_actions=[
        BulkAction(
            label="Mark Success",
            mutation={"status": "success"},
            confirm="{count} deployment(s) marked successful.",
        ),
        BulkAction(
            label="Mark Failed",
            mutation={"status": "failed"},
            confirm="{count} deployment(s) marked failed.",
        ),
    ],
    sync_mode=SyncMode.WEBSOCKET,
    conflict_policy=ConflictPolicy.LAST_WRITE_WINS,
    page_size=50,
)

incident_spec = ViewSpec(
    readonly_fields=["id", "opened_at"],
    field_order=["title", "severity", "status", "service_id",
                 "affected_users", "on_call_owner", "root_cause",
                 "postmortem_done", "opened_at", "resolved_at", "id"],
    bulk_actions=[
        BulkAction(
            label="Resolve",
            mutation={"status": "resolved"},
            confirm="{count} incident(s) marked resolved.",
        ),
        BulkAction(
            label="Mark Postmortem Done",
            mutation={"postmortem_done": True},
            confirm="{count} incident(s) have postmortem completed.",
        ),
    ],
    page_size=25,
)

config_spec = ViewSpec(
    # Hide the actual value column when secret=True is set (shown masked
    # in description — a real app would need a custom widget for this)
    readonly_fields=["id", "updated_at"],
    field_order=["key", "value", "environment", "service_id",
                 "active", "secret", "description", "updated_at", "id"],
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
    page_size=50,
)

metric_spec = ViewSpec(
    readonly_fields=["id", "recorded_at"],
    hidden_fields=["tags"],          # raw JSON tag blob — not useful in table
    field_order=["name", "value", "unit", "server_id", "service_id",
                 "recorded_at", "id"],
    page_size=100,
)

storage_spec = ViewSpec(
    readonly_fields=["id", "created_at", "used_size_gb"],
    field_order=["name", "provider", "base_path", "region", "active",
                 "max_size_gb", "used_size_gb", "created_at", "id"],
    bulk_actions=[
        BulkAction(
            label="Enable",
            mutation={"active": True},
            confirm="{count} location(s) enabled.",
        ),
        BulkAction(
            label="Disable",
            mutation={"active": False},
            confirm="{count} location(s) disabled.",
        ),
    ],
)

asset_spec = ViewSpec(
    readonly_fields=["id", "uploaded_at", "size_bytes", "checksum_md5"],
    field_order=["title", "filename", "asset_type", "mime_type",
                 "storage_location_id", "status", "public",
                 "size_bytes", "duration_seconds", "width_px", "height_px",
                 "published_date", "uploaded_at", "checksum_md5", "id"],
    bulk_actions=[
        BulkAction(
            label="Publish",
            mutation={"public": True, "status": "ready"},
            confirm="{count} asset(s) published.",
        ),
        BulkAction(
            label="Unpublish",
            mutation={"public": False},
            confirm="{count} asset(s) unpublished.",
        ),
    ],
    page_size=50,
)

transcription_spec = ViewSpec(
    readonly_fields=["id", "created_at", "word_count"],
    hidden_fields=["text"],          # large blob — excluded from table, visible in detail
    field_order=["media_asset_id", "language", "engine", "confidence",
                 "word_count", "completed", "created_at", "id"],
    page_size=50,
)

tag_spec = ViewSpec(
    readonly_fields=["id", "created_at"],
    field_order=["media_asset_id", "label", "auto_tagged", "confidence",
                 "created_at", "id"],
    bulk_actions=[
        BulkAction(
            label="Mark Manual",
            mutation={"auto_tagged": False},
            confirm="{count} tag(s) marked as manual.",
        ),
    ],
    page_size=100,
)


# ---------------------------------------------------------------------------
# Register all models
# ---------------------------------------------------------------------------

register(Server,          engine=engine, view=server_spec)
register(Service,         engine=engine, view=service_spec)
register(Deployment,      engine=engine, view=deployment_spec)
register(Incident,        engine=engine, view=incident_spec)
register(ConfigEntry,     engine=engine, view=config_spec)
register(Metric,          engine=engine, view=metric_spec)
register(StorageLocation, engine=engine, view=storage_spec)
register(MediaAsset,      engine=engine, view=asset_spec)
register(Transcription,   engine=engine, view=transcription_spec)
register(MediaTag,        engine=engine, view=tag_spec)


# ---------------------------------------------------------------------------
# Lifecycle event hooks
# ---------------------------------------------------------------------------

from sqlmodel_ui import on_event  # noqa: E402

@on_event(Server, "on_after_create")
def _server_created(record, changes):
    logger.info("New server registered: %s (%s)", record.hostname, record.ip_address)
    notify(Server, record.id)


@on_event(Server, "on_before_delete")
def _server_before_delete(record, changes):
    logger.warning("Server being deleted: %s", record.hostname)


@on_event(Incident, "on_after_create")
def _incident_opened(record, changes):
    logger.warning(
        "INCIDENT OPENED [SEV%d]: %s (assigned: %s)",
        record.severity,
        record.title,
        record.on_call_owner or "unassigned",
    )
    notify(Incident, record.id)


@on_event(Deployment, "on_after_create")
def _deployment_started(record, changes):
    logger.info(
        "Deployment started: service_id=%s version=%s env=%s",
        record.service_id,
        record.version,
        record.environment,
    )


# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------

def _seed():
    with Session(engine) as session:
        # Only seed if the tables are empty
        if session.exec(select(Server)).first():
            return

        logger.info("Seeding demo data…")

        # -- Servers --
        web01 = Server(hostname="web-01", ip_address="10.0.0.1",
                       environment="production", role="app",
                       cpu_cores=8, ram_gb=32.0, disk_gb=500.0,
                       status="active", managed=True,
                       commissioned_on=datetime.date(2022, 1, 15),
                       last_seen=datetime.datetime.utcnow())
        web02 = Server(hostname="web-02", ip_address="10.0.0.2",
                       environment="production", role="app",
                       cpu_cores=8, ram_gb=32.0, disk_gb=500.0,
                       status="active", managed=True,
                       commissioned_on=datetime.date(2022, 1, 15),
                       last_seen=datetime.datetime.utcnow())
        db01  = Server(hostname="db-01",  ip_address="10.0.0.10",
                       environment="production", role="db",
                       cpu_cores=16, ram_gb=128.0, disk_gb=4000.0,
                       status="active", managed=True,
                       commissioned_on=datetime.date(2021, 6, 1),
                       last_seen=datetime.datetime.utcnow())
        cache = Server(hostname="cache-01", ip_address="10.0.0.20",
                       environment="production", role="cache",
                       cpu_cores=4, ram_gb=16.0, disk_gb=200.0,
                       status="maintenance", managed=True,
                       commissioned_on=datetime.date(2023, 3, 1))
        worker = Server(hostname="worker-01", ip_address="10.1.0.1",
                        environment="staging", role="worker",
                        cpu_cores=4, ram_gb=8.0, disk_gb=100.0,
                        status="active", managed=True,
                        commissioned_on=datetime.date(2023, 9, 1))
        session.add_all([web01, web02, db01, cache, worker])
        session.commit()
        for s in [web01, web02, db01, cache, worker]:
            session.refresh(s)

        # -- Services --
        api_gw = Service(name="api-gateway", display_name="API Gateway",
                         team="platform", port=8080,
                         server_id=web01.id, version="v2.14.3",
                         health_check_url="http://10.0.0.1:8080/health",
                         healthy=True, replicas=2, critical=True)
        media_svc = Service(name="media-service", display_name="Media Service",
                            team="media", port=8090,
                            server_id=web02.id, version="v1.8.0",
                            health_check_url="http://10.0.0.2:8090/health",
                            healthy=True, replicas=2, critical=False)
        transcode = Service(name="transcode-worker", display_name="Transcoding Worker",
                            team="media", port=None,
                            server_id=worker.id, version="v3.1.1",
                            healthy=True, replicas=4, critical=False)
        session.add_all([api_gw, media_svc, transcode])
        session.commit()
        for s in [api_gw, media_svc, transcode]:
            session.refresh(s)

        # -- Deployments --
        session.add_all([
            Deployment(service_id=api_gw.id, version="v2.14.3",
                       environment="production", status="success",
                       deployed_by="ci-bot", duration_seconds=142.5,
                       deployed_at=datetime.datetime(2024, 6, 1, 14, 0)),
            Deployment(service_id=media_svc.id, version="v1.8.0",
                       environment="production", status="success",
                       deployed_by="alice", duration_seconds=89.0,
                       notes="Added WebP thumbnail generation.",
                       deployed_at=datetime.datetime(2024, 6, 3, 10, 30)),
            Deployment(service_id=transcode.id, version="v3.1.1",
                       environment="staging", status="failed",
                       deployed_by="ci-bot", duration_seconds=23.0,
                       notes="Dependency conflict with libav.",
                       deployed_at=datetime.datetime(2024, 6, 4, 9, 0)),
        ])
        session.commit()

        # -- Incidents --
        session.add_all([
            Incident(title="API Gateway 503 spike", severity=2,
                     status="resolved", service_id=api_gw.id,
                     affected_users=1200, on_call_owner="bob",
                     root_cause="Memory leak in auth middleware fixed by restart.",
                     opened_at=datetime.datetime(2024, 5, 20, 3, 15),
                     resolved_at=datetime.datetime(2024, 5, 20, 4, 40),
                     postmortem_done=True),
            Incident(title="Transcoding queue backup", severity=3,
                     status="mitigated", service_id=transcode.id,
                     affected_users=50, on_call_owner="alice",
                     opened_at=datetime.datetime(2024, 6, 4, 9, 30)),
        ])
        session.commit()

        # -- ConfigEntries --
        session.add_all([
            ConfigEntry(key="MAX_UPLOAD_MB", value="500",
                        environment="production", service_id=media_svc.id,
                        active=True, description="Maximum upload size in megabytes"),
            ConfigEntry(key="TRANSCODE_CONCURRENCY", value="4",
                        environment="production", service_id=transcode.id,
                        active=True, description="Number of parallel transcode jobs"),
            ConfigEntry(key="FEATURE_WEBP", value="true",
                        environment="production", service_id=media_svc.id,
                        active=True, description="Enable WebP thumbnail output"),
            ConfigEntry(key="DB_POOL_SIZE", value="20",
                        environment="global", active=True,
                        description="SQLAlchemy pool size for all services"),
            ConfigEntry(key="S3_SECRET_KEY", value="REDACTED",
                        environment="production", service_id=media_svc.id,
                        secret=True, active=True,
                        description="S3 secret access key"),
        ])
        session.commit()

        # -- StorageLocations --
        s3_primary = StorageLocation(
            name="Primary S3", provider="s3",
            base_path="my-media-prod", region="us-east-1",
            active=True, max_size_gb=10000.0, used_size_gb=3124.7)
        s3_archive = StorageLocation(
            name="Archive S3", provider="s3",
            base_path="my-media-archive", region="us-east-1",
            active=True, max_size_gb=50000.0, used_size_gb=18000.0)
        local_tmp = StorageLocation(
            name="Temp Local", provider="local",
            base_path="/srv/media/tmp", active=True,
            max_size_gb=200.0, used_size_gb=14.2)
        session.add_all([s3_primary, s3_archive, local_tmp])
        session.commit()
        for loc in [s3_primary, s3_archive, local_tmp]:
            session.refresh(loc)

        # -- MediaAssets --
        promo_vid = MediaAsset(
            title="Summer Promo 2024", filename="promo_summer_2024.mp4",
            asset_type="video", mime_type="video/mp4",
            size_bytes=524_288_000, duration_seconds=120.5,
            width_px=1920, height_px=1080,
            storage_location_id=s3_primary.id,
            status="ready", public=True,
            uploaded_at=datetime.datetime(2024, 5, 1),
            published_date=datetime.date(2024, 5, 15),
        )
        logo = MediaAsset(
            title="Company Logo PNG", filename="logo_2024.png",
            asset_type="image", mime_type="image/png",
            size_bytes=45_000, width_px=800, height_px=400,
            storage_location_id=s3_primary.id,
            status="ready", public=True,
            uploaded_at=datetime.datetime(2024, 1, 10),
            published_date=datetime.date(2024, 1, 10),
        )
        podcast = MediaAsset(
            title="Engineering Podcast Ep. 42", filename="podcast_ep042.mp3",
            asset_type="audio", mime_type="audio/mpeg",
            size_bytes=52_428_800, duration_seconds=3540.0,
            storage_location_id=s3_primary.id,
            status="ready", public=True,
            uploaded_at=datetime.datetime(2024, 6, 1),
            published_date=datetime.date(2024, 6, 2),
        )
        raw_upload = MediaAsset(
            title="Raw upload — needs review", filename="raw_20240605.mov",
            asset_type="video", mime_type="video/quicktime",
            size_bytes=2_147_483_648, duration_seconds=890.0,
            width_px=3840, height_px=2160,
            storage_location_id=local_tmp.id,
            status="processing", public=False,
            uploaded_at=datetime.datetime(2024, 6, 5),
        )
        session.add_all([promo_vid, logo, podcast, raw_upload])
        session.commit()
        for a in [promo_vid, logo, podcast, raw_upload]:
            session.refresh(a)

        # -- Transcriptions --
        session.add_all([
            Transcription(
                media_asset_id=podcast.id, language="en", engine="whisper",
                text=(
                    "Welcome to the engineering podcast. Today we discuss distributed "
                    "systems, reliability, and the future of infrastructure automation."
                ),
                confidence=0.97, word_count=22, completed=True),
        ])
        session.commit()

        # -- MediaTags --
        session.add_all([
            MediaTag(media_asset_id=promo_vid.id, label="marketing",
                     auto_tagged=False),
            MediaTag(media_asset_id=promo_vid.id, label="summer",
                     auto_tagged=True, confidence=0.89),
            MediaTag(media_asset_id=promo_vid.id, label="product",
                     auto_tagged=True, confidence=0.74),
            MediaTag(media_asset_id=logo.id, label="brand",
                     auto_tagged=False),
            MediaTag(media_asset_id=podcast.id, label="engineering",
                     auto_tagged=False),
            MediaTag(media_asset_id=podcast.id, label="audio",
                     auto_tagged=True, confidence=0.99),
        ])
        session.commit()

        # -- Metrics (last 5 readings for each server) --
        now = datetime.datetime.utcnow()
        metrics = []
        for server in [web01, web02, db01]:
            for i in range(5):
                ts = now - datetime.timedelta(minutes=i * 5)
                metrics.append(Metric(
                    name="cpu_usage_pct",
                    value=round(20.0 + (i * 3.5), 1),
                    unit="percent",
                    server_id=server.id,
                    recorded_at=ts,
                ))
                metrics.append(Metric(
                    name="mem_used_gb",
                    value=round(8.0 + i * 0.4, 2),
                    unit="gb",
                    server_id=server.id,
                    recorded_at=ts,
                ))
        session.add_all(metrics)
        session.commit()

        logger.info("Seeding complete.")


_seed()

# ---------------------------------------------------------------------------
# Mount all Panel apps and WebSocket sync routes
# ---------------------------------------------------------------------------

mount(app)
