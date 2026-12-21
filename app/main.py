from uuid import UUID

import psycopg
from fastapi import FastAPI, Header, HTTPException

from .db import get_conn, pool
from .retry import run_transaction, RetryExhausted
from .models import TodoIn, TodoUpdate, UserIn

app = FastAPI(title="Distributed Todo API")

TODO_COLS = [
    "id", "user_id", "title", "description", "status",
    "due_date", "created_at", "updated_at"
]
TODO_SELECT = ", ".join(TODO_COLS)


def todo_dict(row):
    return dict(zip(TODO_COLS, row))


# ---------- health ----------
@app.get("/health")
def health():
    with get_conn() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}


# ---------- users ----------
@app.post("/users", status_code=201)
def create_user(body: UserIn):
    try:
        with get_conn() as conn:
            row = conn.execute(
                "INSERT INTO users (username) VALUES (%s) "
                "RETURNING id, username, created_at",
                (body.username,),
            ).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "Username already exists")

    return {
        "id": row[0],
        "username": row[1],
        "created_at": row[2]
    }


@app.get("/users/{user_id}")
def get_user(user_id: UUID):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, created_at FROM users WHERE id = %s",
            (user_id,),
        ).fetchone()

    if row is None:
        raise HTTPException(404, "User not found")

    return {
        "id": row[0],
        "username": row[1],
        "created_at": row[2]
    }


# ---------- todos ----------
@app.post("/todos", status_code=201)
def create_todo(
    body: TodoIn,
    idempotency_key: UUID | None = Header(None)
):
    def operation(conn):

        # 1. Check whether this request was already processed
        if idempotency_key is not None:
            existing = conn.execute(
                """
                SELECT todo_id
                FROM idempotency_keys
                WHERE user_id = %s AND idem_key = %s
                """,
                (body.user_id, idempotency_key),
            ).fetchone()

            # 2. Return the previously created todo
            if existing is not None:
                row = conn.execute(
                    f"SELECT {TODO_SELECT} FROM todos WHERE id = %s",
                    (existing[0],),
                ).fetchone()

                if row is None:
                    raise HTTPException(
                        410,
                        "The original todo has been deleted"
                    )

                return todo_dict(row)

        # 3. Create a new todo
        row = conn.execute(
            f"""
            INSERT INTO todos
                (user_id, title, description, status, due_date)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING {TODO_SELECT}
            """,
            (
                body.user_id,
                body.title,
                body.description,
                body.status,
                body.due_date,
            ),
        ).fetchone()

        # 4. Store the idempotency key and todo ID
        if idempotency_key is not None:
            conn.execute(
                """
                INSERT INTO idempotency_keys
                    (user_id, idem_key, todo_id)
                VALUES (%s, %s, %s)
                """,
                (body.user_id, idempotency_key, row[0]),
            )

        return todo_dict(row)

    try:
        return run_transaction(pool, operation)

    except psycopg.errors.UniqueViolation:
        # Handle simultaneous requests using the same key
        if idempotency_key is None:
            raise

        with get_conn() as conn:
            existing = conn.execute(
                """
                SELECT todo_id
                FROM idempotency_keys
                WHERE user_id = %s AND idem_key = %s
                """,
                (body.user_id, idempotency_key),
            ).fetchone()

            if existing is not None:
                row = conn.execute(
                    f"SELECT {TODO_SELECT} FROM todos WHERE id = %s",
                    (existing[0],),
                ).fetchone()

                if row is not None:
                    return todo_dict(row)

                raise HTTPException(
                    410,
                    "The original todo has been deleted"
                )

        raise

    except psycopg.errors.ForeignKeyViolation:
        raise HTTPException(404, "User not found")

    except RetryExhausted:
        raise HTTPException(
            503,
            "Database transaction failed after multiple retries"
        )


@app.get("/todos")
def list_todos(user_id: UUID):
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT {TODO_SELECT} FROM todos "
            "WHERE user_id = %s ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()

    return [todo_dict(r) for r in rows]


@app.get("/todos/{todo_id}")
def get_todo(todo_id: UUID):
    with get_conn() as conn:
        row = conn.execute(
            f"SELECT {TODO_SELECT} FROM todos WHERE id = %s",
            (todo_id,)
        ).fetchone()

    if row is None:
        raise HTTPException(404, "Todo not found")

    return todo_dict(row)


@app.put("/todos/{todo_id}")
def update_todo(todo_id: UUID, body: TodoUpdate):
    fields = body.model_dump(exclude_unset=True)

    if not fields:
        raise HTTPException(400, "No fields to update")

    sets = ", ".join(f"{k} = %s" for k in fields) + ", updated_at = now()"

    with get_conn() as conn:
        row = conn.execute(
            f"UPDATE todos SET {sets} WHERE id = %s RETURNING {TODO_SELECT}",
            (*fields.values(), todo_id),
        ).fetchone()

    if row is None:
        raise HTTPException(404, "Todo not found")

    return todo_dict(row)


@app.delete("/todos/{todo_id}", status_code=204)
def delete_todo(todo_id: UUID):
    with get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM todos WHERE id = %s",
            (todo_id,)
        )

        if cur.rowcount == 0:
            raise HTTPException(404, "Todo not found")
