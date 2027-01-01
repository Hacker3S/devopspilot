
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
- MCP Python SDK (`>=2.3.0`)
- uv
- Docker Python SDK (`>=7.2.0`) & Docker Desktop
- GitHub Actions REST API
- Pytest & pytest-cov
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

Phase 6: DevOps Incident Detective - Completed (25 MCP capabilities: 19 tools, 3 resources, 3 prompts)

## Implemented MCP Capabilities

### Tools

| Tool | Description |
|---|---|
| `get_project_status` | Returns project metadata and demo status |
| `evaluate_pipeline_status` | Evaluates pipeline job counts and readiness |
| `get_github_repository` | Retrieve repository metadata |
| `list_github_workflows` | List repository workflows |
| `list_github_workflow_runs` | Retrieve recent workflow executions |
| `get_github_workflow_run` | Inspect a specific workflow run |
| `analyze_github_pipeline` | Analyze workflow jobs, failed steps and pipeline readiness |
| `get_docker_status` | Retrieve local Docker Engine availability, versions and capacity |
| `list_docker_containers` | List local Docker containers with bounded limits and truncation metadata |
| `inspect_docker_container` | Inspect allowlisted container runtime state and health classification |
| `get_docker_container_stats` | Retrieve non-streaming CPU and memory stats for a running container |
| `analyze_docker_health` | Evaluate fleet-wide container health conservatively |
| `check_application_health` | Probe an operator-allowlisted loopback HTTP health target |
| `evaluate_deployment_readiness` | Evaluate GitHub, Docker, and HTTP health evidence into a deterministic gate decision |
| `get_deployment_requirements` | Return configured readiness policy and requirements for a named target |
| `analyze_container_logs` | Return bounded, sanitized container log findings for an approved target |
| `get_incident_timeline` | Construct a UTC-normalized incident timeline from collected evidence |
| `diagnose_incident` | Collect multi-source evidence and return a structured incident report |
| `recommend_incident_recovery` | Return evidence-based, non-destructive recovery recommendations |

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

The project includes 157 automated unit and integration tests covering
core tools, resources, prompts, GitHub integration, Docker integration,
HTTP health checking, deployment readiness policy, log sanitization,
incident investigation, input validation, and security metadata.

Run tests:

    uv run pytest -v

Run code coverage:

    uv run pytest --cov=devopspilot --cov-report=term-missing --cov-report=html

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
- [x] GitHub Actions API integration
- [x] Docker monitoring integration
- [x] Deployment Readiness Gate
- [x] DevOps Incident Detective
- [ ] Automated CI/CD pipeline
- [ ] Dockerized MCP server
- [ ] Documentation and demonstration

## Current Limitations

Infrastructure data is currently simulated or static.
Live GitHub and Docker integrations are planned
for subsequent development phases.

## GitHub Actions Integration

DevOpsPilot integrates with the GitHub REST API to retrieve and analyze real CI/CD pipeline execution data.

### GitHub MCP Tools

| Tool | Description |
|---|---|
| `get_github_repository` | Retrieve repository metadata |
| `list_github_workflows` | List repository workflows |
| `list_github_workflow_runs` | Retrieve recent workflow executions |
| `get_github_workflow_run` | Inspect a specific workflow run |
| `analyze_github_pipeline` | Analyze workflow jobs, failed steps and pipeline readiness |

### Security Features

- Read-only GitHub authentication using fine-grained personal access tokens.
- Environment-based credential management.
- Strict API endpoint validation.
- HTTPS verification and redirect protection.
- Structured MCP error responses.
- Primary and secondary rate-limit detection.
- Retry guidance and per-client cooldown protection.
- Bounded pagination with duplicate detection.
- Conservative pipeline readiness evaluation for incomplete data.
- Explicit untrusted-data labeling for external GitHub responses.

### Configuration

Copy `.env.example` to `.env` and configure:

```env
GITHUB_TOKEN=
GITHUB_OWNER=
GITHUB_REPO=
```

Never commit credentials or environment files containing secrets.

### Testing

```bash
uv run ruff check .
uv run pytest -v
uv run pytest --cov=devopspilot --cov-report=term-missing
```

### Current Limitations

- GitHub integration is read-only.
- Pipeline readiness currently evaluates GitHub workflow evidence only.
- Pagination is bounded to 10 pages and 1,000 jobs.
- Pagination does not guarantee an atomic snapshot.
- Rate-limit cooldown is maintained per client instance.
- External data labeling mitigates but does not eliminate prompt injection risk.

Docker monitoring is integrated for local Docker Desktop environments; comprehensive deployment readiness gating is planned for Day 5.

## Docker Monitoring Integration

DevOpsPilot integrates with the local Docker Engine via the official Docker Python SDK (`docker`) to provide read-only container diagnostics and fleet-wide health monitoring.

### Architecture

- `src/devopspilot/clients/docker_client.py`: Reusable `DockerClient` with dependency injection, context-manager lifecycle, finite timeouts, local-only endpoint enforcement, strict identifier/limit validation, truncation detection, and structured exception mapping.
- `src/devopspilot/services/docker_service.py`: Pure summarization, CPU/memory calculation, and conservative health-classification logic.
- `src/devopspilot/tools/docker_tools.py`: Five read-only MCP tools registered in `server.py` with `ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)`.

### Docker MCP Tools

| Tool | Parameters | Description |
|---|---|---|
| `get_docker_status` | None | Check local Docker Engine availability, versions, OS/arch, container counts, images, CPU, and memory |
| `list_docker_containers` | `include_stopped: bool = True`, `limit: int = 20` | Bounded container listing (max 100) with explicit `truncated` and `data_complete` flags |
| `inspect_docker_container` | `container: str` | Allowlisted runtime state, restart count, health status, and timestamps |
| `get_docker_container_stats` | `container: str` | Single non-streaming CPU and memory usage snapshot for a running container |
| `analyze_docker_health` | `include_stopped: bool = True`, `limit: int = 50` | Conservative fleet-wide health classification (`all_containers_healthy` is `False` on empty/incomplete/truncated results) |

### Docker Desktop Requirements

- Docker Desktop (or a local Docker Engine accessible via `npipe://` on Windows or `unix://` on Linux/macOS) must be running.
- Remote `DOCKER_HOST` endpoints (such as `tcp://`, `http://`, `https://`, `ssh://`) are explicitly rejected.

### Health Classification Rules

- `HEALTHY`: Running, configured health check is `healthy`, and no contradictory runtime failures exist.
- `UNHEALTHY`: Stopped/exited/created, `paused`, `restarting`, `dead`, `OOMKilled`, or failing health check (`unhealthy`).
- `STARTING`: Running with a health check still in `starting` state.
- `UNKNOWN`: Missing health-check evidence or insufficient runtime information.

### CPU and Memory Monitoring

- **CPU Percentage**: Calculated from `(cpu_delta / system_delta) * online_cpus * 100.0` (falling back to `len(percpu_usage)` if `online_cpus` is absent). Returns `null` if deltas are zero/negative or metrics are missing.
- **Memory Working Usage**: Subtracts Linux cgroup `inactive_file` (or `total_inactive_file`) cache from `memory_stats.usage` when available, and computes `memory_percentage` against `memory_stats.limit`. Returns `null` rather than inventing values when metrics are unavailable.

### Security Decisions

- **Explicit Allowlist**: Never returns container environment variables, credentials, raw inspection payloads, host mount paths, arbitrary labels, command arguments, raw health-check output, or raw container logs.
- **Untrusted Data Labeling**: All Docker tool responses are wrapped with `_security.source = "docker_engine"`, `trusted = False`, and `execution_authorized = False`. Security labeling mitigates but does not guarantee prompt injection prevention.
- **Privileged Daemon Access**: Access to the Docker daemon socket/pipe is inherently privileged even though DevOpsPilot exposes only read-only MCP methods; a read-only socket mount does not provide daemon-level authorization.
- **No Raw Exception Leakage**: Internal errors map to structured `DockerError` subclasses without exposing raw exception strings.

### Current Limitations

- Fleet-wide `analyze_docker_health` does not replace deployment-specific readiness gating (planned for Day 5).
- Windows containers or first-read stats snapshots may omit `system_cpu_usage` or `inactive_file` cache metrics, yielding `null` for affected fields.
- Container listing is bounded to 100 containers per call.
- No mutating Docker operations (create, start, stop, restart, remove, exec) are exposed.

## Deployment Readiness Gate

DevOpsPilot implements an evidence-based, advisory **Deployment Readiness Gate** (running-candidate promotion gate) that separates external evidence collection from deterministic policy evaluation.

### Architecture

- `src/devopspilot/models/readiness.py`: Typed enums (`CheckStatus`, `ReadinessDecision`, `ArtifactVerificationStatus`) and frozen dataclasses (`FreshnessPolicy`, `HealthTargetConfig`, `DeploymentTargetConfig`, `HttpHealthCheckResult`, `CheckResult`, `ReadinessEvaluationResult`).
- `src/devopspilot/clients/health_client.py`: Reusable `HealthClient` using `httpx` with strict SSRF prevention, redirect rejection, `trust_env=False`, TLS verification, finite timeouts, and bodyless streaming.
- `src/devopspilot/services/readiness_service.py`: Independent collectors (`collect_github_pipeline_evidence`, `collect_docker_container_evidence`, `collect_http_health_evidence`) and pure deterministic policy evaluation (`evaluate_readiness_policy`).
- `src/devopspilot/tools/readiness_tools.py`: Three read-only MCP tools registered in `server.py`.

### Readiness MCP Tools

| Tool | Parameters | Description |
|---|---|---|
| `check_application_health` | `target: str` | Probe an operator-allowlisted named HTTP health target |
| `evaluate_deployment_readiness` | `target: str`, `run_id: int \| None = None` | Collect GitHub, Docker, and HTTP evidence and evaluate the readiness gate |
| `get_deployment_requirements` | `target: str` | Return configured target policy and requirements without secrets |

### Decision Truth Table

| GitHub Pipeline | Docker Containers | Application HTTP Health | Gate Decision | `deployment_ready` |
|---|---|---|---|---|
| `PASS` | `PASS` | `PASS` | `READY` | `true` |
| Any `FAIL` | Any | Any | `BLOCKED` | `false` |
| Any | Any `FAIL` | Any | `BLOCKED` | `false` |
| Any | Any | Any `FAIL` | `BLOCKED` | `false` |
| No `FAIL`, >=1 `UNKNOWN` | No `FAIL`, >=1 `UNKNOWN` | No `FAIL`, >=1 `UNKNOWN` | `UNKNOWN` | `false` |

- Definitive `FAIL` always takes precedence over `UNKNOWN`.
- Empty, stale, or incomplete evidence never produces `READY`.
- Weighted scores are never used to override mandatory failures.

### Configuration

Configure named targets in `.env` (see `.env.example`):

- `DEVOPSPILOT_READINESS_MAX_AGE_SECONDS` (default: `86400`)
- `DEVOPSPILOT_HEALTH_TARGETS_JSON` (default: `local-app` -> `http://127.0.0.1:8080/health`)
- `DEVOPSPILOT_DEPLOYMENT_TARGETS_JSON` (default: `devopspilot-local`)

MCP callers cannot disable mandatory checks or supply arbitrary health URLs.

### Security and SSRF Prevention

- Only `http` and `https` schemes are permitted.
- Embedded URL credentials, `@` in netloc, and URL fragments are rejected.
- Only canonical literal loopback IP addresses (`127.0.0.1`, `::1`) are allowlisted by default; hostnames, private/LAN IPs, `0.0.0.0`, and cloud metadata endpoints (`169.254.169.254`) are rejected to prevent SSRF and DNS rebinding.
- Redirects (`follow_redirects=False`) and environment proxies (`trust_env=False`) are disabled.
- Unexpected HTTP statuses (including `3xx` redirects) are classified as `FAIL`; timeouts and connection errors are classified conservatively as `UNKNOWN`.
- Aggregated readiness responses carry `_security.source = "deployment_readiness"`, `trusted = False`, and `execution_authorized = False`.

### Artifact Identity and Scope Limitations

- **Running-Candidate Promotion Gate**: Docker and HTTP checks evaluate an already-running candidate, not an application that has never been deployed.
- **Build Equivalence**: A passing GitHub Actions run does **not** prove the running Docker container contains the same build unless `expected_image` (or `sha256:` digest) is configured and verified (`artifact_identity.pipeline_proves_running_container` is always `false`).
- **Evidence Freshness**: GitHub pipeline evidence older than `freshness_policy.max_age_seconds` is rejected as `UNKNOWN` (stale).

### Example Readiness Report

```json
{
  "target": "devopspilot-local",
  "application": "devopspilot",
  "environment": "development",
  "gate_type": "running_candidate_promotion",
  "decision": "BLOCKED",
  "deployment_ready": false,
  "checks": {
    "github_pipeline": { "status": "FAIL" },
    "docker_containers": { "status": "PASS" },
    "application_http_health": { "status": "PASS" }
  },
  "blocking_reasons": [
    "github_pipeline: Workflow run concluded with 'failure'."
  ],
  "artifact_identity": {
    "status": "NOT_REQUIRED",
    "pipeline_proves_running_container": false
  }
}
```

## DevOps Incident Detective

DevOpsPilot implements an evidence-based, non-destructive **DevOps Incident Detective** that correlates GitHub Actions, Docker container runtime state, bounded/sanitized container logs, and loopback HTTP health probes into deterministic incident reports.

### Architecture

- `src/devopspilot/models/incident.py`: Typed enums (`IncidentSeverity`, `HypothesisConfidence`, `IncidentStatus`) and frozen dataclasses (`LogFinding`, `LogAnalysisResult`, `EvidenceRecord`, `TimelineEvent`, `RootCauseHypothesis`, `RecoveryRecommendation`, `IncidentReport`).
- `src/devopspilot/clients/docker_client.py`: Extended with `get_container_logs(...)` enforcing `tail` (default 100, max 500), `lookback_minutes` (default 15, max 60), `max_bytes` (max 256 KiB during streaming), `follow=False`, finite timeouts, and reliable stream closure. No raw log retrieval MCP tool is exposed.
- `src/devopspilot/services/log_service.py`: Linear-time secret redaction, terminal control-character normalization, and deterministic error-signature classification (`out_of_memory`, `database_connection_failure`, `connection_refused`, `network_dns_failure`, `timeout_error`, `permission_denied`, `address_already_in_use`, `missing_configuration`, `http_5xx_error`, `restart_crash_indicator`, `application_exception`).
- `src/devopspilot/services/incident_service.py`: Independent multi-source evidence collection, UTC-normalized timeline builder, deterministic impact-based severity rules, and ranked root cause hypothesis engine.
- `src/devopspilot/tools/incident_tools.py`: Four read-only MCP tools registered in `server.py`.

### Incident Detective MCP Tools

| Tool | Parameters | Description |
|---|---|---|
| `analyze_container_logs` | `target: str`, `tail: int = 100`, `lookback_minutes: int = 15` | Return bounded, sanitized log findings for an approved target |
| `get_incident_timeline` | `target: str`, `run_id: int \| None = None` | Return UTC-normalized chronological events and undated observations |
| `diagnose_incident` | `target: str`, `symptom: str \| None = None`, `run_id: int \| None = None` | Collect evidence and return a structured `IncidentReport` |
| `recommend_incident_recovery` | `target: str`, `symptom: str \| None = None`, `run_id: int \| None = None` | Return prioritized, non-destructive, human-approved recommendations |

### Deterministic Severity Rules

- `CRITICAL`: Confirmed active outage with explicit supporting evidence of critical or widespread service impact.
- `HIGH`: Confirmed target application outage (e.g., `OOMKilled=true`, container failure, or HTTP health failure) without inferred business/customer impact.
- `MEDIUM`: Degraded or partial runtime state (e.g., HTTP probe timeout with healthy container, or error signatures in logs while runtime probes pass).
- `LOW`: All runtime checks pass (`NO_ACTIVE_INCIDENT`) or CI/CD-only failure with healthy runtime (`CI_CD_FAILURE_ONLY`).
- `UNKNOWN`: Both Docker and HTTP runtime evidence are unavailable or inconclusive.

### Log Sanitization & Security Limitations

- Pattern-based redaction strips Bearer tokens, GitHub PATs, cloud keys, JWTs, DB URI credentials, private key blocks, cookies, sensitive query params, and key-value secrets.
- **Limitation:** Pattern-based redaction reduces exposure risk but cannot guarantee removal of every possible sensitive value.
- All log findings, symptoms, and external payloads are labeled untrusted (`_security.source = "docker_logs"` or `"incident_investigation"`), and `automatic_recovery` is always `false`.

### Example Incident Report

```json
{
  "investigation_id": "inc-a1b2c3d4e5f6",
  "target": "devopspilot-local",
  "incident_status": "ACTIVE_INCIDENT",
  "severity": "CRITICAL",
  "hypotheses": [
    {
      "hypothesis_id": "hyp-oom-killed",
      "cause_category": "out_of_memory_termination",
      "confidence": "HIGH",
      "supporting_evidence_ids": ["ev-docker-containers"]
    }
  ],
  "automatic_recovery": false
}
```

