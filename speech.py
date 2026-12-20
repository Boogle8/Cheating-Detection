"""Run with the existing offline faster-whisper environment."""

import io
import os
import sys
import av
import numpy as np
from faster_whisper import WhisperModel


def decode(data):
    samples = []
    resample = av.AudioResampler(format="s16", layout="mono", rate=16000)
    length = 0
    with av.open(io.BytesIO(data), options={"protocol_whitelist": "pipe"}) as audio:
        for frame in audio.decode(audio=0):
            for part in resample.resample(frame):
                length += part.samples
                if length > 16000 * 185:
                    raise ValueError("Audio too long")
                samples.append(part.to_ndarray().flatten())
    return np.concatenate(samples).astype(np.float32) / 32768


if __name__ == "__main__":
    audio = decode(sys.stdin.buffer.read())
    model = WhisperModel(
        "whisper" if os.getenv("VIZU_DESKTOP") else "D:/AI/models/faster-whisper-small",
        local_files_only=True,
        device="cpu",
        compute_type="int8",
        cpu_threads=4,
    )
    segments, _ = model.transcribe(
        audio,
        language="ru",
        beam_size=3,
        condition_on_previous_text=False,
        vad_filter=True,
    )
    sys.stdout.buffer.write(" ".join(s.text.strip() for s in segments).encode("utf8"))
