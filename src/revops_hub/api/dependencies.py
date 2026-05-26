"""FastAPI dependencies."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from revops_hub.db import get_session
from revops_hub.models.tenant import Tenant
from revops_hub.models.user import User

DBSession = Annotated[Session, Depends(get_session)]


def get_current_user(request: Request, session: DBSession) -> User | None:
    """Resolve the user from the session cookie. Returns None when not logged in."""

    user_id = request.session.get("user_id")
    if not user_id:
        return None
    try:
        uid = uuid.UUID(user_id)
    except ValueError:
        return None
    return session.get(User, uid)


def require_current_user(request: Request, session: DBSession) -> User:
    user = get_current_user(request, session)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    return user


def get_current_tenant(
    user: Annotated[User, Depends(require_current_user)],
    session: DBSession,
) -> Tenant:
    tenant = session.get(Tenant, user.tenant_id)
    if tenant is None or not tenant.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant inactive")
    return tenant
