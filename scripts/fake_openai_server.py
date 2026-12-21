"""Minimal OpenAI-compatible chat server for local testing and for running
Voice2KSEB against a stub while you wire up a real provider.

It is NOT a language model. It returns scripted-but-varied natural sentences so
you can verify that:

* ``/api/v1/llm-status`` reports ``live``,
* the phrasing layer is actually consulted,
* tool-calling is parsed correctly.

Run:
    python scripts/fake_openai_server.py --port 8080
Then in .env:
    LLM_PROVIDER=openai
    OPENAI_BASE_URL=http://127.0.0.1:8080/v1
    OPENAI_MODEL=stub-natural
    OPENAI_API_KEY=not-needed
"""

from __future__ import annotations

import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

#: Varied natural renderings, keyed by a hint found in the bundled facts.
_RENDERINGS = {
    "readback": [
        "Okay so it's a {problem} at {place}, {scope}. Is that right?",
        "Let me read that back — {problem}, at {place}, {scope}. Correct?",
        "So {problem} at {place}, and it's {scope}. Shall I go ahead?",
    ],
    "registered": [
        "All set — your complaint is registered. The reference is {reference}. Worth noting down.",
        "Done. Your reference number is {reference}. Please keep that safe.",
    ],
    "duplicate": [
        "Looks like there's already an open complaint for this, reference {existing_reference}. No need to raise it again.",
    ],
    "otp_sent": [
        "This is demo mode, so the code is {otp_code} — just a demo code, not a real SMS. Say those digits back when ready.",
    ],
    "billing": [
        "Your last bill was {amount_rupees} rupees, and it's {payment_status}. This is demo data, mind you.",
    ],
    "status": [
        "Complaint {reference} is currently {status}. That's what our records show.",
    ],
}

_DEFAULT = [
    "ശരി, ഞാൻ സഹായിക്കാം. എന്താണ് പ്രശ്നം?",
    "Sure, I can help with that. Could you tell me a bit more?",
]


def _pick(intent: str, facts: dict, salt: int) -> str:
    options = _RENDERINGS.get(intent) or _DEFAULT
    template = options[salt % len(options)]
    merged = {**_DEFAULT_FACTS, **{k: v for k, v in facts.items() if v not in (None, "")}}
    try:
        return template.format(**merged)
    except (KeyError, IndexError):
        return options[0]


_DEFAULT_FACTS = {
    "problem": "problem",
    "place": "your area",
    "scope": "just your house",
    "reference": "",
    "existing_reference": "",
    "otp_code": "",
    "amount_rupees": "",
    "payment_status": "",
    "status": "",
}


def _extract_intent_and_facts(messages: list[dict]) -> tuple[str, dict]:
    """Parse the human-readable bundle the phrasing layer sends."""
    for message in reversed(messages):
        content = message.get("content") or ""
        if "FACTS" not in content:
            continue
        intent = ""
        facts: dict = {}
        for line in content.splitlines():
            line = line.strip()
            if line.startswith("WHAT YOU MUST SAY:"):
                guidance = line.split(":", 1)[1].lower()
                # Match the guidance prose, not just the intent key, because the
                # bundle carries human-readable instructions.
                rules = (
                    ("readback", ("read the complaint back", "confirm it", "readback")),
                    ("registered", ("registered", "reference slowly")),
                    ("duplicate", ("already open",)),
                    ("otp_sent", ("otp has been sent", "six digits", "demo code")),
                    ("billing", ("bill facts", "bill")),
                    ("status", ("status facts", "status")),
                )
                for key, needles in rules:
                    if any(n in guidance for n in needles):
                        intent = key
                        break
            elif line.startswith("- ") and ":" in line:
                key, _, value = line[2:].partition(":")
                facts[key.strip()] = value.strip()
        return intent, facts
    return "", {}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # keep the console readable
        pass

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            self._json({"object": "list", "data": [{"id": "stub-natural", "object": "model"}]})
        else:
            self._json({"status": "ok"})

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._json({"error": {"message": "bad json"}}, 400)
            return

        messages = payload.get("messages") or []
        intent, facts = _extract_intent_and_facts(messages)
        salt = int(time.time()) + len(messages)
        text = _pick(intent, facts, salt)

        self._json(
            {
                "id": "chatcmpl-stub",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": payload.get("model", "stub-natural"),
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": text,
                            # No tool_calls: the phrasing path is what we exercise.
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            }
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    print(f"Stub OpenAI server on http://127.0.0.1:{args.port}/v1  (Ctrl+C to stop)")
    server.serve_forever()


if __name__ == "__main__":
    main()
