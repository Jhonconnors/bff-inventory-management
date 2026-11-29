"""Consultas de persistencia para activos tecnológicos."""

from sqlalchemy import or_, select
from sqlalchemy.orm import joinedload

from app.core.normalization import case_insensitive_equal
from app.models.entities import Activo
from app.repositories.base import BaseRepository


class ActivoRepository(BaseRepository[Activo]):
    def __init__(self, session):
        super().__init__(session, Activo, "id_activo")

    def duplicate(
        self,
        placa: str,
        serie: str,
        mac: str | None = None,
        exclude_id: int | None = None,
    ) -> str | None:
        conditions = [
            case_insensitive_equal(Activo.placa, placa),
            case_insensitive_equal(Activo.serie, serie),
        ]
        if mac and mac.strip():
            conditions.append(case_insensitive_equal(Activo.mac, mac))

        statement = select(Activo).where(or_(*conditions))
        if exclude_id is not None:
            statement = statement.where(Activo.id_activo != exclude_id)
        existing = self.session.scalar(statement.limit(1))
        if existing is None:
            return None
        if existing.placa.strip().upper() == placa.strip().upper():
            return "placa"
        if existing.serie.strip().upper() == serie.strip().upper():
            return "serie"
        return "dirección MAC"

    def search(self, filters: dict, limit: int, offset: int) -> tuple[list[Activo], int]:
        return self.list(limit, offset, filters)

    def assigned_to_user(self, user_id: int, limit: int, offset: int) -> list[Activo]:
        statement = (
            select(Activo)
            .options(
                joinedload(Activo.tipo),
                joinedload(Activo.marca),
                joinedload(Activo.modelo),
                joinedload(Activo.estado),
                joinedload(Activo.sucursal),
                joinedload(Activo.departamento),
                joinedload(Activo.usuario),
            )
            .where(Activo.id_usuario == user_id)
            .order_by(Activo.id_activo)
            .limit(limit)
            .offset(offset)
        )
        return list(self.session.scalars(statement).all())