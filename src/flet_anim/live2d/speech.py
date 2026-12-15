"""Mouth levels from PCM audio. Decoding and playing the sound stay with the application."""

import wave
from pathlib import Path

RATE = 60  # Levels per second


def read_levels(path: str | Path) -> list[float]:
    """Loudness per 1/60 second in 0..1, normalized so quiet recordings still move the mouth."""
    import numpy as np

    path = Path(path)
    try:
        source = wave.open(str(path), "rb")
    except (wave.Error, EOFError) as exc:
        raise ValueError(f"Lip sync needs an uncompressed PCM WAV file: {path.name}") from exc
    with source:
        channels, width, rate = source.getnchannels(), source.getsampwidth(), source.getframerate()
        if width not in (1, 2, 3, 4) or channels < 1 or rate < RATE:
            raise ValueError(f"Unsupported WAV format: {path.name}")
        levels: list[float] = []
        position = 0
        while True:
            # Rounding each boundary separately keeps long recordings in step.
            end = (len(levels) + 1) * rate // RATE
            data = source.readframes(end - position)
            position = end
            data = data[: len(data) // width * width]
            if not data:
                break
            if width == 1:
                samples = np.frombuffer(data, np.uint8).astype(np.float64) / 128 - 1
            elif width == 3:
                raw = np.frombuffer(data, np.uint8).reshape(-1, 3).astype(np.int32)
                packed = raw[:, 0] << 8 | raw[:, 1] << 16 | raw[:, 2] << 24
                samples = packed / 2**31
            else:
                samples = np.frombuffer(data, f"<i{width}") / 2 ** (8 * width - 1)
            levels.append(float(np.sqrt(np.mean(samples * samples))))
    if not levels:
        raise ValueError(f"The WAV file contains no audio: {path.name}")
    # The loudest syllables open the mouth fully. Near silence stays closed
    # instead of amplifying background noise to full scale.
    peak = max(float(np.percentile(levels, 95)), 0.01)
    return [min(1.0, level / peak) for level in levels]


def level_at(levels: list[float], seconds: float) -> float:
    position = seconds * RATE
    if position < 0 or position >= len(levels):
        return 0.0
    i = int(position)
    following = levels[i + 1] if i + 1 < len(levels) else 0.0
    return levels[i] + (following - levels[i]) * (position - i)
