from uuid import UUID

import psycopg
from fastapi import FastAPI, Header, HTTPException

from .db import get_conn
from .models import TodoIn, TodoUpdate, UserIn

app = FastAPI(title="Distributed Todo API")

TODO_COLS = ["id", "user_id", "title", "description", "status",
             "due_date", "created_at", "updated_at"]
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
    return {"id": row[0], "username": row[1], "created_at": row[2]}


@app.get("/users/{user_id}")
def get_user(user_id: UUID):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, created_at FROM users WHERE id = %s",
            (user_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "User not found")
    return {"id": row[0], "username": row[1], "created_at": row[2]}


# ---------- todos ----------
@app.post("/todos", status_code=201)
def create_todo(body: TodoIn, idempotency_key: UUID | None = Header(None)):
    # TODO (Member 4): wrap this in the retry helper and use idempotency_key
    # (check idempotency_keys table first, store todo_id after insert).
    try:
        with get_conn() as conn:
            row = conn.execute(
                f"""INSERT INTO todos (user_id, title, description, status, due_date)
                    VALUES (%s, %s, %s, %s, %s) RETURNING {TODO_SELECT}""",
                (body.user_id, body.title, body.description,
                 body.status, body.due_date),
            ).fetchone()
    except psycopg.errors.ForeignKeyViolation:
        raise HTTPException(404, "User not found")
    return todo_dict(row)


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
            f"SELECT {TODO_SELECT} FROM todos WHERE id = %s", (todo_id,)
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
        cur = conn.execute("DELETE FROM todos WHERE id = %s", (todo_id,))
        if cur.rowcount == 0:
            raise HTTPException(404, "Todo not found")