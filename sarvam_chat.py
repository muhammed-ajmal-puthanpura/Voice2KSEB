import os
from pathlib import Path
from sarvamai import SarvamAI

# Load SARVAM_API_KEY from .env next to this script (keeps existing environment variables first).
for raw in (Path(__file__).resolve().parent / ".env").read_text(encoding="utf-8-sig").splitlines():
    line = raw.strip()
    if line.startswith("SARVAM_API_KEY="):
        os.environ.setdefault("SARVAM_API_KEY", line.split("=", 1)[1].strip().strip('"').strip("'"))

api_key = os.environ.get("SARVAM_API_KEY", "").strip()
if not api_key:
    raise SystemExit("SARVAM_API_KEY is empty. Paste your key into .env and run again.")

client = SarvamAI(api_subscription_key=api_key)
response = client.chat.completions(
    model="sarvam-105b-conversations",
    messages=[{"role": "user", "content": "Hello! Reply with one short greeting to confirm our chat connection works."}],
)
print(response.choices[0].message.content)
