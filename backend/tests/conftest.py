"""Shared test fixtures."""
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

# backend.config reads APPDATA at import, creates the folders under it and may
# rename a legacy folder, so the throwaway data dir must be in place before any
# backend module is imported. Without it a test that touches Studio files or
# the default database would run against the real user data folder.
def _detect_real_appdata() -> str:
    if os.environ.get("APPDATA"):
        return os.environ["APPDATA"]
    if sys.platform == "darwin":
        return str(Path.home() / "Library" / "Application Support")
    return str(Path.home() / ".local" / "share")


REAL_APPDATA = _detect_real_appdata()
_RUN_ROOT = Path(tempfile.mkdtemp(prefix="whisker-tests-"))
atexit.register(shutil.rmtree, _RUN_ROOT, ignore_errors=True)
_RUN_APPDATA = str(_RUN_ROOT / "appdata")
_RUN_DATABASE_URL = f"sqlite:///{(_RUN_ROOT / 'run.db').as_posix()}"
os.makedirs(_RUN_APPDATA, exist_ok=True)
os.environ["APPDATA"] = _RUN_APPDATA
os.environ["DATABASE_URL"] = _RUN_DATABASE_URL
# A BLOB_URL from the shell would send test blobs to a real store.
os.environ.pop("BLOB_URL", None)


@pytest.fixture(scope="session")
def real_appdata():
    return REAL_APPDATA


def _isolate(monkeypatch, tmp_path: Path) -> str:
    """Give one test its own APPDATA and database. Returns the database URL."""
    appdata = tmp_path / "appdata"
    appdata.mkdir(exist_ok=True)
    url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.setenv("DATABASE_URL", url)
    return url


def _restore_run_env():
    # Teardown runs before monkeypatch undoes its setenv calls, so the env
    # still points at the test folder. Put the run-level values back before
    # reloading so nothing can bind to the real folder or a deleted tmp_path.
    os.environ["APPDATA"] = _RUN_APPDATA
    os.environ["DATABASE_URL"] = _RUN_DATABASE_URL
    os.environ.pop("BLOB_URL", None)


@pytest.fixture
def tmp_db_url(tmp_path: Path, monkeypatch):
    """Point the whole stack at a fresh SQLite file and app data dir for one test.

    Reloads backend.config and backend.database both before the test (so they
    see the tmp env) and after (so the module-level engine/config attributes
    return to the run-level throwaway bindings).
    """
    url = _isolate(monkeypatch, tmp_path)

    import importlib
    from backend import config, database
    importlib.reload(config)
    importlib.reload(database)

    try:
        yield url
    finally:
        _restore_run_env()
        importlib.reload(config)
        importlib.reload(database)


@pytest.fixture
def tmp_db(tmp_path: Path, monkeypatch):
    """Fresh SQLite DB and app data dir with full schema applied. Reloads
    config, settings, database, db and studio so all module-level bindings
    (including each module's own `from backend.database import SessionLocal`
    and the settings file path) see the tmp env. Also reloads the queue modules
    so they rebind to the fresh engine and start with a fresh _handlers dict +
    worker state.
    """
    _isolate(monkeypatch, tmp_path)

    import importlib
    from backend import config, database, db, settings, studio
    importlib.reload(config)
    importlib.reload(settings)
    importlib.reload(database)
    importlib.reload(db)
    importlib.reload(studio)
    db.init_schema()

    import backend.jobqueue.inproc as inproc
    import backend.jobqueue as queue_pkg
    importlib.reload(inproc)
    importlib.reload(queue_pkg)

    try:
        yield db
    finally:
        from backend import blob as blob_module
        if hasattr(blob_module, "_reset_cache_for_tests"):
            blob_module._reset_cache_for_tests()
        _restore_run_env()
        importlib.reload(config)
        importlib.reload(settings)
        importlib.reload(database)
        importlib.reload(db)
        importlib.reload(studio)
        importlib.reload(inproc)
        importlib.reload(queue_pkg)
