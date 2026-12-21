import os
import sys
from pathlib import Path
from sarvamai import SarvamAI

# Load SARVAM_API_KEY from .env next to this script (existing environment variables win).
for raw in (Path(__file__).resolve().parent / ".env").read_text(encoding="utf-8-sig").splitlines():
    line = raw.strip()
    if line.startswith("SARVAM_API_KEY="):
        os.environ.setdefault("SARVAM_API_KEY", line.split("=", 1)[1].strip().strip('"').strip("'"))

if not os.environ.get("SARVAM_API_KEY", "").strip():
    raise SystemExit("SARVAM_API_KEY is empty. Paste your key into .env and run again.")

audio_path = Path(sys.argv[1] if len(sys.argv) > 1 else "audio.wav")
if not audio_path.is_file() or audio_path.stat().st_size == 0:
    raise SystemExit(
        f"Audio file not found (or empty): {audio_path}\n"
        'Pass an audio path, e.g.: python sarvam_stt.py "C:\\Users\\You\\Documents\\audio.m4a"'
    )

client = SarvamAI(api_subscription_key=os.environ["SARVAM_API_KEY"].strip())

# Malayalam STT with Saaras v4 (REST endpoint, max 30s per request).
# mode="codemix" keeps Malayalam in Malayalam script and English words in English.
with audio_path.open("rb") as audio_file:
    response = client.speech_to_text.transcribe(
        file=audio_file,
        model="saaras:v4",
        language_code="ml-IN",
        mode="codemix",
    )

print(response.transcript)
