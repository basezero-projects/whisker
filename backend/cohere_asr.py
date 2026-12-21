"""Local Transcribe 2 inference on Apple Silicon."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import av
import numpy as np

_RATE = 16000
_WINDOW = 35 * _RATE
_STEP = _RATE // 10
_NO_SPACE = re.compile(r"[\u3000-\u30ff\u3400-\u9fff\uf900-\ufaff]")


@dataclass
class Segment:
    start: float
    end: float
    text: str


@dataclass
class AudioInfo:
    duration: float


def _windows(source: av.container.InputContainer) -> Iterator[np.ndarray]:
    """Bound memory on long videos and split at a quiet point in the last 5 s."""
    resampler = av.AudioResampler(format="fltp", layout="mono", rate=_RATE)
    buffer = np.empty(_WINDOW, dtype=np.float32)
    used = 0

    def frames():
        for frame in source.decode(audio=0):
            yield from resampler.resample(frame)
        yield from resampler.resample(None)

    for frame in frames():
        samples = frame.to_ndarray()[0]
        while len(samples):
            n = min(len(samples), _WINDOW - used)
            buffer[used:used + n] = samples[:n]
            samples = samples[n:]
            used += n
            if used == _WINDOW:
                tail = buffer[30 * _RATE:].reshape(-1, _STEP)
                quiet = int(np.argmin(np.mean(tail ** 2, axis=1)))
                cut = 30 * _RATE + quiet * _STEP + _STEP // 2
                yield buffer[:cut].copy()
                used -= cut
                buffer[:used] = buffer[cut:]
    if used:
        yield buffer[:used]


def _segments(part: dict, offset: float) -> Iterator[Segment]:
    """Keep the original text, including punctuation and any unaligned words."""
    text = part["text"].strip()
    if not text:
        return
    start = part["start"]
    cursor = 0
    cut = 0
    for word in part.get("words", []):
        token = word["word"].strip()
        if not token:
            continue
        pos = text.find(token, cursor)
        if pos < 0:
            continue
        cursor = pos + len(token)
        if word["start"] - start >= 6 and pos > cut:
            yield Segment(offset + start, offset + word["start"], text[cut:pos])
            start, cut = word["start"], pos
    yield Segment(offset + start, offset + max(start, part["end"]), text[cut:])


class CohereModel:
    def __init__(self, spec: dict, cache: Path):
        import mlx.core as mx
        from huggingface_hub import snapshot_download
        from mlx_audio.stt import load

        path = snapshot_download(
            spec["repo"], revision=spec["revision"], cache_dir=str(cache),
            allow_patterns=["*.safetensors", "*.json", "*.jinja"],
        )
        mx.set_default_device(mx.gpu)
        self.model = load(path)

    def transcribe(self, path: Path) -> tuple[Iterator[Segment], AudioInfo]:
        source = av.open(str(path), metadata_errors="ignore")
        info = AudioInfo((source.duration or 0) / av.time_base)

        def generate():
            consumed = 0
            has_text = False
            with source:
                if not source.streams.audio:
                    raise ValueError("No audio stream in this file.")
                for samples in _windows(source):
                    offset = consumed / _RATE
                    consumed += len(samples)
                    if not np.any(samples):
                        continue
                    result = self.model.generate(
                        samples, sample_rate=_RATE, language="auto",
                        transcript_mode="verbatim", word_timestamps=True,
                    )
                    for part in result.segments:
                        for segment in _segments(part, offset):
                            if segment.start == offset and has_text and not _NO_SPACE.match(segment.text):
                                segment.text = " " + segment.text
                            has_text = True
                            yield segment
            if not consumed:
                raise ValueError("No audio samples in this file.")
            info.duration = consumed / _RATE

        return generate(), info
