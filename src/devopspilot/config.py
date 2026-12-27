import math
import os
import re
from dataclasses import dataclass, field

from dotenv import load_dotenv

GITHUB_API_URL = "https://api.github.com"

OWNER_PATTERN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")

REPO_PATTERN = re.compile(r"[A-Za-z0-9_.-]{1,100}")


@dataclass(frozen=True)
class GitHubConfig:
    """Validated GitHub API configuration."""

    token: str = field(repr=False)
    owner: str
    repo: str
    base_url: str = GITHUB_API_URL
    timeout: float = 10.0

    def __post_init__(self) -> None:
        """Validate configuration after initialization."""

        if not self.token.strip():
            raise ValueError("GITHUB_TOKEN is not configured.")

        if any(char.isspace() for char in self.token):
            raise ValueError("GITHUB_TOKEN contains invalid whitespace.")

        if not OWNER_PATTERN.fullmatch(self.owner):
            raise ValueError("Invalid GitHub owner name.")

        if not REPO_PATTERN.fullmatch(self.repo) or self.repo in {".", ".."}:
            raise ValueError("Invalid GitHub repository name.")

        if self.base_url != GITHUB_API_URL:
            raise ValueError("Only the official GitHub API URL is allowed.")

        if not math.isfinite(self.timeout) or not 0 < self.timeout <= 60:
            raise ValueError("Timeout must be greater than 0 and at most 60 seconds.")


def load_github_config() -> GitHubConfig:
    """Load and validate GitHub configuration."""

    load_dotenv(override=False)

    token = os.getenv("GITHUB_TOKEN", "").strip()
    owner = os.getenv("GITHUB_OWNER", "").strip()
    repo = os.getenv("GITHUB_REPO", "").strip()

    if not token:
        raise ValueError("GITHUB_TOKEN is not configured.")

    if not owner:
        raise ValueError("GITHUB_OWNER is not configured.")

    if not repo:
        raise ValueError("GITHUB_REPO is not configured.")

    return GitHubConfig(
        token=token,
        owner=owner,
        repo=repo,
    )
