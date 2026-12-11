import os
from pathlib import Path


def _is_under(path, parent):
    path, parent = Path(path).resolve(), Path(parent).resolve()
    return path == parent or parent in path.parents


def _check(real_appdata):
    from backend import config
    real = Path(real_appdata) / "whisker"
    assert not _is_under(config.APP_DATA, real)
    assert not _is_under(config.DB_PATH, real)
    assert str(real.as_posix()).lower() not in config.DATABASE_URL.lower()


def test_run_level_data_is_not_the_real_folder(real_appdata):
    _check(real_appdata)


def test_tmp_db_data_is_not_the_real_folder(tmp_db, tmp_path, real_appdata):
    from backend import config
    _check(real_appdata)
    assert _is_under(config.APP_DATA, tmp_path)
    assert str(tmp_path.as_posix()) in config.DATABASE_URL


def test_studio_follows_each_tests_database(tmp_db):
    from backend import studio
    assert studio.list_sessions() == []
    studio.create_session(title="a", source_type="file", source_label="a.wav", mode="ask")
    assert len(studio.list_sessions()) == 1


def test_studio_database_is_fresh_for_the_next_test(tmp_db):
    from backend import studio
    assert studio.list_sessions() == []


def test_settings_follow_each_tests_data_folder(tmp_db, tmp_path):
    from backend import settings
    assert _is_under(settings._SETTINGS_PATH, tmp_path)


def test_restored_run_env_drops_blob_url(monkeypatch):
    from tests.conftest import _restore_run_env
    monkeypatch.setenv("BLOB_URL", "s3://real-bucket/whisker")
    _restore_run_env()
    assert "BLOB_URL" not in os.environ
