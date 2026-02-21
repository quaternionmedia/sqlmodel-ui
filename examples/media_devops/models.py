"""
examples/media_devops/models.py

SQLModel data models covering common media/multimedia and DevOps base types.

Domain coverage
---------------
Media / Multimedia
  StorageLocation   — cloud or on-prem storage bucket / directory
  MediaAsset        — image, video, audio, or document file
  Transcription     — speech-to-text result attached to a MediaAsset
  MediaTag          — label attached to a MediaAsset (FK example)

DevOps
  Server            — physical or virtual machine
  Service           — running service / micro-service
  Deployment        — deployment record (version → server)
  Incident          — on-call incident
  ConfigEntry       — key/value configuration store
  Metric            — point-in-time metric snapshot

Field-type coverage
-------------------
  str, int, float, bool
  datetime.datetime, datetime.date
  Optional[…] (nullable) fields
  Fields with foreign_key references
  Fields with description (becomes table tooltip)
"""
from __future__ import annotations

import datetime

from sqlmodel import Field, SQLModel


# ===========================================================================
# Media / Multimedia
# ===========================================================================

class StorageLocation(SQLModel, table=True):
    """A storage bucket or directory where media files are kept."""
    __tablename__ = "storage_location"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(description="Human-readable label, e.g. 'Primary S3 Bucket'")
    provider: str = Field(
        default="local",
        description="Storage provider: local | s3 | gcs | azure",
    )
    base_path: str = Field(description="Bucket name or root directory path")
    region: str | None = Field(default=None, description="Cloud region, if applicable")
    active: bool = Field(default=True, description="Whether this location accepts new uploads")
    max_size_gb: float = Field(default=1000.0, description="Storage quota in gigabytes")
    used_size_gb: float = Field(default=0.0, description="Current usage in gigabytes")
    created_at: datetime.datetime = Field(
        default_factory=datetime.datetime.utcnow,
        description="When this location was registered",
    )


class MediaAsset(SQLModel, table=True):
    """A single media file: image, video, audio, or document."""
    __tablename__ = "media_asset"

    id: int | None = Field(default=None, primary_key=True)
    title: str = Field(description="Display title for the asset")
    filename: str = Field(description="Original filename as uploaded")
    asset_type: str = Field(
        default="image",
        description="Media type: image | video | audio | document",
    )
    mime_type: str | None = Field(default=None, description="IANA MIME type, e.g. video/mp4")
    size_bytes: int = Field(default=0, description="File size in bytes")
    duration_seconds: float | None = Field(
        default=None,
        description="Duration in seconds (audio/video only)",
    )
    width_px: int | None = Field(default=None, description="Width in pixels (image/video only)")
    height_px: int | None = Field(default=None, description="Height in pixels (image/video only)")
    storage_location_id: int | None = Field(
        default=None,
        foreign_key="storage_location.id",
        description="Storage location where this file is kept",
    )
    status: str = Field(
        default="pending",
        description="Processing status: pending | processing | ready | failed",
    )
    public: bool = Field(default=False, description="Whether the asset is publicly accessible")
    checksum_md5: str | None = Field(default=None, description="MD5 hex digest for integrity check")
    uploaded_at: datetime.datetime = Field(
        default_factory=datetime.datetime.utcnow,
        description="Upload timestamp (UTC)",
    )
    published_date: datetime.date | None = Field(
        default=None, description="Date the asset was officially published"
    )


class Transcription(SQLModel, table=True):
    """Speech-to-text result for an audio or video asset."""
    __tablename__ = "transcription"

    id: int | None = Field(default=None, primary_key=True)
    media_asset_id: int = Field(
        foreign_key="media_asset.id",
        description="The audio/video asset this transcription belongs to",
    )
    language: str = Field(default="en", description="BCP 47 language tag, e.g. 'en', 'fr'")
    engine: str = Field(
        default="whisper",
        description="Transcription engine used: whisper | google | aws",
    )
    text: str = Field(default="", description="Full transcript text")
    confidence: float | None = Field(
        default=None,
        description="Average confidence score 0.0–1.0",
    )
    word_count: int = Field(default=0, description="Number of words in the transcript")
    completed: bool = Field(default=False, description="Whether transcription is finalised")
    created_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)


class MediaTag(SQLModel, table=True):
    """A label/keyword applied to a media asset."""
    __tablename__ = "media_tag"

    id: int | None = Field(default=None, primary_key=True)
    media_asset_id: int = Field(
        foreign_key="media_asset.id",
        description="Asset this tag is applied to",
    )
    label: str = Field(description="Tag text, e.g. 'landscape', 'product', 'approved'")
    confidence: float | None = Field(
        default=None,
        description="ML confidence score if auto-tagged, else None",
    )
    auto_tagged: bool = Field(
        default=False, description="True if applied by an ML model, False if manual"
    )
    created_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)


# ===========================================================================
# DevOps
# ===========================================================================

class Server(SQLModel, table=True):
    """A physical or virtual machine in the fleet."""
    __tablename__ = "server"

    id: int | None = Field(default=None, primary_key=True)
    hostname: str = Field(description="Fully qualified hostname or short name")
    ip_address: str = Field(description="Primary IP address (v4 or v6)")
    environment: str = Field(
        default="production",
        description="Environment: production | staging | development | lab",
    )
    role: str = Field(
        default="app",
        description="Server role: app | db | cache | lb | worker | storage",
    )
    os: str = Field(default="linux", description="Operating system: linux | windows | macos")
    cpu_cores: int = Field(default=4, description="Number of vCPU / physical cores")
    ram_gb: float = Field(default=16.0, description="RAM in gigabytes")
    disk_gb: float = Field(default=500.0, description="Primary disk size in gigabytes")
    status: str = Field(
        default="active",
        description="Operational status: active | maintenance | decommissioned",
    )
    managed: bool = Field(default=True, description="Whether this server is under automation")
    last_seen: datetime.datetime | None = Field(
        default=None, description="Last heartbeat / check-in timestamp"
    )
    commissioned_on: datetime.date | None = Field(
        default=None, description="Date the server was first put into service"
    )


class Service(SQLModel, table=True):
    """A running service or micro-service in the fleet."""
    __tablename__ = "service"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(description="Service identifier, e.g. 'api-gateway'")
    display_name: str = Field(description="Human-readable name")
    team: str | None = Field(default=None, description="Owning team slug")
    port: int | None = Field(default=None, description="Primary network port")
    server_id: int | None = Field(
        default=None,
        foreign_key="server.id",
        description="Server this service is running on",
    )
    version: str | None = Field(default=None, description="Currently deployed version / git SHA")
    health_check_url: str | None = Field(
        default=None, description="URL polled for health (200 = healthy)"
    )
    healthy: bool = Field(default=True, description="Last known health status")
    replicas: int = Field(default=1, description="Target replica count")
    critical: bool = Field(default=False, description="Whether this is a P0 critical service")
    updated_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)


class Deployment(SQLModel, table=True):
    """A single deployment event — what version went where and when."""
    __tablename__ = "deployment"

    id: int | None = Field(default=None, primary_key=True)
    service_id: int = Field(
        foreign_key="service.id",
        description="Service that was deployed",
    )
    version: str = Field(description="Git SHA, image tag, or semantic version")
    environment: str = Field(
        default="production",
        description="Target environment: production | staging | development",
    )
    status: str = Field(
        default="in_progress",
        description="Outcome: in_progress | success | failed | rolled_back",
    )
    deployed_by: str | None = Field(default=None, description="Username or CI system that triggered deployment")
    duration_seconds: float | None = Field(
        default=None, description="How long the deployment pipeline took"
    )
    rollback: bool = Field(
        default=False, description="True if this deployment was a rollback"
    )
    notes: str | None = Field(default=None, description="Free-text release notes or change log")
    deployed_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)


class Incident(SQLModel, table=True):
    """An operational incident or outage."""
    __tablename__ = "incident"

    id: int | None = Field(default=None, primary_key=True)
    title: str = Field(description="One-line incident summary")
    severity: int = Field(
        default=3,
        description="SEV level: 1 (critical) through 5 (informational)",
    )
    status: str = Field(
        default="open",
        description="Lifecycle status: open | investigating | mitigated | resolved | postmortem",
    )
    service_id: int | None = Field(
        default=None,
        foreign_key="service.id",
        description="Primary affected service",
    )
    affected_users: int = Field(
        default=0, description="Estimated number of users impacted"
    )
    on_call_owner: str | None = Field(
        default=None, description="Username of the assigned on-call engineer"
    )
    root_cause: str | None = Field(
        default=None, description="Post-incident root-cause summary"
    )
    opened_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)
    resolved_at: datetime.datetime | None = Field(
        default=None, description="When the incident was resolved (None if still open)"
    )
    postmortem_done: bool = Field(
        default=False, description="Whether the post-mortem document has been completed"
    )


class ConfigEntry(SQLModel, table=True):
    """A key/value configuration entry, optionally scoped to an environment."""
    __tablename__ = "config_entry"

    id: int | None = Field(default=None, primary_key=True)
    key: str = Field(description="Configuration key, e.g. 'MAX_UPLOAD_MB'")
    value: str = Field(description="String-encoded configuration value")
    environment: str = Field(
        default="production",
        description="Target environment, or 'global' for all",
    )
    service_id: int | None = Field(
        default=None,
        foreign_key="service.id",
        description="Service this config entry belongs to (None = global)",
    )
    secret: bool = Field(
        default=False, description="True if this value should be masked in the UI"
    )
    active: bool = Field(default=True, description="Whether this entry is currently applied")
    description: str | None = Field(default=None, description="Human-readable explanation of this key")
    updated_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)


class Metric(SQLModel, table=True):
    """A single point-in-time metric observation."""
    __tablename__ = "metric"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(description="Metric name, e.g. 'cpu_usage_pct'")
    value: float = Field(description="Numeric measurement")
    unit: str | None = Field(
        default=None, description="Unit of measure, e.g. 'percent', 'ms', 'bytes'"
    )
    server_id: int | None = Field(
        default=None,
        foreign_key="server.id",
        description="Server this metric was collected from",
    )
    service_id: int | None = Field(
        default=None,
        foreign_key="service.id",
        description="Service this metric was collected from",
    )
    tags: str | None = Field(
        default=None,
        description="JSON-encoded key/value tag dict for filtering",
    )
    recorded_at: datetime.datetime = Field(
        default_factory=datetime.datetime.utcnow,
        description="UTC timestamp of the measurement",
    )
