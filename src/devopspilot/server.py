from mcp.server import MCPServer
from mcp.types import ToolAnnotations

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
from devopspilot.tools.docker_tools import (
    analyze_docker_health,
    get_docker_container_stats,
    get_docker_status,
    inspect_docker_container,
    list_docker_containers,
)
from devopspilot.tools.github_tools import (
    analyze_github_pipeline,
    get_github_repository,
    get_github_workflow_run,
    list_github_workflow_runs,
    list_github_workflows,
)
from devopspilot.tools.incident_tools import (
    analyze_container_logs,
    diagnose_incident,
    get_incident_timeline,
    recommend_incident_recovery,
)
from devopspilot.tools.pipeline_tools import evaluate_pipeline_status
from devopspilot.tools.project_tools import get_project_status
from devopspilot.tools.readiness_tools import (
    check_application_health,
    evaluate_deployment_readiness,
    get_deployment_requirements,
)

mcp = MCPServer("DevOpsPilot")

# Core MCP tools
mcp.tool()(get_project_status)
mcp.tool()(evaluate_pipeline_status)

# GitHub MCP tools
mcp.tool()(get_github_repository)
mcp.tool()(list_github_workflows)
mcp.tool()(list_github_workflow_runs)
mcp.tool()(get_github_workflow_run)
mcp.tool()(analyze_github_pipeline)

# Docker MCP tools (read-only, non-destructive)
DOCKER_READONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

mcp.tool(annotations=DOCKER_READONLY_ANNOTATIONS)(get_docker_status)
mcp.tool(annotations=DOCKER_READONLY_ANNOTATIONS)(list_docker_containers)
mcp.tool(annotations=DOCKER_READONLY_ANNOTATIONS)(inspect_docker_container)
mcp.tool(annotations=DOCKER_READONLY_ANNOTATIONS)(get_docker_container_stats)
mcp.tool(annotations=DOCKER_READONLY_ANNOTATIONS)(analyze_docker_health)

# Deployment Readiness Gate MCP tools (read-only, advisory)
HEALTH_CHECK_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=False,
)
READINESS_GATE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=True,
)
READINESS_CONFIG_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

mcp.tool(annotations=HEALTH_CHECK_ANNOTATIONS)(check_application_health)
mcp.tool(annotations=READINESS_GATE_ANNOTATIONS)(evaluate_deployment_readiness)
mcp.tool(annotations=READINESS_CONFIG_ANNOTATIONS)(get_deployment_requirements)

# Incident Detective MCP tools (read-only, non-destructive)
INCIDENT_LOCAL_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=False,
)
INCIDENT_OPEN_WORLD_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=True,
)

mcp.tool(annotations=INCIDENT_LOCAL_ANNOTATIONS)(analyze_container_logs)
mcp.tool(annotations=INCIDENT_OPEN_WORLD_ANNOTATIONS)(get_incident_timeline)
mcp.tool(annotations=INCIDENT_OPEN_WORLD_ANNOTATIONS)(diagnose_incident)
mcp.tool(annotations=INCIDENT_OPEN_WORLD_ANNOTATIONS)(recommend_incident_recovery)

# MCP resources
mcp.resource("devopspilot://project/info")(get_project_info)
mcp.resource("devopspilot://deployment/config")(get_deployment_config)
mcp.resource("devopspilot://docs/runbook")(get_diagnostic_runbook)

# MCP prompts
mcp.prompt()(analyze_pipeline_failure)
mcp.prompt()(assess_deployment_readiness)
mcp.prompt()(investigate_incident)

if __name__ == "__main__":
    mcp.run()
