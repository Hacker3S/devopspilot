from typing import Any


def summarize_workflow(
    workflow: dict[str, Any],
) -> dict[str, Any]:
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
    runs = [summarize_workflow_run(run) for run in response.get("workflow_runs", [])]

    return {
        "total_count": response.get("total_count", 0),
        "returned_count": len(runs),
        "workflow_runs": runs,
    }


def summarize_workflow_step(
    step: dict[str, Any],
) -> dict[str, Any]:
    return {
        "number": step.get("number"),
        "name": step.get("name"),
        "status": step.get("status"),
        "conclusion": step.get("conclusion"),
        "started_at": step.get("started_at"),
        "completed_at": step.get("completed_at"),
    }


def summarize_workflow_job(
    job: dict[str, Any],
) -> dict[str, Any]:
    steps = [summarize_workflow_step(step) for step in job.get("steps", [])]

    failed_steps = [step for step in steps if step["conclusion"] == "failure"]

    return {
        "id": job.get("id"),
        "name": job.get("name"),
        "status": job.get("status"),
        "conclusion": job.get("conclusion"),
        "started_at": job.get("started_at"),
        "completed_at": job.get("completed_at"),
        "runner_name": job.get("runner_name"),
        "url": job.get("html_url"),
        "steps": steps,
        "failed_steps": failed_steps,
        "failed_step_count": len(failed_steps),
    }


def summarize_workflow_jobs(
    response: dict[str, Any],
) -> dict[str, Any]:
    jobs = [summarize_workflow_job(job) for job in response.get("jobs", [])]

    successful_jobs = [
        job
        for job in jobs
        if job["status"] == "completed" and job["conclusion"] == "success"
    ]

    failed_jobs = [
        job
        for job in jobs
        if job["status"] == "completed" and job["conclusion"] == "failure"
    ]

    pending_jobs = [job for job in jobs if job["status"] != "completed"]

    other_jobs = [
        job
        for job in jobs
        if job["status"] == "completed"
        and job["conclusion"] not in ("success", "failure")
    ]

    returned_count = len(jobs)
    total_count = response.get("total_count")
    pagination = response.get("pagination")

    count_matches = (
        type(total_count) is int and total_count >= 0 and total_count == returned_count
    )

    if pagination is None:
        data_complete = count_matches

    elif isinstance(pagination, dict):
        data_complete = (
            count_matches
            and pagination.get("data_complete") is True
            and pagination.get("returned_count") == returned_count
            and pagination.get("total_count") == total_count
        )

    else:
        data_complete = False

    success_rate = (
        round(
            len(successful_jobs) / returned_count * 100,
            2,
        )
        if returned_count > 0
        else None
    )

    return {
        "total_count": total_count,
        "returned_count": returned_count,
        "data_complete": data_complete,
        "pagination": pagination,
        "successful_jobs": len(successful_jobs),
        "failed_jobs": len(failed_jobs),
        "pending_jobs": len(pending_jobs),
        "other_jobs": len(other_jobs),
        "success_rate": success_rate,
        "all_jobs_successful": (
            data_complete
            and returned_count > 0
            and len(successful_jobs) == returned_count
        ),
        "failed_job_details": failed_jobs,
        "jobs": jobs,
    }
