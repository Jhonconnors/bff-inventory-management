"""Validación e importación de registros desde archivos."""

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.database import get_db
from app.services.excel_migration_service import import_records, parse_import_file

router = APIRouter(prefix="/migraciones/registros", tags=["Migración de registros"])
WRITE = require_roles("ADMINISTRADOR", "ENCARGADO_INVENTARIO")


async def _read_upload(file: UploadFile) -> tuple[str, bytes]:
    content = await file.read(10 * 1024 * 1024 + 1)
    return file.filename or "", content


@router.post("/validar")
async def validate_file(file: UploadFile = File(...), _user=Depends(WRITE)):
    filename, content = await _read_upload(file)
    records = parse_import_file(filename, content)
    return {"valido": True, "registros": len(records)}


@router.post("/importar")
async def import_file(file: UploadFile = File(...), session: Session = Depends(get_db), _user=Depends(WRITE)):
    filename, content = await _read_upload(file)
    records = parse_import_file(filename, content)
    return import_records(session, records)
