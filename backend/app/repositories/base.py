"""Generic paginated repository helpers with whitelisted sorting."""
from sqlalchemy import func, or_, select

from backend.app.core.errors import APIError


def search_pattern(value):
    escaped = value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    return f'%{escaped}%'


class BaseRepository:
    model = None

    def __init__(self, session):
        self.session = session

    def get(self, identifier):
        return self.session.get(self.model, identifier)

    def add(self, instance):
        self.session.add(instance)
        return instance

    def paginate(self, statement, params, sortable, default_sort):
        key = params.sort or default_sort
        if key not in sortable:
            raise APIError(
                422,
                'invalid_sort',
                'Unsupported sort field',
                {'allowed': sorted(sortable)},
            )
        column = sortable[key]
        ordering = column.asc() if params.order == 'asc' else column.desc()
        count_statement = select(func.count()).select_from(statement.subquery())
        total = self.session.scalar(count_statement) or 0
        items = list(
            self.session.scalars(
                statement.order_by(ordering, self.model.id).offset((params.page - 1) * params.page_size).limit(params.page_size)
            ).all()
        )
        return items, total

    @staticmethod
    def search_clause(columns, term):
        if not term:
            return None
        pattern = search_pattern(term)
        return or_(*[column.ilike(pattern, escape='\\') for column in columns])
