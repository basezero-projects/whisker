# Changelog

## [0.18.0] - 2026-12-11

### Added
- **Open-source release preparation**: Added MIT `LICENSE`, `CONTRIBUTING.md`, GitHub Actions CI (`ci.yml` covering frontend typecheck/build, backend `pytest`, and Windows desktop `dotnet build`), and a rewritten `README.md` covering Windows desktop setup, Docker self-hosting, Whisker Studio, visual transcripts, Ask Claude, and MCP setup.
- **Full-stack self-hosted Docker image**: `Dockerfile` now builds `frontend/dist` in a Node build stage and installs `nodejs` alongside `ffmpeg`, so running `docker compose up` serves both the web UI and the transcription engine out of the box.
- **CPU-only desktop sidecar builds**: `build/whisker-engine.spec` now warns and builds a CPU-only engine binary when no NVIDIA CUDA wheels are installed (instead of hard-failing), while still bundling CUDA DLLs automatically when present and failing fast if `WHISKER_REQUIRE_CUDA=1` or on partial CUDA installs.

### Changed
- **Public `/api/about` metadata**: Updated `/api/about` version to `0.18.0` and replaced private hosted URLs with GitHub repository, README, and Releases links.

### Removed
- **Removed unused SaaS/workspace packages and legacy Tauri code**: Dropped the internal `web/`, `auth-api/`, and `shared/` packages, root pnpm workspace files, internal project docs, and the unused `@tauri-apps/api` dependency and Tauri drag-drop/window-control code from `frontend/`.
