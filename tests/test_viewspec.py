"""
tests/test_viewspec.py — Unit tests for ViewSpec and related config objects.
"""
from __future__ import annotations

from sqlmodel_ui.viewspec import (
    ChartSpec,
    ConflictPolicy,
    DashboardSpec,
    SyncMode,
    ViewSpec,
)


def test_default_viewspec():
    vs = ViewSpec()
    assert vs.hidden_fields == []
    assert vs.readonly_fields == []
    assert vs.editable_fields == []
    assert vs.page_size == 50
    assert vs.sync_mode == SyncMode.WEBSOCKET
    assert vs.conflict_policy == ConflictPolicy.LAST_WRITE_WINS
    assert "table" in vs.views


def test_viewspec_with_hidden_fields():
    vs = ViewSpec(hidden_fields=["token", "password"])
    assert "token" in vs.hidden_fields
    assert "password" in vs.hidden_fields


def test_viewspec_readonly():
    vs = ViewSpec(readonly_fields=["id", "created_at"])
    assert "id" in vs.readonly_fields


def test_chartspec_defaults():
    cs = ChartSpec(x="timestamp", y="value")
    assert cs.kind == "line"
    assert cs.group_by is None
    assert cs.aggregate is None


def test_conflict_policy_enum():
    assert ConflictPolicy.REJECT_STALE != ConflictPolicy.LAST_WRITE_WINS
    assert ConflictPolicy.MERGE_FIELDS != ConflictPolicy.LAST_WRITE_WINS


def test_sync_mode_enum():
    assert SyncMode.WEBSOCKET != SyncMode.POLL
