import json
from typing import Any

from mcp.types import CallToolResult, TextContent

from devopspilot.exceptions import (
    DevOpsPilotError,
    InputValidationError,
)


def build_error_response(
    error: Exception,
) -> dict[str, Any]:
    """Convert exceptions into safe, structured errors."""

    if isinstance(error, DevOpsPilotError):
        return error.to_dict()

    if isinstance(error, ValueError):
        return InputValidationError().to_dict()

    return DevOpsPilotError().to_dict()


def build_mcp_error(
    error: Exception,
) -> CallToolResult:
    """Create a protocol-level MCP tool error."""

    response = build_error_response(error)

    return CallToolResult(
        content=[
            TextContent(
                type="text",
                text=json.dumps(response),
            )
        ],
        structured_content=response,
        is_error=True,
    )


def build_mcp_success(
    data: dict[str, Any],
) -> CallToolResult:
    """Create a successful MCP tool response."""

    return CallToolResult(
        content=[
            TextContent(
                type="text",
                text=json.dumps(data),
            )
        ],
        structured_content=data,
        is_error=False,
    )
