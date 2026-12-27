from devopspilot.exceptions import InputValidationError
from devopspilot.models.pagination import (
    PaginationConfig,
    PaginationInfo,
)


def main() -> None:
    config = PaginationConfig()

    assert config.page_size == 100
    assert config.max_pages == 10
    assert config.max_records == 1000

    print("[PASS] Default pagination boundaries")

    custom = PaginationConfig(
        page_size=25,
        max_pages=4,
    )

    assert custom.max_records == 100

    print("[PASS] Custom pagination boundaries")

    invalid_configs = [
        {"page_size": 0},
        {"page_size": 101},
        {"page_size": -1},
        {"page_size": True},
        {"page_size": 10.5},
        {"max_pages": 0},
        {"max_pages": 11},
        {"max_pages": -1},
        {"max_pages": True},
        {"max_pages": 2.5},
    ]

    for values in invalid_configs:
        try:
            PaginationConfig(**values)

        except InputValidationError:
            pass

        else:
            raise AssertionError(f"Invalid configuration accepted: {values}")

    print("[PASS] Invalid configurations rejected")

    complete = PaginationInfo(
        total_count=250,
        returned_count=250,
        pages_fetched=3,
        page_size=100,
        max_pages=10,
    )

    assert complete.data_complete is True

    print("[PASS] Complete collection detection")

    incomplete = PaginationInfo(
        total_count=250,
        returned_count=100,
        pages_fetched=1,
        page_size=100,
        max_pages=1,
        limit_reached=True,
    )

    assert incomplete.data_complete is False

    print("[PASS] Pagination limit detection")

    unknown = PaginationInfo(
        total_count=None,
        returned_count=100,
        pages_fetched=1,
        page_size=100,
        max_pages=10,
    )

    assert unknown.data_complete is False

    print("[PASS] Unknown total count handled safely")

    duplicates = PaginationInfo(
        total_count=100,
        returned_count=100,
        pages_fetched=2,
        page_size=100,
        max_pages=10,
        duplicate_count=5,
    )

    assert duplicates.data_complete is False

    print("[PASS] Duplicate records prevent completeness")

    inconsistent = PaginationInfo(
        total_count=100,
        returned_count=100,
        pages_fetched=2,
        page_size=50,
        max_pages=10,
        consistent=False,
    )

    assert inconsistent.data_complete is False

    print("[PASS] Inconsistent collection detection")

    empty = PaginationInfo(
        total_count=0,
        returned_count=0,
        pages_fetched=1,
        page_size=100,
        max_pages=10,
    )

    assert empty.data_complete is True

    print("[PASS] Empty collection handling")

    serialized = complete.to_dict()

    assert serialized["data_complete"] is True
    assert serialized["pages_fetched"] == 3
    assert serialized["returned_count"] == 250

    print("[PASS] JSON-compatible pagination metadata")

    print("\nAll pagination model checks passed.")


if __name__ == "__main__":
    main()
