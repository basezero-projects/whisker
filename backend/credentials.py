"""User-scoped encrypted credentials for the Windows desktop app."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import tempfile

from backend import config


_KEY_FILE = "gemini-api-key.dpapi"
_ENTROPY = b"Whisker Gemini API key v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1
_MAX_API_KEY_CHARS = 512


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _blob(data: bytes) -> tuple[_DataBlob, object]:
    buffer = ctypes.create_string_buffer(data)
    value = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    return value, buffer


def _dpapi(operation: str, data: bytes) -> bytes:
    if os.name != "nt":
        raise RuntimeError("Saved API keys require Windows DPAPI")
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


def save_gemini_api_key(api_key: str) -> None:
    api_key = api_key.strip()
    if not api_key:
        raise ValueError("Gemini API key is required")
    if len(api_key) > _MAX_API_KEY_CHARS:
        raise ValueError("Gemini API key is too long")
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
    _path().unlink(missing_ok=True)
