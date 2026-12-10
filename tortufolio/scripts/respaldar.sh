#!/bin/sh
# Copia de seguridad de la base de datos y de storage/. Lo ejecuta el servicio "respaldo" de docker-compose.
#   sin argumentos : se queda corriendo y hace una copia por día
#   ahora          : hace (o renueva) la copia de hoy y termina
set -eu                                   # -e: parar ante un error; -u: error si falta una variable

# Datos de conexión. Los POSTGRES_* vienen del .env; las herramientas de PostgreSQL leen los PG*.
export PGHOST="${PGHOST:-db}"             # "db" es el nombre del servicio de la base en docker-compose
export PGUSER="$POSTGRES_USER"
export PGPASSWORD="$POSTGRES_PASSWORD"
export PGDATABASE="$POSTGRES_DB"
DESTINO="${DESTINO:-/respaldos}"          # dónde quedan las copias (carpeta ./respaldos de tu PC)
ORIGEN="${ORIGEN:-/storage}"              # los archivos subidos
CONSERVAR=7                               # cuántos días se guardan

respaldar() {
    hoy=$(date -u +%Y-%m-%d)              # fecha en UTC, usada como nombre de la carpeta
    temporal="$DESTINO/.incompleto-$$"    # se arma aparte: una copia a medias nunca parece completa
    mkdir -p "$temporal"
    # Primero la base y después los archivos: así todo archivo que la base menciona ya está en disco.
    if pg_dump --format=custom --file="$temporal/base.dump" &&
       tar -czf "$temporal/storage.tar.gz" -C "$ORIGEN" .
    then
        rm -rf "${DESTINO:?}/$hoy"        # reemplaza la de hoy solo cuando la nueva ya está lista
        mv "$temporal" "$DESTINO/$hoy"
        echo "Respaldo listo: $hoy"
        # Borra lo más antiguo: ordena de nuevo a viejo y salta los primeros 7.
        ls -1d "$DESTINO"/????-??-?? | sort -r | tail -n +$((CONSERVAR + 1)) |
            while read -r vieja; do rm -rf "$vieja"; done
    else
        rm -rf "$temporal"                # falló: no se borra ninguna copia anterior
        echo "ERROR: no se pudo hacer el respaldo de $hoy" >&2
        return 1
    fi
}

case "${1:-diario}" in
    ahora)
        respaldar
        ;;
    diario)
        trap 'exit 0' TERM INT            # para que "docker compose stop" no tenga que esperar
        rm -rf "${DESTINO:?}"/.incompleto-*    # restos de un apagón a mitad de una copia
        while true; do
            # Si ya está la de hoy no hace nada. Si falla, lo reintenta en la próxima vuelta.
            [ -d "$DESTINO/$(date -u +%Y-%m-%d)" ] || respaldar || echo "Se reintentará en una hora" >&2
            sleep "${ESPERA:-3600}" &     # revisa cada hora
            wait $!
        done
        ;;
    *)
        echo "Uso: respaldar.sh [ahora]" >&2
        exit 2
        ;;
esac
