"""Shared short-lived HMAC-signed SSO token helper for EduSphere modules."""

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

SSO_SALT = "edusphere-sso-v1"


def create_sso_token(secret: str, module_key: str, target_username: str, role: str) -> str:
    """Create a 60-second signed token authorizing entry into a specific module."""
    serializer = URLSafeTimedSerializer(secret)
    return serializer.dumps(
        {
            "module": module_key,
            "target_username": target_username,
            "role": role,
        },
        salt=SSO_SALT,
    )


def verify_sso_token(secret: str, token: str, expected_module: str, max_age: int = 60) -> dict | None:
    """Verify an SSO token and confirm it matches expected_module."""
    if not secret or not token:
        return None
    serializer = URLSafeTimedSerializer(secret)
    try:
        payload = serializer.loads(token, salt=SSO_SALT, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    if payload.get("module") != expected_module:
        return None
    return payload
