from datetime import UTC, datetime


def get_project_status() -> dict:
    """Get the current status and basic information
    about the DevOpsPilot project.
    """

    return {
        "project": "DevOpsPilot",
        "version": "0.1.0",
        "status": "healthy",
        "description": "AI-powered DevOps assistant using MCP",
        "timestamp": datetime.now(UTC).isoformat(),
    }
