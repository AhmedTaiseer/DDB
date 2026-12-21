from datetime import date
from typing import Optional
from uuid import UUID
from pydantic import BaseModel


class UserIn(BaseModel):
    username: str


class TodoIn(BaseModel):
    user_id: UUID
    title: str
    description: Optional[str] = None
    status: str = "pending"
    due_date: Optional[date] = None


class TodoUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    due_date: Optional[date] = None