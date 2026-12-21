"""Small service helpers shared by administrative operations."""
from sqlalchemy.exc import IntegrityError

from backend.app.core.errors import APIError, conflict
from backend.app.schemas.common import Page


def commit(session):
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise conflict() from error


def page(items, total, params):
    pages = (total + params.page_size - 1) // params.page_size if total else 0
    return Page(items=items, total=total, page=params.page, page_size=params.page_size, pages=pages)


def reject_none(payload, fields):
    for field in fields:
        if field in payload and payload[field] is None:
            raise APIError(422, 'invalid_null', f'{field} cannot be null')
