"""User-scoped encrypted credentials for the desktop app (Windows DPAPI and macOS Keychain)."""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from backend import config

if os.name == "nt":
    from ctypes import wintypes

    class _DataBlob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


_KEY_FILE = "gemini-api-key.dpapi"
_ENTROPY = b"Whisker Gemini API key v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1
_MAX_API_KEY_CHARS = 512

_KEYCHAIN_BIN = "/usr/bin/security"
_KEYCHAIN_SERVICE = "Whisker"
_KEYCHAIN_ACCOUNT = "gemini-api-key"
_KEYCHAIN_ERR_ITEM_NOT_FOUND = 44


def _blob(data: bytes) -> tuple[_DataBlob, object]:
    buffer = ctypes.create_string_buffer(data)
    value = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    return value, buffer


def _dpapi(operation: str, data: bytes) -> bytes:
    if os.name != "nt":
        raise RuntimeError("Saved API keys require Windows DPAPI or macOS Keychain")
    source, source_buffer = _blob(data)
    entropy, entropy_buffer = _blob(_ENTROPY)
    output = _DataBlob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    function = getattr(crypt32, operation)
    function.argtypes = [
        ctypes.POINTER(_DataBlob),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    function.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    if not function(
        ctypes.byref(source),
        None,
        ctypes.byref(entropy),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(output),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(output.pbData, output.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(output.pbData, ctypes.c_void_p))
        _ = source_buffer, entropy_buffer


def _protect(data: bytes) -> bytes:
    return _dpapi("CryptProtectData", data)


def _unprotect(data: bytes) -> bytes:
    return _dpapi("CryptUnprotectData", data)


def _path() -> Path:
    return config.APP_DATA / _KEY_FILE


def _is_macos() -> bool:
    return sys.platform == "darwin"


def _keychain_save(api_key: str) -> None:
    if any(ord(ch) < 32 or ord(ch) > 126 for ch in api_key):
        raise ValueError("Gemini API key must contain printable ASCII characters only")
    escaped = api_key.replace("\\", "\\\\").replace('"', '\\"')
    # Pass via stdin to `security -i` so the raw key never appears in process argv.
    cmd = f'add-generic-password -U -s "{_KEYCHAIN_SERVICE}" -a "{_KEYCHAIN_ACCOUNT}" -w "{escaped}"\n'
    result = subprocess.run(
        [_KEYCHAIN_BIN, "-i"],
        input=cmd,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip() or f"exit {result.returncode}"
        raise RuntimeError(f"Could not save key to macOS Keychain: {detail}")


def _keychain_load() -> str | None:
    try:
        result = subprocess.run(
            [
                _KEYCHAIN_BIN,
                "find-generic-password",
                "-s",
                _KEYCHAIN_SERVICE,
                "-a",
                _KEYCHAIN_ACCOUNT,
                "-w",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    value = (result.stdout or "").strip()
    return value or None


def _keychain_delete() -> None:
    result = subprocess.run(
        [
            _KEYCHAIN_BIN,
            "delete-generic-password",
            "-s",
            _KEYCHAIN_SERVICE,
            "-a",
            _KEYCHAIN_ACCOUNT,
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode not in (0, _KEYCHAIN_ERR_ITEM_NOT_FOUND):
        detail = (result.stderr or result.stdout or "").strip() or f"exit {result.returncode}"
        raise RuntimeError(f"Could not delete key from macOS Keychain: {detail}")


def save_gemini_api_key(api_key: str) -> None:
    api_key = api_key.strip()
    if not api_key:
        raise ValueError("Gemini API key is required")
    if len(api_key) > _MAX_API_KEY_CHARS:
        raise ValueError("Gemini API key is too long")
    if _is_macos():
        _keychain_save(api_key)
        return
    encrypted = _protect(api_key.encode("utf-8"))
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    stage: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix="gemini-key-",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as output:
            stage = Path(output.name)
            output.write(encrypted)
            output.flush()
            os.fsync(output.fileno())
        stage.replace(path)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


def load_gemini_api_key() -> str | None:
    if _is_macos():
        return _keychain_load()
    path = _path()
    try:
        encrypted = path.read_bytes()
    except FileNotFoundError:
        return None
    if not encrypted:
        return None
    try:
        value = _unprotect(encrypted).decode("utf-8").strip()
    except (OSError, RuntimeError, UnicodeError):
        return None
    return value or None


def delete_gemini_api_key() -> None:
    if _is_macos():
        _keychain_delete()
        return
    _path().unlink(missing_ok=True)
