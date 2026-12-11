# Whisker

Local video and audio transcription with a searchable SQLite library, inline audio playback, visual screenshot transcripts, Gemini media Q&A, Ask Claude, and a Claude Code MCP server. Runs as a Windows desktop app or as a self-hosted Docker web app.

## What it does

- **Local transcription**: Paste a YouTube/video URL, playlist URL, or pick a local audio/video file. Downloads via `yt-dlp` and transcribes locally with `faster-whisper` (NVIDIA CUDA when available, automatic CPU `int8` fallback otherwise).
- **Library and playback**: Full-text search (SQLite FTS5), tags, queue management, and inline audio playback synced to transcript timestamps.
- **Visual transcripts**: Optional visual mode captures screenshots at visual cues in videos and exports portable Markdown alongside matched JPEGs.
- **Whisker Studio (BYOK Gemini)**: Open a local audio/video file (up to 2 GB) or a YouTube URL and ask Gemini questions about it using your own Gemini API key, with saved sessions and timestamped notes.
- **Ask Claude**: Ask one-shot questions about any transcript from the toolbar. Shells out to the local `claude` CLI (`claude -p`), using your existing Claude login with no API key required.
- **MCP server**: Read-only stdio MCP server (`backend/mcp_server.py`) that lets Claude Code or other MCP clients list, search, and read transcripts directly from the local SQLite database.

## Architecture

- `desktop/`: Avalonia 12 + .NET 10 + Velopack Windows desktop shell hosting the UI in WebView2 and managing the Python engine sidecar via a Win32 Job Object (`KILL_ON_JOB_CLOSE`).
- `frontend/`: React 18 + Vite 5 + Tailwind CSS 4 UI, bundled into `frontend/dist/` and served by FastAPI.
- `backend/`: Python 3.11+ FastAPI engine (`faster-whisper`, `yt-dlp`, SQLAlchemy 2.0 + Alembic + SQLite FTS5), CLI (`backend.cli`), and MCP server (`backend.mcp_server`).
- `build/`: PyInstaller spec (`build/whisker-engine.spec`) for packaging the standalone `whisker-engine.exe` sidecar.
- `Dockerfile` and `docker-compose.yml`: Multi-stage self-hosted container build (React UI + FastAPI engine + worker + Postgres + MinIO).

## Prerequisites

- **Python 3.11+** (tested on 3.11 and 3.13)
- **Node.js 18+** (also required on `PATH` at runtime so `yt-dlp` can solve YouTube signatures)
- **ffmpeg** on `PATH`
- **.NET 10 SDK** (only needed for the Windows desktop shell)
- **Optional**: NVIDIA GPU + recent driver for CUDA acceleration (falls back to CPU `int8` automatically)
- **Optional**: `claude` CLI on `PATH` (for Ask Claude), Gemini API key (for Studio), and `vpk` global .NET tool (only for packaging Windows installers)

## Run in development

1. Set up the Python backend:

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
```

If you are on a CPU-only machine and want to skip downloading the NVIDIA CUDA wheels:

```powershell
python -m venv backend/.venv
(Get-Content backend/requirements.txt) -notmatch '^nvidia-' | Set-Content backend/requirements-cpu.txt
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-cpu.txt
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

## Build the Windows desktop app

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

If CUDA wheels are installed in `backend/.venv`, the spec bundles them automatically. If none are installed, it builds a CPU-only engine binary (set `WHISKER_REQUIRE_CUDA=1` to fail if CUDA wheels are missing).

3. Build the Velopack installer (requires `dotnet tool install --global vpk`):

```powershell
powershell -ExecutionPolicy Bypass -File desktop/build-release.ps1
```

This writes `Setup.exe`, `RELEASES`, and `.nupkg` artifacts to `desktop/Releases/`.

To run the Avalonia shell directly during development without packaging:

```powershell
dotnet run --project desktop/Whisker.Desktop.csproj
```

(The shell expects `whisker-engine.exe` next to its output under `Resources/engine/`, or run `desktop/build-release.ps1` once to stage it.)

## Self-host with Docker

The Docker image builds both the React UI and the FastAPI engine so you can access Whisker from any browser or phone on your network (for example over Tailscale or behind Cloudflare Access).

```bash
cp .env.example .env
docker compose up --build
```

Open `http://localhost:8765`.

- **CPU mode (default in `.env.example`)**: `WHISPER_DEVICE=cpu`, `WHISPER_COMPUTE=int8`.
- **NVIDIA GPU mode**: Set `WHISPER_DEVICE=cuda` and `WHISPER_COMPUTE=float16` in `.env`, uncomment the `deploy.resources` GPU block in `docker-compose.yml`, and run on a host with the NVIDIA Container Toolkit.
- **Model baking**: `docker-compose.yml` passes `BAKE_MODEL=0` so weights download on first transcription. Build directly with `docker build --build-arg BAKE_MODEL=1 -t whisker .` to bake `faster-whisper-large-v3` into the image.

## Storage and configuration

On Windows desktop, all local data lives under `%APPDATA%\whisker\`:

- `transcripts.db`: SQLite database (WAL mode, FTS5 full-text index)
- `audio/`: Cached audio files for inline playback
- `settings.json`: Selected Whisper model, compute device, and UI preferences
- `credentials.json`: DPAPI-encrypted Gemini API key (Windows only; you can also set `GEMINI_API_KEY` in the environment)

Key environment variables (see `.env.example` for the full list):

- `WHISPER_MODEL` (default `large-v3`), `WHISPER_DEVICE` (`cuda` or `cpu`), `WHISPER_COMPUTE` (`float16` or `int8`)
- `WHISKER_DATA_DIR`: Override the SQLite/audio data directory
- `WHISKER_HOST` (default `127.0.0.1`) and `WHISKER_PORT` (default `8765`)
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
