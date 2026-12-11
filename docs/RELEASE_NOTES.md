# Whisker 0.20.0

December 11, 2026

- Major security, reliability, and packaging overhaul across Windows, macOS, and Docker.
- Hardened Ask Claude (no shell execution, strict model validation, tools disabled on untrusted transcripts), locked down all local API routes against DNS rebinding and cross-site requests, and restricted `yt-dlp` browser cookie fallback strictly to YouTube.
- Switched desktop engine packaging from `--onefile` to `--onedir`, cutting temp unpack/leak overhead on every job and re-enabling fast Velopack delta updates, plus single-instance protection, ephemeral loopback ports, live per-segment progress bars, and macOS `Info.plist`.
- Fixed reading mode crash, edit-switch overwrite bug, broken textarea refs, audio output picker mic prompt and System default reset, background polling leaks, and cut the frontend bundle nearly in half (778 KB down to 426 KB).
- Stripped unused Postgres/S3/gateway leftovers into one clean SQLite backend and simplified Docker self-hosting to a single non-root container with persistent volumes and working Linux CUDA.
