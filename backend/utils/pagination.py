import math
from typing import Literal

from fastapi import Query
from sqlalchemy.orm import Session

SortOrder = Literal["asc", "desc"]


class PageParams:
    def __init__(
        self,
        page: int = Query(1, ge=1, le=100_000, description="1-based page number"),
        page_size: int = Query(12, ge=1, le=100, description="Items per page (max 100)"),
    ):
        self.page = page
        self.page_size = page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def like_pattern(term: str) -> str:
    """Escape LIKE wildcards so user input is matched literally."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def paginate(db: Session, stmt, count_stmt, params: PageParams) -> dict:
    total = db.scalar(count_stmt) or 0
    items = db.scalars(stmt.offset(params.offset).limit(params.page_size)).unique().all()
    return {
        "items": list(items),
        "total": total,
        "page": params.page,
        "page_size": params.page_size,
        "pages": max(1, math.ceil(total / params.page_size)),
    }
