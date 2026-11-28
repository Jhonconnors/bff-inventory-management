"""Casos de uso de autenticación."""

import logging

from app.core.exceptions import UnauthorizedError
from app.core.security import create_access_token, verify_password
from app.repositories.usuario_repository import UsuarioRepository

logger = logging.getLogger(__name__)


class AuthenticationService:
    def __init__(self, repository: UsuarioRepository) -> None:
        self.repository = repository

    def login(self, correo: str, password: str) -> dict[str, str]:
        user = self.repository.by_email(correo)
        if user is None or not user.activo or not verify_password(password, user.password_hash):
            logger.warning("Intento de autenticación fallido para %s", correo)
            raise UnauthorizedError("Credenciales inválidas")
        return {"access_token": create_access_token(user.id_usuario), "token_type": "bearer"}