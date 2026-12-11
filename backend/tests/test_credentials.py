def test_saved_key_is_encrypted_and_persists(tmp_path, monkeypatch):
    from backend import credentials

    monkeypatch.setattr(credentials.config, "APP_DATA", tmp_path)
    ciphertext = b"\x01\x02dpapi-ciphertext\xff"
    monkeypatch.setattr(credentials, "_protect", lambda value: ciphertext)
    monkeypatch.setattr(
        credentials,
        "_unprotect",
        lambda value: b"gemini-secret" if value == ciphertext else b"",
    )

    credentials.save_gemini_api_key("gemini-secret")

    saved = (tmp_path / "gemini-api-key.dpapi").read_bytes()
    assert saved == ciphertext
    assert b"gemini-secret" not in saved
    assert credentials.load_gemini_api_key() == "gemini-secret"
    assert list(tmp_path.glob("gemini-key-*.tmp")) == []


def test_delete_key_is_idempotent(tmp_path, monkeypatch):
    from backend import credentials

    monkeypatch.setattr(credentials.config, "APP_DATA", tmp_path)
    path = tmp_path / "gemini-api-key.dpapi"
    path.write_bytes(b"encrypted")

    credentials.delete_gemini_api_key()
    credentials.delete_gemini_api_key()

    assert not path.exists()


def test_unreadable_key_is_not_treated_as_configured(tmp_path, monkeypatch):
    from backend import credentials

    monkeypatch.setattr(credentials.config, "APP_DATA", tmp_path)
    (tmp_path / "gemini-api-key.dpapi").write_bytes(b"corrupt")

    def fail_unprotect(value):
        raise OSError("DPAPI rejected the blob")

    monkeypatch.setattr(credentials, "_unprotect", fail_unprotect)

    assert credentials.load_gemini_api_key() is None
