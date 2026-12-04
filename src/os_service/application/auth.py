from os_service.application.ports import PasswordHasher, TokenService, UserRepository
from os_service.domain.exceptions import UnauthorizedError
from os_service.domain.user import User


class AuthService:
    def __init__(self, users: UserRepository, hasher: PasswordHasher, tokens: TokenService) -> None:
        self._users = users
        self._hasher = hasher
        self._tokens = tokens

    def login(self, username: str, password: str) -> str:
        user = self._users.get_by_username(username)
        if user is None or not self._hasher.verify(password, user.hashed_password):
            raise UnauthorizedError("Credenciais inválidas")
        if not user.is_active:
            raise UnauthorizedError("Usuário inativo")
        return self._tokens.issue(user)

    def current_user(self, token: str) -> User:
        user = self._users.get_by_username(self._tokens.subject(token))
        if user is None or not user.is_active:
            raise UnauthorizedError("Token inválido")
        return user
