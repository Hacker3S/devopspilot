import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime


def parse_non_negative_int(
    value: str | None,
) -> int | None:
    """Safely parse a non-negative integer header."""

    if value is None:
        return None

    try:
        number = int(value)
    except ValueError:
        return None

    return number if number >= 0 else None


@dataclass(frozen=True)
class RateLimitInfo:
    """GitHub API rate-limit metadata."""

    limit: int | None = None
    remaining: int | None = None
    used: int | None = None
    reset_timestamp: int | None = None
    resource: str | None = None
    retry_after: int | None = None

    @classmethod
    def from_headers(
        cls,
        headers: Mapping[str, str],
    ) -> "RateLimitInfo":
        """Extract rate-limit information from HTTP headers."""

        normalized = {key.lower(): value for key, value in headers.items()}

        return cls(
            limit=parse_non_negative_int(normalized.get("x-ratelimit-limit")),
            remaining=parse_non_negative_int(normalized.get("x-ratelimit-remaining")),
            used=parse_non_negative_int(normalized.get("x-ratelimit-used")),
            reset_timestamp=parse_non_negative_int(normalized.get("x-ratelimit-reset")),
            resource=normalized.get("x-ratelimit-resource"),
            retry_after=parse_non_negative_int(normalized.get("retry-after")),
        )

    @property
    def exhausted(self) -> bool:
        """Check whether the known quota is exhausted."""

        return self.remaining == 0

    @property
    def reset_at(self) -> str | None:
        """Return the reset time in UTC ISO format."""

        if self.reset_timestamp is None:
            return None

        try:
            return datetime.fromtimestamp(
                self.reset_timestamp,
                tz=UTC,
            ).isoformat()

        except (OverflowError, OSError, ValueError):
            return None

    def to_dict(self) -> dict:
        """Return structured rate-limit information."""

        return {
            "limit": self.limit,
            "remaining": self.remaining,
            "used": self.used,
            "reset_at": self.reset_at,
            "resource": self.resource,
            "retry_after": self.retry_after,
            "exhausted": self.exhausted,
        }

    def recommended_retry_delay(
        self,
        now: datetime | None = None,
    ) -> int:
        """Calculate a conservative retry delay in seconds."""

        if now is None:
            now = datetime.now(UTC)

        delays = []

        if self.retry_after is not None:
            delays.append(self.retry_after)

        if self.exhausted and self.reset_at is not None:
            remaining_seconds = self.reset_timestamp - now.timestamp()

            delays.append(max(0, math.ceil(remaining_seconds)) + 1)

        if not delays:
            return 60

        return max(1, *delays)
