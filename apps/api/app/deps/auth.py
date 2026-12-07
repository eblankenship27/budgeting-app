import uuid
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import User

DEV_USER_EMAIL = "fluffy2578@gmail.com"


def _get_or_create(db: Session, column: Any, value: str, **fields: str) -> uuid.UUID:
    user = db.execute(select(User).where(column == value)).scalar_one_or_none()
    if user is None:
        # shortcut: a concurrent first request or a re-signup with the same email hits a unique
        # constraint and returns 500; catch IntegrityError and re-select if that ever shows up.
        user = User(**fields)
        db.add(user)
        db.commit()
        db.refresh(user)
    return user.id


def get_current_user_id(request: Request, db: Annotated[Session, Depends(get_db)]) -> uuid.UUID:
    event = request.scope.get("aws.event")
    if event is None:
        # Local uvicorn has no API Gateway in front of it: never fall back anywhere else
        if settings.environment != "local":
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
        return _get_or_create(
            db, User.email, DEV_USER_EMAIL, email=DEV_USER_EMAIL, username="devuser"
        )

    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    # The authorizer also accepts access tokens, which carry no email: require the ID token.
    if claims.get("token_use") != "id":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Send the Cognito ID token")

    return _get_or_create(
        db,
        User.cognito_sub,
        claims["sub"],
        cognito_sub=claims["sub"],
        email=claims["email"],
        username=claims["cognito:username"],
    )
