import errno
import math
import os
import re
from typing import Any, Self

import docker
from docker.errors import APIError, DockerException, NotFound

from devopspilot.exceptions import (
    DevOpsPilotError,
    DockerConnectionError,
    DockerContainerNotFoundError,
    DockerEndpointError,
    DockerError,
    DockerInvalidStateError,
    DockerPermissionError,
    InputValidationError,
)

MAX_CONTAINERS = 100
DEFAULT_TIMEOUT_SECONDS = 10.0
CONTAINER_IDENTIFIER_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
ALLOWED_LOCAL_HOST_PREFIXES = ("npipe://", "unix://")


class DockerClient:
    """Secure, read-only client for the local Docker Engine.

    Note: Access to the Docker daemon is inherently privileged even when the
    application exposes only read-only operations.
    """

    def __init__(
        self,
        *,
        client: Any | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or not 0 < timeout <= 60
        ):
            raise InputValidationError(
                "Timeout must be a finite number greater than 0 and at most 60 seconds."
            )

        self.timeout = float(timeout)

        if client is not None:
            self._client = client
            return

        docker_host = os.environ.get("DOCKER_HOST", "").strip()
        if docker_host and not docker_host.lower().startswith(
            ALLOWED_LOCAL_HOST_PREFIXES
        ):
            raise DockerEndpointError(
                "Remote or unsupported Docker endpoints are not allowed."
            )

        try:
            self._client = docker.from_env(timeout=math.ceil(self.timeout))
        except Exception as error:
            raise self._map_exception(error) from error

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying Docker SDK client if open."""

        if self._client is not None and hasattr(self._client, "close"):
            try:
                self._client.close()
            finally:
                self._client = None

    @staticmethod
    def _validate_container(container: Any) -> str:
        if not isinstance(container, str):
            raise InputValidationError("Container name or ID must be a string.")

        if not container or container != container.strip():
            raise InputValidationError("Container name or ID must not be empty.")

        if not CONTAINER_IDENTIFIER_PATTERN.fullmatch(container):
            raise InputValidationError("Invalid Docker container name or ID.")

        return container

    @staticmethod
    def _validate_list_params(
        include_stopped: Any,
        limit: Any,
    ) -> tuple[bool, int]:
        if type(include_stopped) is not bool:
            raise InputValidationError("include_stopped must be a boolean.")

        if type(limit) is not int or not 1 <= limit <= MAX_CONTAINERS:
            raise InputValidationError(
                f"limit must be an integer between 1 and {MAX_CONTAINERS}."
            )

        return include_stopped, limit

    @classmethod
    def _map_exception(cls, error: Exception) -> DevOpsPilotError:
        if isinstance(error, DevOpsPilotError):
            return error

        if isinstance(error, NotFound):
            return DockerContainerNotFoundError()

        if isinstance(error, APIError):
            status_code = getattr(error, "status_code", None)
            if status_code == 404:
                return DockerContainerNotFoundError()
            if status_code in (401, 403):
                return DockerPermissionError()
            if status_code == 409:
                return DockerInvalidStateError()

            message = str(error).lower()
            if "permission denied" in message or "access is denied" in message:
                return DockerPermissionError()
            return DockerError()

        if isinstance(error, PermissionError):
            return DockerPermissionError()

        if isinstance(error, (ConnectionError, TimeoutError)):
            return DockerConnectionError()

        if isinstance(error, OSError):
            winerror = getattr(error, "winerror", None)
            err_no = getattr(error, "errno", None)
            message = str(error).lower()
            if (
                err_no in (errno.EACCES, errno.EPERM)
                or winerror == 5
                or "access is denied" in message
                or "permission denied" in message
            ):
                return DockerPermissionError()
            return DockerConnectionError()

        if isinstance(error, DockerException):
            cause = getattr(error, "__cause__", None)
            if isinstance(cause, Exception) and cause is not error:
                mapped_cause = cls._map_exception(cause)
                if type(mapped_cause) is not DockerError:
                    return mapped_cause

            message = str(error).lower()
            if "permission denied" in message or "access is denied" in message:
                return DockerPermissionError()
            if any(
                keyword in message
                for keyword in (
                    "connection",
                    "connect",
                    "timeout",
                    "timed out",
                    "pipe",
                    "socket",
                    "refused",
                    "error while fetching server api version",
                )
            ):
                return DockerConnectionError()
            return DockerError()

        return DockerError()

    def _require_client(self) -> Any:
        if self._client is None:
            raise DockerConnectionError("Docker client is closed.")
        return self._client

    def get_status(self) -> dict[str, Any]:
        """Retrieve Docker Engine connectivity, version, and host summary."""

        client = self._require_client()
        try:
            ping_ok = bool(client.ping())
            version = client.version()
            info = client.info()
        except Exception as error:
            raise self._map_exception(error) from error

        return {
            "ping": ping_ok,
            "version": version if isinstance(version, dict) else {},
            "info": info if isinstance(info, dict) else {},
        }

    def list_containers(
        self,
        include_stopped: bool = True,
        limit: int = 20,
    ) -> dict[str, Any]:
        """List Docker containers up to a bounded maximum with truncation info."""

        validated_include_stopped, validated_limit = self._validate_list_params(
            include_stopped,
            limit,
        )
        client = self._require_client()

        try:
            raw_containers = client.containers.list(
                all=validated_include_stopped,
                limit=validated_limit + 1,
            )
        except Exception as error:
            raise self._map_exception(error) from error

        if not isinstance(raw_containers, list):
            raise DockerError("Unexpected container list format from Docker Engine.")

        truncated = len(raw_containers) > validated_limit
        selected = raw_containers[:validated_limit]

        container_attrs: list[dict[str, Any]] = []
        for item in selected:
            attrs = getattr(item, "attrs", None)
            if isinstance(attrs, dict):
                container_attrs.append(attrs)
            elif isinstance(item, dict):
                container_attrs.append(item)

        return {
            "containers": container_attrs,
            "returned_count": len(container_attrs),
            "limit": validated_limit,
            "include_stopped": validated_include_stopped,
            "truncated": truncated,
            "data_complete": not truncated,
        }

    def inspect_container(self, container: str) -> dict[str, Any]:
        """Inspect a specific Docker container by name or ID."""

        validated = self._validate_container(container)
        client = self._require_client()

        try:
            container_obj = client.containers.get(validated)
        except Exception as error:
            raise self._map_exception(error) from error

        attrs = getattr(container_obj, "attrs", None)
        if not isinstance(attrs, dict):
            raise DockerError("Unexpected container inspection payload.")

        return attrs

    def get_container_stats(self, container: str) -> dict[str, Any]:
        """Retrieve a single non-streaming stats snapshot for a running container."""

        validated = self._validate_container(container)
        client = self._require_client()

        try:
            container_obj = client.containers.get(validated)
        except Exception as error:
            raise self._map_exception(error) from error

        attrs = getattr(container_obj, "attrs", None)
        state = attrs.get("State", {}) if isinstance(attrs, dict) else {}
        status = (
            state.get("Status")
            if isinstance(state, dict) and state.get("Status") is not None
            else getattr(container_obj, "status", None)
        )
        running = state.get("Running") if isinstance(state, dict) else None

        if status != "running" or running is False:
            raise DockerInvalidStateError(
                "Container is not running; stats are only available for running containers."
            )

        try:
            stats = container_obj.stats(stream=False)
        except Exception as error:
            raise self._map_exception(error) from error

        if not isinstance(stats, dict):
            raise DockerError("Unexpected container stats payload.")

        return stats
