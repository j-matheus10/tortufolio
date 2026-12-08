# Respaldos de TortuFolio

El servicio `respaldo` guarda una copia por día en `respaldos/AAAA-MM-DD/` (fecha UTC) y conserva las últimas 7:

- `base.dump`: la base de datos (usuarios, proyectos y el nombre real de cada archivo).
- `storage.tar.gz`: los archivos subidos.

Los dos van juntos: restaura siempre ambos de la **misma** fecha.

## Hacer una copia ahora

    docker compose exec respaldo sh /scripts/respaldar.sh ahora

## Ver si está funcionando

    docker compose logs respaldo

## Restaurar (PowerShell, en la carpeta que tiene docker-compose.yml)

Cambia `AAAA-MM-DD` por la fecha de la copia.

    docker compose stop backend
    docker compose exec respaldo sh /scripts/restaurar.sh AAAA-MM-DD
    tar -xzf respaldos\AAAA-MM-DD\storage.tar.gz -C storage
    docker compose start backend

La copia contiene datos personales: no la subas a git ni la compartas. Está en el mismo disco que la
aplicación, así que de vez en cuando copia una a otro lugar.
