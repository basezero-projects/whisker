"""Tests for throttled per-segment transcription progress and worker lifecycle."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


def test_transcribe_file_in_process_emits_throttled_pct_cb(monkeypatch, tmp_path):
    from backend import transcribe

    audio = tmp_path / "clip.wav"
    audio.write_bytes(b"RIFF")

    segments = [
        SimpleNamespace(start=0.0, end=0.1, text="a", words=None),
        SimpleNamespace(start=0.1, end=0.2, text=" b", words=None),   # < 1% delta, skipped
        SimpleNamespace(start=0.2, end=1.5, text=" c", words=None),   # >= 1% delta, emitted
        SimpleNamespace(start=1.5, end=1.6, text=" d", words=None),   # < 1% delta, skipped
        SimpleNamespace(start=1.6, end=50.0, text=" e", words=None),  # >= 1% delta, emitted
        SimpleNamespace(start=50.0, end=100.0, text=" f", words=None),
    ]
    info = SimpleNamespace(duration=100.0)

    class FakeModel:
        def transcribe(self, *args, **kwargs):
            return iter(segments), info

    monkeypatch.setattr(transcribe, "get_model", lambda: FakeModel())
    # Keep monotonic clock constant so throttling is purely by >= 1% delta.
    monkeypatch.setattr(transcribe.time, "monotonic", lambda: 1000.0)

    seen_pcts: list[float] = []
    seen_phases: list[str] = []
    result = transcribe._transcribe_file_in_process(
        audio,
        progress_cb=seen_phases.append,
        pct_cb=seen_pcts.append,
    )

    assert "transcribing" in seen_phases
    assert result["duration"] == 100.0
    assert seen_pcts == pytest.approx([0.001, 0.015, 0.5, 1.0])


def test_transcribe_file_consumes_progress_events_and_clears_progress(monkeypatch, tmp_path):
    from backend import db, transcribe

    audio = tmp_path / "sample.mp3"
    audio.write_bytes(b"ID3")

    recorded_progress: list[tuple[int, float | None]] = []
    monkeypatch.setattr(db, "set_progress", lambda tid, pct: recorded_progress.append((tid, pct)))

    class FakeProc:
        def __init__(self, out_path: Path):
            out_path.write_text(
                json.dumps({"text": "hello world", "segments": [], "duration": 12.0}),
                encoding="utf-8",
            )
            self.stdout = iter([
                json.dumps({"event": "phase", "phase": "transcribing"}) + "\n",
                json.dumps({"event": "progress", "pct": 0.25}) + "\n",
                json.dumps({"event": "progress", "pct": 0.75}) + "\n",
            ])

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    def fake_popen(cmd, **kwargs):
        out_idx = cmd.index("--output-path") + 1
        return FakeProc(Path(cmd[out_idx]))

    monkeypatch.setattr(transcribe.subprocess, "Popen", fake_popen)

    phases: list[str] = []
    result = transcribe.transcribe_file(audio, progress_cb=phases.append, transcript_id=42)

    assert result["text"] == "hello world"
    assert "transcribing" in phases
    assert recorded_progress == [(42, 0.25), (42, 0.75), (42, None)]


def test_run_engine_worker_kills_and_waits_on_exception(monkeypatch):
    from backend import transcribe

    calls: list[str] = []

    class ExplodingStdout:
        def __iter__(self):
            return self

        def __next__(self):
            raise RuntimeError("boom")

    class FakeProc:
        def __init__(self):
            self.stdout = ExplodingStdout()

        def kill(self):
            calls.append("kill")

        def wait(self, timeout=None):
            calls.append(f"wait:{timeout}")
            return -9

    monkeypatch.setattr(transcribe.subprocess, "Popen", lambda *a, **kw: FakeProc())

    with pytest.raises(RuntimeError, match="boom"):
        transcribe._run_engine_worker(["model-warm-worker"])

    assert calls == ["kill", "wait:5"]
