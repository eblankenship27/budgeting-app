from typing import Any

import pytest
from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.config import settings
from app.deps.auth import get_current_user_id
from app.models import User

ID_CLAIMS = {
    "token_use": "id",
    "sub": "sub-123",
    "email": "new@example.com",
    "cognito:username": "sub-123",
}


def lambda_request(claims: dict[str, str] | None) -> Request:
    """A request shaped like Mangum's: the API Gateway event sits at scope["aws.event"]."""
    event: dict[str, Any] = {"requestContext": {}}
    if claims is not None:
        event["requestContext"]["authorizer"] = {"jwt": {"claims": claims}}
    return Request({"type": "http", "aws.event": event})


def test_first_request_creates_the_user_and_later_ones_reuse_it(db_session: Session) -> None:
    first = get_current_user_id(lambda_request(ID_CLAIMS), db_session)
    again = get_current_user_id(lambda_request(ID_CLAIMS), db_session)
    assert first == again
    user = db_session.get(User, first)
    assert user is not None
    assert user.cognito_sub == "sub-123"
    assert user.email == "new@example.com"


@pytest.mark.parametrize("claims", [None, {**ID_CLAIMS, "token_use": "access"}])
def test_missing_or_access_token_claims_are_rejected(
    db_session: Session, claims: dict[str, str] | None
) -> None:
    with pytest.raises(HTTPException) as exc:
        get_current_user_id(lambda_request(claims), db_session)
    assert exc.value.status_code == 401


def test_dev_fallback_never_runs_outside_local(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "environment", "dev")
    with pytest.raises(HTTPException) as exc:
        get_current_user_id(Request({"type": "http"}), db_session)
    assert exc.value.status_code == 401
