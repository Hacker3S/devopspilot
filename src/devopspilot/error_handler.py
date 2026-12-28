import json
from typing import Any

from mcp.types import CallToolResult, TextContent

from devopspilot.exceptions import (
    DevOpsPilotError,
    InputValidationError,
)
from devopspilot.security import protect_external_data


def build_error_response(
    error: Exception,
) -> dict[str, Any]:
    if isinstance(error, DevOpsPilotError):
        return error.to_dict()

    if isinstance(error, ValueError):
        return InputValidationError().to_dict()

    return DevOpsPilotError().to_dict()


def build_mcp_error(
    error: Exception,
) -> CallToolResult:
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
    *,
    source: str = "github_api",
) -> CallToolResult:
    response = protect_external_data(data, source=source)

    return CallToolResult(
        content=[
            TextContent(
                type="text",
                text=json.dumps(response),
            )
        ],
        structured_content=response,
        is_error=False,
    )
