from dataclasses import dataclass
from datetime import datetime

from os_service.domain.enums import UserRole


@dataclass(frozen=True)
class User:
    id: int | None
    username: str
    email: str
    hashed_password: str
    role: UserRole = UserRole.OPERATOR
    is_active: bool = True
    created_at: datetime | None = None
