"""Validación e importación transaccional de activos desde CSV o Excel."""

import csv
import io
import re
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, ConflictError
from app.core.normalization import case_insensitive_equal
from app.models.entities import Activo, Departamento, EstadoEquipo, Marca, Modelo, Sucursal, TipoEquipo

MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_ROWS = 5000
REQUIRED_COLUMNS = (
    "placa",
    "serie",
    "tipo_equipo",
    "marca",
    "modelo",
    "estado",
    "sucursal",
    "departamento",
)
OPTIONAL_COLUMNS = ("mac", "posicion_monitor")
ALLOWED_COLUMNS = set(REQUIRED_COLUMNS + OPTIONAL_COLUMNS)
ASSET_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


def _normalize_header(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").strip().lower())
    text = "".join(character for character in text if not unicodedata.combining(character))
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def _clean_cell(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _read_rows(filename: str, content: bytes) -> list[tuple[int, list[Any]]]:
    extension = Path(filename).suffix.lower()
    if extension == ".csv":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise AppError("El CSV debe estar codificado en UTF-8.") from exc
        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        return [(index, row) for index, row in enumerate(csv.reader(io.StringIO(text), dialect), start=1)]

    if extension == ".xlsx":
        try:
            workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            try:
                sheet = workbook.active
                return [(index, list(row)) for index, row in enumerate(sheet.iter_rows(values_only=True), start=1)]
            finally:
                workbook.close()
        except (ValueError, OSError, KeyError, zipfile.BadZipFile, InvalidFileException) as exc:
            raise AppError("No se pudo leer el archivo Excel. Verifica que sea un .xlsx válido.") from exc

    raise AppError("Formato no compatible. Carga un archivo .csv o .xlsx.")


def parse_import_file(filename: str, content: bytes) -> list[dict[str, str]]:
    """Valida estructura y datos y devuelve filas normalizadas por nombre de columna."""
    if not filename:
        raise AppError("El archivo no tiene un nombre válido.")
    if len(content) > MAX_FILE_SIZE:
        raise AppError("El archivo supera el límite de 10 MB.")
    if not content:
        raise AppError("El archivo está vacío.")

    rows = _read_rows(filename, content)
    if not rows:
        raise AppError("El archivo no contiene encabezados.")

    header_row = rows[0][1]
    headers = [_normalize_header(value) for value in header_row]
    if any(not header for header in headers):
        raise AppError("Todos los encabezados deben tener un nombre.")
    if len(headers) != len(set(headers)):
        raise AppError("El archivo contiene encabezados duplicados.")

    missing = sorted(set(REQUIRED_COLUMNS) - set(headers))
    unknown = sorted(set(headers) - ALLOWED_COLUMNS)
    if missing or unknown:
        details = []
        if missing:
            details.append(f"faltan columnas: {', '.join(missing)}")
        if unknown:
            details.append(f"columnas no reconocidas: {', '.join(unknown)}")
        raise AppError(f"Estructura de columnas incorrecta ({'; '.join(details)}).")

    column_indexes = {header: index for index, header in enumerate(headers)}
    parsed: list[dict[str, str]] = []
    seen_plates: set[str] = set()
    seen_serials: set[str] = set()
    seen_macs: set[str] = set()

    for row_number, values in rows[1:]:
        if not any(_clean_cell(value) for value in values):
            continue
        if row_number > MAX_ROWS + 1:
            raise AppError(f"El archivo supera el máximo de {MAX_ROWS} registros.")
        if len(values) > len(headers) and any(_clean_cell(value) for value in values[len(headers):]):
            raise AppError(f"La fila {row_number} contiene datos fuera de las columnas definidas.")

        record = {
            header: _clean_cell(values[index]) if index < len(values) else ""
            for header, index in column_indexes.items()
        }
        for column in REQUIRED_COLUMNS:
            if not record[column]:
                raise AppError(f"La fila {row_number} no tiene valor en '{column}'.")

        for column, maximum in (
            ("placa", 50),
            ("serie", 100),
            ("mac", 50),
            ("posicion_monitor", 50),
            ("tipo_equipo", 100),
            ("marca", 100),
            ("modelo", 100),
            ("estado", 100),
            ("sucursal", 100),
            ("departamento", 100),
        ):
            if len(record.get(column, "")) > maximum:
                raise AppError(f"El valor de '{column}' en la fila {row_number} supera {maximum} caracteres.")

        for column in ("placa", "serie"):
            if not ASSET_IDENTIFIER.fullmatch(record[column]):
                raise AppError(f"El valor de '{column}' en la fila {row_number} tiene un formato inválido.")

        plate_key = record["placa"].casefold()
        serial_key = record["serie"].casefold()
        mac_key = record.get("mac", "").casefold()
        if plate_key in seen_plates:
            raise AppError(f"La placa '{record['placa']}' está duplicada en el archivo (fila {row_number}).")
        if serial_key in seen_serials:
            raise AppError(f"La serie '{record['serie']}' está duplicada en el archivo (fila {row_number}).")
        if mac_key and mac_key in seen_macs:
            raise AppError(f"La dirección MAC '{record['mac']}' está duplicada en el archivo (fila {row_number}).")
        seen_plates.add(plate_key)
        seen_serials.add(serial_key)
        if mac_key:
            seen_macs.add(mac_key)
        parsed.append(record)

    if not parsed:
        raise AppError("El archivo no contiene registros para importar.")
    if len(parsed) > MAX_ROWS:
        raise AppError(f"El archivo supera el máximo de {MAX_ROWS} registros.")
    return parsed


def _title_case(value: str) -> str:
    return " ".join(value.split()).title()


def _find_or_create(session: Session, entity_type, name: str, **filters):
    normalized = _title_case(name)
    query = select(entity_type).where(
        case_insensitive_equal(entity_type.nombre, normalized)
    )
    for field, value in filters.items():
        query = query.where(getattr(entity_type, field) == value)
    entity = session.scalar(query)
    if entity is None:
        entity = entity_type(nombre=normalized, **filters)
        session.add(entity)
        session.flush()
        return entity, True
    return entity, False


def import_records(session: Session, records: list[dict[str, str]]) -> dict[str, int]:
    """Crea los catálogos faltantes e inserta todos los activos en una transacción."""
    plate_keys = [record["placa"].strip().upper() for record in records]
    serial_keys = [record["serie"].strip().upper() for record in records]
    mac_keys = [record["mac"].strip().upper() for record in records if record.get("mac", "").strip()]
    existing_plate = session.scalar(
        select(Activo.placa)
        .where(func.upper(func.trim(Activo.placa)).in_(plate_keys))
        .limit(1)
    )
    existing_serial = session.scalar(
        select(Activo.serie)
        .where(func.upper(func.trim(Activo.serie)).in_(serial_keys))
        .limit(1)
    )
    existing_mac = session.scalar(
        select(Activo.mac)
        .where(func.upper(func.trim(Activo.mac)).in_(mac_keys))
        .limit(1)
    ) if mac_keys else None
    if existing_plate:
        raise ConflictError(f"La placa '{existing_plate}' ya está registrada.")
    if existing_serial:
        raise ConflictError(f"La serie '{existing_serial}' ya está registrada.")
    if existing_mac:
        raise ConflictError(f"La dirección MAC '{existing_mac}' ya está registrada.")

    created = {"marcas": 0, "modelos": 0, "tipos_equipo": 0, "estados": 0, "sucursales": 0, "departamentos": 0}
    cache: dict[tuple[Any, ...], Any] = {}

    def get_catalog(entity_type, name: str, *scope):
        key = (entity_type, _title_case(name).casefold(), *scope)
        if key not in cache:
            filters = {}
            if entity_type is Modelo:
                filters["id_marca"] = scope[0]
            cache[key], was_created = _find_or_create(session, entity_type, name, **filters)
            if was_created:
                created_field = {
                    Marca: "marcas",
                    Modelo: "modelos",
                    TipoEquipo: "tipos_equipo",
                    EstadoEquipo: "estados",
                    Sucursal: "sucursales",
                    Departamento: "departamentos",
                }[entity_type]
                created[created_field] += 1
        return cache[key]

    try:
        for record in records:
            brand = get_catalog(Marca, record["marca"])
            model = get_catalog(Modelo, record["modelo"], brand.id_marca)
            device_type = get_catalog(TipoEquipo, record["tipo_equipo"])
            state = get_catalog(EstadoEquipo, record["estado"])
            branch = get_catalog(Sucursal, record["sucursal"])
            department = get_catalog(Departamento, record["departamento"])
            session.add(Activo(
                placa=record["placa"],
                serie=record["serie"],
                mac=record.get("mac") or None,
                posicion_monitor=record.get("posicion_monitor") or None,
                id_tipo=device_type.id_tipo,
                id_marca=brand.id_marca,
                id_modelo=model.id_modelo,
                id_estado=state.id_estado,
                id_sucursal=branch.id_sucursal,
                id_departamento=department.id_departamento,
                id_usuario=None,
            ))
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError("La importación entra en conflicto con registros existentes; no se insertó ningún dato.") from exc
    except Exception:
        session.rollback()
        raise

    return {"registros_procesados": len(records), **created}
