"""
router.py — FastAPI route generation

Given the model registry, generates:
    GET  /api/ui/{model_name}          — paginated JSON data
    GET  /api/ui/{model_name}/{id}     — single record JSON
    POST /api/ui/{model_name}          — create
    PUT  /api/ui/{model_name}/{id}     — update
    DELETE /api/ui/{model_name}/{id}   — delete
    POST /api/ui/{model_name}/notify   — external write notification
    WS   /ws/ui/{model_name}           — bidirectional sync (Phase 3)

Panel UI routes are mounted separately by panel_app.py.

Only /ui/* and /api/ui/* prefixes are added — no collision with consumer routes.
"""
from __future__ import annotations

import json
import math
from contextlib import contextmanager
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from sqlmodel import Session, select

from sqlmodel_ui import registry


@contextmanager
def _get_session(engine, expire_on_commit: bool = True):
    """Yield a SQLModel Session for the given engine."""
    with Session(engine, expire_on_commit=expire_on_commit) as session:
        yield session


def build_api_router(prefix: str = "") -> APIRouter:
    """
    Return an APIRouter with all data API endpoints for every registered model.

    This is mounted onto the consumer's FastAPI app by ``mount()``.
    """
    router = APIRouter(prefix=f"{prefix}/api/ui", tags=["sqlmodel-ui data API"])

    # ------------------------------------------------------------------
    # GET /api/ui/{model_name}  — paginated list
    # ------------------------------------------------------------------
    @router.get("/{model_name}")
    async def list_records(
        model_name: str,
        request: Request,
        page: int = Query(1, ge=1),
        page_size: int = Query(50, ge=1, le=500),
    ) -> dict[str, Any]:
        try:
            reg = registry.get(model_name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        # Resolve ViewSpec (may be callable for dynamic permissions)
        view_spec = reg.view_spec
        if reg.view_spec_factory is not None:
            view_spec = reg.view_spec_factory(request)

        model_class = reg.model_class
        engine = reg.engine

        # Extra query params (beyond page / page_size) are treated as field filters
        _reserved = {"page", "page_size"}
        field_filters = {
            k: v
            for k, v in request.query_params.items()
            if k not in _reserved
        }

        with _get_session(engine) as session:
            stmt = select(model_class)

            # Apply server-side column filters
            for field_name, raw_val in field_filters.items():
                col = getattr(model_class, field_name, None)
                if col is None:
                    continue  # unknown field — skip silently
                field_meta = reg.meta.get_field(field_name) if hasattr(reg.meta, "get_field") else None
                py_type = field_meta.python_type if field_meta else None
                if py_type is str:
                    stmt = stmt.where(col.ilike(f"%{raw_val}%"))
                elif py_type is bool:
                    stmt = stmt.where(col == (raw_val.lower() in ("true", "1", "yes")))
                else:
                    try:
                        typed_val = py_type(raw_val) if py_type else raw_val
                        stmt = stmt.where(col == typed_val)
                    except (ValueError, TypeError):
                        continue  # bad type coercion — skip filter

            all_records = session.exec(stmt).all()

        # Apply hidden_fields filter
        hidden = set(view_spec.hidden_fields)
        field_names = [
            f.name for f in reg.meta.data_fields if f.name not in hidden
        ]

        records = [
            {k: getattr(r, k) for k in field_names}
            for r in all_records
        ]

        total = len(records)
        start = (page - 1) * page_size
        end = start + page_size
        page_records = records[start:end]

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "pages": math.ceil(total / page_size) if total else 1,
            "data": page_records,
        }

    # ------------------------------------------------------------------
    # GET /api/ui/{model_name}/{record_id}  — single record
    # ------------------------------------------------------------------
    @router.get("/{model_name}/{record_id}")
    async def get_record(
        model_name: str,
        record_id: str,
        request: Request,
    ) -> dict[str, Any]:
        try:
            reg = registry.get(model_name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        model_class = reg.model_class
        engine = reg.engine
        pk_field = reg.meta.primary_key_field
        pk_meta = reg.meta.get_field(pk_field)

        # Coerce record_id to the primary key type
        try:
            pk_value = pk_meta.python_type(record_id)
        except (ValueError, TypeError):
            raise HTTPException(status_code=422, detail=f"Invalid id: {record_id!r}")

        with _get_session(engine) as session:
            record = session.get(model_class, pk_value)

        if record is None:
            raise HTTPException(
                status_code=404,
                detail=f"{model_class.__name__} with id={record_id} not found.",
            )

        view_spec = reg.view_spec
        hidden = set(view_spec.hidden_fields)
        return {
            k: getattr(record, k)
            for k in (f.name for f in reg.meta.data_fields)
            if k not in hidden
        }

    # ------------------------------------------------------------------
    # POST /api/ui/{model_name}  — create (Phase 2)
    # ------------------------------------------------------------------
    @router.post("/{model_name}", status_code=201)
    async def create_record(
        model_name: str,
        payload: dict[str, Any],
        request: Request,
    ) -> dict[str, Any]:
        try:
            reg = registry.get(model_name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        model_class = reg.model_class
        engine = reg.engine
        view_spec = reg.view_spec

        # Block writes to readonly fields
        readonly = set(view_spec.readonly_fields)
        filtered = {k: v for k, v in payload.items() if k not in readonly}

        try:
            record = model_class(**filtered)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        with _get_session(engine, expire_on_commit=False) as session:
            session.add(record)
            session.commit()
            session.refresh(record)
            pk = reg.meta.primary_key_field
            record_id = getattr(record, pk)

        # Fire events (Phase 3: events module)
        _fire_event(model_class, "on_after_create", record, filtered)

        return {"id": record_id, "status": "created"}

    # ------------------------------------------------------------------
    # PUT /api/ui/{model_name}/{record_id}  — update (Phase 2)
    # ------------------------------------------------------------------
    @router.put("/{model_name}/{record_id}")
    async def update_record(
        model_name: str,
        record_id: str,
        payload: dict[str, Any],
        request: Request,
    ) -> dict[str, Any]:
        try:
            reg = registry.get(model_name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        model_class = reg.model_class
        engine = reg.engine
        view_spec = reg.view_spec
        pk_field = reg.meta.primary_key_field
        pk_meta = reg.meta.get_field(pk_field)

        try:
            pk_value = pk_meta.python_type(record_id)
        except (ValueError, TypeError):
            raise HTTPException(status_code=422, detail=f"Invalid id: {record_id!r}")

        readonly = set(view_spec.readonly_fields) | {pk_field}
        filtered = {k: v for k, v in payload.items() if k not in readonly}

        with _get_session(engine, expire_on_commit=False) as session:
            record = session.get(model_class, pk_value)
            if record is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"{model_class.__name__} with id={record_id} not found.",
                )

            # ConflictPolicy.REJECT_STALE check (Phase 3)
            _check_conflict(reg, record, payload)

            for k, v in filtered.items():
                setattr(record, k, v)

            session.add(record)
            session.commit()

        _fire_event(model_class, "on_after_update", record, filtered)

        return {"id": pk_value, "status": "updated"}

    # ------------------------------------------------------------------
    # DELETE /api/ui/{model_name}/{record_id}  — delete (Phase 2)
    # ------------------------------------------------------------------
    @router.delete("/{model_name}/{record_id}", status_code=204)
    async def delete_record(
        model_name: str,
        record_id: str,
        request: Request,
    ) -> None:
        try:
            reg = registry.get(model_name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        model_class = reg.model_class
        engine = reg.engine
        pk_field = reg.meta.primary_key_field
        pk_meta = reg.meta.get_field(pk_field)

        try:
            pk_value = pk_meta.python_type(record_id)
        except (ValueError, TypeError):
            raise HTTPException(status_code=422, detail=f"Invalid id: {record_id!r}")

        with _get_session(engine, expire_on_commit=False) as session:
            record = session.get(model_class, pk_value)
            if record is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"{model_class.__name__} with id={record_id} not found.",
                )
            _fire_event(model_class, "on_before_delete", record, {})
            session.delete(record)
            session.commit()

        _fire_event(model_class, "on_after_delete", record, None)

    # ------------------------------------------------------------------
    # POST /api/ui/{model_name}/notify  — external write notification (Phase 3)
    # ------------------------------------------------------------------
    @router.post("/{model_name}/notify")
    async def notify_external(
        model_name: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            reg = registry.get(model_name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        ids = payload.get("ids", [])
        # Phase 3: propagate to sync engine / connected WebSocket clients
        # For now, just acknowledge
        return {"status": "notified", "ids": ids}

    return router


# ---------------------------------------------------------------------------
# WebSocket sync router (Phase 3)
# ---------------------------------------------------------------------------

def build_ws_router(prefix: str = "") -> APIRouter:
    """
    Return an APIRouter with the WebSocket sync endpoint for every registered
    model.  Mounted at ``{prefix}/ws/ui/{model_name}``.

    WS protocol (JSON):
        Client → Server:
            {"op": "create", "data": {field: value, …}}
            {"op": "update", "id": pk_val, "changes": {field: value, …}}
            {"op": "delete", "id": pk_val}
        Server → Client:
            {"type": "snapshot", "model": name, "data": [{…}, …]}
            {"type": "patch",    "model": name, "patches": [{op, id, …}, …]}
            {"type": "error",    "code": int,   "message": "…"}
    """
    from sqlmodel_ui.sync import ConflictError, Mutation, _get_or_create_stream

    ws_router = APIRouter(
        prefix=f"{prefix}/ws/ui", tags=["sqlmodel-ui WebSocket sync"]
    )

    @ws_router.websocket("/{model_name}")
    async def ws_endpoint(websocket: WebSocket, model_name: str) -> None:  # noqa: D401
        try:
            reg = registry.get(model_name)
        except KeyError as exc:
            await websocket.close(code=4004, reason=str(exc))
            return

        await websocket.accept()
        stream = _get_or_create_stream(reg)
        stream.subscribe(websocket)

        try:
            # Send the current snapshot so the client has a baseline
            await stream.send_snapshot(websocket)

            while True:
                try:
                    raw = await websocket.receive_text()
                except WebSocketDisconnect:
                    break

                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    await websocket.send_text(
                        json.dumps({"type": "error", "message": "Invalid JSON."})
                    )
                    continue

                op = msg.get("op")
                if op not in ("create", "update", "delete"):
                    await websocket.send_text(
                        json.dumps({
                            "type": "error",
                            "message": f"Unknown op {op!r}. Use create / update / delete.",
                        })
                    )
                    continue

                # Determine changes dict: "data" for create, "changes" for update
                changes = msg.get("data") or msg.get("changes") or {}
                record_id = msg.get("id")

                try:
                    mutation = Mutation(
                        operation=op,
                        record_id=record_id,
                        changes=changes,
                    )
                    await stream.apply_and_broadcast(mutation, reg.view_spec)

                    # Fire events
                    event_map = {
                        "create": ("on_before_create", "on_after_create"),
                        "update": ("on_before_update", "on_after_update"),
                        "delete": ("on_before_delete", "on_after_delete"),
                    }
                    # Events were already fired inside Mutation.apply via FormView;
                    # here we fire them for WS-originated mutations.
                    _fire_event(
                        reg.model_class,
                        event_map[op][1],  # on_after_*
                        None,
                        changes,
                    )

                except ConflictError as exc:
                    await websocket.send_text(
                        json.dumps({"type": "error", "code": 409, "message": str(exc)})
                    )
                except ValueError as exc:
                    await websocket.send_text(
                        json.dumps({"type": "error", "code": 404, "message": str(exc)})
                    )
                except HTTPException as exc:
                    await websocket.send_text(
                        json.dumps({
                            "type": "error",
                            "code": exc.status_code,
                            "message": exc.detail,
                        })
                    )
                except Exception as exc:
                    await websocket.send_text(
                        json.dumps({"type": "error", "message": str(exc)})
                    )
        finally:
            stream.unsubscribe(websocket)

    return ws_router


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _fire_event(model_class: type, event: str, record: Any, changes: Any) -> None:
    """Dispatch a lifecycle event through the EventBus.

    on_before_* exceptions are re-raised so they can abort the write.
    on_after_*  exceptions are swallowed so one bad hook can't break others.
    """
    try:
        from sqlmodel_ui import events
        events.fire(model_class, event, record, changes)
    except Exception:
        if event.startswith("on_before_"):
            raise  # let before_* hooks abort the write
        # after_* exceptions already logged by events.fire — suppress here


def _check_conflict(reg, record: Any, payload: dict) -> None:
    """Apply ConflictPolicy.REJECT_STALE if configured."""
    from sqlmodel_ui.viewspec import ConflictPolicy
    if reg.view_spec.conflict_policy == ConflictPolicy.REJECT_STALE:
        client_ts = payload.get("updated_at")
        server_ts = getattr(record, "updated_at", None)
        if client_ts and server_ts and str(client_ts) != str(server_ts):
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "stale_write",
                    "message": "Record was modified since you last loaded it.",
                    "current": {
                        k: getattr(record, k)
                        for k in (f.name for f in reg.meta.data_fields)
                    },
                },
            )
