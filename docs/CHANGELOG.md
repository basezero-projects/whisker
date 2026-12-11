# Changelog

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
