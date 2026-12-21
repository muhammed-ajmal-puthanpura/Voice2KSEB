"""Verify the configured LLM really answers, without placing a call.

    python -m app.cli.check_llm

Checks, in order:

1. Which provider and model are configured (and whether it is live or mock).
2. A tiny chat completion, to prove the key, the endpoint and the model id work.
3. A tool-calling round trip, because the agent depends on function calling.
4. A phrasing round trip, to prove the natural-wording layer is wired up.

Exit code is non-zero if any check fails, so this is CI-friendly.
"""

from __future__ import annotations

import asyncio
import sys

from app.core.config import settings
from app.core.logging import get_logger
from app.services.llm.provider import build_llm_provider, describe_llm_mode

logger = get_logger(__name__)

OK = "\u2705"
FAIL = "\u274c"
WARN = "\u26a0\ufe0f"


class Checks:
    def __init__(self) -> None:
        self.failures = 0

    def ok(self, label: str, detail: str = "") -> None:
        print(f"{OK} {label}" + (f" — {detail}" if detail else ""))

    def fail(self, label: str, detail: str = "") -> None:
        self.failures += 1
        print(f"{FAIL} {label}" + (f" — {detail}" if detail else ""))

    def warn(self, label: str, detail: str = "") -> None:
        print(f"{WARN} {label}" + (f" — {detail}" if detail else ""))


async def run() -> int:
    checks = Checks()

    print(f"Provider : {settings.llm_provider}")
    print(f"Mode     : {describe_llm_mode()}")
    if settings.llm_provider == "groq":
        print(f"Model    : {settings.groq_model}")
        print(f"Endpoint : {settings.groq_base_url}")
        print(f"Effort   : {settings.groq_reasoning_effort}")
    print("-" * 60)

    provider = build_llm_provider()
    if provider.is_mock:
        checks.fail(
            "Provider is MOCK",
            "set LLM_PROVIDER and the matching API key in .env, then restart",
        )
        print(
            "\nNo real model configured. The agent will still work, but replies "
            "come from the deterministic router."
        )
        return 1
    checks.ok("Provider is live", provider.name)

    # 1. Plain completion.
    try:
        response = await provider.chat(
            [{"role": "user", "content": "Reply with exactly: OK"}],
            tools=None,
            max_tokens=40,
        )
    except Exception as exc:  # noqa: BLE001 - surface everything to the operator
        checks.fail("Chat completion", str(exc)[:300])
        return 1

    if response.content.strip():
        checks.ok("Chat completion", f"{response.latency_ms:.0f} ms")
    else:
        checks.warn(
            "Chat completion returned no text",
            "reasoning model may have run out of tokens; raise LLM_MAX_TOKENS",
        )

    # 2. Tool calling - the agent cannot work without this.
    tools = [
        {
            "type": "function",
            "function": {
                "name": "report_intent",
                "description": "Record the caller's intent.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "intent": {
                            "type": "string",
                            "enum": ["power_failure", "billing"],
                        }
                    },
                    "required": ["intent"],
                },
            },
        }
    ]
    try:
        tool_response = await provider.chat(
            [
                {
                    "role": "system",
                    "content": (
                        "You are a KSEB call agent. Always call report_intent "
                        "to record what the caller wants."
                    ),
                },
                {"role": "user", "content": "There is no power at my house since morning."},
            ],
            tools=tools,
            max_tokens=200,
        )
    except Exception as exc:  # noqa: BLE001
        checks.fail("Tool calling", str(exc)[:300])
        return 1

    if tool_response.tool_calls:
        checks.ok("Tool calling", f"called {tool_response.tool_calls[0].name}")
    else:
        # Not fatal: the engine has a deterministic router safety net.
        checks.warn(
            "Model did not emit a tool call",
            "the deterministic router will cover this, but a tool-capable "
            "model gives better results",
        )

    # 3. Phrasing layer.
    from app.conversation.phrasing import PhrasingRequest, phrase

    out = await phrase(
        PhrasingRequest(
            intent="readback",
            facts={"problem": "power failure", "place": "Kollam"},
            language="en",
            fallback="TEMPLATE",
        ),
        llm=provider,
    )
    if out != "TEMPLATE":
        checks.ok("Natural phrasing", out[:70])
    else:
        checks.warn(
            "Phrasing fell back to the template",
            "either LLM_PHRASING_ENABLED is false, or the model's reply was "
            "rejected by the grounding guard (check the logs)",
        )

    print("-" * 60)
    if checks.failures:
        print(f"{FAIL} {checks.failures} check(s) failed.")
        return 1
    print(f"{OK} All critical checks passed. The agent will use a real model.")
    if settings.llm_provider == "groq":
        print(
            "\nReminder: Groq serves the LLM only. Hearing Malayalam audio still "
            "needs SARVAM_API_KEY."
        )
    return 0


def main() -> None:
    sys.exit(asyncio.run(run()))


if __name__ == "__main__":
    main()
