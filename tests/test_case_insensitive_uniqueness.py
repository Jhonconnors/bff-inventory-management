import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.database import Base
from app.models.entities import Activo, Marca, Modelo
from app.repositories.activo_repository import ActivoRepository
from app.repositories.usuario_repository import UsuarioRepository
from app.services.marca_service import MarcaService
from app.services.modelo_service import ModeloService
from app.services.rol_service import RolService
from app.services.usuario_service import UsuarioService


class CaseInsensitiveUniquenessTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_catalog_and_role_names_are_checked_without_case(self):
        brands = MarcaService(self.session)
        brand = brands.create({"nombre": "Lenovo"})
        brands.update(brand.id_marca, {"nombre": "LENOVO"})
        with self.assertRaises(ConflictError):
            brands.create({"nombre": "lenovo"})

        roles = RolService(self.session)
        roles.create({"nombre": "OPERADOR"})
        with self.assertRaises(ConflictError):
            roles.create({"nombre": "operador"})

    def test_model_name_comparison_is_scoped_to_its_brand(self):
        lenovo = MarcaService(self.session).create({"nombre": "Lenovo"})
        dell = MarcaService(self.session).create({"nombre": "Dell"})
        self.session.add(Modelo(id_modelo=1, nombre="ThinkPad", id_marca=lenovo.id_marca))
        self.session.commit()

        service = ModeloService(self.session)
        with self.assertRaises(ConflictError):
            service._validate({"nombre": "thinkpad", "id_marca": lenovo.id_marca})
        service._validate({"nombre": "thinkpad", "id_marca": dell.id_marca})

    def test_email_uniqueness_and_login_ignore_case(self):
        role = RolService(self.session).create({"nombre": "ADMINISTRADOR"})
        users = UsuarioService(UsuarioRepository(self.session))
        users.create({
            "nombre": "Ana",
            "correo": "Ana@Example.com",
            "password": "contraseña-segura-123",
            "id_rol": role.id_rol,
        })

        self.assertIsNotNone(UsuarioRepository(self.session).by_email("ANA@example.com"))
        with self.assertRaises(ConflictError):
            users.create({
                "nombre": "Otra Ana",
                "correo": "ana@example.com",
                "password": "contraseña-segura-456",
                "id_rol": role.id_rol,
            })

    def test_asset_identifiers_are_checked_without_case(self):
        self.session.add(Activo(
            placa="INV-001",
            serie="SERIE-001",
            mac="AA:BB:CC:DD:EE:FF",
            id_tipo=1,
            id_marca=1,
            id_modelo=1,
            id_estado=1,
            id_sucursal=1,
            id_departamento=1,
        ))
        self.session.commit()
        repository = ActivoRepository(self.session)

        self.assertEqual(repository.duplicate("inv-001", "OTHER"), "placa")
        self.assertEqual(repository.duplicate("OTHER", "serie-001"), "serie")
        self.assertEqual(
            repository.duplicate("OTHER", "OTHER", mac="aa:bb:cc:dd:ee:ff"),
            "dirección MAC",
        )


if __name__ == "__main__":
    unittest.main()
