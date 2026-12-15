from datetime import UTC, datetime

from mcp.server import MCPServer

# Initialize the MCP server
mcp = MCPServer("DevOpsPilot")


# Register our first MCP tool
@mcp.tool()
def get_project_status() -> dict:
    """
    Get the current status and basic information
    about the DevOpsPilot project.
    """

    return {
        "project": "DevOpsPilot",
        "version": "0.1.0",
        "status": "healthy",
        "description": "AI-powered DevOps assistant using MCP",
        "timestamp": datetime.now(UTC).isoformat(),
    }


# Start the MCP server
if __name__ == "__main__":
    mcp.run()
