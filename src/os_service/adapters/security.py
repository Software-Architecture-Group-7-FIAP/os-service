from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

from os_service.domain.exceptions import UnauthorizedError, UpstreamError
from os_service.domain.user import User

ISSUER = "os-service"
AUDIENCE = "gateway"
CUSTOMER_AUDIENCE = "auto-shop-api"
CUSTOMER_SCOPE = "customer"


class BcryptHasher:
    def hash(self, password: str) -> str:
        return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

    def verify(self, password: str, hashed: str) -> bool:
        return bcrypt.checkpw(password.encode(), hashed.encode())


class JwtTokenService:
    """JWT HS256 do admin (o authorizer do API Gateway so aceita RSA: cada servico valida)."""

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


class CustomerTokenVerifier:
    """JWT RS256 do cliente, emitido pela lambda-auth. O API Gateway tambem valida, mas a EC2
    responde no IP publico sem passar por ele."""

    def __init__(self, keys: Any, issuer: str) -> None:
        self._keys = keys
        self._issuer = issuer

    def customer_id(self, token: str) -> int:
        try:
            claims = jwt.decode(
                token,
                self._keys.get_signing_key_from_jwt(token).key,
                algorithms=["RS256"],
                audience=CUSTOMER_AUDIENCE,
                issuer=self._issuer,
                options={"require": ["exp", "sub"]},
            )
            if claims.get("scope") != CUSTOMER_SCOPE:
                raise UnauthorizedError("Token inválido")
            return int(claims["sub"])
        except jwt.PyJWKClientConnectionError as error:
            raise UpstreamError("Chaves do login de cliente indisponíveis") from error
        except (jwt.PyJWTError, ValueError) as error:
            raise UnauthorizedError("Token inválido") from error
