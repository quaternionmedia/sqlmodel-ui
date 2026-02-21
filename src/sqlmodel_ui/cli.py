"""
cli.py — sqlmodel-ui command-line interface

Commands:
    sqlmodel-ui doctor  [-v]             Validate the sqlmodel-ui integration
    sqlmodel-ui serve   APP [options]    Serve a FastAPI app with uvicorn
    sqlmodel-ui cookbook [options]       Serve the built-in cookbook example explorer
    sqlmodel-ui test    [PATH] [-v]      Run the sqlmodel-ui test suite with pytest
"""
from __future__ import annotations

import subprocess
import sys
from typing import NamedTuple

import click


# ---------------------------------------------------------------------------
# CLI group
# ---------------------------------------------------------------------------

@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(prog_name="sqlmodel-ui", package_name="sqlmodel-ui")
def cli() -> None:
    """sqlmodel-ui — live admin UI + data API for FastAPI + SQLModel apps."""


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------

@cli.command()
@click.option("-v", "--verbose", is_flag=True, help="Show field lists and hook detail.")
def doctor(verbose: bool) -> None:
    """Validate the sqlmodel-ui integration and print a health report."""
    sys.exit(_doctor(verbose=verbose))


# ---------------------------------------------------------------------------
# serve
# ---------------------------------------------------------------------------

@cli.command()
@click.argument("app")
@click.option("--host", default="127.0.0.1", show_default=True, help="Host to bind.")
@click.option("--port", default=8000, show_default=True, help="Port to listen on.")
@click.option("--reload/--no-reload", default=False, help="Auto-reload on code changes.")
def serve(app: str, host: str, port: int, reload: bool) -> None:
    """Serve APP with uvicorn.

    APP is a module:variable import string, e.g. myapp.main:app
    """
    cmd = [sys.executable, "-m", "uvicorn", app, "--host", host, "--port", str(port)]
    if reload:
        cmd.append("--reload")
    click.echo(f"Starting: {' '.join(cmd)}")
    result = subprocess.run(cmd)
    sys.exit(result.returncode)


# ---------------------------------------------------------------------------
# cookbook
# ---------------------------------------------------------------------------

@cli.command()
@click.option("--host", default="127.0.0.1", show_default=True, help="Host to bind.")
@click.option("--port", default=8000, show_default=True, help="Port to listen on.")
@click.option("--reload/--no-reload", default=False, help="Auto-reload on code changes.")
def cookbook(host: str, port: int, reload: bool) -> None:
    """Serve the built-in cookbook example explorer.

    Opens a live sqlmodel-ui dashboard with five demo models (Incident, Deployment,
    Metric, ConfigEntry, AuditLog) and a composite ops dashboard at /ui/dashboard.
    """
    app_path = "sqlmodel_ui._examples.cookbook.main:app"
    cmd = [sys.executable, "-m", "uvicorn", app_path, "--host", host, "--port", str(port)]
    if reload:
        cmd.append("--reload")
    click.echo(f"Cookbook explorer → http://{host}:{port}/ui/dashboard")
    click.echo(f"OpenAPI docs      → http://{host}:{port}/docs")
    click.echo(f"Starting: {' '.join(cmd)}")
    result = subprocess.run(cmd)
    sys.exit(result.returncode)


# ---------------------------------------------------------------------------
# test
# ---------------------------------------------------------------------------

@cli.command("test")
@click.argument("path", default="tests", required=False,
                metavar="[PATH]")
@click.option("-v", "--verbose", is_flag=True, help="Verbose pytest output.")
@click.option("-k", "kfilter", default=None, metavar="EXPR",
              help="Only run tests matching EXPR (passed to pytest -k).")
@click.option("--no-header", is_flag=True, help="Suppress pytest header.")
def run_tests(path: str, verbose: bool, kfilter: str | None, no_header: bool) -> None:
    """Run the test suite with pytest.

    PATH defaults to the 'tests/' directory.
    """
    cmd = [sys.executable, "-m", "pytest", path]
    if verbose:
        cmd.append("-v")
    if kfilter:
        cmd.extend(["-k", kfilter])
    if no_header:
        cmd.append("--no-header")
    result = subprocess.run(cmd)
    sys.exit(result.returncode)


# ---------------------------------------------------------------------------
# doctor implementation
# ---------------------------------------------------------------------------

class _CheckResult(NamedTuple):
    ok: bool
    label: str
    detail: str = ""


def _icon(ok: bool) -> str:
    return "[ok  ]" if ok else "[FAIL]"


def _warn() -> str:
    return "[warn]"


def _doctor(verbose: bool = False) -> int:  # noqa: C901
    ok_overall = True

    print("sqlmodel-ui doctor")
    print("=" * 50)

    # ------------------------------------------------------------------
    # 1. Dependency versions
    # ------------------------------------------------------------------
    print()
    print("Dependencies")
    print("-" * 30)

    deps: list[tuple[str, str]] = [
        ("panel",     "1.3"),
        ("bokeh",     "3.3"),
        ("fastapi",   "0.100"),
        ("sqlmodel",  "0.0.14"),
        ("pydantic",  "2.0"),
        ("starlette", "0.27"),
        ("pandas",    "1.5"),
        ("click",     "8.0"),
    ]

    for pkg, min_ver in deps:
        res = _check_package(pkg, min_ver)
        if not res.ok:
            ok_overall = False
        suffix = f"  {res.detail}" if res.detail else ""
        print(f"  {_icon(res.ok)} {pkg}{suffix}")

    for pkg in ("websockets", "httpx", "uvicorn"):
        try:
            mod = __import__(pkg.replace("-", "_"))
            ver = getattr(mod, "__version__", "?")
            if verbose:
                print(f"  [opt ] {pkg} {ver}")
        except ImportError:
            if verbose:
                print(f"  [opt ] {pkg} not installed (optional)")

    # ------------------------------------------------------------------
    # 2. Registered models
    # ------------------------------------------------------------------
    print()
    print("Registered models")
    print("-" * 30)

    try:
        from sqlmodel_ui import registry as _registry
        from sqlmodel_ui.viewspec import ConflictPolicy

        regs = _registry.all_registrations()
        if not regs:
            print(f"  {_warn()} No models registered. Call register() before mount().")
        else:
            for reg in regs:
                pk = reg.meta.primary_key_field
                model_name = reg.meta.model_class.__name__

                if not pk:
                    print(f"  {_icon(False)} {model_name}: missing primary key")
                    ok_overall = False
                    continue

                print(
                    f"  {_icon(True)} {model_name}"
                    f"  pk={pk}  table={reg.meta.table_name}"
                    f"  fields={len(reg.meta.data_fields)}"
                )

                if verbose:
                    fnames = [f.name for f in reg.meta.data_fields]
                    print(f"         fields   : {', '.join(fnames)}")
                    if reg.view_spec.hidden_fields:
                        print(f"         hidden   : {', '.join(reg.view_spec.hidden_fields)}")
                    if reg.view_spec.readonly_fields:
                        print(f"         readonly : {', '.join(reg.view_spec.readonly_fields)}")
                    print(
                        f"         sync     : {reg.view_spec.sync_mode.value}"
                        f"  interval={reg.view_spec.sync_interval}s"
                    )
                    print(f"         conflict : {reg.view_spec.conflict_policy.value}")

                # Warn if REJECT_STALE is configured without an updated_at field
                if reg.view_spec.conflict_policy == ConflictPolicy.REJECT_STALE:
                    has_ts = any(f.name == "updated_at" for f in reg.meta.data_fields)
                    if not has_ts:
                        print(
                            f"  {_warn()} {model_name}: ConflictPolicy.REJECT_STALE"
                            " requires an 'updated_at: datetime' field on the model"
                        )

    except Exception as exc:
        print(f"  {_icon(False)} Registry error: {exc}")
        ok_overall = False

    # ------------------------------------------------------------------
    # 3. Event hooks
    # ------------------------------------------------------------------
    print()
    print("Event hooks")
    print("-" * 30)

    try:
        from sqlmodel_ui import events as _events
        handlers = _events._handlers
        if not handlers:
            print(f"  {_warn()} No event hooks registered.")
        else:
            total = 0
            for model_class, event_map in handlers.items():
                for event_name, hook_list in event_map.items():
                    for fn in hook_list:
                        total += 1
                        print(
                            f"  {_icon(True)} {model_class.__name__}.{event_name}"
                            f"  ->  {fn.__qualname__}"
                        )
            print(f"  {total} hook(s) registered.")
    except Exception as exc:
        print(f"  {_icon(False)} Events error: {exc}")

    # ------------------------------------------------------------------
    # 4. Active sync streams
    # ------------------------------------------------------------------
    print()
    print("Sync streams")
    print("-" * 30)

    try:
        from sqlmodel_ui import sync as _sync
        streams = _sync._streams
        if not streams:
            print(f"  {_warn()} No active DataStreams (no browsers connected yet).")
        else:
            for model_name, stream in streams.items():
                n = len(stream._clients)
                running = stream._poll_task is not None and not stream._poll_task.done()
                print(
                    f"  {_icon(True)} {model_name}:"
                    f"  {n} client(s)"
                    f"  poll={'running' if running else 'idle'}"
                    f"  interval={stream.sync_interval}s"
                )
    except Exception as exc:
        print(f"  {_icon(False)} Sync error: {exc}")

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------
    print()
    print("=" * 50)
    if ok_overall:
        print("All checks passed.")
    else:
        print("Some checks failed — see above for details.")
    return 0 if ok_overall else 1


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _check_package(pkg: str, min_ver: str) -> _CheckResult:
    import importlib
    import importlib.metadata

    import_name = pkg.replace("-", "_")
    try:
        mod = importlib.import_module(import_name)
    except ImportError:
        return _CheckResult(
            ok=False,
            label=pkg,
            detail=f"not installed  ->  pip install '{pkg}>={min_ver}'",
        )

    try:
        installed_ver = importlib.metadata.version(pkg)
    except importlib.metadata.PackageNotFoundError:
        installed_ver = getattr(mod, "__version__", "unknown")

    meets = _version_ok(installed_ver, min_ver)
    detail = installed_ver if meets else f"{installed_ver}  (need >={min_ver})"
    return _CheckResult(ok=meets, label=pkg, detail=detail)


def _version_ok(installed: str, minimum: str) -> bool:
    try:
        def _parts(v: str) -> tuple[int, ...]:
            return tuple(int(x) for x in v.split(".")[:3])
        return _parts(installed) >= _parts(minimum)
    except (ValueError, AttributeError):
        return True


if __name__ == "__main__":
    cli()
