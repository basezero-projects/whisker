"""Sentry initialization — no-op if SENTRY_DSN is not set.

Loaded by both backend.main (when running under uvicorn) and backend.cli's
serve + worker subcommands so all entry points get the same observability.
"""
import os


def init() -> None:
    dsn = os.environ.get("SENTRY_DSN")
    if not dsn:
        return
    try:
        import sentry_sdk
        from sentry_sdk.integrations.fastapi import FastApiIntegration
        from sentry_sdk.integrations.starlette import StarletteIntegration
    except ImportError:
        # Sentry not installed — happens in trimmed deploys. Silent no-op.
        return

    sentry_sdk.init(
        dsn=dsn,
        environment=os.environ.get("WHISKER_ENV", "production"),
        release=os.environ.get("WHISKER_VERSION"),
        traces_sample_rate=float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
        integrations=[
            FastApiIntegration(),
            StarletteIntegration(),
        ],
        send_default_pii=False,
    )
