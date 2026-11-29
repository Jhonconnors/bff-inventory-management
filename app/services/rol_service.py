"""Casos de uso para roles."""

from app.repositories.rol_repository import RolRepository
from app.services.catalog_service import CatalogService


class RolService(CatalogService):
    def __init__(self, session):
        super().__init__(RolRepository(session), "id_rol")