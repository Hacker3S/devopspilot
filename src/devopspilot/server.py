from mcp.server import MCPServer

from devopspilot.prompts.diagnostic_prompts import (
    analyze_pipeline_failure,
    assess_deployment_readiness,
    investigate_incident,
)
from devopspilot.resources.project_resources import (
    get_deployment_config,
    get_diagnostic_runbook,
    get_project_info,
)
from devopspilot.tools.pipeline_tools import (
    evaluate_pipeline_status,
)
from devopspilot.tools.project_tools import get_project_status

# Initialize MCP server
mcp = MCPServer("DevOpsPilot")


# Register tools
mcp.tool()(get_project_status)
mcp.tool()(evaluate_pipeline_status)


# Register resources
mcp.resource("devopspilot://project/info")(get_project_info)

mcp.resource("devopspilot://deployment/config")(get_deployment_config)

mcp.resource("devopspilot://docs/runbook")(get_diagnostic_runbook)


# Register prompts
mcp.prompt()(analyze_pipeline_failure)
mcp.prompt()(assess_deployment_readiness)
mcp.prompt()(investigate_incident)


# Start MCP server
if __name__ == "__main__":
    mcp.run()
