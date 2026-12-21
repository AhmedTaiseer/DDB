import os
from psycopg_pool import ConnectionPool

DSN = os.getenv(
    "DATABASE_URL",
    "postgresql://root@localhost:26257/todo_app?sslmode=disable",
)

pool = ConnectionPool(
    DSN,
    min_size=2,
    max_size=10,
    open=True,
    check=ConnectionPool.check_connection,  # test each connection before handing it out
    max_idle=30,        # drop connections idle for 30s
    max_lifetime=300,   # recycle connections every 5 min
)


def get_conn():
    """Use as: with get_conn() as conn: ...
    Commits on success, rolls back on error."""
    return pool.connection()