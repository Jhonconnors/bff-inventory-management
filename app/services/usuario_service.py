"""Casos de uso para administración de usuarios."""

import json

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ConflictError, NotFoundError
from app.core.normalization import case_insensitive_equal
from app.core.security import hash_password
from app.models.entities import Activo, BitacoraAuditoria, EstadoEquipo, Rol, Usuario
from app.repositories.usuario_repository import UsuarioRepository


class UsuarioService:
    def __init__(self, repository: UsuarioRepository) -> None:
        self.repository = repository
        self.session = repository.session

    def list(self, limit: int, offset: int, include_inactive: bool = False):
        filters = None if include_inactive else {"activo": True}
        return self.repository.list(limit, offset, filters)

    def get(self, user_id: int) -> Usuario:
        user = self.repository.get_or_raise(user_id)
        if not user.activo:
            raise NotFoundError(f"Usuario {user_id} no existe")
        return user

    def create(self, values: dict):
        if self.session.get(Rol, values["id_rol"]) is None:
            raise NotFoundError("El rol indicado no existe")
        values["correo"] = values["correo"].strip().casefold()
        self._validate_email_unique(values["correo"])
        values["password_hash"] = hash_password(values.pop("password"))
        try:
            user = self.repository.add(values)
            self.session.commit()
            return user
        except IntegrityError as exc:
            self.session.rollback()
            raise ConflictError("El correo ya está registrado") from exc

    def update(self, user_id: int, values: dict, actor_id: int):
        user = self.repository.get_or_raise(user_id)
        if user_id == actor_id:
            if values.get("activo") is False:
                raise ConflictError("No puedes desactivar tu propia cuenta")
            if "id_rol" in values and values["id_rol"] != user.id_rol:
                raise ConflictError("No puedes cambiarte el rol a ti mismo")
        if self.session.get(Rol, values["id_rol"]) is None:
            raise NotFoundError("El rol indicado no existe")
        values["correo"] = values["correo"].strip().casefold()
        self._validate_email_unique(values["correo"], exclude_user_id=user_id)
        password = values.pop("password", None)
        if password:
            values["password_hash"] = hash_password(password)
        try:
            updated = self.repository.update(user, values)
            self.session.commit()
            return updated
        except IntegrityError as exc:
            self.session.rollback()
            raise ConflictError("El correo ya está registrado") from exc

    def _validate_email_unique(self, correo: str, exclude_user_id: int | None = None) -> None:
        statement = select(Usuario.id_usuario).where(
            case_insensitive_equal(Usuario.correo, correo)
        )
        if exclude_user_id is not None:
            statement = statement.where(Usuario.id_usuario != exclude_user_id)
        if self.session.scalar(statement.limit(1)) is not None:
            raise ConflictError("El correo ya está registrado")

    def set_active(self, user_id: int, active: bool, actor_id: int):
        user = self.repository.get_or_raise(user_id)
        if user_id == actor_id and not active:
            raise ConflictError("No puedes desactivar tu propia cuenta")
        if active:
            user.activo = True
            self.session.commit()
            return user

        try:
            assigned_assets = list(self.session.scalars(
                select(Activo).where(Activo.id_usuario == user_id)
            ).all())
            available = self.session.scalar(
                select(EstadoEquipo).where(EstadoEquipo.nombre.ilike("Disponible en bodega")).limit(1)
            )
            for asset in assigned_assets:
                before = {
                    "id_usuario": asset.id_usuario,
                    "id_estado": asset.id_estado,
                }
                asset.id_usuario = None
                if available is not None:
                    asset.id_estado = available.id_estado
                details = {
                    "antes": before,
                    "despues": {
                        "id_usuario": None,
                        "id_estado": available.id_estado if available is not None else asset.id_estado,
                    },
                    "motivo": f"Usuario {user.nombre} desactivado",
                }
                self.session.add(BitacoraAuditoria(
                    accion="UNASSIGN_USER",
                    detalle=json.dumps(details, ensure_ascii=False),
                    id_activo=asset.id_activo,
                    id_usuario=actor_id,
                ))
            user.activo = False
            self.session.commit()
            return user
        except Exception:
            self.session.rollback()
            raise

    def delete(self, user_id: int, actor_id: int) -> None:
        if user_id == actor_id:
            raise ConflictError("No puedes eliminar la cuenta con la que iniciaste sesión")

        user = self.repository.get_or_raise(user_id)
        has_audit_events = self.session.scalar(
            select(BitacoraAuditoria.id_evento)
            .where(BitacoraAuditoria.id_usuario == user_id)
            .limit(1)
        )
        if has_audit_events is not None:
            raise ConflictError(
                "No se puede eliminar este usuario porque tiene eventos en la bitácora; desactívalo para conservar el historial"
            )

        has_assigned_assets = self.session.scalar(
            select(Activo.id_activo)
            .where(Activo.id_usuario == user_id)
            .limit(1)
        )
        if has_assigned_assets is not None:
            raise ConflictError(
                "No se puede eliminar este usuario porque tiene activos asignados; cambia o retira la asignación primero"
            )

        try:
            self.repository.delete(user)
            self.session.commit()
        except IntegrityError as exc:
            self.session.rollback()
            raise ConflictError("No se puede eliminar este usuario porque está referenciado") from exc
        except Exception:
            self.session.rollback()
            raise