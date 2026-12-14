# TortuFolio

Sistema web para que la Dirección de Innovación y Transferencia (DIT) de la Universidad Alberto Hurtado gestione su portafolio de proyectos, la documentación de cada uno y la comunicación con los investigadores.

Proyecto de la asignatura Ingeniería de Software.
Equipo: Jesús Matheus, Octavio Marchant y Martín Jofré.

## Funciones por rol

| Función | Investigador | DIT | TI |
|---|:---:|:---:|:---:|
| Ver proyectos | Solo los suyos | Todos | Todos |
| Subir documentos y versiones nuevas | En proyectos donde está activo | Sí | Sí |
| Descargar documentos y plantillas | Sí | Sí | Sí |
| Ver metas y línea de tiempo | Sí | Sí | Sí |
| Enviar sugerencias | Sí | Sí | Sí |
| Crear proyectos, asignar miembros y definir metas | No | Sí | Sí |
| Cambiar el estado de la documentación | No | Sí | Sí |
| Publicar plantillas y enviar newsletters | No | Sí | Sí |
| Archivar, recuperar y descargar todo en ZIP | No | Sí | Sí |
| Consultar la auditoría | No | Sí | Sí |
| Administrar usuarios y revisar sugerencias | No | No | Sí |

Los proyectos, documentos, metas y plantillas no se borran: se archivan. Los cambios quedan registrados con su autor y fecha.

## Tecnologías

| Capa | Tecnología |
|---|---|
| Backend | Python 3.12 y FastAPI |
| Base de datos | PostgreSQL 16, con migraciones de Alembic |
| Frontend | React 18 y Vite |
| Infraestructura | Docker Compose; en producción, Nginx y Tailscale Funnel |

## Cómo ejecutarlo en tu computador

Necesitas Git y Docker con `docker compose` (en Windows, Docker Desktop abierto).

### 1. Descargar el código

```bash
git clone https://github.com/j-matheus10/tortufolio.git
cd tortufolio/tortufolio
```

Los comandos siguientes se ejecutan en esta carpeta, la que tiene `docker-compose.yml`.

### 2. Crear el archivo `.env`

```bash
cp .env.example .env
```

Abre `.env` y completa:

- `SECRET_KEY`: una clave aleatoria. Puedes generarla con
  `docker run --rm python:3.12-slim python -c "import secrets; print(secrets.token_urlsafe(32))"`
- `POSTGRES_PASSWORD`: la clave de la base de datos. Debe ser la misma que va dentro de `DATABASE_URL`.
  Usa solo letras y números.
- `TI_EMAIL`, `TI_PASSWORD` (mínimo 8 caracteres) y `TI_NOMBRE`: el primer usuario TI.

El archivo `.env` contiene claves: no lo subas a Git.
PostgreSQL toma la clave solo la primera vez que crea la base.

### 3. Levantar la aplicación

```bash
docker compose up -d --build
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.seed
```

El primer comando construye y arranca los contenedores, el segundo crea las tablas y el tercero crea el usuario TI.

### 4. Abrirla

| Dirección | Qué es |
|---|---|
| http://localhost:3000 | La aplicación |
| http://localhost:8000/docs | Documentación interactiva de la API |
| http://localhost:8000/health/db | Comprobación de la conexión con la base |
| http://localhost:8025 | Mailpit: aquí llegan los correos de prueba |

Para detenerla: `docker compose down`. Los datos se conservan.
**No agregues `-v`: borra la base de datos.**

## Pruebas

```bash
docker compose exec backend pip install -r requirements-dev.txt
docker compose exec backend pytest -q
```

Las pruebas usan una base aparte, `tortufolio_test`, que se crea de cero en cada ejecución.
Si la cobertura baja del 80 %, la ejecución falla.
Último resultado registrado (14 de diciembre de 2026): 563 pruebas aprobadas y 99,25 % de cobertura sobre los módulos medidos.
La instalación del primer comando se pierde al recrear el contenedor; en ese caso, repítela.

## Estructura

```
tortufolio/
├── backend/
│   ├── app/
│   │   ├── core/       configuración, seguridad y dependencias
│   │   ├── models/     tablas
│   │   ├── schemas/    validación de entrada y salida
│   │   ├── routers/    endpoints de la API
│   │   └── services/   reglas de negocio y patrones de diseño
│   ├── alembic/        migraciones
│   └── tests/
├── frontend/           aplicación React
├── scripts/            respaldo y restauración
├── docker-compose.yml       desarrollo
├── docker-compose.prod.yml  producción
└── DESPLIEGUE.md
docs_tortu/             documentación del proyecto
```

## Despliegue y respaldos

- [Publicar en un servidor Linux](tortufolio/DESPLIEGUE.md)
- [Hacer y restaurar respaldos](tortufolio/scripts/LEEME.md)

## Documentación

- [Documento de diseño](docs_tortu/documentacion/01%20Documento%20de%20diseno/Documento%20de%20diseno%20v3%20-%20TortuFolio.docx) (Word, se descarga)
- [Stack tecnológico](docs_tortu/documentacion/02%20Stack%20tecnologico/Stack%20Tecnologico%20v3%20-%20TortuFolio.docx) (Word, se descarga)
- [Diagramas](docs_tortu/documentacion/03%20Diagramas) (PNG y SVG)

## Limitaciones conocidas

- El correo usa Mailpit, un servidor de prueba: los mensajes no llegan a casillas reales. Para enviarlos hay que configurar las variables `SMTP_*`.
- La API debe ejecutarse en un solo proceso.
- El rendimiento con usuarios simultáneos, la compatibilidad entre navegadores y el contraste de colores no se han medido.

El detalle está en el documento de diseño.
