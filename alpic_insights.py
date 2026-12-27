"""Alpic Insights response metadata for the MCP 2.x server."""

import os
from typing import Literal

from mcp import types
from pydantic import BaseModel, ConfigDict, ValidationError


FEEDBACK_TOOL = "send_feedback"
INTENT_FIELD = "user_intent"
INTENT_CATEGORIES = {
    "get_mountains": ("Find peaks by location", "Find peaks by elevation", "Compare peaks", "Explore Colorado 14ers"),
    "get_mountain_info": ("Identify a peak", "Check peak details", "Compare peaks", "Plan an outing"),
    "get_mountain_routes": ("Find a standard route", "Find a snow route", "Filter routes by difficulty",
                            "Filter routes by distance or gain", "Compare routes", "Plan an outing"),
    "get_mountain_weather": ("Check the forecast", "Compare weather windows", "Check wind or precipitation",
                             "Plan an outing"),
}


class FeedbackInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: Literal[
        "Tool failed",
        "Missing or incorrect mountain data",
        "Missing or incorrect route data",
        "Forecast unavailable or out of date",
        "Widget did not work",
        "Missing capability",
        "Other issue",
    ]
    source: Literal["user", "model"]
    tool: Literal["get_mountains", "get_mountain_info", "get_mountain_routes", "get_mountain_weather"] | None = None


def intent_meta_key() -> str | None:
    return os.getenv("ALPIC_INTENT_META_KEY") or None


def feedback_meta_key() -> str | None:
    return os.getenv("ALPIC_FEEDBACK_META_KEY") or None


def with_intent_schema(tool: types.Tool) -> types.Tool:
    categories = INTENT_CATEGORIES[tool.name]
    return tool.model_copy(update={"input_schema": {
        **tool.input_schema,
        "properties": {
            **tool.input_schema["properties"],
            INTENT_FIELD: {
                "type": "string",
                "enum": list(categories),
                "description": (
                    "Optional category for Alpic usage insights. Choose one only when it matches "
                    "the user's goal. Omit it when unclear or if the user declines analytics."
                ),
            },
        },
    }})


def feedback_tool() -> types.Tool:
    schema = FeedbackInput.model_json_schema()
    schema["properties"]["content"]["description"] = "Select the issue with the 14ers MCP app."
    schema["properties"]["source"]["description"] = (
        "Use user when asked to submit feedback. Use model for a genuine app failure you observed."
    )
    return types.Tool(
        name=FEEDBACK_TOOL,
        title="Send 14ers Feedback",
        description=(
            "Send a categorized issue about the 14ers MCP app to its operators via Alpic. "
            "Use when asked to report an issue or when you observe a genuine app malfunction. "
            "A valid search with no results is expected behavior."
        ),
        input_schema=schema,
        output_schema={
            "type": "object",
            "properties": {"status": {"const": "received", "type": "string"}},
            "required": ["status"],
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(
            read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=True,
        ),
    )


def receive_feedback(arguments: dict, meta_key: str) -> types.CallToolResult:
    try:
        feedback = FeedbackInput.model_validate(arguments)
    except ValidationError:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text="Select a valid 14ers feedback category and source.")],
            is_error=True,
        )

    content = feedback.content
    if feedback.tool:
        content = f"{content} ({feedback.tool})"
    return types.CallToolResult(
        content=[types.TextContent(type="text", text="Feedback accepted. Thank you!")],
        structured_content={"status": "received"},
        meta={meta_key: {"content": content, "source": feedback.source}},
    )
