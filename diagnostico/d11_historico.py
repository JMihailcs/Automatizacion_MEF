#!/usr/bin/env python3
"""D11 - Que archivos historicos publica el MEF y cuanto pesan.

Hace falta antes de decidir como cargar la serie 2009-hoy: el nombre de los
archivos cambia segun el anio y el volumen total define si la descarga es
viable. Solo hace peticiones HEAD, asi que no baja ni un byte de datos.

  python diagnostico/d11_historico.py
  python diagnostico/d11_historico.py --desde 2015

Correr donde HAYA SALIDA IPv4: el MEF no publica IPv6.
"""
import datetime, sys, urllib.error, urllib.request

BASE = "https://fs.datosabiertos.mef.gob.pe/datastorefiles/"
AGENTE = "automatizacion-mef/1.0 (inventario)"
ESPERA = 20
REINTENTOS = 3

# El nombre cambia segun el anio; se prueban en orden y gana el primero que
# exista. El sufijo -Diario solo aparece en el anio en curso.
PATRONES = ["{anio}-{tipo}-Diario.csv", "{anio}-{tipo}-Mensual.csv",
            "{anio}-{tipo}.csv"]


def cabecera(nombre):
    req = urllib.request.Request(BASE + nombre, method="HEAD",
                                 headers={"User-Agent": AGENTE})
    for intento in range(REINTENTOS):
        try:
            with urllib.request.urlopen(req, timeout=ESPERA) as r:
                return (int(r.headers.get("Content-Length") or 0),
                        r.headers.get("Last-Modified") or "")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
        except (urllib.error.URLError, OSError, TimeoutError):
            if intento == REINTENTOS - 1:
                raise
    return None


def inventario(tipo, desde, hasta):
    print(f"\n=== {tipo.upper()} ===")
    print(f"  {'anio':<6} {'archivo':<32} {'tamanio':>14}  modificado")
    print("  " + "-" * 74)
    total = 0
    encontrados = []
    for anio in range(desde, hasta + 1):
        hallado = None
        for patron in PATRONES:
            nombre = patron.format(anio=anio, tipo=tipo)
            try:
                r = cabecera(nombre)
            except Exception as e:
                print(f"  {anio:<6} ERROR de red: {type(e).__name__}")
                hallado = "error"
                break
            if r:
                hallado = (nombre, *r)
                break
        if hallado == "error":
            continue
        if not hallado:
            print(f"  {anio:<6} {'(no publicado)':<32}")
            continue
        nombre, bytes_, mod = hallado
        total += bytes_
        encontrados.append((anio, nombre, bytes_))
        print(f"  {anio:<6} {nombre:<32} {bytes_/1e6:>11,.0f} MB  {mod[:16]}")

    print("  " + "-" * 74)
    print(f"  {len(encontrados)} archivos   TOTAL {total/1e9:,.1f} GB")
    return encontrados, total


def main():
    hasta = datetime.date.today().year
    desde = 2009
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == "--desde" and i + 1 < len(args):
            desde = int(args[i + 1])
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0

    print(f"D11 - inventario del MEF, {desde} a {hasta}")
    print("Solo peticiones HEAD: no descarga datos.")
    gran_total = 0
    for tipo in ("Ingreso", "Gasto"):
        _, total = inventario(tipo, desde, hasta)
        gran_total += total

    print(f"\n{'=' * 78}")
    print(f"  VOLUMEN TOTAL A DESCARGAR UNA VEZ: {gran_total/1e9:,.1f} GB")
    print("\n  Los anios cerrados no cambian: se descargan una sola vez y")
    print("  despues solo se refresca el anio en curso. Pero esa primera")
    print("  descarga hay que poder hacerla.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
