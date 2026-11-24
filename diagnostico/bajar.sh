#!/usr/bin/env bash
# Baja un CSV del MEF de forma reanudable y verificada.
#
# El servidor de fs.datosabiertos.mef.gob.pe SE CUELGA a media transferencia
# sin cerrar la conexion (medido: se detuvo a los 300 MB de 371 y curl quedo
# esperando 18 min sin recibir un byte). Por eso:
#   --speed-limit/--speed-time  abortan una conexion estancada en vez de colgarse
#   --retry + -C -              reanudan desde donde quedo
#   la verificacion final       compara bytes contra Content-Length
#
# Una descarga truncada produce un parquet silenciosamente incompleto. Es el
# modo de fallo mas peligroso del proyecto: no da error, da datos de menos.
set -euo pipefail
cd "$(dirname "$0")/.."

ARCHIVO="${1:-2026-Ingreso-Diario.csv}"
URL="https://fs.datosabiertos.mef.gob.pe/datastorefiles/$ARCHIVO"
DEST="datos/crudos/$ARCHIVO"

esperado=$(curl -sSI --max-time 60 "$URL" | tr -d '\r' \
           | awk -F': ' 'tolower($1)=="content-length"{print $2}')
echo "esperado: $esperado bytes"

for intento in $(seq 1 20); do
  actual=$(stat -c%s "$DEST" 2>/dev/null || echo 0)
  [ "$actual" = "$esperado" ] && break
  echo "intento $intento: $actual/$esperado ($(( actual * 100 / esperado ))%)"
  curl -sS -C - -o "$DEST" \
       --speed-limit 50000 --speed-time 20 \
       --retry 5 --retry-delay 5 --retry-all-errors \
       --max-time 1800 "$URL" || true
done

actual=$(stat -c%s "$DEST" 2>/dev/null || echo 0)
if [ "$actual" != "$esperado" ]; then
  echo "ABORTA: $actual bytes de $esperado. Descarga incompleta, NO procesar." >&2
  exit 1
fi
echo "OK: $DEST completo ($actual bytes)"
curl -sSI --max-time 60 "$URL" | tr -d '\r' \
  | grep -iE "^(last-modified|etag|content-length)" > diagnostico/d1_corte.txt
date -Is >> diagnostico/d1_corte.txt
