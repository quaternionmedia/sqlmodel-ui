"""
sync.py — Two-way data sync engine (Phase 3)

Three primitives:

DataStream
    Reactive wrapper around a SQLModel query. Tracks connected WebSocket
    clients and maintains a snapshot of the current DB state. On each
    poll tick (or after a WS mutation) it diffs the snapshot, broadcasts
    JSON patches to all subscribers, and updates the snapshot.

Mutation
    Structured write intent (create / update / delete). Validated and
    applied to the database in a single SQLModel session. Returns the
    affected record (or None for delete).

EventBus integration
    events.drain_notifications() is checked on every poll tick so that
    external writes (flagged via sqlmodel_ui.notify()) surface to connected
    browsers within one poll interval.

SyncMode
    WEBSOCKET — DataStream polls at sync_interval; mutations from clients
                are applied immediately and broadcast to all subscribers.
    POLL       — same DataStream mechanism; no client-side mutation channel.

WS protocol
    Client → Server:  {"op": "create"|"update"|"delete", "id": ..., "data": {...}}
                      (use "data" for create, "changes" for update)
    Server → Client:  {"type": "snapshot", "model": "...", "data": [...]}
                      {"type": "patch",    "model": "...", "patches": [...]}
                      {"type": "error",    "code": int, "message": "..."}
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# JSON serialisation helper
# ---------------------------------------------------------------------------

def _json_default(obj: Any) -> Any:
    """Fallback serialiser for types not handled by the standard library."""
    import datetime
    import decimal
    if isinstance(obj, (datetime.datetime, datetime.date)):
        return obj.isoformat()
    if isinstance(obj, decimal.Decimal):
        return float(obj)
    raise TypeError(f"Type {type(obj)!r} is not JSON serialisable")


def _dumps(obj: Any) -> str:
    return json.dumps(obj, default=_json_default)


# ---------------------------------------------------------------------------
# DataStream
# ---------------------------------------------------------------------------

class DataStream:
    """
    Reactive wrapper around a SQLModel query.

    Attributes
    ----------
    model_class:   The SQLModel table class.
    engine:        SQLAlchemy engine.
    meta:          ModelMeta for this model (field names, PK, etc.).
    sync_interval: Seconds between poll ticks.
    """

    def __init__(
        self,
        model_class: type,
        engine,
        meta,
        sync_interval: float = 2.0,
    ) -> None:
        self.model_class = model_class
        self.engine = engine
        self.meta = meta
        self.sync_interval = sync_interval
        self._clients: set[Any] = set()
        self._snapshot: dict[Any, dict] = {}   # {pk: {field: value}}
        self._poll_task: asyncio.Task | None = None

    # ------------------------------------------------------------------
    # Client management
    # ------------------------------------------------------------------

    def subscribe(self, websocket) -> None:
        self._clients.add(websocket)
        logger.debug(
            "DataStream[%s]: +1 client (%d total)",
            self.model_class.__name__, len(self._clients),
        )
        if self._poll_task is None or self._poll_task.done():
            try:
                loop = asyncio.get_event_loop()
                self._poll_task = loop.create_task(self.poll_loop())
            except RuntimeError:
                pass

    def unsubscribe(self, websocket) -> None:
        self._clients.discard(websocket)
        logger.debug(
            "DataStream[%s]: -1 client (%d total)",
            self.model_class.__name__, len(self._clients),
        )
        if not self._clients and self._poll_task is not None:
            self._poll_task.cancel()
            self._poll_task = None

    # ------------------------------------------------------------------
    # Snapshot helpers
    # ------------------------------------------------------------------

    def _take_snapshot(self) -> dict[Any, dict]:
        """Query the database and return a ``{pk: {field: value}}`` dict."""
        from sqlmodel import Session, select

        pk_field = self.meta.primary_key_field
        field_names = [f.name for f in self.meta.data_fields]

        with Session(self.engine) as session:
            records = session.exec(select(self.model_class)).all()

        return {
            getattr(r, pk_field): {
                fname: _serialise_value(getattr(r, fname))
                for fname in field_names
            }
            for r in records
        }

    def _compute_diff(self, new_snap: dict[Any, dict]) -> list[dict]:
        """
        Compare *new_snap* against the stored ``_snapshot``.
        Returns a list of patch objects:
            {"op": "create", "id": pk, "data": {…}}
            {"op": "update", "id": pk, "changes": {field: new_val, …}}
            {"op": "delete", "id": pk}
        """
        old = self._snapshot
        patches: list[dict] = []

        for pk in old:
            if pk not in new_snap:
                patches.append({"op": "delete", "id": pk})

        for pk, new_data in new_snap.items():
            if pk not in old:
                patches.append({"op": "create", "id": pk, "data": new_data})
            else:
                changes = {
                    k: v for k, v in new_data.items()
                    if old[pk].get(k) != v
                }
                if changes:
                    patches.append({"op": "update", "id": pk, "changes": changes})

        return patches

    def current_data_list(self) -> list[dict]:
        """Return snapshot values as a list (for snapshot messages)."""
        return list(self._snapshot.values())

    # ------------------------------------------------------------------
    # WebSocket helpers
    # ------------------------------------------------------------------

    async def send_snapshot(self, websocket) -> None:
        """Send the current state as a ``{"type": "snapshot"}`` message."""
        if not self._snapshot:
            self._snapshot = self._take_snapshot()
        await websocket.send_text(
            _dumps({
                "type": "snapshot",
                "model": self.meta.model_name,
                "data": self.current_data_list(),
            })
        )

    async def broadcast_patch(self, patch: dict) -> None:
        """Broadcast *patch* to all connected clients, removing dead ones."""
        message = _dumps(patch)
        dead: set = set()
        for ws in list(self._clients):
            try:
                await ws.send_text(message)
            except Exception:
                dead.add(ws)
        self._clients -= dead

    async def apply_and_broadcast(
        self,
        mutation: "Mutation",
        view_spec=None,
    ) -> Any:
        """
        Apply *mutation* to the database, diff the snapshot, and broadcast
        the resulting patches to all subscribers.

        Returns the affected record (or None for delete).
        """
        from sqlmodel_ui import registry as _registry
        try:
            reg = _registry.get(self.meta.model_name)
            vs = view_spec or reg.view_spec
        except KeyError:
            vs = None

        record = mutation.apply(self.model_class, self.engine, vs)

        new_snap = self._take_snapshot()
        patches = self._compute_diff(new_snap)
        self._snapshot = new_snap

        if patches and self._clients:
            await self.broadcast_patch({
                "type": "patch",
                "model": self.meta.model_name,
                "patches": patches,
            })

        return record

    # ------------------------------------------------------------------
    # Poll loop
    # ------------------------------------------------------------------

    async def poll_loop(self) -> None:
        """
        Poll the database every ``sync_interval`` seconds.
        Computes a diff against the last snapshot and broadcasts any
        changes to connected clients. Also drains any pending external
        notifications queued via ``sqlmodel_ui.notify()``.
        """
        # Seed the snapshot before the first diff
        self._snapshot = self._take_snapshot()

        while True:
            await asyncio.sleep(self.sync_interval)

            if not self._clients:
                continue

            try:
                # Drain external notifications (may be empty)
                from sqlmodel_ui import events
                events.drain_notifications(self.meta.model_name)

                new_snap = self._take_snapshot()
                patches = self._compute_diff(new_snap)
                self._snapshot = new_snap

                if patches:
                    await self.broadcast_patch({
                        "type": "patch",
                        "model": self.meta.model_name,
                        "patches": patches,
                    })
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception(
                    "DataStream[%s]: error in poll_loop", self.meta.model_name
                )


# ---------------------------------------------------------------------------
# ConflictError
# ---------------------------------------------------------------------------

class ConflictError(ValueError):
    """
    Raised by Mutation.apply() when ConflictPolicy.REJECT_STALE is active
    and the client's ``updated_at`` timestamp does not match the server's.

    Treated as a 409 Conflict at the WebSocket layer.
    """


# ---------------------------------------------------------------------------
# Mutation
# ---------------------------------------------------------------------------

class Mutation:
    """
    A structured write intent from the browser.

    Parameters
    ----------
    operation:  "create", "update", or "delete".
    record_id:  PK value of the target record (required for update/delete).
    changes:    ``{field: new_value}`` dict (used for create + update).
    """

    def __init__(
        self,
        operation: str,
        record_id: Any,
        changes: dict[str, Any],
    ) -> None:
        if operation not in ("create", "update", "delete"):
            raise ValueError(f"Invalid mutation operation: {operation!r}")
        self.operation = operation
        self.record_id = record_id
        self.changes = changes

    def apply(self, model_class: type, engine, view_spec=None) -> Any:
        """
        Apply this mutation to the database.

        Returns the affected record for create/update, or ``None`` for delete.
        Raises ``ValueError`` if the record is not found.
        Raises ``ConflictError`` when ConflictPolicy.REJECT_STALE is active and
        the client's ``updated_at`` is stale.
        """
        import datetime
        from sqlmodel import Session
        from sqlmodel_ui.viewspec import ConflictPolicy, ViewSpec

        vs = view_spec or ViewSpec()
        readonly = set(vs.readonly_fields)
        filtered = {k: v for k, v in self.changes.items() if k not in readonly}

        with Session(engine) as session:
            if self.operation == "create":
                record = model_class(**filtered)
                # Auto-stamp updated_at on create if the field exists and is unset
                if hasattr(record, "updated_at") and getattr(record, "updated_at") is None:
                    setattr(record, "updated_at", datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None))
                session.add(record)
                session.commit()
                session.refresh(record)
                return record

            elif self.operation == "update":
                if self.record_id is None:
                    raise ValueError("record_id is required for an update mutation.")
                record = session.get(model_class, self.record_id)
                if record is None:
                    raise ValueError(
                        f"{model_class.__name__} with id={self.record_id!r} not found."
                    )

                # ConflictPolicy.REJECT_STALE — compare timestamps
                if vs.conflict_policy == ConflictPolicy.REJECT_STALE:
                    client_ts = self.changes.get("updated_at")
                    server_ts = getattr(record, "updated_at", None)
                    if client_ts is not None and server_ts is not None:
                        if str(client_ts) != str(server_ts):
                            raise ConflictError(
                                f"{model_class.__name__} id={self.record_id!r} was "
                                "modified since you last loaded it (stale write)."
                            )

                for k, v in filtered.items():
                    setattr(record, k, v)

                # Auto-stamp updated_at on every update if the field exists
                if hasattr(record, "updated_at"):
                    setattr(record, "updated_at", datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None))

                session.add(record)
                session.commit()
                session.refresh(record)
                return record

            elif self.operation == "delete":
                if self.record_id is None:
                    raise ValueError("record_id is required for a delete mutation.")
                record = session.get(model_class, self.record_id)
                if record is None:
                    raise ValueError(
                        f"{model_class.__name__} with id={self.record_id!r} not found."
                    )
                session.delete(record)
                session.commit()
                return None


# ---------------------------------------------------------------------------
# Notify push helper (called from sqlmodel_ui.notify())
# ---------------------------------------------------------------------------

async def _push_pending_notifications(model_name: str) -> None:
    """
    Push patches for any IDs queued in events._pending_notifications.
    Intended to be scheduled as an asyncio task by sqlmodel_ui.notify() when
    called from an async context.
    """
    from sqlmodel_ui import events

    stream = _streams.get(model_name)
    if stream is None or not stream._clients:
        return

    # Drain notifications (clears the queue)
    events.drain_notifications(model_name)

    new_snap = stream._take_snapshot()
    patches = stream._compute_diff(new_snap)
    stream._snapshot = new_snap

    if patches:
        await stream.broadcast_patch({
            "type": "patch",
            "model": model_name,
            "patches": patches,
        })


# ---------------------------------------------------------------------------
# Stream registry
# ---------------------------------------------------------------------------

_streams: dict[str, DataStream] = {}


def _get_or_create_stream(reg) -> DataStream:
    name = reg.meta.model_name
    if name not in _streams:
        _streams[name] = DataStream(
            model_class=reg.model_class,
            engine=reg.engine,
            meta=reg.meta,
            sync_interval=reg.view_spec.sync_interval,
        )
    return _streams[name]


def clear() -> None:
    """Clear all registered streams (mainly for testing)."""
    for stream in _streams.values():
        if stream._poll_task is not None:
            stream._poll_task.cancel()
    _streams.clear()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _serialise_value(value: Any) -> Any:
    """Convert non-JSON-native types to serialisable equivalents."""
    import datetime
    import decimal
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return float(value)
    return value
