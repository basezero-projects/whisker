from pathlib import Path

import pytest
import yt_dlp
from yt_dlp.utils import DownloadError

from backend import transcribe


class FakeYoutubeDL:
    attempts: list[dict] = []
    outcomes: list[dict | Exception] = []

    def __init__(self, options: dict):
        self.options = options

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def extract_info(self, url: str, download: bool):
        self.attempts.append(self.options)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def sanitize_info(self, info: dict) -> dict:
        return info


@pytest.fixture
def fake_youtube_dl(monkeypatch, tmp_path: Path):
    FakeYoutubeDL.attempts = []
    FakeYoutubeDL.outcomes = []
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYoutubeDL)
    monkeypatch.setattr(transcribe.config, "APP_DATA", tmp_path)
    monkeypatch.setattr(transcribe.config, "AUDIO_CACHE", tmp_path)
    monkeypatch.setenv("WHISKER_COOKIES_BROWSER", "chrome")
    return FakeYoutubeDL


def test_youtube_403_tries_cookie_file_then_browser(
    fake_youtube_dl, tmp_path: Path
):
    cookies_file = tmp_path / "cookies.txt"
    cookies_file.write_text("cookie data", encoding="utf-8")
    fake_youtube_dl.outcomes = [
        DownloadError("ERROR: unable to download video data: HTTP Error 403: Forbidden"),
        DownloadError("ERROR: unable to download video data: HTTP Error 403: Forbidden"),
        {"_filename": str(tmp_path / "audio.m4a"), "title": "Recovered"},
    ]

    audio_path, title = transcribe.download_audio(
        "https://www.youtube.com/watch?v=video-id"
    )

    assert audio_path == tmp_path / "audio.m4a"
    assert title == "Recovered"
    assert len(fake_youtube_dl.attempts) == 3
    assert "cookiefile" not in fake_youtube_dl.attempts[0]
    assert "cookiesfrombrowser" not in fake_youtube_dl.attempts[0]
    assert fake_youtube_dl.attempts[1]["cookiefile"] == str(cookies_file)
    assert fake_youtube_dl.attempts[2]["cookiesfrombrowser"] == ("chrome",)


def test_unrelated_download_error_does_not_try_cookies(fake_youtube_dl):
    fake_youtube_dl.outcomes = [DownloadError("ERROR: Unsupported URL")]

    with pytest.raises(RuntimeError, match="Unsupported URL"):
        transcribe.download_audio("https://www.youtube.com/watch?v=video-id")

    assert len(fake_youtube_dl.attempts) == 1
    assert "cookiefile" not in fake_youtube_dl.attempts[0]
    assert "cookiesfrombrowser" not in fake_youtube_dl.attempts[0]


def test_successful_anonymous_download_does_not_try_cookies(
    fake_youtube_dl, tmp_path: Path
):
    fake_youtube_dl.outcomes = [
        {"_filename": str(tmp_path / "audio.webm"), "title": "First try"}
    ]

    audio_path, title = transcribe.download_audio(
        "https://www.youtube.com/watch?v=video-id"
    )

    assert audio_path == tmp_path / "audio.webm"
    assert title == "First try"
    assert len(fake_youtube_dl.attempts) == 1
    assert "cookiefile" not in fake_youtube_dl.attempts[0]
    assert "cookiesfrombrowser" not in fake_youtube_dl.attempts[0]
