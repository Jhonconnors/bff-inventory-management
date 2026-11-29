import unittest

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.controllers import activos_controller, auditoria_controller, catalog_routes
from app.core.exceptions import NotFoundError
from app.core.security import require_roles_except
from app.database import Base
from app.models.entities import Activo, BitacoraAuditoria, Departamento, EstadoEquipo, Marca, Modelo, Rol, Sucursal, TipoEquipo, Usuario
from app.repositories.usuario_repository import UsuarioRepository
from app.services.usuario_service import UsuarioService


class ConsultaScopeTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)

        consulta_role = Rol(nombre="CONSULTA")
        encargado_role = Rol(nombre="ENCARGADO_INVENTARIO")
        self.session.add_all([consulta_role, encargado_role])
        self.session.flush()
        self.consultation_user = Usuario(
            nombre="Usuario consulta",
            correo="consulta@example.com",
            password_hash="test",
            id_rol=consulta_role.id_rol,
        )
        self.inventory_user = Usuario(
            nombre="Otro usuario",
            correo="otro@example.com",
            password_hash="test",
            id_rol=encargado_role.id_rol,
        )
        self.session.add_all([self.consultation_user, self.inventory_user])

        device_type = TipoEquipo(id_tipo=1, nombre="Notebook")
        brand = Marca(nombre="Dell")
        state = EstadoEquipo(nombre="Asignado")
        available_state = EstadoEquipo(nombre="Disponible en bodega")
        branch = Sucursal(nombre="Casa Matriz")
        department = Departamento(nombre="Tecnologia")
        self.session.add_all([device_type, brand, state, available_state, branch, department])
        self.session.flush()
        model = Modelo(id_modelo=1, nombre="Latitude 5450", id_marca=brand.id_marca)
        self.session.add(model)
        self.session.flush()
        self.own_asset = Activo(
            placa="OWN-001",
            serie="OWN-SERIAL-001",
            id_tipo=device_type.id_tipo,
            id_marca=brand.id_marca,
            id_modelo=model.id_modelo,
            id_estado=state.id_estado,
            id_sucursal=branch.id_sucursal,
            id_departamento=department.id_departamento,
            id_usuario=self.consultation_user.id_usuario,
        )
        other_asset = Activo(
            placa="OTHER-001",
            serie="OTHER-SERIAL-001",
            id_tipo=device_type.id_tipo,
            id_marca=brand.id_marca,
            id_modelo=model.id_modelo,
            id_estado=state.id_estado,
            id_sucursal=branch.id_sucursal,
            id_departamento=department.id_departamento,
            id_usuario=self.inventory_user.id_usuario,
        )
        self.session.add_all([self.own_asset, other_asset])
        self.session.flush()
        self.other_asset_id = other_asset.id_activo

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_consulta_only_lists_and_searches_its_own_assignments(self):
        listed = activos_controller.list_assets(
            limit=50, offset=0, session=self.session, user=self.consultation_user
        )
        searched = activos_controller.search_assets(
            placa=None,
            serie=None,
            id_usuario=9999,
            id_departamento=None,
            id_sucursal=None,
            id_estado=None,
            id_tipo=None,
            limit=50,
            offset=0,
            session=self.session,
            user=self.consultation_user,
        )
        assignments = activos_controller.my_assignments(
            limit=50, offset=0, session=self.session, user=self.consultation_user
        )

        self.assertEqual([asset.placa for asset in listed], ["OWN-001"])
        self.assertEqual([asset.placa for asset in searched], ["OWN-001"])
        self.assertEqual([asset["placa"] for asset in assignments], ["OWN-001"])
        self.assertEqual(assignments[0]["custodio"], "Usuario consulta")

    def test_non_consulta_roles_still_list_all_assets(self):
        listed = activos_controller.list_assets(
            limit=50, offset=0, session=self.session, user=self.inventory_user
        )

        self.assertEqual({asset.placa for asset in listed}, {"OWN-001", "OTHER-001"})

    def test_consulta_cannot_fetch_other_assets_or_write(self):
        with self.assertRaises(NotFoundError):
            activos_controller.get_asset(
                self.other_asset_id, session=self.session, user=self.consultation_user
            )
        with self.assertRaises(HTTPException):
            activos_controller.WRITE(self.consultation_user)

    def test_consulta_cannot_read_catalogs_audit_or_asset_history(self):
        for dependency in (
            catalog_routes.READ,
            auditoria_controller.READ,
            require_roles_except("CONSULTA"),
        ):
            with self.subTest(dependency=dependency):
                with self.assertRaises(HTTPException):
                    dependency(self.consultation_user)

    def test_deactivating_user_returns_assets_and_adds_audit_events(self):
        user_id = self.consultation_user.id_usuario
        asset_id = self.own_asset.id_activo

        UsuarioService(UsuarioRepository(self.session)).set_active(
            user_id,
            False,
            self.inventory_user.id_usuario,
        )

        self.session.refresh(self.consultation_user)
        self.session.refresh(self.own_asset)
        event = self.session.scalar(
            select(BitacoraAuditoria).where(
                BitacoraAuditoria.id_activo == asset_id,
                BitacoraAuditoria.accion == "UNASSIGN_USER",
            )
        )

        self.assertFalse(self.consultation_user.activo)
        self.assertIsNone(self.own_asset.id_usuario)
        self.assertEqual(self.own_asset.estado.nombre, "Disponible en bodega")
        self.assertIsNotNone(event)


if __name__ == "__main__":
    unittest.main()
