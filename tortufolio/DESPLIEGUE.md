# Publicar TortuFolio en el servidor Linux

    Internet → Tailscale Funnel (HTTPS) → Nginx (127.0.0.1:8080) → backend → PostgreSQL

Requisitos: Docker con `docker compose` y Tailscale ya conectado. Si `docker` pide permisos, usa `sudo`.

Antes de empezar, en tu PC haz `commit` y `push`: el servidor descarga el código desde GitHub.

## 1. Descargar el código

    git clone https://github.com/j-matheus10/tortufolio.git
    cd tortufolio/tortufolio

Todos los comandos siguientes se ejecutan en esta carpeta.

## 2. Crear el `.env` del servidor

No copies el de tu PC: el servidor lleva sus propias claves.

    cp .env.example .env
    sed -i 's/\r$//' .env          # quita saltos de línea de Windows, si los hay
    chmod 600 .env                 # solo tu usuario puede leerlo
    openssl rand -hex 32           # copia el resultado: es SECRET_KEY
    openssl rand -hex 16           # copia el resultado: es la clave de la base
    nano .env                      # Ctrl+O guarda, Ctrl+X sale

En `.env`:

- `SECRET_KEY`: el primer valor.
- `POSTGRES_PASSWORD` y la clave dentro de `DATABASE_URL` (entre `:` y `@`): el segundo valor, idéntico en las dos.
- `TI_EMAIL`, `TI_PASSWORD` (mínimo 8 caracteres) y `TI_NOMBRE`: tu usuario TI.
- Agrega al final esta línea, para que `docker compose` use siempre la configuración de la demo:

      COMPOSE_FILE=docker-compose.prod.yml

  Sin ella, `docker compose` usaría la de desarrollo, que abre el puerto 8000.

Comprueba que las claves coincidan:

    grep -q ":$(grep '^POSTGRES_PASSWORD=' .env | cut -d= -f2-)@" .env && echo "Claves iguales" || echo "NO coinciden"

## 3. Arrancar

    docker compose up -d --build                          # construye las imágenes y arranca todo
    docker compose ps                                     # deben estar: db, backend, web, mailpit y respaldo
    docker compose exec backend alembic upgrade head      # crea las tablas
    docker compose exec backend python -m app.seed        # crea tu usuario TI

## 4. Comprobar antes de publicar

    curl http://127.0.0.1:8080/api/health/db                                 # {"db":"connected"}
    curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/api/docs  # 404

## 5. Publicar

    sudo tailscale serve status              # si ya usas el puerto 443 u 8443 para otra cosa, para y revisa
    sudo tailscale funnel --bg 8080          # publica la app en internet
    tailscale funnel status                  # muestra la dirección https://...ts.net

La primera vez puede mostrar un enlace para activar HTTPS y Funnel en tu cuenta: ábrelo y repite el comando.
La dirección puede tardar unos minutos en responder la primera vez.

Bandeja de correos (solo para tus equipos de Tailscale, no es pública):

    sudo tailscale serve --bg --https=8443 8025      # https://TU-SERVIDOR.ts.net:8443

## 6. Comprobar el límite de peticiones

Abre la dirección desde el teléfono **con datos móviles** y luego ejecuta:

    docker compose logs web --tail 5

El primer dato de cada línea debe ser una IP pública (la del teléfono). Si empieza con `172.` o `127.`,
todos los visitantes compartirían el mismo límite: avísame antes de la demo.

## Antes de la demo

- Un docente que se registre queda como investigador y no ve proyectos hasta que se los asignen.
  Si quieres que prueben el rol DIT, créales cuentas en **Usuarios** y carga proyectos de ejemplo.
- El servidor no debe suspenderse.

## Actualizar

    git pull
    docker compose up -d --build
    docker compose exec backend alembic upgrade head

## Apagar

    sudo tailscale funnel --https=443 off      # deja de ser pública
    sudo tailscale serve --https=8443 off      # cierra la bandeja de correos
    docker compose down                        # detiene la app; los datos se conservan

**Nunca uses `docker compose down -v`: borra la base de datos.**

## Restaurar un respaldo en el servidor

Igual que en `scripts/LEEME.md`, pero el `tar` se escribe así:

    sudo tar -xzf respaldos/AAAA-MM-DD/storage.tar.gz -C storage
