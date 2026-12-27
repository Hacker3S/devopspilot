import json

from devopspilot.clients.github_client import GitHubClient
from devopspilot.config import load_github_config
from devopspilot.exceptions import GitHubAPIError
from devopspilot.services.github_service import (
    summarize_workflow_run,
    summarize_workflow_runs,
    summarize_workflows,
)


def main() -> None:
    try:
        config = load_github_config()

        print(f"Repository: {config.owner}/{config.repo}")

        with GitHubClient(config) as client:
            workflows = summarize_workflows(client.list_workflows(limit=10))

            print("\nAvailable workflows:")
            print(json.dumps(workflows, indent=4))

            runs = summarize_workflow_runs(client.list_workflow_runs(limit=5))

            print("\nRecent workflow runs:")
            print(json.dumps(runs, indent=4))

            if not runs["workflow_runs"]:
                print("\nNo workflow runs found.")
                return

            run_id = runs["workflow_runs"][0]["id"]

            if run_id is None:
                raise GitHubAPIError("Workflow run ID is missing.")

            run = summarize_workflow_run(client.get_workflow_run(run_id))

            print("\nSelected workflow run details:")
            print(json.dumps(run, indent=4))

        print("\nWorkflow retrieval completed successfully.")

    except ValueError as error:
        print(f"Configuration or input error: {error}")
        raise SystemExit(1) from None

    except GitHubAPIError as error:
        print(f"GitHub error: {error}")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
