# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Whisker engine sidecar (--onedir).

Produces a directory bundle under build/_pyinstaller-dist/whisker-engine/
containing whisker-engine(.exe) and _internal/. The Avalonia shell spawns it as
`whisker-engine serve --host 127.0.0.1 --port <port> --parent-pid <pid> --watch-stdin`
(see desktop/Services/EngineProcess.cs), and the release build scripts copy the
entire directory into Resources/engine/ under the Windows publish directory
or the Mac app bundle’s Contents directory.

Run from the project root. The --distpath is NOT optional: without it PyInstaller
writes to ./dist and the release scripts fail with "Engine binary missing".

    backend/.venv/Scripts/python.exe -m PyInstaller --noconfirm \
        --distpath build/_pyinstaller-dist --workpath build/_pyinstaller-work \
        build/whisker-engine.spec

Requires frontend/dist to exist first (`cd frontend && npm run build`); this
spec hard-fails below if it is missing.
"""
import importlib.util
import os
import platform
import sys
from pathlib import Path
from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)


PROJECT_ROOT = Path(SPECPATH).parent.resolve()
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _keep_cuda_dll(filename: str) -> bool:
    low = filename.lower()
    if low.endswith(".alt.dll") or low.startswith("nvblas"):
        return False
    return True


def _is_native_library(filename: str) -> bool:
    low = filename.lower()
    return low.endswith((".dll", ".so", ".dylib")) or ".so." in low


# Bundle CUDA runtime DLLs from the pip-installed nvidia wheels so the
# packaged engine doesn't require a system CUDA install. CTranslate2 only uses
# cublas + cudnn (cuda_nvrtc is unused and adds ~178 MB). transcribe.py adds
# the bundled directories to the DLL search path at startup.
_NVIDIA_SUBS = {"nvidia.cublas": "cublas", "nvidia.cudnn": "cudnn"}

binaries = []
_found = {}
for wheel, sub in _NVIDIA_SUBS.items():
    try:
        raw = collect_dynamic_libs(wheel)
        got = [item for item in raw if _keep_cuda_dll(Path(item[0]).name)]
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
            dlls = [dll for dll in lib_dir.glob("*.dll") if _keep_cuda_dll(dll.name)]
            for dll in dlls:
                binaries.append((str(dll), f"nvidia/{sub}/bin"))
            _found[sub] += len(dlls)
            print(f"[spec] nvidia fallback: recovered {len(dlls)} DLLs for {sub} from {lib_dir}")

_missing = sorted(sub for sub, n in _found.items() if n == 0)
_require_cuda = os.environ.get("WHISKER_REQUIRE_CUDA", "").strip().lower() in ("1", "true", "yes")
if _missing:
    if len(_missing) == len(_NVIDIA_SUBS) and not _require_cuda:
        print(
            "[spec] WARNING: no NVIDIA CUDA wheels found; building without CUDA. "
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
# Filter native libraries out of ctranslate2 data files so ctranslate2.dll
# (57 MB) is not duplicated alongside binaries.
try:
    datas += [
        item for item in collect_data_files("ctranslate2")
        if not _is_native_library(Path(item[0]).name)
    ]
except Exception:
    pass

# Fail fast if faster_whisper assets (Silero VAD ONNX, etc.) cannot be collected.
datas += collect_data_files("faster_whisper")

# tiktoken / huggingface_hub assets
try:
    datas += collect_data_files("tokenizers")
except Exception:
    pass

# Alembic loads migration files dynamically by file path, so bundle only .py
# files under backend/migrations (excluding __pycache__) plus alembic.ini.
_migrations_root = PROJECT_ROOT / "backend" / "migrations"
for _py_file in sorted(_migrations_root.rglob("*.py")):
    if "__pycache__" in _py_file.parts:
        continue
    _rel_dir = _py_file.relative_to(_migrations_root).parent
    _dest_dir = (Path("backend/migrations") / _rel_dir).as_posix()
    datas.append((str(_py_file), _dest_dir))
if (PROJECT_ROOT / "backend" / "alembic.ini").exists():
    datas += [(str(PROJECT_ROOT / "backend" / "alembic.ini"), "backend")]

# Frontend SPA bundle: the engine serves it via FastAPI StaticFiles at "/" so
# the desktop WebView (production) can load the UI from the local loopback port.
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
    "uvicorn.protocols.websockets.websockets_impl",
    "uvicorn.lifespan.on",
    "uvicorn.loops.asyncio",
    # FastAPI dynamic imports
    "fastapi.staticfiles",
    "starlette.middleware.cors",
    # SQLAlchemy dialect
    "sqlalchemy.dialects.sqlite",
    # Alembic loads migration modules dynamically
    *collect_submodules("backend.migrations.versions"),
    # MCP server
    "mcp.server.fastmcp",
    # Our handlers (registered via decorator at import time)
    "backend.main",
    "backend.cli",
    "backend.transcribe",
    "backend.mcp_server",
]


module_collection_mode = {}
# MLX loads its Metal kernels from the directory next to libmlx.
if sys.platform == "darwin" and platform.machine() == "arm64" and int(platform.release().split(".")[0]) >= 24:
    import mlx.core
    metal = Path(mlx.core.__file__).parent / "lib" / "mlx.metallib"
    datas.append((str(metal), "mlx/lib"))
    # Native MLX imports two Python helpers at initialization. MLX Audio
    # discovers model families by scanning directories on disk.
    hiddenimports += ["mlx._reprlib_fix", "mlx.__array_api_info", "mlx_audio.stt.models.cohere_asr_v2"]
    module_collection_mode["mlx_audio.stt.models.cohere_asr_v2"] = "py"


a = Analysis(
    [str(PROJECT_ROOT / "backend" / "cli.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    module_collection_mode=module_collection_mode,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        # Cuts unused transitive bloat from the desktop bundle
        # The MLX Cohere loader uses tokenizers and NumPy directly.
        "transformers",
        "scipy",
        "matplotlib",
        "tkinter",
        "PIL.ImageQt",
        "pytest",
        "_pytest",
        "boto3",
        "botocore",
        "psycopg",
        "psycopg_binary",
        "setuptools",
        "procrastinate",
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
    [],
    exclude_binaries=True,
    name="whisker-engine",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # UPX often breaks faster-whisper's bundled DLLs
    console=True,  # Keep stdout/stderr visible to the desktop shell pipe
    icon=None,
)


coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="whisker-engine",
)
