"""Exercise audio windows and timestamp alignment without downloading weights."""
import wave
from types import SimpleNamespace

import av
import numpy as np
import pytest

from backend import cohere_asr


def test_windows_preserve_audio_and_split_at_quiet_points(tmp_path):
    rate = 16000
    path = tmp_path / "speech.wav"
    samples = np.random.default_rng(42).integers(-30000, 30000, 71 * rate, dtype="<i2")
    samples[31 * rate:31 * rate + 1600] = 0
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", ""))
        audio.writeframes(samples.tobytes())
    with av.open(str(path)) as source:
        chunks = list(cohere_asr._windows(source))
    assert len(chunks) == 3
    assert len(chunks[0]) == 31 * rate + 800
    assert all(len(chunk) <= 35 * rate for chunk in chunks)
    np.testing.assert_array_equal(np.concatenate(chunks), samples.astype(np.float32) / 32768)


def test_captions_preserve_punctuation_and_unaligned_words():
    part = dict(text="One, two... three!", start=0, end=10, words=[
        {"word": "One", "start": 0.3},
        {"word": "mismatch", "start": 2},
        {"word": "three", "start": 7},
    ])
    captions = list(cohere_asr._segments(part, 30))
    assert "".join(s.text for s in captions) == part["text"]
    assert [(s.start, s.end) for s in captions] == [(30, 37), (37, 40)]


@pytest.mark.parametrize("words,expected", [
    (["First.", "Next."], "First. Next."),
    (["你好。", "世界。"], "你好。世界。"),
])
def test_streaming_uses_decoded_length_and_skips_silence(tmp_db, monkeypatch, tmp_path, words, expected):
    from backend import transcribe

    class Source:
        duration = av.time_base
        streams = SimpleNamespace(audio=[object()])

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    def generate(samples, **kwargs):
        assert kwargs["word_timestamps"]
        return SimpleNamespace(segments=[dict(text=words.pop(0), start=0, end=1)])

    monkeypatch.setattr(cohere_asr.av, "open", lambda *args, **kwargs: Source())
    sound = np.ones(16000)
    monkeypatch.setattr(cohere_asr, "_windows", lambda source: [sound, sound * 0, sound])
    model = object.__new__(cohere_asr.CohereModel)
    model.model = SimpleNamespace(generate=generate)
    monkeypatch.setattr(transcribe, "get_model", lambda: model)
    result = transcribe._transcribe_file_in_process(tmp_path / "stream.m4a")
    assert result["duration"] == 3
    assert result["text"] == expected
    assert [s["start"] for s in result["segments"]] == [0, 2]
