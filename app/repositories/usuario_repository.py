"""Repositorio de usuarios."""

from sqlalchemy import select

from app.core.normalization import case_insensitive_equal
from app.models.entities import Usuario
from app.repositories.base import BaseRepository


class UsuarioRepository(BaseRepository[Usuario]):
    def __init__(self, session):
        super().__init__(session, Usuario, "id_usuario")

    def by_email(self, correo: str) -> Usuario | None:
        matches = list(self.session.scalars(
            select(Usuario)
            .where(case_insensitive_equal(Usuario.correo, correo))
            .limit(2)
        ))
        return matches[0] if len(matches) == 1 else None