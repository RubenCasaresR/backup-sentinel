"""Pagination and query primitives shared by the administrative API."""
from dataclasses import dataclass


@dataclass(frozen=True)
class PageParams:
    page: int = 1
    page_size: int = 25
    search: str | None = None
    sort: str | None = None
    order: str = 'desc'

    def __post_init__(self):
        if self.page < 1:
            raise ValueError('page must be >= 1')
        if not 1 <= self.page_size <= 100:
            raise ValueError('page_size must be between 1 and 100')
