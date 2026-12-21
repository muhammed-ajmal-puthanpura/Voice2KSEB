"""OpenAI-compatible JSON schemas for every tool the LLM may call.

The schemas are the *only* tools the model is offered, which keeps it within
the backend's permitted capability set.
"""

from __future__ import annotations

from typing import Any


def _fn(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


TOOL_SCHEMAS: list[dict] = [
    _fn(
        "classify_intent",
        "Record the customer's primary intent for this call.",
        {
            "intent": {
                "type": "string",
                "enum": [
                    "power_failure", "low_voltage", "transformer_issue",
                    "damaged_equipment", "fallen_wire", "pole_damage", "sparking",
                    "billing", "complaint_status", "new_connection", "human_agent", "unknown",
                ],
            },
            "location": {"type": "string", "description": "Place mentioned by the customer, if any"},
        },
        ["intent"],
    ),
    _fn(
        "verify_consumer",
        "Validate a consumer number exists and is active. Does not reveal personal data.",
        {"consumer_number": {"type": "string", "description": "10-13 digit consumer number"}},
        ["consumer_number"],
    ),
    _fn(
        "send_otp",
        "Send a one-time password to the consumer's registered mobile for verification.",
        {"consumer_number": {"type": "string"}},
        ["consumer_number"],
    ),
    _fn(
        "verify_otp",
        "Verify the OTP digits the customer read out.",
        {"otp": {"type": "string", "description": "4-8 digit OTP"}},
        ["otp"],
    ),
    _fn(
        "prepare_complaint",
        "Prepare a complaint summary for the customer to confirm. Does NOT register it.",
        {
            "category": {"type": "string", "enum": [c.value for c in __import__("app.models", fromlist=["ComplaintCategory"]).ComplaintCategory]},
            "description": {"type": "string"},
            "location": {"type": "string"},
            "affects_multiple_households": {"type": "boolean"},
        },
        ["category", "description", "location"],
    ),
    _fn(
        "register_complaint",
        "Register the complaint AFTER the customer explicitly said yes. Backend rejects this unless the workflow is in the confirmation state.",
        {
            "category": {"type": "string"},
            "description": {"type": "string"},
            "location": {"type": "string"},
            "affects_multiple_households": {"type": "boolean"},
        },
        ["category", "description", "location"],
    ),
    _fn(
        "check_complaint_status",
        "Look up a complaint by its reference number.",
        {
            "complaint_reference": {"type": "string"},
            "consumer_number": {"type": "string"},
        },
        ["complaint_reference"],
    ),
    _fn(
        "get_billing_information",
        "Get bill amount, due date and payment status for a verified consumer.",
        {"consumer_number": {"type": "string"}},
        ["consumer_number"],
    ),
    _fn(
        "get_power_outage_info",
        "Check whether a known outage is registered in an area.",
        {"location": {"type": "string"}},
        ["location"],
    ),
    _fn(
        "create_service_request",
        "Create a non-complaint service request such as a new connection enquiry.",
        {
            "request_type": {"type": "string", "enum": ["new_connection", "meter_issue", "name_change", "load_enhancement"]},
            "description": {"type": "string"},
        },
        ["request_type", "description"],
    ),
    _fn(
        "escalate_complaint",
        "Escalate an existing complaint.",
        {"complaint_reference": {"type": "string"}, "reason": {"type": "string"}},
        ["complaint_reference", "reason"],
    ),
]

TOOL_NAMES = {schema["function"]["name"] for schema in TOOL_SCHEMAS}
