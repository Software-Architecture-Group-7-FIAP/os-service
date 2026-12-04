from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from os_service.domain.exceptions import UnauthorizedError
from os_service.domain.user import User

ISSUER = "os-service"
AUDIENCE = "gateway"


class BcryptHasher:
    def hash(self, password: str) -> str:
        return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

    def verify(self, password: str, hashed: str) -> bool:
        return bcrypt.checkpw(password.encode(), hashed.encode())


class JwtTokenService:
    """JWT HS256 do admin (mesmo modelo da Fase 3; o API Gateway valida na 5.6)."""

    def __init__(self, secret: str, ttl_minutes: int) -> None:
        self._secret = secret
        self._ttl = timedelta(minutes=ttl_minutes)

    def issue(self, user: User) -> str:
        now = datetime.now(UTC)
        claims = {
            "sub": user.username,
            "role": user.role.value,
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": now,
            "exp": now + self._ttl,
        }
        return jwt.encode(claims, self._secret, algorithm="HS256")

    def subject(self, token: str) -> str:
        try:
            claims = jwt.decode(
                token, self._secret, algorithms=["HS256"], audience=AUDIENCE, issuer=ISSUER
            )
        except jwt.PyJWTError as error:
            raise UnauthorizedError("Token inválido") from error
        return str(claims["sub"])
