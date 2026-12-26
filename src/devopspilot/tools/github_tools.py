from typing import Any

from devopspilot.clients.github_client import GitHubClient
from devopspilot.config import load_github_config
from devopspilot.exceptions import GitHubAPIError
from devopspilot.services.github_service import (
    summarize_workflow_jobs,
    summarize_workflow_run,
    summarize_workflow_runs,
    summarize_workflows,
)


def get_github_repository() -> dict[str, Any]:
    """Retrieve information about the configured GitHub repository."""

    try:
        config = load_github_config()

        with GitHubClient(config) as client:
            repository = client.get_repository()

        return {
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

    except (ValueError, GitHubAPIError) as error:
        return {"error": str(error)}


def list_github_workflows(
    limit: int = 10,
) -> dict[str, Any]:
    """List GitHub Actions workflows in the configured repository."""

    try:
        config = load_github_config()

        with GitHubClient(config) as client:
            response = client.list_workflows(limit=limit)

        return summarize_workflows(response)

    except (ValueError, GitHubAPIError) as error:
        return {"error": str(error)}


def list_github_workflow_runs(
    limit: int = 5,
    branch: str | None = None,
) -> dict[str, Any]:
    """Retrieve recent GitHub Actions runs, optionally filtered by branch."""

    try:
        config = load_github_config()

        with GitHubClient(config) as client:
            response = client.list_workflow_runs(
                limit=limit,
                branch=branch,
            )

        return summarize_workflow_runs(response)

    except (ValueError, GitHubAPIError) as error:
        return {"error": str(error)}


def get_github_workflow_run(
    run_id: int,
) -> dict[str, Any]:
    """Retrieve detailed information about a specific GitHub Actions run."""

    try:
        config = load_github_config()

        with GitHubClient(config) as client:
            response = client.get_workflow_run(run_id)

        return summarize_workflow_run(response)

    except (ValueError, GitHubAPIError) as error:
        return {"error": str(error)}


def analyze_github_pipeline(
    run_id: int | None = None,
    branch: str | None = None,
) -> dict[str, Any]:
    """Analyze a GitHub Actions run, including jobs and failed steps.

    If no run ID is supplied, analyze the most recent returned
    workflow run, optionally filtered by branch.
    """

    try:
        if run_id is not None and branch is not None:
            raise ValueError("Provide either run_id or branch, not both.")

        config = load_github_config()

        with GitHubClient(config) as client:
            if run_id is None:
                response = client.list_workflow_runs(
                    limit=1,
                    branch=branch,
                )

                runs = response.get("workflow_runs", [])

                if not runs:
                    return {
                        "error": "No workflow runs found.",
                        "branch": branch,
                    }

                run_id = runs[0].get("id")

                if not isinstance(run_id, int):
                    raise GitHubAPIError("Workflow run ID is missing or invalid.")

            run = summarize_workflow_run(client.get_workflow_run(run_id))

            analysis = summarize_workflow_jobs(client.list_workflow_jobs(run_id))

        return {
            "repository": f"{config.owner}/{config.repo}",
            "workflow_run": run,
            "job_analysis": analysis,
            "pipeline_check_passed": (
                run["pipeline_passed"] and analysis["all_jobs_successful"]
            ),
        }

    except (ValueError, GitHubAPIError) as error:
        return {"error": str(error)}
