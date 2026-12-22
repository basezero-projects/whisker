# Changelog

## [0.21.3] - 2026-12-22

### Changed
- **Desktop installation**. The Windows installer and app can now carry verified publisher signatures. On Apple Silicon, signed builds use a notarized disk image. Drag Whisker to Applications to install it. The app keeps its transcription engine in Contents/Resources so macOS can verify the bundle.

## [0.21.2] - 2026-12-22

### Security
- **Transcript downloads**. Download > PDF (.pdf) still includes timestamps when available and page numbers on every page. Whisker now uses jsPDF 4.2.1 for PDF exports and Vite 6.4.6 to build the interface. These updates and the refreshed dependency lockfile resolve the 12 findings reported by npm.

## [0.21.1] - 2026-12-21

### Fixed
- **Mac app name**. The application menu now says Whisker and includes About Whisker and Settings. About shows the installed version and app icon.
- **Mac app icon**. The Dock and Finder show the white Whisker mark on a charcoal tile. The Mac build renders the shared vector logo at each icon size.
- **One Mac title bar**. History sits beside the native window controls. The logo, queue, Studio, Settings, updates and keyboard shortcuts share the same row. Drag empty space to move the window or double-click to zoom.

## [0.21.0] - 2026-12-21

### Added
- Whisker now uses the Apple GPU automatically on supported Macs. Settings shows the device and precision for each model.
- Cohere Transcribe 2 Nano is the default on Apple Silicon with MLX. The larger Transcribe 2 model is also available. Both run locally in 14 languages and split long recordings at quiet points. Existing selections stay in place.

### Changed
- Whisper can run on Metal using Float16. Select a Whisper model to use more languages or switch to CPU.

### Fixed
- Whisper no longer carries text from one window into the next, which could cause repeated passages. Whisker also keeps Whisper timestamps within the recording.

## [0.20.2] - 2026-12-21

### Fixed
- **Mac transcription**. Starting a transcription no longer sends Python’s background process arguments to Whisker’s command line. The packaged engine handles the multiprocessing resource tracker before parsing commands and releases its semaphores when a Mac worker exits.
- **Engine help and errors**. The packaged engine displays help and invalid argument messages again. It includes Pygments for Typer’s formatting, and the Mac build checks that help opens before packaging.
- **Whisker in Finder**. The Mac app now declares its executable, app type, icon and version in the bundle so Finder can show the Whisker icon and the correct version in Get Info.

## [0.20.1] - 2026-12-11

### Removed
- **Removed Ask Claude feature and token badge**: Deleted `backend/claude.py`, `/api/claude/status`, `/api/transcripts/{tid}/ask`, `/api/claude/usage`, `db.log_claude_request`, `db.get_claude_usage_summary`, `AskClaudePanel.tsx`, `TokenUsageBadge.tsx`, `frontend/src/lib/claude.ts`, and the Ask Claude button from `DetailToolbar.tsx` and `README.md`. The Claude Code MCP server (`backend/mcp_server.py`) remains intact.

### Fixed
- **Velopack delta mode enum in release scripts**: Changed `--delta normal` to `--delta BestSize` in `desktop/build-release.ps1`, `desktop/build-release-macos.sh`, and `.github/workflows/release.yml` to match `vpk 0.0.1298`'s `DeltaMode` enum (`BestSize`, `BestSpeed`, `None`).

## [0.20.0] - 2026-12-11

### Removed
- **Stripped unused SaaS, Postgres, S3, and gateway leftovers**: Removed `backend/auth.py` (`HmacMiddleware`), `/api/internal/*` routes, `_post_usage_event`, `backend/jobqueue/procrastinate.py`, `backend/blob/s3.py`, `backend/search/pg_fts.py`, `scripts/postgres-init/`, and unused `boto3`/`procrastinate`/`psycopg` dependencies. Split dev/build dependencies (`pytest`, `pytest-asyncio`, `pyinstaller`) into `backend/requirements-dev.txt`. Whisker now runs on one unified SQLite + local-storage backend across Windows, macOS, and Docker.

### Changed
- **Single-container self-hosted Docker stack**: Replaced the multi-service Postgres/MinIO/worker `docker-compose.yml` with a single `whisker` service backed by SQLite and persistent named volumes (`whisker_data`, `whisker_models`), non-root `USER whisker`, `/api/about` `HEALTHCHECK`, Linux pip CUDA `ldconfig` registration, and `faster_whisper.download_model` model baking loaded via `WHISPER_MODEL_DIR`. Added a `backend-linux` (`ubuntu-latest`) pytest job in `.github/workflows/ci.yml`.
- **Faster transcript library loading**: Optimized `db.list_transcripts()` with `selectinload(Transcript.tags)` and deferred body columns (2 SQL queries instead of 201), and removed unused `word_timestamps=True` overhead in `transcribe.py`.

### Fixed
- **Visual transcripts, Gemini Studio cleanup, and settings defaults**: Made `visual_export.py` manifest writes atomic with per-transcript `RLock` + `_deleting` guards, switched `scene_candidates` to keyframe-only scanning (`skip_frame = "NONKEY"`), fixed seek `stream.start_time` offsets, rounded JPEG dimensions to even integers, included final-bucket `ts == duration`, and shut down `_executor` on exit. Shielded `gemini_media.py` cancel cleanup with `anyio.CancelScope(shield=True)`, forwarded `422`/`504` statuses, unified upload extension allowlists, moved Keychain reads off the event loop in `ask_media`, added `shutil.copy2` fallback on `studio_media.py` hardlink errors, added `_preload_lock` around `/api/model-preload`, and fixed `Settings.load()` first-run defaults and env overrides.

## [0.19.3] - 2026-12-11

### Changed
- **Switched desktop engine packaging from `--onefile` to `--onedir` and trimmed bloat**: `build/whisker-engine.spec` now produces a `--onedir` bundle (`COLLECT`) instead of unpacking 2.16 GB into `%TEMP%\_MEI*` on every transcription and leaking 2.16 GB on close. Re-enabled Velopack `--delta normal` in `desktop/build-release.ps1`, `desktop/build-release-macos.sh`, and `.github/workflows/release.yml`, dropped unused `nvidia.cuda_nvrtc` / duplicate `ctranslate2.dll` / AWS `boto3` / `pytest` / `psycopg` bloat from the sidecar, and removed unused `CommunityToolkit.Mvvm` from `Whisker.Desktop.csproj`.

### Added
- **Single-instance guard, ephemeral port, and startup nonce**: `desktop/Program.cs` enforces one running desktop instance per OS (named `Mutex` on Windows, exclusive `.instance.lock` on macOS/Linux). `EngineProcess.cs` binds an ephemeral free loopback port, verifies a per-launch `WHISKER_INSTANCE_NONCE` on `/api/about`, logs stdout/stderr to `engine.log`, and uses `--watch-stdin` for instant parent-death shutdown across Windows and macOS.
- **Live per-segment transcription progress**: `backend/transcribe.py` and `backend/cli.py` now stream throttled `progress` events from `transcribe-file-worker` into `db.set_progress`, fixing the previously dead progress bar.
- **macOS `Info.plist` and error recovery UI**: Added `desktop/Info.plist` (`dev.syvr.whisker`), pinned `vpk --version 0.0.1298` and added version-parity + dual-platform publish guards in `.github/workflows/release.yml`, and added Retry and Close buttons on `MainWindow.axaml`'s startup error screen.

### Fixed
- **Desktop shell WebView and updater races**: Hardened `UpdateService.cs` synchronization (all state under `_stateLock`, `StateChanged` outside lock, `WaitExitThenApplyUpdates` + graceful UI-thread close so failed updates never brick the engine), moved Windows WebView2 `UserDataFolder` out of Velopack's `current\` folder, gated `FocusSink` to Windows minimize-restore only, added `NewWindowRequested` and `NavigationStarted` handlers so external links open in the default browser and file drops cannot hijack the UI, awaited `InvokeScript`, and wired `window`/`set-title`.

## [0.19.2] - 2026-12-11

### Fixed
- **Reading mode crash and edit-switch data overwrite**: Fixed the React Rules of Hooks crash in `TranscriptView.tsx`, wrapped the app in an `ErrorBoundary`, keyed `EditView`/`AudioPlayer`/`PhaseIndicator` by transcript ID, and reset editing state when switching transcripts so edits can never overwrite another transcript.
- **Broken textarea refs and unsanitized source links**: Wrapped `Textarea` in `React.forwardRef` so auto-resize and keyboard focus work in `UrlBar`, `EditView`, `AskClaudePanel`, and `MediaAskPanel`. Added `http`/`https` protocol checks before rendering `<a href>` source links and validated single-URL input in `UrlBar`.
- **Background leaks, audio controls, and fetch races**: Fixed the permanent 1 Hz re-render leak in `ModelLoadBanner` and re-armed it on Settings "Download now"; removed the unconditional `getUserMedia` mic prompt and fixed reverting to "System default" in `AudioOutputPicker`; stabilized `AudioPlayer` callback refs and scrub cleanup; removed the 60s `TokenUsageBadge` poll and 15s idle `useTranscripts` poll; added `AbortController` guards to transcript selection, FTS search, visual polling, and Ask Claude; fixed `useStudioLibrary` impure state updaters and stuck loading states; fixed duplicate blur saves in `EditableTitle`; fixed naive-UTC `relativeTime` offsets; synced `TagPicker` and sidebar refreshes; guarded modal shortcuts, drawer focus, and `TitleBar` non-left drag clicks; and replaced `dangerouslySetInnerHTML` in `HistoryItem`.
- **UI copy and bundle size**: Lazy-loaded `jsPDF` on PDF export and stubbed its unused HTML-rendering dependencies (`html2canvas`, `canvg`, `dompurify`), cutting the initial frontend JS bundle from 778 KB to 426 KB (126 KB gzip). Made API key storage hints OS-aware (macOS Keychain vs Windows encrypted storage) and cleaned remaining UI copy and dashes.

## [0.19.1] - 2026-12-11

### Security
- **Hardened Ask Claude against command and prompt injection**: `AskClaudeRequest.model` is now strictly validated against the model allowlist, `backend/claude.py` runs the resolved `claude` executable with `shell=False`, and `--dangerously-skip-permissions` was replaced with `--tools ""` and `--no-session-persistence` so untrusted video transcripts cannot invoke Claude Code tools.
- **Protected all `/api/*` routes from DNS rebinding, CSRF, and symlink file-read bypasses**: Replaced media-only middleware with `protect_api_routes` covering every `/api/*` endpoint (except `/api/about`), strictly parsing `Host` (rejecting `@`/userinfo), blocking `Sec-Fetch-Site: cross-site`, defaulting `backend.cli serve` to `127.0.0.1`, disabling `/api/transcribe-file` in network server mode, resolving symlinks before checking file extensions, and validating `http`/`https` schemes on transcription and playlist endpoints.
- **Restricted `yt-dlp` browser cookie fallback to YouTube**: `_needs_cookie_fallback` now refuses to extract or send browser/file cookies to non-YouTube hosts, and `visual_export.py` reuses the shared fallback helper instead of duplicating it.

### Fixed
- **Local-file retranscription (single and batch)**: `POST /api/transcribe-file` now saves `source_path` immediately before enqueueing, and `POST /api/transcripts/retranscribe-errored` dispatches `transcribe.file` vs `transcribe.url` and clears visuals properly.
- **Audio cache cleanup safety on Windows**: `backend/cleanup.py` now compares normalized case-insensitive paths and aborts without deleting anything if a referenced blob key cannot be resolved.
- **MCP server connection leaks and search**: `backend/mcp_server.py` now closes SQLite connections via `contextlib.closing()`, opens in read-only URI mode with `busy_timeout=5000` resolved from `DATABASE_URL` (without creating empty DB files), uses FTS5 with escaped `LIKE` fallback, and reads segments from the `segments` table.
- **SQLite concurrency, atomic job claiming, and event-driven queue**: Added `PRAGMA busy_timeout=15000` and `PRAGMA synchronous=NORMAL`, replaced check-then-update job claiming with atomic `UPDATE ... RETURNING`, replaced 250ms idle SQLite polling in `inproc.py` with an `asyncio.Event`, moved transcript error marking to final job failure (stopping retry-vs-error races), cancelled queued jobs on delete/retranscribe, made `create_tag` and `Settings.save()` atomic, fixed naive-UTC comparison in `get_claude_usage_summary()`, and fixed lowercase `anthropic cloud` correction in `vocab.py`.

## [0.19.0] - 2026-12-11

### Added
- **macOS desktop port (`osx-arm64`)**: Added native macOS support across backend, desktop shell, CI, and release packaging. Saved Gemini API keys now use macOS Keychain via `/usr/bin/security` (Windows keeps DPAPI), app data lives under `~/Library/Application Support/whisker`, `backend/requirements.txt` skips NVIDIA CUDA wheels on macOS via `sys_platform != "darwin"`, the Avalonia shell switches to native macOS window chrome (hiding custom Windows min/max/close buttons in `TitleBar`), and `desktop/build-release-macos.sh` builds Apple Silicon Velopack `.pkg` and `-Portable.zip` packs with generated `.icns` icons.
- **Wireless auto-updater UI (Velopack over GitHub Releases)**: Added a SimSweep-style automatic update flow for installed Windows and macOS apps. `UpdateService` checks GitHub Releases 3 seconds after startup and every 4 hours, pre-downloads new releases silently in the background, and pushes live progress to the React UI over the WebView bridge. When an update is available, a gold `Update now · vX.Y.Z` button appears in the title bar (showing `Getting update N%...` if clicked while still downloading, then stopping the Python engine cleanly and restarting into the new build). Settings also includes a new **Updates** section showing the current version and a manual **Check for updates** button.
- **Automated Windows and macOS GitHub Release workflow**: Added `.github/workflows/release.yml` (triggered on `v*.*.*` tags or manual dispatch) to build and publish both `win-x64` (`Whisker-win-Setup.exe` + `releases.win.json`) and `osx-arm64` (`Whisker-osx.pkg` + `Whisker-osx-Portable.zip` + `releases.osx.json`) to the same GitHub Release, plus a new `macos` CI job in `.github/workflows/ci.yml` and a top-level **Download** section in `README.md`.

### Fixed
- **macOS release artifact upload and publish step in `.github/workflows/release.yml`**: Replaced bash 4 `mapfile` with a bash 3.2-compatible `while read` loop for macOS runners, passed `--repo` explicitly in the `publish` job so `gh release edit` works without a checkout step, and added a `platforms` selector (`all`, `windows`, `macos`) to manual `workflow_dispatch` runs.

### Changed
- **Windows Velopack release channel**: Changed `desktop/build-release.ps1` default channel from `stable` to `win` (`releases.win.json`) so Windows and macOS (`osx` / `releases.osx.json`) share one GitHub Release without colliding and match Velopack's default platform channels automatically.

## [0.18.3] - 2026-12-11

### Fixed
- **Pinned `mcp>=1.27.0,<2` in `backend/requirements.txt`**: Fresh Python installs were pulling `mcp` 2.x, which removed `mcp.server.fastmcp` and broke `backend/mcp_server.py`. Pinning `<2` keeps fresh installs and GitHub Actions CI on the compatible `mcp` 1.x SDK.

## [0.18.2] - 2026-12-11

### Changed
- **Clarified supported video sites in README**: Updated the README intro and feature table to call out YouTube, TikTok, Instagram, Facebook, X, Twitch, and any other `yt-dlp`-supported site alongside playlists and local audio/video files.

## [0.18.1] - 2026-12-11

### Added
- **README visuals and navigation**: Added dark/light theme-aware Whisker SVG logo lockups (`docs/assets/logo-dark.svg`, `docs/assets/logo-light.svg`), centered status and stack badges, quick-jump section links, an app interface screenshot (`docs/assets/screenshot.png`), a feature summary table, and a Mermaid architecture diagram in `README.md`.

### Fixed
- **Backend tests and fresh-clone startup without `frontend/dist`**: `backend/main.py` now skips mounting `StaticFiles` when `frontend/dist` has not been built yet, `backend/tests/test_migrations.py` invokes Alembic with `sys.executable` instead of a hardcoded Windows `.venv` path, and `backend/tests/test_database.py` compares parsed SQLAlchemy URLs via `make_url` so newer SQLAlchemy versions pass on Windows CI.

## [0.18.0] - 2026-12-11

### Added
- **Open-source release preparation**: Added MIT `LICENSE`, `CONTRIBUTING.md`, GitHub Actions CI (`ci.yml` covering frontend typecheck/build, backend `pytest`, and Windows desktop `dotnet build`), and a rewritten `README.md` covering Windows desktop setup, Docker self-hosting, Whisker Studio, visual transcripts, Ask Claude, and MCP setup.
- **Full-stack self-hosted Docker image**: `Dockerfile` now builds `frontend/dist` in a Node build stage and installs `nodejs` alongside `ffmpeg`, so running `docker compose up` serves both the web UI and the transcription engine out of the box.
- **CPU-only desktop sidecar builds**: `build/whisker-engine.spec` now warns and builds a CPU-only engine binary when no NVIDIA CUDA wheels are installed (instead of hard-failing), while still bundling CUDA DLLs automatically when present and failing fast if `WHISKER_REQUIRE_CUDA=1` or on partial CUDA installs.

### Changed
- **Public `/api/about` metadata**: Updated `/api/about` version to `0.18.0` and replaced private hosted URLs with GitHub repository, README, and Releases links.

### Removed
- **Removed unused SaaS/workspace packages and legacy Tauri code**: Dropped the internal `web/`, `auth-api/`, and `shared/` packages, root pnpm workspace files, internal project docs, and the unused `@tauri-apps/api` dependency and Tauri drag-drop/window-control code from `frontend/`.
