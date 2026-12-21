-- Todo list app, CockroachDB v23.1
CREATE DATABASE IF NOT EXISTS todo_app;
USE todo_app;

CREATE TABLE IF NOT EXISTS users (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    username   STRING NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS todos (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    title       STRING NOT NULL CHECK (length(title) > 0),
    description STRING,
    status      STRING NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'in_progress', 'done')),
    due_date    DATE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- "list my todos, newest first"
    INDEX todos_user_created_idx (user_id, created_at DESC)
        STORING (title, status, due_date),
    -- "list my pending / done todos"
    INDEX todos_user_status_idx (user_id, status, created_at DESC)
);

-- Makes "create todo" safe to resend
CREATE TABLE IF NOT EXISTS idempotency_keys (
    user_id    UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    idem_key   UUID NOT NULL,
    todo_id    UUID NOT NULL, -- no FK: the key must outlive a deleted todo
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, idem_key)
);

-- Split the small demo table into ranges so more than one node can serve it
ALTER TABLE todos SPLIT AT VALUES
    ('40000000-0000-0000-0000-000000000000'),
    ('80000000-0000-0000-0000-000000000000'),
    ('c0000000-0000-0000-0000-000000000000');
