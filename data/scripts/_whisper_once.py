#!/usr/bin/env python3
import sys
from faster_whisper import WhisperModel
audio, model_name = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "base"
m = WhisperModel(model_name, device="cpu", compute_type="int8")
segments, _ = m.transcribe(audio, language="en", vad_filter=True)
print(" ".join(s.text.strip() for s in segments))
