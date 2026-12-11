def test_about_returns_links(monkeypatch, tmp_db):
    import importlib
    from backend import main
    importlib.reload(main)
    from fastapi.testclient import TestClient
    res = TestClient(main.app).get("/api/about")
    assert res.status_code == 200
    j = res.json()
    assert j["version"] == "0.18.1"
    assert "github.com/basezero-projects/whisker" in j["links"]["github"]
