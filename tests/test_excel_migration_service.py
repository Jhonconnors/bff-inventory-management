import io
import unittest

from openpyxl import Workbook
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, ConflictError
from app.database import Base
from app.models.entities import Activo, Marca, Modelo, TipoEquipo
from app.services.excel_migration_service import import_records, parse_import_file


class ExcelMigrationServiceTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)

        @event.listens_for(self.session, "before_flush")
        def assign_catalog_ids(session, flush_context, instances):
            for entity in session.new:
                if isinstance(entity, (Modelo, TipoEquipo)):
                    id_field = "id_modelo" if isinstance(entity, Modelo) else "id_tipo"
                    if getattr(entity, id_field) is None:
                        last_id = session.scalar(
                            select(func.max(getattr(type(entity), id_field)))
                        ) or 0
                        setattr(entity, id_field, last_id + 1)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_parses_xlsx_headers_and_records(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["placa", "serie", "tipo_equipo", "marca", "modelo", "estado", "sucursal", "departamento"])
        sheet.append(["TEST-001", "SERIE-001", "Notebook", "DELL", "LATITUDE 5450", "Disponible", "Casa Matriz", "Tecnologia"])
        content = io.BytesIO()
        workbook.save(content)

        records = parse_import_file("registros.xlsx", content.getvalue())

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["marca"], "DELL")

    def test_rejects_missing_columns_and_duplicate_identifiers(self):
        missing_columns = (
            "placa,serie,marca,modelo\nTEST-001,SERIE-001,Dell,Latitude 5450\n"
        ).encode()
        with self.assertRaisesRegex(AppError, "faltan columnas"):
            parse_import_file("registros.csv", missing_columns)

        duplicate_plates = (
            "placa,serie,tipo_equipo,marca,modelo,estado,sucursal,departamento\n"
            "TEST-001,SERIE-001,Notebook,Dell,Latitude 5450,Disponible,Casa Matriz,Tecnologia\n"
            "test-001,SERIE-002,Notebook,Dell,Latitude 5450,Disponible,Casa Matriz,Tecnologia\n"
        ).encode()
        with self.assertRaisesRegex(AppError, "duplicada"):
            parse_import_file("registros.csv", duplicate_plates)

    def test_rejects_invalid_excel_files_with_a_validation_error(self):
        with self.assertRaisesRegex(AppError, "xlsx válido"):
            parse_import_file("registros.xlsx", b"no es un libro de Excel")

    def test_imports_assets_and_normalizes_new_catalog_values(self):
        records = [
            {
                "placa": "TEST-001",
                "serie": "SERIE-001",
                "tipo_equipo": "Notebook",
                "marca": "DELL",
                "modelo": "LATITUDE 5450",
                "estado": "Disponible en bodega",
                "sucursal": "Casa Matriz",
                "departamento": "Tecnologia",
                "mac": "",
                "posicion_monitor": "",
            },
            {
                "placa": "TEST-002",
                "serie": "SERIE-002",
                "tipo_equipo": "Notebook",
                "marca": "dell",
                "modelo": "latitude 5450",
                "estado": "disponible en bodega",
                "sucursal": "casa matriz",
                "departamento": "tecnologia",
                "mac": "",
                "posicion_monitor": "",
            },
        ]

        result = import_records(self.session, records)

        self.assertEqual(result["registros_procesados"], 2)
        self.assertEqual(result["marcas"], 1)
        self.assertEqual(result["modelos"], 1)
        self.assertEqual(self.session.scalar(select(Activo).where(Activo.placa == "TEST-001")).id_marca, 1)
        self.assertEqual(self.session.scalar(select(Marca.nombre)), "Dell")
        self.assertEqual(self.session.scalar(select(Modelo.nombre)), "Latitude 5450")
        with self.assertRaises(ConflictError):
            import_records(
                self.session,
                [{**records[0], "placa": "test-001", "serie": "SERIE-003"}],
            )


if __name__ == "__main__":
    unittest.main()
