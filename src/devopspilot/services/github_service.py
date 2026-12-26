from typing import Any


def summarize_workflow(
    workflow: dict[str, Any],
) -> dict[str, Any]:
    """Extract relevant workflow information."""

    return {
        "id": workflow.get("id"),
        "name": workflow.get("name"),
        "path": workflow.get("path"),
        "state": workflow.get("state"),
        "url": workflow.get("html_url"),
    }


def summarize_workflow_run(
    run: dict[str, Any],
) -> dict[str, Any]:
    """Extract relevant workflow execution information."""

    status = run.get("status")
    conclusion = run.get("conclusion")

    return {
        "id": run.get("id"),
        "name": run.get("name"),
        "run_number": run.get("run_number"),
        "status": status,
        "conclusion": conclusion,
        "branch": run.get("head_branch"),
        "commit_sha": run.get("head_sha"),
        "event": run.get("event"),
        "created_at": run.get("created_at"),
        "updated_at": run.get("updated_at"),
        "url": run.get("html_url"),
        "pipeline_passed": (status == "completed" and conclusion == "success"),
    }


def summarize_workflows(
    response: dict[str, Any],
) -> dict[str, Any]:
    """Summarize a workflow list response."""

    workflows = [
        summarize_workflow(workflow) for workflow in response.get("workflows", [])
    ]

    return {
        "total_count": response.get("total_count", 0),
        "returned_count": len(workflows),
        "workflows": workflows,
    }


def summarize_workflow_runs(
    response: dict[str, Any],
) -> dict[str, Any]:
    """Summarize a workflow run list response."""

    runs = [summarize_workflow_run(run) for run in response.get("workflow_runs", [])]

    return {
        "total_count": response.get("total_count", 0),
        "returned_count": len(runs),
        "workflow_runs": runs,
    }
