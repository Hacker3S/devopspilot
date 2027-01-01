import re
from datetime import UTC, datetime
from typing import Any

from devopspilot.models.incident import LogAnalysisResult, LogFinding

MAX_LOG_TEXT_CHARS = 262144
MAX_LOG_LINES = 500
MAX_EXCERPT_CHARS = 180
MAX_EXCERPTS_PER_CATEGORY = 3
MAX_TIMESTAMPS_PER_CATEGORY = 5

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]{0,16}[A-Za-z]")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

# Non-backtracking redaction patterns applied in priority order.
_REDACTION_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]{1,40} PRIVATE KEY-----[\s\S]{0,8192}?-----END [A-Z0-9 ]{1,40} PRIVATE KEY-----"
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (
        re.compile(r"-----BEGIN [A-Z0-9 ]{1,40} PRIVATE KEY-----[\s\S]{0,8192}$"),
        "[REDACTED_TRUNCATED_PRIVATE_KEY]",
    ),
    (
        re.compile(
            r"\b(?:gh[pousr]_[A-Za-z0-9_]{10,255}|github_pat_[A-Za-z0-9_]{10,255})\b"
        ),
        "[REDACTED_GITHUB_TOKEN]",
    ),
    (
        re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
        "[REDACTED_CLOUD_KEY]",
    ),
    (
        re.compile(r"\bAIza[0-9A-Za-z_-]{20,60}\b"),
        "[REDACTED_CLOUD_KEY]",
    ),
    (
        re.compile(
            r"\beyJ[A-Za-z0-9_-]{4,128}\.eyJ[A-Za-z0-9_-]{4,256}\.[A-Za-z0-9_-]{4,128}\b"
        ),
        "[REDACTED_JWT]",
    ),
    (
        re.compile(
            r"\b(?:postgres|postgresql|mysql|mongodb(?:\+srv)?|redis|rediss|amqp|amqps)://[^:\s/@]{1,64}:[^@\s]{1,128}@"
        ),
        "[REDACTED_DB_URI_CREDENTIALS]@",
    ),
    (
        re.compile(
            r"(?i)\b(?:authorization\s*:\s*bearer|bearer)\s+[A-Za-z0-9._~+/-]{8,512}=*"
        ),
        "Bearer [REDACTED_TOKEN]",
    ),
    (
        re.compile(r"(?i)\b(?:set-cookie|cookie)\s*:\s*[^\n]{1,512}"),
        "[REDACTED_COOKIE]",
    ),
    (
        re.compile(
            r"(?i)([?&](?:token|api_key|apikey|secret|password|passwd|auth|key|signature)=)[^&\s]{1,256}"
        ),
        r"\1[REDACTED]",
    ),
    (
        re.compile(
            r"(?i)\b(?:password|passwd|secret|api_key|apikey|access_token|auth_token|client_secret|private_key)\b\s*[:=]\s*['\"]?[^\s'\"]{1,256}['\"]?"
        ),
        "[REDACTED_CREDENTIAL]",
    ),
)

_LEADING_TIMESTAMP_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})?)\s+(.*)$"
)

_SIGNATURE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "out_of_memory",
        ("out of memory", "oomkilled", "cannot allocate memory", "memoryerror"),
    ),
    (
        "database_connection_failure",
        (
            "could not connect to server",
            "connection to database",
            "database connection",
            "operationalerror",
            "too many connections",
            "psycopg",
            "pg::",
        ),
    ),
    (
        "connection_refused",
        ("connection refused", "econnrefused"),
    ),
    (
        "network_dns_failure",
        (
            "name or service not known",
            "temporary failure in name resolution",
            "enotfound",
            "eai_again",
            "network is unreachable",
        ),
    ),
    (
        "timeout_error",
        ("timed out", "timeout", "etimedout", "deadline exceeded"),
    ),
    (
        "permission_denied",
        ("permission denied", "eacces", "eperm", "access denied", "unauthorized"),
    ),
    (
        "address_already_in_use",
        ("address already in use", "eaddrinuse"),
    ),
    (
        "missing_configuration",
        (
            "missing required",
            "not configured",
            "environment variable",
            "keyerror",
            "filenotfounderror",
            "no such file or directory",
        ),
    ),
    (
        "http_5xx_error",
        (
            '" 500 ',
            '" 502 ',
            '" 503 ',
            '" 504 ',
            "http/1.1 500",
            "http/1.1 502",
            "http/1.1 503",
            "http/1.1 504",
            "status=500",
            "status=502",
            "status=503",
            "status=504",
            "500 internal server error",
            "502 bad gateway",
            "503 service unavailable",
            "504 gateway timeout",
        ),
    ),
    (
        "restart_crash_indicator",
        (
            "crashloop",
            "segmentation fault",
            "sigkill",
            "sigterm",
            "fatal error",
            "panic:",
            "unhandled exception",
        ),
    ),
    (
        "application_exception",
        (
            "traceback (most recent call last)",
            "exception:",
            "error:",
            "critical:",
        ),
    ),
)


def _normalize_control_chars(text: str) -> str:
    cleaned = _ANSI_ESCAPE_RE.sub("", text)
    return _CONTROL_CHAR_RE.sub(" ", cleaned)


def sanitize_log_text(raw_text: str) -> tuple[str, int, bool]:
    """Normalize terminal controls and redact common secret patterns with bounded work."""

    if not isinstance(raw_text, str) or not raw_text:
        return "", 0, False

    truncated = False
    bounded = raw_text
    if len(bounded) > MAX_LOG_TEXT_CHARS:
        bounded = bounded[:MAX_LOG_TEXT_CHARS]
        truncated = True

    cleaned = _normalize_control_chars(bounded)
    redaction_count = 0
    for pattern, replacement in _REDACTION_RULES:
        cleaned, count = pattern.subn(replacement, cleaned)
        redaction_count += count

    return cleaned, redaction_count, truncated


def sanitize_untrusted_text(
    raw_text: str | None, *, max_length: int = 300
) -> str | None:
    """Sanitize untrusted user-supplied text such as incident symptoms."""

    if raw_text is None:
        return None
    if not isinstance(raw_text, str):
        raise TypeError("Symptom must be a string.")
    stripped = raw_text.strip()
    if not stripped:
        return None
    cleaned, _, _ = sanitize_log_text(stripped[:max_length])
    return cleaned.replace("\n", " ").strip()[:max_length]


def _parse_docker_log_timestamp(raw_ts: str) -> str | None:
    normalized = raw_ts.strip().replace(" ", "T")
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"
    # Truncate nanoseconds to microseconds for Python fromisoformat compatibility.
    match = re.match(
        r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(\.\d+)?([+-]\d{2}:\d{2})?$",
        normalized,
    )
    if not match:
        return None
    base, frac, tz = match.groups()
    if frac and len(frac) > 7:
        frac = frac[:7]
    iso_str = f"{base}{frac or ''}{tz or '+00:00'}"
    try:
        dt = datetime.fromisoformat(iso_str)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat()


def analyze_log_payload(
    log_payload: dict[str, Any],
    *,
    collected_at: str | None = None,
) -> LogAnalysisResult:
    """Sanitize and deterministically classify bounded container logs."""

    ts_now = collected_at or datetime.now(UTC).isoformat()
    container = str(log_payload.get("container") or "unknown")
    raw_text = str(log_payload.get("text") or "")
    bytes_collected = int(log_payload.get("bytes_collected") or 0)
    stream_truncated = bool(log_payload.get("truncated", False))
    incomplete = bool(log_payload.get("incomplete", False))

    sanitized_text, redaction_count, text_truncated = sanitize_log_text(raw_text)
    lines = sanitized_text.splitlines()
    is_truncated = stream_truncated or text_truncated
    if is_truncated and lines:
        # Drop the final potentially mid-token truncated line so partial credentials
        # cannot leak into excerpts.
        lines = lines[:-1]
    if len(lines) > MAX_LOG_LINES:
        lines = lines[-MAX_LOG_LINES:]
        is_truncated = True

    buckets: dict[str, dict[str, Any]] = {}
    undated_finding_count = 0

    for line in lines:
        if not line.strip():
            continue

        parsed_ts: str | None = None
        message = line
        ts_match = _LEADING_TIMESTAMP_RE.match(line)
        if ts_match:
            parsed_ts = _parse_docker_log_timestamp(ts_match.group(1))
            if parsed_ts is not None:
                message = ts_match.group(2)

        lowered = message.lower()
        matched_categories = [
            category
            for category, needles in _SIGNATURE_RULES
            if any(needle in lowered for needle in needles)
        ]
        if not matched_categories:
            continue

        if len(message.strip()) > 512:
            excerpt = "[EXCERPT_SUPPRESSED_OVERSIZED_LINE]"
        else:
            excerpt = message.strip()[:MAX_EXCERPT_CHARS]
        for category in matched_categories:
            bucket = buckets.setdefault(
                category,
                {
                    "count": 0,
                    "excerpts": [],
                    "timestamps": [],
                    "has_undated": False,
                },
            )
            bucket["count"] += 1
            if len(bucket["excerpts"]) < MAX_EXCERPTS_PER_CATEGORY:
                bucket["excerpts"].append(excerpt)
            if parsed_ts is not None:
                if (
                    parsed_ts not in bucket["timestamps"]
                    and len(bucket["timestamps"]) < MAX_TIMESTAMPS_PER_CATEGORY
                ):
                    bucket["timestamps"].append(parsed_ts)
            else:
                bucket["has_undated"] = True
                undated_finding_count += 1

    findings = tuple(
        LogFinding(
            category=cat,
            occurrence_count=data["count"],
            excerpts=tuple(data["excerpts"]),
            timestamps=tuple(data["timestamps"]),
            has_undated_matches=data["has_undated"],
        )
        for cat, data in sorted(
            buckets.items(), key=lambda item: item[1]["count"], reverse=True
        )
    )

    return LogAnalysisResult(
        container=container,
        lines_analyzed=len(lines),
        bytes_collected=bytes_collected,
        truncated=is_truncated,
        incomplete=incomplete,
        redaction_count=redaction_count,
        findings=findings,
        undated_finding_count=undated_finding_count,
        collected_at=ts_now,
    )
