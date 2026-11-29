import unittest

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import Base
from app.models.entities import Marca, Modelo, TipoEquipo
from app.repositories.modelo_repository import ModeloRepository


class CatalogConstraintTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_brand_name_must_be_unique(self):
        self.session.add(Marca(nombre="Dell"))
        self.session.flush()
        self.session.add(Marca(nombre="Dell"))

        with self.assertRaises(IntegrityError):
            self.session.flush()

    def test_model_name_is_unique_per_brand_and_id_remains_queryable(self):
        self.assertEqual(
            tuple(column.name for column in Modelo.__table__.primary_key.columns),
            ("id_marca", "nombre"),
        )
        dell = Marca(nombre="Dell")
        lenovo = Marca(nombre="Lenovo")
        self.session.add_all([dell, lenovo])
        self.session.flush()

        dell_model = Modelo(id_modelo=1, nombre="ThinkPad", id_marca=dell.id_marca)
        lenovo_model = Modelo(id_modelo=2, nombre="ThinkPad", id_marca=lenovo.id_marca)
        self.session.add_all([dell_model, lenovo_model])
        self.session.flush()

        repository = ModeloRepository(self.session)
        self.assertEqual(repository.get(1), dell_model)

        self.session.expunge_all()
        self.session.add(Modelo(id_modelo=3, nombre="ThinkPad", id_marca=dell.id_marca))
        with self.assertRaises(IntegrityError):
            self.session.flush()

    def test_equipment_type_name_is_the_primary_key(self):
        self.assertEqual(
            tuple(column.name for column in TipoEquipo.__table__.primary_key.columns),
            ("nombre",),
        )
        self.assertTrue(TipoEquipo.__table__.c.id_tipo.unique)

        self.session.add(TipoEquipo(id_tipo=1, nombre="Notebook"))
        self.session.flush()
        self.session.add(TipoEquipo(id_tipo=2, nombre="Notebook"))
        with self.assertRaises(IntegrityError):
            self.session.flush()


if __name__ == "__main__":
    unittest.main()
