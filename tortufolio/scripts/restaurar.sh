#!/bin/sh
# Reemplaza la base de datos actual por la de un respaldo. Los archivos de storage/ se restauran aparte (ver LEEME.md).
set -eu

export PGHOST="${PGHOST:-db}"
export PGUSER="$POSTGRES_USER"
export PGPASSWORD="$POSTGRES_PASSWORD"
DESTINO="${DESTINO:-/respaldos}"

fecha="${1:?Uso: restaurar.sh AAAA-MM-DD}"             # sin fecha, muestra cómo usarlo y termina
copia="$DESTINO/$fecha/base.dump"
[ -f "$copia" ] || { echo "No existe $copia" >&2; exit 1; }

printf 'Se BORRARÁ la base "%s" y quedará como el %s. Escribe SI para continuar: ' "$POSTGRES_DB" "$fecha"
read -r respuesta
[ "$respuesta" = "SI" ] || { echo "Cancelado"; exit 1; }

# Primero se restaura en una base NUEVA. Si la copia está dañada, la actual queda intacta.
nueva="${POSTGRES_DB}_restaurada"
dropdb --if-exists "$nueva"
createdb "$nueva"
pg_restore --exit-on-error --no-owner --dbname="$nueva" "$copia"

# Solo si todo salió bien: se borra la actual y la nueva toma su nombre.
dropdb --force "$POSTGRES_DB"                            # --force corta las conexiones abiertas
psql -d postgres -v ON_ERROR_STOP=1 -c "ALTER DATABASE \"$nueva\" RENAME TO \"$POSTGRES_DB\""
echo "Base restaurada al $fecha"
