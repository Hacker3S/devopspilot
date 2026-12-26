class GitHubAPIError(Exception):
    """Base exception for GitHub API errors."""


class GitHubAuthenticationError(GitHubAPIError):
    """Raised when GitHub authentication fails."""


class GitHubPermissionError(GitHubAPIError):
    """Raised when GitHub denies access."""


class GitHubNotFoundError(GitHubAPIError):
    """Raised when a GitHub resource is not found."""


class GitHubRateLimitError(GitHubAPIError):
    """Raised when GitHub API rate limits are exceeded."""


class GitHubConnectionError(GitHubAPIError):
    """Raised when communication with GitHub fails."""
