# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Whisker engine sidecar binary.

Produces a onefile whisker-engine.exe. The Avalonia shell spawns it as
`whisker-engine.exe serve --parent-pid <pid>` (see desktop/Services/EngineProcess.cs),
and desktop/build-release.ps1 expects to find it at
build/_pyinstaller-dist/whisker-engine.exe.

Run from the project root. The --distpath is NOT optional: without it PyInstaller
writes to ./dist and build-release.ps1 then fails with "Engine binary missing".

    backend/.venv/Scripts/python.exe -m PyInstaller --noconfirm \
        --distpath build/_pyinstaller-dist --workpath build/_pyinstaller-work \
        build/whisker-engine.spec

Requires frontend/dist to exist first (`cd frontend && npm run build`); this
spec hard-fails below if it is missing.
"""
import importlib.util
import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs


PROJECT_ROOT = Path(SPECPATH).parent.resolve()


# Bundle CUDA runtime DLLs from the pip-installed nvidia wheels so the
# packaged binary doesn't require a system CUDA install. transcribe.py adds
# the bundled directories to the DLL search path at startup.
_NVIDIA_SUBS = {"nvidia.cublas": "cublas", "nvidia.cudnn": "cudnn", "nvidia.cuda_nvrtc": "cuda_nvrtc"}

binaries = []
_found = {}
for wheel, sub in _NVIDIA_SUBS.items():
    try:
        got = collect_dynamic_libs(wheel)
    except Exception as e:
        got = []
        print(f"[spec] WARNING: could not collect DLLs for {wheel}: {e}")
    binaries += got
    _found[sub] = len(got)

# Fallback: walk the nvidia wheel install dirs explicitly in case
# collect_dynamic_libs misses the lib subdir layout some wheels use. Only runs
# for the subpackages that came back empty above, otherwise it would re-add the
# exact same DLLs from the exact same directory under a second dest spelling.
_empty = sorted(sub for sub, n in _found.items() if n == 0)
if _empty:
    # `nvidia` is a namespace package, so nvidia.__file__ is None and
    # Path(nvidia.__file__) raises TypeError. Use the spec's search locations.
    _spec = importlib.util.find_spec("nvidia")
    _roots = [Path(p) for p in (getattr(_spec, "submodule_search_locations", None) or [])]
    if not _roots:
        print(f"[spec] WARNING: nvidia namespace package not importable, cannot fall back for: {', '.join(_empty)}")
    for nvidia_root in _roots:
        for sub in _empty:
            lib_dir = nvidia_root / sub / "bin"
            if not lib_dir.exists():
                lib_dir = nvidia_root / sub / "lib"
            if not lib_dir.exists():
                continue
            dlls = list(lib_dir.glob("*.dll"))
            for dll in dlls:
                binaries.append((str(dll), f"nvidia/{sub}/bin"))
            _found[sub] += len(dlls)
            print(f"[spec] nvidia fallback: recovered {len(dlls)} DLLs for {sub} from {lib_dir}")

_missing = sorted(sub for sub, n in _found.items() if n == 0)
_require_cuda = os.environ.get("WHISKER_REQUIRE_CUDA", "").strip().lower() in ("1", "true", "yes")
if _missing:
    if len(_missing) == len(_NVIDIA_SUBS) and not _require_cuda:
        print(
            "[spec] WARNING: no NVIDIA CUDA wheels found; building CPU-only engine. "
            "Set WHISKER_REQUIRE_CUDA=1 to fail when CUDA DLLs are absent."
        )
    else:
        # Fail fast on partial CUDA installs or when CUDA bundling is explicitly required.
        raise SystemExit(
            f"[spec] FATAL: no CUDA DLLs found for: {', '.join(_missing)}. The packaged "
            "engine would fail to initialise the GPU at runtime. Check that the nvidia "
            "wheels are installed in the build venv:\n"
            "    backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt"
        )
else:
    print(f"[spec] CUDA DLLs bundled: {sum(_found.values())} ({', '.join(f'{k}={v}' for k, v in sorted(_found.items()))})")


datas = []
# faster-whisper + ctranslate2 ship a few data files (tokenizers, vocab).
try:
    datas += collect_data_files("ctranslate2")
except Exception:
    pass
try:
    datas += collect_data_files("faster_whisper")
except Exception:
    pass
# tiktoken / huggingface_hub assets
try:
    datas += collect_data_files("tokenizers")
except Exception:
    pass

# Alembic loads migration files dynamically by file path, so bundle the whole
# migrations directory plus alembic.ini.
datas += [(str(PROJECT_ROOT / "backend" / "migrations"), "backend/migrations")]
if (PROJECT_ROOT / "backend" / "alembic.ini").exists():
    datas += [(str(PROJECT_ROOT / "backend" / "alembic.ini"), "backend")]

# Frontend SPA bundle: the engine serves it via FastAPI StaticFiles at "/" so
# the desktop WebView (production) can load the UI from http://127.0.0.1:8765.
# main.py computes _FRONTEND_DIST = <parent of backend/>/frontend/dist, which in
# the frozen bundle resolves to _MEIPASS/frontend/dist, hence the destination.
_frontend_dist = PROJECT_ROOT / "frontend" / "dist"
if _frontend_dist.exists():
    datas += [(str(_frontend_dist), "frontend/dist")]
else:
    raise SystemExit(
        f"[spec] FATAL: {_frontend_dist} missing. Run `cd frontend && npm run build` "
        "before building the engine binary."
    )


hiddenimports = [
    "uvicorn.logging",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets.wsproto_impl",
    "uvicorn.lifespan.on",
    "uvicorn.loops.asyncio",
    # FastAPI dynamic imports
    "fastapi.staticfiles",
    "starlette.middleware.cors",
    # SQLAlchemy dialects
    "sqlalchemy.dialects.sqlite",
    "sqlalchemy.dialects.postgresql",
    # Alembic loads migration modules dynamically
    "backend.migrations.versions.0001_initial_schema",
    "backend.migrations.versions.0002_add_orgs",
    "backend.migrations.versions.0003_split_segments",
    "backend.migrations.versions.0004_add_jobs",
    "backend.migrations.versions.0005_rename_audio_to_blob",
    "backend.migrations.versions.0006_add_source_path",
    "backend.migrations.versions.0007_use_fts_helper",
    "backend.migrations.versions.0008_add_studio_sessions",
    # MCP server
    "mcp.server.fastmcp",
    # Our handlers (registered via decorator at import time)
    "backend.main",
    "backend.cli",
    "backend.transcribe",
    "backend.mcp_server",
]


a = Analysis(
    [str(PROJECT_ROOT / "backend" / "cli.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        # Cuts ~50MB of unused matplotlib/scipy bloat from transitive deps
        "matplotlib", "scipy.spatial", "scipy.io",
        "tkinter", "PIL.ImageQt",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=None,
    noarchive=False,
)


pyz = PYZ(a.pure, a.zipped_data, cipher=None)


exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="whisker-engine",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # UPX often breaks faster-whisper's bundled DLLs
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,  # Keep stdout/stderr visible to the desktop shell pipe
    icon=None,
)
