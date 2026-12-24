from typing import Any

import psycopg
from psycopg.rows import RowFactory


def connect(
    database_url: str,
    *,
    row_factory: RowFactory[Any] | None = None,
    connect_timeout: int | None = None,
) -> psycopg.Connection[Any]:
    if row_factory is None:
        if connect_timeout is None:
            return psycopg.connect(database_url)
        return psycopg.connect(database_url, connect_timeout=connect_timeout)
    if connect_timeout is None:
        return psycopg.connect(database_url, row_factory=row_factory)
    return psycopg.connect(
        database_url,
        row_factory=row_factory,
        connect_timeout=connect_timeout,
    )
