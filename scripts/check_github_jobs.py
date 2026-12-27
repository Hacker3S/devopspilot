import argparse
import json

from devopspilot.clients.github_client import GitHubClient
from devopspilot.config import load_github_config
from devopspilot.exceptions import GitHubAPIError
from devopspilot.services.github_service import (
    summarize_workflow_job,
    summarize_workflow_jobs,
    summarize_workflow_run,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Analyze GitHub Actions workflow jobs."
    )

    parser.add_argument(
        "--run-id",
        type=int,
        help="Specific workflow run ID",
    )

    args = parser.parse_args()

    try:
        config = load_github_config()

        with GitHubClient(config) as client:
            run_id = args.run_id

            if run_id is None:
                response = client.list_workflow_runs(limit=1)

                runs = response.get("workflow_runs", [])

                if not runs:
                    print("No workflow runs found.")
                    return

                run_id = runs[0]["id"]

            run = summarize_workflow_run(client.get_workflow_run(run_id))

            print("\nWorkflow run:")
            print(json.dumps(run, indent=4))

            analysis = summarize_workflow_jobs(client.list_workflow_jobs(run_id))

            print("\nWorkflow job analysis:")
            print(json.dumps(analysis, indent=4))

            failed_jobs = analysis["failed_job_details"]

            if failed_jobs:
                print("\nFailed job details:")

                for failed_job in failed_jobs:
                    job_id = failed_job["id"]

                    if job_id is None:
                        continue

                    job = summarize_workflow_job(client.get_workflow_job(job_id))

                    print(json.dumps(job, indent=4))

            else:
                print("\nNo failed jobs found in retrieved results.")

            if not analysis["data_complete"]:
                print("\nWarning: Job results may be incomplete.")

        print("\nJob analysis completed successfully.")

    except (ValueError, GitHubAPIError) as error:
        print(f"Error: {error}")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
