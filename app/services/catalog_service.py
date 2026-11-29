"""Servicio CRUD base para catálogos con relaciones opcionales."""

from sqlalchemy import select

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.core.normalization import case_insensitive_equal
from app.models.entities import Marca
from app.services.base import CRUDService


class CatalogService(CRUDService):
    def create(self, values: dict):
        self._validate(values)
        return super().create(values)

    def update(self, entity_id: int, values: dict):
        self._validate(values, exclude_id=entity_id)
        return super().update(entity_id, values)

    def _validate(self, values: dict, exclude_id: int | None = None) -> None:
        if "id_marca" in values and self.session.get(Marca, values["id_marca"]) is None:
            raise NotFoundError("La marca indicada no existe")

        name = values.get("nombre")
        if name is None:
            return

        name = name.strip()
        if not name:
            raise BusinessRuleError("El nombre del catálogo no puede estar vacío")
        values["nombre"] = name

        catalog = self.repository.model
        statement = select(catalog).where(
            case_insensitive_equal(catalog.nombre, name)
        )
        if "id_marca" in values:
            statement = statement.where(catalog.id_marca == values["id_marca"])
        if exclude_id is not None:
            statement = statement.where(getattr(catalog, self.id_field) != exclude_id)

        if self.session.scalar(statement.limit(1)) is not None:
            raise ConflictError(f"El nombre '{name}' ya existe en este catálogo")