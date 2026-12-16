
# DevOpsPilot

An AI-powered DevOps assistant built using the Model Context
Protocol (MCP), designed to connect AI assistants with
development and infrastructure tools.

## Project Status

Under active development - v0.1.0

## Objectives

- Build a custom MCP server using Python.
- Integrate GitHub Actions for CI/CD monitoring.
- Monitor Docker containers and application health.
- Implement automated deployment readiness checks.
- Enable evidence-based DevOps incident analysis.

## Technology Stack

- Python 3.12
- MCP Python SDK
- uv
- Docker (planned)
- GitHub Actions (planned)
- Pytest
- Ruff

## Implemented Features

- Custom MCP server initialization
- STDIO-based communication
- MCP tool registration
- Project status tool
- Successful testing using MCP Inspector

## Getting Started

Clone the repository and navigate to the project directory.

Install dependencies:

    uv sync

Launch MCP Inspector:

    uv run mcp dev src/devopspilot/server.py

## Available MCP Tools

| Tool | Description |
|------|-------------|
| get_project_status | Returns project metadata and a demo health status |

## Roadmap

- [x] Project initialization
- [x] Basic MCP server
- [x] MCP Inspector testing
- [ ] MCP tools, resources and prompts
- [ ] GitHub Actions integration
- [ ] Docker monitoring
- [ ] Deployment Readiness Gate
- [ ] DevOps Incident Detective
- [ ] Automated testing and CI/CD
- [ ] Containerization and documentation

## Purpose

This project explores the practical integration of AI,
Model Context Protocol and modern DevOps workflows through
hands-on engineering.


## Current Development Status

Phase 1: MCP Foundations - Completed

## Implemented MCP Capabilities

### Tools

| Tool | Description |
|---|---|
| get_project_status | Returns project metadata and demo status |
| evaluate_pipeline_status | Evaluates pipeline job counts and readiness |

### Resources

| Resource URI | Description |
|---|---|
| devopspilot://project/info | Project metadata |
| devopspilot://deployment/config | Sample deployment configuration |
| devopspilot://docs/runbook | DevOps diagnostic runbook |

### Prompts

| Prompt | Description |
|---|---|
| analyze_pipeline_failure | Structured pipeline failure analysis |
| assess_deployment_readiness | Deployment readiness assessment |
| investigate_incident | Evidence-based incident investigation |

## Project Architecture

    src/devopspilot/
    ├── server.py
    ├── tools/
    │   ├── project_tools.py
    │   └── pipeline_tools.py
    ├── resources/
    │   └── project_resources.py
    └── prompts/
        └── diagnostic_prompts.py

    tests/
    ├── test_project_tools.py
    ├── test_pipeline_tools.py
    ├── test_resources.py
    └── test_prompts.py

## Testing and Code Quality

The project includes 28 automated unit tests covering
tools, resources, prompts and input validation.

Run tests:

    uv run pytest -v

Run code coverage:

    uv run pytest --cov=devopspilot --cov-report=term-missing

Run linting:

    uv run ruff check .

Check formatting:

    uv run ruff format --check .

## Security Principles

- Read-only infrastructure integrations
- No hardcoded credentials
- Evidence-based diagnostic reports
- Treat external logs as untrusted data
- Human approval for sensitive operations

## Roadmap

- [x] MCP server initialization
- [x] MCP tools
- [x] MCP resources
- [x] MCP prompts
- [x] Modular architecture
- [x] Automated unit testing
- [ ] GitHub Actions API integration
- [ ] Docker monitoring integration
- [ ] Deployment Readiness Gate
- [ ] DevOps Incident Detective
- [ ] Automated CI/CD pipeline
- [ ] Dockerized MCP server
- [ ] Documentation and demonstration

## Current Limitations

Infrastructure data is currently simulated or static.
Live GitHub and Docker integrations are planned
for subsequent development phases.
