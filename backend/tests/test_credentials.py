import subprocess


def test_saved_key_is_encrypted_and_persists(tmp_path, monkeypatch):
    from backend import credentials

    monkeypatch.setattr(credentials, "_is_macos", lambda: False)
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

    monkeypatch.setattr(credentials, "_is_macos", lambda: False)
    monkeypatch.setattr(credentials.config, "APP_DATA", tmp_path)
    path = tmp_path / "gemini-api-key.dpapi"
    path.write_bytes(b"encrypted")

    credentials.delete_gemini_api_key()
    credentials.delete_gemini_api_key()

    assert not path.exists()


def test_unreadable_key_is_not_treated_as_configured(tmp_path, monkeypatch):
    from backend import credentials

    monkeypatch.setattr(credentials, "_is_macos", lambda: False)
    monkeypatch.setattr(credentials.config, "APP_DATA", tmp_path)
    (tmp_path / "gemini-api-key.dpapi").write_bytes(b"corrupt")

    def fail_unprotect(value):
        raise OSError("DPAPI rejected the blob")

    monkeypatch.setattr(credentials, "_unprotect", fail_unprotect)

    assert credentials.load_gemini_api_key() is None


def test_macos_keychain_save_load_delete(monkeypatch):
    from backend import credentials

    monkeypatch.setattr(credentials, "_is_macos", lambda: True)
    store: dict[tuple[str, str], str] = {}

    def fake_run(cmd, input=None, text=None, capture_output=None, check=None):
        if cmd == ["/usr/bin/security", "-i"]:
            assert input is not None and "add-generic-password" in input
            # Extract quoted value after -w
            val = input.split('-w "', 1)[1].rsplit('"', 1)[0]
            store[(credentials._KEYCHAIN_SERVICE, credentials._KEYCHAIN_ACCOUNT)] = val
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if cmd[1] == "find-generic-password":
            key = (credentials._KEYCHAIN_SERVICE, credentials._KEYCHAIN_ACCOUNT)
            if key in store:
                return subprocess.CompletedProcess(cmd, 0, store[key] + "\n", "")
            return subprocess.CompletedProcess(cmd, 44, "", "not found")
        if cmd[1] == "delete-generic-password":
            key = (credentials._KEYCHAIN_SERVICE, credentials._KEYCHAIN_ACCOUNT)
            if key in store:
                del store[key]
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return subprocess.CompletedProcess(cmd, 44, "", "not found")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(credentials.subprocess, "run", fake_run)

    assert credentials.load_gemini_api_key() is None
    credentials.save_gemini_api_key("AIza-test-mac-key")
    assert credentials.load_gemini_api_key() == "AIza-test-mac-key"
    credentials.delete_gemini_api_key()
    credentials.delete_gemini_api_key()
    assert credentials.load_gemini_api_key() is None
