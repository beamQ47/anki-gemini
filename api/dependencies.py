"""FastAPI залежності: автентифікація, пул БД."""

from typing import Annotated

import asyncpg
from fastapi import Depends, Header

import db as database
from auth import current_user_id as _current_user_id


async def get_pool() -> asyncpg.Pool:
    """Отримати пул підключень до БД."""
    return await database.get_pool()


async def current_user_id(authorization: Annotated[str | None, Header()] = None) -> str:
    """FastAPI-залежність: повертає UUID автора запиту."""
    return await _current_user_id(authorization)


# Type aliases for common dependencies
CurrentUserId = Annotated[str, Depends(current_user_id)]
DatabasePool = Annotated[asyncpg.Pool, Depends(get_pool)]
