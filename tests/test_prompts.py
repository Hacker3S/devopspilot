from devopspilot.prompts.diagnostic_prompts import (
    analyze_pipeline_failure,
    assess_deployment_readiness,
    investigate_incident,
)


def test_pipeline_failure_prompt():
    result = analyze_pipeline_failure("demo/devopspilot")

    assert "demo/devopspilot" in result
    assert "root causes" in result


def test_deployment_readiness_prompt():
    result = assess_deployment_readiness("sample-app", "staging")

    assert "sample-app" in result
    assert "Environment: staging" in result


def test_default_environment():
    result = assess_deployment_readiness("sample-app")

    assert "Environment: development" in result


def test_incident_investigation_prompt():
    result = investigate_incident(
        "sample-app",
        "Application returning HTTP 500",
    )

    assert "sample-app" in result
    assert "Application returning HTTP 500" in result


def test_incident_security_instructions():
    result = investigate_incident("sample-app", "Crash")

    assert "Never expose secrets" in result
    assert "Do not execute destructive" in result
