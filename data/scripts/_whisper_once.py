#!/usr/bin/env python3
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import sys
from faster_whisper import WhisperModel
audio, model_name = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "base"
m = WhisperModel(model_name, device="cpu", compute_type="int8")
segments, _ = m.transcribe(audio, language="en", vad_filter=True)
print(" ".join(s.text.strip() for s in segments))
