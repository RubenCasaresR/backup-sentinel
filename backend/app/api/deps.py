"""Shared FastAPI dependencies."""
from typing import Annotated, Literal

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from backend.app.core.errors import APIError
from backend.app.core.pagination import PageParams
from backend.app.security.auth import Principal, get_principal
from backend.app.security.validation import CONTROL


def get_session(request: Request):
    factory = request.app.state.session_factory
    session = factory()
    try:
        yield session
    finally:
        session.close()


def get_request_id(request: Request):
    return getattr(request.state, 'request_id', None)


def pagination(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    search: str | None = Query(None, max_length=120),
    sort: str | None = Query(None, max_length=40, pattern=r'^[a-z_]{1,40}$'),
    order: Literal['asc', 'desc'] = Query('desc'),
):
    if search and CONTROL.search(search):
        raise APIError(422, 'invalid_search', 'Search must not contain control characters')
    return PageParams(page=page, page_size=page_size, search=search, sort=sort, order=order)


SessionDep = Annotated[Session, Depends(get_session)]
PrincipalDep = Annotated[Principal, Depends(get_principal)]
RequestIdDep = Annotated[str | None, Depends(get_request_id)]
PaginationDep = Annotated[PageParams, Depends(pagination)]
