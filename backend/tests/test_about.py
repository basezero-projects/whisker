def test_about_returns_links(monkeypatch, tmp_db):
    import importlib
    from backend import main
    monkeypatch.delenv("WHISKER_INSTANCE_NONCE", raising=False)
    importlib.reload(main)
    from fastapi.testclient import TestClient
    res = TestClient(main.app).get("/api/about")
    assert res.status_code == 200
    j = res.json()
    assert j["version"] == "0.19.3"
    assert "nonce" not in j
    assert "github.com/basezero-projects/whisker" in j["links"]["github"]


def test_about_includes_instance_nonce_when_set(monkeypatch, tmp_db):
    import importlib
    from backend import main
    monkeypatch.setenv("WHISKER_INSTANCE_NONCE", "a1b2c3d4e5f60718293a4b5c6d7e8f90")
    importlib.reload(main)
    from fastapi.testclient import TestClient
    res = TestClient(main.app).get("/api/about")
    assert res.status_code == 200
    j = res.json()
    assert j["nonce"] == "a1b2c3d4e5f60718293a4b5c6d7e8f90"
