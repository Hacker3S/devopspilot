import os
from dataclasses import dataclass, field

from dotenv import load_dotenv


@dataclass(frozen=True)
class GitHubConfig:
    token: str = field(repr=False)
    owner: str
    repo: str
    base_url: str = "https://api.github.com"
    timeout: float = 10.0


def load_github_config() -> GitHubConfig:
    """Load and validate GitHub configuration."""

    load_dotenv()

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
