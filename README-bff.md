# Inventario Trazable

Backend REST para el de gestión de activos tecnológicos. Usa Python 3.12, FastAPI, Pydantic v2, SQLAlchemy y PostgreSQL. La API se publica bajo `/api/v1`.

## Inicio local

1. Instala Python 3.12 y PostgreSQL.
2. Instala dependencias: `python -m pip install -r requirements.txt`.
3. Configura `DATABASE_URL` y `JWT_SECRET_KEY` en el archivo local `.env`. No subas ese archivo al repositorio.
4. En pgAdmin, si aún no existe la base, conéctate a `postgres` y ejecuta `database/00-crear-base-manual.sql`.
5. Conéctate a `inventario_tecnologico` y ejecuta `database/01-esquema.sql` una sola vez; crea las tablas y los roles iniciales. Para cargar los usuarios y registros de demostración, ejecuta también `database/02-datos-prueba.sql`. Estas restricciones se aplican al crear una base nueva; una base existente requiere actualizar el esquema en PostgreSQL antes de usar los cambios.
6. Inicia el entorno Virtual: `source .venv/Scripts/activate` y para desactivar es `deactivate`
7. Inicia FastAPI: `python -m uvicorn app.main:app --reload`.

La URL de PostgreSQL tiene el formato `postgresql+psycopg2://USUARIO:CLAVE@HOST:5432/BASE`. La aplicación lee `DATABASE_URL` desde el entorno; el esquema se inicializa con los scripts SQL, no con migraciones automáticas.

La documentación interactiva está en `http://localhost:8000/docs`; el health check es `http://localhost:8000/api/v1/health`.

## Despliegue local con Docker

1. Instala Docker Desktop desde [docker.com/products/docker-desktop](https://www.docker.com/products/docker-desktop/) e inicia Docker Desktop. En Windows, usa el backend WSL 2 si el instalador lo solicita.
2. Verifica la instalación en PowerShell:

   ```powershell
   docker --version
   docker compose version
   ```

3. En esta carpeta, conserva en `.env` los valores de desarrollo para `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_PORT` y `JWT_SECRET_KEY`. Si aún no tienes ese archivo, créalo con esas variables y completa los valores de tu entorno local. No publiques ni compartas el archivo. Docker usa las credenciales de PostgreSQL tanto para iniciar la base como para conectar la API.
4. Desde la raíz del proyecto, cambia a la carpeta del backend:

   ```powershell
   Set-Location .\bff-inventory-management
   ```

5. Construye las imágenes e inicia los tres contenedores:

   ```powershell
   docker compose up --build -d
   ```

   El servicio `db` construye la imagen desde `database/Dockerfile`, crea la base definida por `POSTGRES_DB` y ejecuta `01-esquema.sql` y `02-datos-prueba.sql` en una base nueva. Los scripts de inicialización no se ejecutan sobre volúmenes existentes; actualiza su esquema en PostgreSQL antes de usar los cambios. El servicio `api` espera a que la base esté saludable y luego inicia FastAPI. El servicio `frontend` construye el MFE y Nginx reenvía `/api` al backend.
6. Comprueba el estado:

   ```powershell
   docker compose ps
   docker compose logs -f db api frontend
   ```

7. Abre:
   - Frontend: `http://localhost:3000`
   - Swagger del backend: `http://localhost:8000/docs`
   - Health check: `http://localhost:8000/api/v1/health`
   - PostgreSQL del contenedor desde una herramienta local: `localhost:5433`, con las credenciales del `.env`. El puerto `5432` dentro de Docker no cambia; la API se conecta por la red interna al host `db`.

Los usuarios y roles de demostración provienen de `database/02-datos-prueba.sql` y conservan la contraseña de desarrollo `SigatiDemo123!`. La carpeta `database/` contiene también `00-crear-base-manual.sql` para uso manual con pgAdmin; no se ejecuta en Docker porque la imagen oficial crea la base a partir de `POSTGRES_DB`.

Los scripts de inicialización de PostgreSQL solo se ejecutan cuando el volumen de datos está vacío. `docker compose down` detiene los servicios sin borrar la base. **`docker compose down -v` elimina permanentemente el volumen y todos sus datos**, y solo debe usarse cuando se quiera reiniciar la base desde cero.

Las imágenes `inventario-db:local`, `inventario-api:local` y `inventario-frontend:local` se construyen y quedan disponibles en el almacenamiento local de Docker; los `Dockerfile` están en las carpetas `database/`, backend y frontend, respectivamente. El puerto `5433` del equipo evita competir por `5432` con un PostgreSQL instalado localmente.

## Carga de datos de prueba

En pgAdmin, conéctate a la base `inventario_tecnologico`, abre **Query Tool**, carga `database/02-datos-prueba.sql` y ejecuta todo el archivo. El SQL inserta datos idempotentemente en las diez tablas dentro de una transacción. Es solo para desarrollo/QA.

Las cuentas demo usan la contraseña `SigatiDemo123!`:

- `sigati.admin@example.com` (rol `ADMINISTRADOR`)
- `sigati.inventario@example.com` (rol `ENCARGADO_INVENTARIO`)
- `sigati.consulta@example.com` (rol `CONSULTA`)

## Postman

Importa `Inventario Trazable Postman.json`. La variable `baseUrl` usa por defecto `http://localhost:8000/api/v1`. Ejecuta **Authentication / POST Login** para que Postman guarde el access token en la variable de colección. Ajusta las variables `id_*` si los identificadores de tu base de datos no empiezan en 1.

## Migración de registros Excel

El módulo permite importar activos y crear los catálogos faltantes en una sola transacción. Los endpoints `POST /api/v1/migraciones/registros/validar` y `POST /api/v1/migraciones/registros/importar` reciben un archivo multipart en el campo `file`; ambos requieren rol `ADMINISTRADOR` o `ENCARGADO_INVENTARIO`. Se aceptan `.csv` UTF-8 y `.xlsx` (primera hoja), hasta 10 MB y 5.000 registros.

Las columnas requeridas son `placa`, `serie`, `tipo_equipo`, `marca`, `modelo`, `estado`, `sucursal` y `departamento`. `mac` y `posicion_monitor` son opcionales. Encabezados no reconocidos, columnas requeridas ausentes, valores inválidos y placas/series duplicadas rechazan el archivo. La API repite todas las validaciones durante la importación; ante un conflicto de base de datos revierte la transacción completa. Marcas, modelos y los catálogos relacionados se normalizan a Capital Case y se reutilizan sin distinguir mayúsculas/minúsculas.

## Controllers y tablas

Los controllers reciben y validan requests, delegan la lógica a los services y serializan respuestas. Las operaciones de escritura y sus validaciones están en `app/services`; SQLAlchemy se accede desde los repositories. Las tablas indicadas a continuación usan los nombres singulares del modelo físico.

| Controller | Responsabilidad | Tablas consultadas o modificadas |
| --- | --- | --- |
| `authentication_controller` | Login, refresh, logout y perfil autenticado. | `usuario` (y `rol` al validar permisos). |
| `usuarios_controller` | CRUD, activación y baja lógica de usuarios. | `usuario`, `rol` (validación de `id_rol`). |
| `roles_controller` | CRUD de roles. | `rol`. |
| `activos_controller` | CRUD, búsqueda, historial, asignación, traslado, devolución y baja. | `activo`; consulta `tipo_equipo`, `marca`, `modelo`, `estado_equipo`, `sucursal`, `departamento`, `usuario`; inserta en `bitacora_auditoria` en cambios. |
| `auditoria_controller` | Consulta paginada de eventos y consulta por ID; no permite escritura. | Solo lectura de `bitacora_auditoria`. |
| `sucursales_controller` | CRUD de sucursales. | `sucursal`. |
| `departamentos_controller` | CRUD de departamentos. | `departamento`. |
| `marcas_controller` | CRUD de marcas. | `marca`. |
| `modelos_controller` | CRUD de modelos y validación de marca asociada. | `modelo`, `marca`. |
| `tipos_equipo_controller` | CRUD del catálogo de tipos. | `tipo_equipo`. |
| `estados_equipo_controller` | CRUD del catálogo de estados. | `estado_equipo`. |
| `migraciones_controller` | Validación e importación atómica de archivos CSV/XLSX. | `activo`, `marca`, `modelo`, `tipo_equipo`, `estado_equipo`, `sucursal`, `departamento`. |
| Endpoints de sistema en `main.py` | Health check y versión. | Ninguna tabla. |

`app/` contiene modelos, schemas, controllers, services, repositories, seguridad y configuración. `database/` contiene los scripts SQL para crear y poblar la base, además del Dockerfile de PostgreSQL. `swagger.yml` es la especificación OpenAPI fuente y `Inventario Trazable Postman.json` contiene las solicitudes para probar la API.

En usuarios, `PATCH /api/v1/usuarios/{id_usuario}/desactivar` conserva la cuenta, retira sus asignaciones y la excluye de las consultas predeterminadas. No existe eliminación permanente de usuarios desde la API actual. Un administrador tampoco puede desactivar su propia cuenta ni cambiarse el rol.

Los roles predefinidos son `ADMINISTRADOR`, `ENCARGADO_INVENTARIO` y `CONSULTA`. `ADMINISTRADOR` tiene acceso total; `ENCARGADO_INVENTARIO` puede realizar operaciones de activos y catálogos y consultar usuarios y roles, sin modificarlos. `CONSULTA` solo puede consultar sus propios activos asignados mediante `GET /api/v1/activos/asignaciones/mias`; las búsquedas y consultas de activos también se limitan a ese usuario. No puede consultar catálogos, auditoría ni historiales, y no tiene permisos de escritura. Estas reglas se validan en los endpoints y sustituyen cualquier descripción general previa de la autorización en este documento.

El listado de usuarios oculta cuentas inactivas de forma predeterminada. Los administradores pueden incluirlas mediante `GET /api/v1/usuarios?include_inactive=true`; `PUT /api/v1/usuarios/{id_usuario}` permite cambiar `activo` para desactivar o reactivar la cuenta.

## Seguridad y alcance

La API usa JWT bearer. `CONSULTA` tiene acceso de solo lectura a las asignaciones propias; las operaciones de escritura de activos están restringidas a `ADMINISTRADOR` y `ENCARGADO_INVENTARIO`. Logout requiere el access token en el header Bearer y revoca ese token. El frontend muestra una confirmación 25 segundos antes de la expiración y puede emitir un nuevo access token mediante `POST /authentication/extend`. La lista de revocación vive en memoria: es adecuada para el proceso único del, pero se pierde al reiniciar y no se comparte entre múltiples workers/instancias. Para desplegar escalado horizontal debe sustituirse por almacenamiento compartido. La bitácora es inmutable desde la API y las modificaciones de activos insertan su evento en la misma transacción.

Las contraseñas aceptan hasta 255 caracteres. Los hashes nuevos usan bcrypt con prehash SHA-256 versionado; los hashes bcrypt existentes continúan verificándose.

Los usuarios no se eliminan permanentemente desde la interfaz ni desde los endpoints existentes. Al desactivarlos, sus activos asignados pasan a `Sin asignar`, reciben estado disponible cuando existe esa catalogación y cada activo genera un evento `UNASSIGN_USER` en la bitácora. Un administrador no puede desactivar su propia cuenta ni cambiarse el rol. Los roles no se eliminan desde la interfaz y pueden seguir editándose sin modificar el esquema de base de datos.

El no incluye dashboard gerencial, QR, alertas de obsolescencia ni funciones predictivas.