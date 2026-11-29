import json
import unittest

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models.entities import (
    Activo,
    BitacoraAuditoria,
    Departamento,
    EstadoEquipo,
    Marca,
    Modelo,
    Rol,
    Sucursal,
    TipoEquipo,
    Usuario,
)
from app.repositories.activo_repository import ActivoRepository
from app.services.activo_service import ActivoService


class AssetAuditDetailsTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)

        role = Rol(nombre="ADMINISTRADOR")
        self.session.add(role)
        self.session.flush()
        actor = Usuario(
            nombre="Operador",
            correo="operador@example.com",
            password_hash="hash",
            id_rol=role.id_rol,
        )
        first_user = Usuario(
            nombre="Ana Inicial",
            correo="ana@example.com",
            password_hash="hash",
            id_rol=role.id_rol,
        )
        next_user = Usuario(
            nombre="Luis Nuevo",
            correo="luis@example.com",
            password_hash="hash",
            id_rol=role.id_rol,
        )
        self.session.add_all([actor, first_user, next_user])
        self.session.flush()
        self.actor_id = actor.id_usuario
        self.first_user_id = first_user.id_usuario
        self.next_user_id = next_user.id_usuario

        self.session.add_all([
            TipoEquipo(id_tipo=1, nombre="Notebook"),
            Marca(id_marca=1, nombre="Lenovo"),
            EstadoEquipo(id_estado=1, nombre="Disponible en bodega"),
            EstadoEquipo(id_estado=2, nombre="Asignado"),
            Sucursal(id_sucursal=1, nombre="Casa matriz"),
            Sucursal(id_sucursal=2, nombre="Sucursal norte"),
            Departamento(id_departamento=1, nombre="Informática"),
            Departamento(id_departamento=2, nombre="Finanzas"),
        ])
        self.session.flush()
        self.session.add(Modelo(id_modelo=1, nombre="ThinkPad", id_marca=1))
        self.session.flush()
        self.asset = Activo(
            placa="DEMO-001",
            serie="SERIE-001",
            mac="AA:BB:CC:DD:EE:FF",
            posicion_monitor=None,
            id_tipo=1,
            id_marca=1,
            id_modelo=1,
            id_estado=1,
            id_sucursal=1,
            id_departamento=1,
            id_usuario=None,
        )
        self.session.add(self.asset)
        self.session.commit()
        self.service = ActivoService(ActivoRepository(self.session))

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def _latest_details(self):
        event = self.session.scalar(
            select(BitacoraAuditoria).order_by(BitacoraAuditoria.id_evento.desc())
        )
        return json.loads(event.detalle)

    def test_first_assignment_and_reassignment_keep_full_before_after_metadata(self):
        self.service.assign(
            self.asset.id_activo,
            self.first_user_id,
            1,
            1,
            "Asignación inicial",
            self.actor_id,
        )
        first_assignment = self._latest_details()
        self.assertIsNone(first_assignment["antes"]["usuario"])
        self.assertEqual(first_assignment["despues"]["usuario"]["nombre"], "Ana Inicial")
        self.assertEqual(first_assignment["despues"]["sucursal"], "Casa matriz")
        self.assertEqual(first_assignment["despues"]["tipo_equipo"], "Notebook")
        self.assertEqual(first_assignment["ejecutado_por"]["nombre"], "Operador")

        self.service.assign(
            self.asset.id_activo,
            self.next_user_id,
            2,
            2,
            "Cambio de custodio",
            self.actor_id,
        )
        reassignment = self._latest_details()
        self.assertEqual(reassignment["antes"]["usuario"]["nombre"], "Ana Inicial")
        self.assertEqual(reassignment["antes"]["id_usuario"], self.first_user_id)
        self.assertEqual(reassignment["despues"]["usuario"]["nombre"], "Luis Nuevo")
        self.assertEqual(reassignment["despues"]["id_usuario"], self.next_user_id)
        self.assertEqual(reassignment["antes"]["sucursal"], "Casa matriz")
        self.assertEqual(reassignment["despues"]["sucursal"], "Sucursal norte")
        self.assertEqual(reassignment["nota_interna"], "Cambio de custodio")


if __name__ == "__main__":
    unittest.main()
