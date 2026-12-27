from mcp.types import CallToolResult

from devopspilot.tools.github_tools import (
    analyze_github_pipeline,
    get_github_repository,
    get_github_workflow_run,
    list_github_workflow_runs,
    list_github_workflows,
)


def main() -> None:
    result = get_github_repository()

    assert isinstance(result, CallToolResult)
    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["full_name"]

    print("[PASS] Successful repository response")

    test_cases = [
        (
            "Workflow limit zero",
            list_github_workflows,
            {"limit": 0},
        ),
        (
            "Workflow run limit 101",
            list_github_workflow_runs,
            {"limit": 101},
        ),
        (
            "Negative workflow run ID",
            get_github_workflow_run,
            {"run_id": -1},
        ),
        (
            "Zero workflow run ID",
            get_github_workflow_run,
            {"run_id": 0},
        ),
        (
            "Negative pipeline run ID",
            analyze_github_pipeline,
            {"run_id": -1},
        ),
        (
            "Conflicting pipeline parameters",
            analyze_github_pipeline,
            {"run_id": 123, "branch": "main"},
        ),
    ]

    for name, tool, parameters in test_cases:
        result = tool(**parameters)

        assert isinstance(result, CallToolResult)
        assert result.is_error is True
        assert result.structured_content is not None

        error = result.structured_content["error"]

        assert error["code"] == "INVALID_INPUT"
        assert error["retryable"] is False

        print(f"[PASS] {name}")

    print("\nAll MCP tool integration checks passed.")


if __name__ == "__main__":
    main()
