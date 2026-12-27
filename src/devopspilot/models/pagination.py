from dataclasses import dataclass

from devopspilot.exceptions import InputValidationError

MAX_PAGE_SIZE = 100
MAX_PAGES = 10
MAX_RECORDS = 1000


@dataclass(frozen=True)
class PaginationConfig:
    """Configuration for secure bounded pagination."""

    page_size: int = MAX_PAGE_SIZE
    max_pages: int = MAX_PAGES

    def __post_init__(self) -> None:
        """Validate pagination safety boundaries."""

        if type(self.page_size) is not int or not 1 <= self.page_size <= MAX_PAGE_SIZE:
            raise InputValidationError("Page size must be between 1 and 100.")

        if type(self.max_pages) is not int or not 1 <= self.max_pages <= MAX_PAGES:
            raise InputValidationError("Maximum pages must be between 1 and 10.")

    @property
    def max_records(self) -> int:
        """Return the maximum number of retrievable records."""

        return min(
            self.page_size * self.max_pages,
            MAX_RECORDS,
        )


@dataclass(frozen=True)
class PaginationInfo:
    """Metadata describing the pagination result."""

    total_count: int | None
    returned_count: int
    pages_fetched: int
    page_size: int
    max_pages: int
    duplicate_count: int = 0
    limit_reached: bool = False
    consistent: bool = True

    @property
    def data_complete(self) -> bool:
        """Determine whether all expected records were retrieved."""

        return (
            self.consistent
            and self.total_count is not None
            and self.returned_count == self.total_count
            and self.duplicate_count == 0
            and not self.limit_reached
        )

    def to_dict(self) -> dict:
        """Return JSON-compatible pagination metadata."""

        return {
            "total_count": self.total_count,
            "returned_count": self.returned_count,
            "pages_fetched": self.pages_fetched,
            "page_size": self.page_size,
            "max_pages": self.max_pages,
            "duplicate_count": self.duplicate_count,
            "limit_reached": self.limit_reached,
            "consistent": self.consistent,
            "data_complete": self.data_complete,
        }
