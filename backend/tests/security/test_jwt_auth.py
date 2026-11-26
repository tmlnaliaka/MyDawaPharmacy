import time
from fastapi import status

MALFORMED_TOKENS = [
    "not-a-token",
    "Bearer invalid.token.here",
    "",
]

EXPIRED_TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"


def test_invalid_token_rejected(client):
    for token in MALFORMED_TOKENS:
        response = client.get(
            "/api/v1/products/",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_missing_token_rejected(client):
    response = client.get("/api/v1/products/")
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_access_with_inactive_user(client, db, test_user):
    test_user.is_active = False
    db.commit()
    db.refresh(test_user)
    response = client.post(
        "/api/v1/auth/login",
        json={"email": test_user.email, "password": "securepass123"},
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN
    test_user.is_active = True
    db.commit()
