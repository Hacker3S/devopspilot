from mcp.types import CallToolResult

from devopspilot.clients.github_client import GitHubClient
from devopspilot.config import load_github_config
from devopspilot.error_handler import (
    build_mcp_error,
    build_mcp_success,
)
from devopspilot.exceptions import (
    GitHubAPIError,
    GitHubNotFoundError,
    InputValidationError,
)
from devopspilot.services.github_service import (
    summarize_workflow_jobs,
    summarize_workflow_run,
    summarize_workflow_runs,
    summarize_workflows,
)


def get_github_repository() -> CallToolResult:
    """Retrieve information about the configured GitHub repository."""

    try:
        config = load_github_config()

        with GitHubClient(config) as client:
            repository = client.get_repository()

        return build_mcp_success(
            {
                "name": repository.get("name"),
                "full_name": repository.get("full_name"),
                "description": repository.get("description"),
                "private": repository.get("private"),
                "default_branch": repository.get("default_branch"),
                "language": repository.get("language"),
                "stars": repository.get("stargazers_count"),
                "forks": repository.get("forks_count"),
                "url": repository.get("html_url"),
            }
        )

    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)


def list_github_workflows(
    limit: int = 10,
) -> CallToolResult:
    """List workflows in the configured GitHub repository."""

    try:
        config = load_github_config()

        with GitHubClient(config) as client:
            response = client.list_workflows(limit=limit)

        return build_mcp_success(summarize_workflows(response))

    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)


def list_github_workflow_runs(
    limit: int = 5,
    branch: str | None = None,
) -> CallToolResult:
    """Retrieve recent workflow runs, optionally filtered by branch."""

    try:
        config = load_github_config()

        with GitHubClient(config) as client:
            response = client.list_workflow_runs(
                limit=limit,
                branch=branch,
            )

        return build_mcp_success(summarize_workflow_runs(response))

    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)


def get_github_workflow_run(
    run_id: int,
) -> CallToolResult:
    """Retrieve details about a specific GitHub Actions run."""

    try:
        config = load_github_config()

        with GitHubClient(config) as client:
            response = client.get_workflow_run(run_id)

        return build_mcp_success(summarize_workflow_run(response))

    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)


def analyze_github_pipeline(
    run_id: int | None = None,
    branch: str | None = None,
) -> CallToolResult:
    """Analyze a workflow run, including jobs and failed steps."""

    try:
        if run_id is not None and branch is not None:
            raise InputValidationError("Provide either run_id or branch, not both.")

        config = load_github_config()

        with GitHubClient(config) as client:
            if run_id is None:
                response = client.list_workflow_runs(
                    limit=1,
                    branch=branch,
                )

                runs = response.get("workflow_runs", [])

                if not runs:
                    raise GitHubNotFoundError("No workflow runs found.")

                run_id = runs[0].get("id")

                if not isinstance(run_id, int):
                    raise GitHubAPIError("Workflow run ID is missing or invalid.")

            run = summarize_workflow_run(client.get_workflow_run(run_id))

            analysis = summarize_workflow_jobs(client.list_workflow_jobs(run_id))

        return build_mcp_success(
            {
                "repository": f"{config.owner}/{config.repo}",
                "workflow_run": run,
                "job_analysis": analysis,
                "pipeline_check_passed": (
                    run["pipeline_passed"] and analysis["all_jobs_successful"]
                ),
            }
        )

    except Exception as error:  # noqa: BLE001
        return build_mcp_error(error)
