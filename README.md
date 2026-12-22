<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/logo-light.svg">
  <img alt="Whisker" src="docs/assets/logo-dark.svg" width="280">
</picture>

<br/>

[![CI](https://github.com/basezero-projects/whisker/actions/workflows/ci.yml/badge.svg)](https://github.com/basezero-projects/whisker/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/basezero-projects/whisker?color=d4af37)](https://github.com/basezero-projects/whisker/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-22c55e)](LICENSE)
![Platforms](https://img.shields.io/badge/Windows%20%7C%20macOS-.NET%2010%20%2B%20Avalonia-0ea5e9)
![Docker](https://img.shields.io/badge/Docker-Self--Hosted-2563eb)
![Local transcription](https://img.shields.io/badge/Transcription-Metal%20%7C%20CUDA%20%7C%20CPU-f97316)

<p>
  <a href="#download">Download</a> &middot;
  <a href="#features">Features</a> &middot;
  <a href="#run-in-development">Quick Start</a> &middot;
  <a href="#build-from-source">Build</a> &middot;
  <a href="#self-host-with-docker">Docker</a> &middot;
  <a href="#claude-code-mcp-server">MCP Server</a>
</p>

</div>

Transcribe videos from YouTube, TikTok, Instagram, Facebook, X, Twitch, or any other site supported by `yt-dlp` (plus playlists and local audio/video files) on your own hardware, search everything instantly in a local SQLite library, and query your transcripts from Claude Code or Gemini without paying per-minute cloud transcription fees. Runs as a Windows or macOS desktop app with automatic updates, or as a self-hosted Docker web app.

<p align="center">
  <img src="docs/assets/screenshot.png" alt="Whisker desktop interface showing the searchable transcript history, tag filters, action toolbar, and timestamped transcript reader" width="100%" />
</p>

## Download

Grab the latest prebuilt desktop installer from [GitHub Releases](https://github.com/basezero-projects/whisker/releases/latest):

| Platform | Download | Notes |
| :--- | :--- | :--- |
| **Windows (x64)** | `Whisker-win-Setup.exe` | Includes CUDA runtime for NVIDIA GPUs and falls back to CPU `int8` automatically. |
| **macOS (Apple Silicon)** | `Whisker-osx-Portable.zip` or the disk image when available | Drag Whisker into Applications. Choose a model and device in Settings. Older releases may include a .pkg instead. |

**Runtime prerequisites on your machine:** `ffmpeg` and `node` on `PATH` (for media handling and `yt-dlp` video extraction).

**Automatic updates:** Installed desktop builds check GitHub Releases automatically in the background, pre-download new versions quietly, and show an **Update now** button in the title bar so you never have to re-download installers by hand. You can also trigger a manual check anytime under **Settings -> Updates**.

## Features

| Feature | Details |
| :--- | :--- |
| **Local transcription** | Paste a link from YouTube, TikTok, Instagram, Facebook, X, Twitch, or any other `yt-dlp`-supported site, a playlist URL, or pick a local audio/video file. Whisker downloads media via `yt-dlp` and runs transcription on your computer. |
| **Library and playback** | SQLite + FTS5 full-text search across titles and transcript bodies, custom tags, auto-tag rules, queue management, and inline audio playback synced to timestamps. |
| **Visual transcripts** | Optional visual mode extracts matched keyframe screenshots at visual cues in videos and exports portable Markdown alongside JPEGs. |
| **Whisker Studio (BYOK Gemini)** | Open a local audio/video file (up to 2 GB) or a YouTube link and ask Gemini questions about it using your own Gemini API key, with saved sessions and timestamped notes. |
| **Claude Code MCP server** | Read-only stdio MCP server (`backend/mcp_server.py`) so Claude Code or any MCP client can list, search, and read transcripts from the same SQLite database while the app is open. |

## Local models and devices

On Apple Silicon with MLX and Metal, Whisker 0.21.0 starts with **Cohere Transcribe 2 Nano** and **Auto · Apple GPU (Metal)**. Existing model and device choices stay in place. Choose a model under **Settings** and use **Download now** to prepare it for offline use. The app downloads the weights on first use if needed.

| Model | Approximate download | When to use it |
| :--- | :--- | :--- |
| [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano) | 0.9 GB | Everyday transcription on the Apple GPU with MLX BF16 |
| [Cohere Transcribe 2](https://huggingface.co/CohereLabs/cohere-transcribe-2.0) | 2.6 GB | Try this larger model for difficult speech. Whisker uses 8-bit MLX weights. |
| Whisper Turbo | 1.6 GB | Broader language support, CPU use or systems without MLX |

Both Cohere models detect speech in Arabic, Dutch, English, French, German, Greek, Italian, Japanese, Korean, Mandarin Chinese, Polish, Portuguese, Spanish and Vietnamese. Whisker splits long files at quiet points and uses word timing to create seekable transcript segments.

Choose Whisper for other languages or to enable the CPU option. Auto uses [experimental Metal support in CTranslate2](https://github.com/OpenNMT/CTranslate2/releases/tag/v4.9.0) for Whisper on supported Macs, CUDA on supported NVIDIA systems and Int8 on CPU-only systems. MLX requires a compatible Apple Silicon build and macOS 15 or newer. The minimum system version can also depend on the MLX wheel used during packaging.

## Architecture

```mermaid
flowchart LR
    UI["Avalonia 12 Desktop Shell (.NET 10)<br/>or Browser / Phone (Docker)"]
    API["FastAPI Engine (Python 3.11+)<br/>React 18 + Vite UI"]
    W["MLX Audio (Metal) or faster-whisper (Metal / CUDA / CPU)<br/>+ yt-dlp + ffmpeg"]
    DB[("SQLite WAL + FTS5")]
    AI["Studio (BYOK Gemini)"]
    MCP["MCP Server (stdio)<br/>Claude Code / MCP Clients"]

    UI <--> API
    API --> W
    API <--> DB
    API --> AI
    MCP --> DB
```

- `desktop/`: Avalonia 12 + .NET 10 + Velopack desktop shell (Windows and macOS) hosting the UI in WebView2 / WKWebView and managing the Python engine sidecar.
- `frontend/`: React 18 + Vite 6 + Tailwind CSS 4 UI, bundled into `frontend/dist/` and served by FastAPI.
- `backend/`: Python 3.11+ FastAPI engine (`mlx-audio` on supported Macs, `faster-whisper`, `yt-dlp`, SQLAlchemy 2.0 + Alembic + SQLite FTS5), CLI (`backend.cli`), and MCP server (`backend.mcp_server`).
- `build/`: PyInstaller spec (`build/whisker-engine.spec`) for packaging the standalone `whisker-engine.exe` sidecar.
- `Dockerfile` and `docker-compose.yml`: Single-container self-hosted build (React UI + FastAPI engine + SQLite with persistent volumes).

## Prerequisites

- **Python 3.11+** (tested on 3.11 and 3.13)
- **Node.js 18+** (also required on `PATH` at runtime so `yt-dlp` can solve YouTube signatures)
- **ffmpeg** on `PATH`
- **.NET 10 SDK** (needed for the desktop shell)
- **Optional**: NVIDIA GPU + recent driver for CUDA acceleration (falls back to CPU `int8` automatically)
- **Optional**: Gemini API key (for Studio), and `vpk` global .NET tool (only for packaging desktop installers)

## Run in development

1. Set up the Python backend (add `-r backend/requirements-dev.txt` for tests and PyInstaller builds):

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt
```

If you are on a CPU-only machine and want to skip downloading the NVIDIA CUDA wheels:

```powershell
python -m venv backend/.venv
(Get-Content backend/requirements.txt) -notmatch '^nvidia-' | Set-Content backend/requirements-cpu.txt
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-cpu.txt -r backend/requirements-dev.txt
```

2. Install frontend dependencies:

```powershell
cd frontend
npm install
cd ..
```

3. Start the backend and frontend dev servers in two terminals:

```powershell
# Terminal 1: FastAPI engine on http://127.0.0.1:8765
backend/.venv/Scripts/python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8765 --reload

# Terminal 2: Vite dev server on http://localhost:5173 (proxies /api to :8765)
cd frontend
npm run dev
```

Open `http://localhost:5173` in a browser, or run the Avalonia desktop shell against the built frontend and sidecar.

## Build from source

### Windows (`win-x64`)

1. Build the frontend bundle:

```powershell
cd frontend
npm run build
cd ..
```

2. Package the Python engine sidecar (`--distpath` is required):

```powershell
backend/.venv/Scripts/python.exe -m PyInstaller --noconfirm `
  --distpath build/_pyinstaller-dist `
  --workpath build/_pyinstaller-work `
  build/whisker-engine.spec
```

On Windows and Linux, if CUDA wheels are installed in `backend/.venv`, the spec bundles them automatically. If none are installed, it builds a CPU-only engine binary (set `WHISKER_REQUIRE_CUDA=1` to fail if CUDA wheels are missing).

3. Build the Velopack installer (requires `dotnet tool install --global vpk`):

```powershell
powershell -ExecutionPolicy Bypass -File desktop/build-release.ps1
```

This writes `Setup.exe`, `RELEASES`, and `.nupkg` artifacts to `desktop/Releases/`.

To run the Avalonia shell directly during development without packaging:

```powershell
dotnet run --project desktop/Whisker.Desktop.csproj
```

The shell expects `whisker-engine.exe` under `Resources/engine/` next to its build output (or run `desktop/build-release.ps1` once to stage it).

### macOS (`osx-arm64`)

1. Install Python deps (NVIDIA CUDA wheels are skipped automatically on macOS), build the frontend, and package the engine:

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt -r backend/requirements-dev.txt
(cd frontend && npm ci && npm run build)
backend/.venv/bin/python -m PyInstaller --noconfirm \
  --distpath build/_pyinstaller-dist \
  --workpath build/_pyinstaller-work \
  build/whisker-engine.spec
```

2. Package the macOS `.pkg` and `-Portable.zip` locally with Velopack (`dotnet tool install --global vpk --version 0.0.1298`). The build uses Swift from the Xcode Command Line Tools and `iconutil` to render the Mac icon from `frontend/public/favicon.svg`.

```bash
bash desktop/build-release-macos.sh
```

### Signing desktop builds

Use `-PrepareOnly` on Windows or `--prepare-only` on macOS to stop before packaging. Windows stages the shell and engine under `desktop/publish/`. On Mac the app is `desktop/publish-macos/Whisker.app`, with the engine under `Contents/Resources/engine/`.

Official signing runs manually in a private Azure DevOps project against a reviewed commit on `main`. The Windows PC uses Microsoft Artifact Signing. The MacBook uses Developer ID and Apple notarization for the app and disk image. Local development builds need no signing credentials. GitHub Actions is disabled. Publishing a GitHub release is a separate manual step.

## Self-host with Docker

The Docker image bundles both the React UI and the FastAPI engine into a single container backed by SQLite and persistent named volumes (`whisker_data` for `/data` and `whisker_models` for `/models`). You can run it from a fresh clone with zero extra configuration and access it from any browser or phone on your network (for example over Tailscale or behind Cloudflare Access):

```bash
docker compose up --build
```

Open `http://localhost:8765`.

- **CPU mode (default)**: Runs `large-v3-turbo` on CPU `int8` out of the box, bound to `127.0.0.1:8765`. Copy `.env.example` to `.env` if you want to override defaults.
- **NVIDIA GPU mode**: Set `WHISPER_DEVICE=cuda` and `WHISPER_COMPUTE=int8_float16` (or `float16`) in `.env`, uncomment the `deploy.resources` GPU block in `docker-compose.yml`, and run on a host with the NVIDIA Container Toolkit.
- **Model baking**: `docker-compose.yml` passes `BAKE_MODEL=0` so weights download into the persistent `whisker_models` volume on first transcription. Build directly with `docker build --build-arg BAKE_MODEL=1 -t whisker .` to bake the configured model into the image.

## Storage and configuration

On Windows desktop, all local data lives under `%APPDATA%\whisker\` (on macOS: `~/Library/Application Support/whisker/`; on Linux: `~/.local/share/whisker/`):

- `transcripts.db`: SQLite database (WAL mode, FTS5 full-text index)
- `models/`: Local transcription model cache (overridable via `WHISPER_MODEL_DIR`)
- `audio/`: Cached audio files for inline playback
- `visuals/`: Extracted screenshots for visual transcripts
- `settings.json`: Selected transcription model, compute device, and UI preferences
- `credentials.json`: DPAPI-encrypted Gemini API key on Windows; macOS stores the key in macOS Keychain (`GEMINI_API_KEY` env var also works everywhere)

Key environment variables (see `.env.example` for the full list):

- `WHISPER_MODEL` (default `large-v3-turbo`), `WHISPER_DEVICE` (`auto`, `cuda`, or `cpu`), `WHISPER_COMPUTE` (`int8_float16`, `float16`, or `int8`)
- `WHISKER_DATA_DIR`: Override the SQLite and cache data directory (Docker uses `/data`)
- `WHISPER_MODEL_DIR`: Override the transcription model cache directory (Docker uses `/models`)
- `WHISKER_PORT` (default `8765`)
- `GEMINI_API_KEY`: Optional fallback key for Whisker Studio

## Claude Code MCP server

Whisker includes a read-only stdio MCP server exposing four tools: `list_transcripts`, `search_transcripts`, `get_transcript`, and `get_stats`.

Add it to `~/.claude.json` (replace `<path-to-whisker>` with your local checkout):

```json
{
  "mcpServers": {
    "whisker": {
      "command": "<path-to-whisker>/backend/.venv/Scripts/python.exe",
      "args": ["-m", "backend.mcp_server"],
      "cwd": "<path-to-whisker>"
    }
  }
}
```

Restart Claude Code after editing `~/.claude.json`. Both the desktop app and the MCP server can stay open at the same time (SQLite WAL mode).

## Running tests

```powershell
# Backend tests
backend/.venv/Scripts/python.exe -m pytest backend/tests

# Frontend typecheck and build
cd frontend
npm run build
cd ..

# Desktop shell build
dotnet build desktop/Whisker.Desktop.csproj
```

## License

MIT. See [LICENSE](LICENSE).
