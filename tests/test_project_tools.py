from datetime import datetime

from devopspilot.tools.project_tools import get_project_status


def test_project_name():
    result = get_project_status()
    assert result["project"] == "DevOpsPilot"


def test_project_version():
    result = get_project_status()
    assert result["version"] == "0.1.0"


def test_project_health():
    result = get_project_status()
    assert result["status"] == "healthy"


def test_project_timestamp():
    result = get_project_status()
    timestamp = datetime.fromisoformat(result["timestamp"])
    assert timestamp.tzinfo is not None
