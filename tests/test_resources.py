import json

from devopspilot.resources.project_resources import (
    get_deployment_config,
    get_diagnostic_runbook,
    get_project_info,
)


def test_project_info():
    result = json.loads(get_project_info())

    assert result["name"] == "DevOpsPilot"
    assert result["version"] == "0.1.0"


def test_technology_stack():
    result = json.loads(get_project_info())

    assert "Python" in result["technology_stack"]
    assert "MCP" in result["technology_stack"]


def test_deployment_config():
    result = json.loads(get_deployment_config())

    assert result["environment"] == "development"
    assert result["expected_http_status"] == 200


def test_automatic_deployment_disabled():
    result = json.loads(get_deployment_config())

    assert result["automatic_deployment"] is False


def test_readiness_requirements():
    result = json.loads(get_deployment_config())
    requirements = result["readiness_requirements"]

    assert requirements["pipeline_success"] is True
    assert requirements["container_running"] is True
    assert requirements["application_healthy"] is True


def test_diagnostic_runbook():
    result = get_diagnostic_runbook()

    assert "Pipeline Failure" in result
    assert "Docker Container Failure" in result
    assert "Application Health Failure" in result
    assert "Security Rules" in result
