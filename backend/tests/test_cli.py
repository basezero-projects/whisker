"""Smoke tests for the `whisker-engine` CLI entrypoint."""
import pytest
from typer.testing import CliRunner

from backend.cli import app


runner = CliRunner()


@pytest.mark.parametrize("code", [0, 1])
def test_macos_worker_allows_python_cleanup(monkeypatch, code):
    from backend import cli

    monkeypatch.setattr(cli.sys, "platform", "darwin")
    monkeypatch.setattr(cli.os, "_exit", lambda _: pytest.fail("Skipped Python cleanup"))
    with pytest.raises(SystemExit) as result:
        cli._exit_worker(code)
    assert result.value.code == code


def test_help_lists_all_subcommands():
    res = runner.invoke(app, ["--help"])
    assert res.exit_code == 0
    for sub in ("serve", "worker", "mcp", "migrate"):
        assert sub in res.stdout


def test_migrate_runs_alembic_to_head(tmp_db_url):
    """migrate subcommand should run Alembic upgrade head against the
    DATABASE_URL from the environment."""
    res = runner.invoke(app, ["migrate"])
    assert res.exit_code == 0, res.stdout


def test_serve_command_wires_uvicorn(monkeypatch):
    """serve subcommand should hand off to uvicorn.run with our FastAPI app
    AFTER running migrations (Phase 3: makes the sidecar binary one-step).
    We patch both uvicorn.run and database.run_migrations to capture the
    calls without actually starting a server or touching the DB."""
    import backend.cli as cli_mod
    from backend import database

    captured = {}

    def fake_run(app_ref, **kwargs):
        captured["app_ref"] = app_ref
        captured["kwargs"] = kwargs

    monkeypatch.setattr(cli_mod.uvicorn, "run", fake_run)

    migrate_calls = {"n": 0}

    def fake_migrate():
        migrate_calls["n"] += 1

    monkeypatch.setattr(database, "run_migrations", fake_migrate)

    res = runner.invoke(app, ["serve", "--host", "0.0.0.0", "--port", "9999"])
    assert res.exit_code == 0, res.stdout
    assert captured["app_ref"] == "backend.main:app"
    assert captured["kwargs"]["host"] == "0.0.0.0"
    assert captured["kwargs"]["port"] == 9999
    assert migrate_calls["n"] == 1


def test_serve_starts_watch_stdin_before_migrations(monkeypatch):
    """--watch-stdin should start the stdin EOF watchdog before running migrations."""
    import backend.cli as cli_mod
    from backend import database

    order: list[str] = []

    monkeypatch.setattr(cli_mod, "_start_stdin_eof_watchdog", lambda: order.append("stdin_watchdog"))
    monkeypatch.setattr(database, "run_migrations", lambda: order.append("migrations"))
    monkeypatch.setattr(cli_mod.uvicorn, "run", lambda *a, **kw: order.append("uvicorn"))

    res = runner.invoke(app, ["serve", "--watch-stdin"])
    assert res.exit_code == 0, res.stdout
    assert order == ["stdin_watchdog", "migrations", "uvicorn"]


def test_worker_command_starts_loop(monkeypatch):
    """worker subcommand should register the transcribe handlers and enter the
    worker loop. We patch the loop to return immediately so the test finishes."""
    import backend.cli as cli_mod

    started = {"n": 0}

    async def fake_loop():
        started["n"] += 1

    monkeypatch.setattr(cli_mod, "_run_worker_forever", fake_loop)
    res = runner.invoke(app, ["worker"])
    assert res.exit_code == 0, res.stdout
    assert started["n"] == 1


def test_mcp_command_invokes_mcp_run(monkeypatch):
    """mcp subcommand should call backend.mcp_server.run()."""
    from backend import mcp_server

    called = {"n": 0}

    def fake_run():
        called["n"] += 1

    monkeypatch.setattr(mcp_server, "run", fake_run)
    res = runner.invoke(app, ["mcp"])
    assert res.exit_code == 0, res.stdout
    assert called["n"] == 1
