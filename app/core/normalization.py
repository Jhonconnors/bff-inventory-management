from sqlalchemy import func
from sqlalchemy.sql.elements import ColumnElement


def case_insensitive_equal(column, value: str) -> ColumnElement[bool]:
    return func.upper(func.trim(column)) == value.strip().upper()
