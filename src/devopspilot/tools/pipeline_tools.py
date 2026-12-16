def evaluate_pipeline_status(
    total_jobs: int,
    successful_jobs: int,
    failed_jobs: int,
) -> dict:
    """Evaluate pipeline status using job execution counts."""

    if total_jobs <= 0:
        return {"error": "Total jobs must be greater than zero"}

    if successful_jobs < 0 or failed_jobs < 0:
        return {"error": "Job counts cannot be negative"}

    if successful_jobs + failed_jobs > total_jobs:
        return {"error": "Job counts exceed total jobs"}

    pending_jobs = total_jobs - successful_jobs - failed_jobs

    success_rate = round((successful_jobs / total_jobs) * 100, 2)

    if failed_jobs > 0:
        status = "FAILED"
    elif pending_jobs > 0:
        status = "INCOMPLETE"
    else:
        status = "SUCCESS"

    return {
        "total_jobs": total_jobs,
        "successful_jobs": successful_jobs,
        "failed_jobs": failed_jobs,
        "pending_jobs": pending_jobs,
        "success_rate": success_rate,
        "pipeline_status": status,
        "deployment_ready": status == "SUCCESS",
    }
