#!/usr/bin/env python3
"""Hace cuanto se actualizo cada tabla, para la nota junto al boton ACTUALIZAR.

La fecha de ingreso, gasto y el empleo del MTPE vive en un archivo chico al
lado del parquet (`<archivo>.actualizado`: la fecha ISO y, en la segunda linea,
el tamaño en bytes del parquet), un sidecar que no toca los datos ni el esquema
de la tabla. Si el tamaño no es el del parquet que hay ahora, el archivo es
otro y el sidecar se ignora. Se escribe con marcar() al terminar una corrida
CON EXITO, aunque no haya encontrado nada nuevo; nunca con una corrida fallida,
cancelada o a medias, que no deja (ni debe dejar) rastro aca.

Las tablas calculadas no llevan sidecar: su metadata "generado" ya es la fecha
en que se escribieron.

El Banco de Inversiones es la excepcion: su parquet ya guarda la fecha de la
ultima actualizacion COMPLETA en la metadata "refrescado" (ver
banco.ultimo_refresco), que es la misma que muestra la fila "Última
actualización" de su ficha. Para que las dos coincidan, la nota de esa ficha
lee ese campo en vez de este sidecar.

Sin sidecar valido (tablas que no lo llevan, o que trajo la 1.9.0 o anterior),
se usa lo que ya hubiera en disco:

  - tablas calculadas, la poblacion y el empleo del MTPE: el "generado" que ya
    escribe cada una en su metadata.
  - ingreso y gasto NO usan "generado": sale del cache de un anio y queda mas
    viejo que la ultima corrida (ver _generado). En su lugar se usa la ultima
    fila de `registro_cortes_<clave>.csv` (registro.py), que solo se agrega
    tras una corrida completa, pero unicamente si coincide con el parquet que
    hay en la carpeta elegida: ese registro es uno por instalacion, no por
    carpeta, y puede ser de otra. Coincide si el total de filas que anoto esa
    corrida es el mismo que trae la metadata del parquet actual (nunca se leen
    sus filas). Si no coincide, queda «sin fecha»: mejor eso que una fecha de
    otra carpeta u otro archivo.
  - sin nada de eso: «sin fecha». Nunca la fecha de modificacion del archivo.
"""
import csv
import datetime
import os

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
          "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def _sidecar(ruta):
    return ruta + ".actualizado"


def marcar(ruta, momento=None):
    """Deja constancia de que `ruta` se actualizo con exito hoy (o `momento`).

    Se llama con el parquet ya en su lugar. Si la nota no se puede escribir,
    se queda sin ella: nunca hace fallar una corrida que ya termino bien.
    """
    momento = momento or datetime.date.today()
    tmp = _sidecar(ruta) + ".tmp"
    try:
        tamano = os.path.getsize(ruta)
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(f"{momento.isoformat()}\n{tamano}\n")
        os.replace(tmp, _sidecar(ruta))
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


def fecha(ruta):
    """La fecha (date) de la ultima actualizacion exitosa de `ruta`, o None."""
    try:
        with open(_sidecar(ruta), encoding="utf-8") as f:
            momento, tamano = f.read().splitlines()
        if int(tamano) != os.path.getsize(ruta):
            return None
        return datetime.date.fromisoformat(momento)
    except (OSError, ValueError):
        return None


def _metadato(ruta, clave):
    try:
        import pyarrow.parquet as pq
        meta = pq.read_schema(ruta).metadata or {}
    except Exception:
        return None
    valor = meta.get(clave.encode() if isinstance(clave, str) else clave)
    return valor.decode() if valor else None


def _generado(ruta):
    """La fecha (date) del "generado" que ya escribe cada tabla calculada."""
    valor = _metadato(ruta, "generado")
    if not valor:
        return None
    try:
        return datetime.date.fromisoformat(valor[:10])
    except ValueError:
        return None


def _filas_parquet(ruta):
    """Las filas del parquet, SOLO de la metadata (nunca se abren filas)."""
    try:
        import pyarrow.parquet as pq
        return pq.read_metadata(ruta).num_rows
    except Exception:
        return None


def _coincide_registro(ruta, ruta_registro):
    """La fecha de la ultima corrida de `registro_cortes_<clave>.csv`, solo
    si el total de filas que anoto esa corrida es el que trae el parquet de
    `ruta` ahora mismo: el registro es uno por instalacion, no por carpeta, y
    puede pertenecer a un parquet distinto del que hay en la elegida.
    """
    if not ruta_registro or not os.path.exists(ruta_registro):
        return None
    try:
        with open(ruta_registro, encoding="utf-8", newline="") as f:
            filas = list(csv.DictReader(f))
    except OSError:
        return None
    fechas = [r["fecha_ejecucion"] for r in filas if r.get("fecha_ejecucion")]
    if not fechas:
        return None
    ultima = max(fechas)
    previas = [r for r in filas if r.get("fecha_ejecucion") == ultima]
    try:
        esperadas = sum(int(r["filas"]) for r in previas)
    except (KeyError, TypeError, ValueError):
        return None
    en_disco = _filas_parquet(ruta)
    if en_disco is None or en_disco != esperadas:
        return None
    try:
        return datetime.date.fromisoformat(ultima[:10])
    except ValueError:
        return None


def para_ficha(d, carpeta):
    """La fecha de ultima actualizacion de `d` para su ficha, o None.

    Solo mira metadata (o el sidecar, que es igual de chico, o el registro de
    cortes, que es un log chico aparte): nunca abre las filas del parquet,
    para no volver lenta la pantalla de DATOS.
    """
    import catalogo
    ruta = catalogo.ruta(d, carpeta)
    if not ruta or not os.path.exists(ruta):
        return None
    if d.clave == "banco_inversiones":
        import banco
        valor = banco.ultimo_refresco(ruta)
        if not valor:
            return None
        try:
            return datetime.date.fromisoformat(valor[:10])
        except ValueError:
            return None
    propia = fecha(ruta)
    if propia is not None:
        return propia
    if d.clave in ("ingreso", "gasto"):
        import rutas
        return _coincide_registro(ruta, rutas.ruta_registro(d.clave))
    return _generado(ruta)


def relativa(fecha_valor):
    """"hoy", "ayer", "hace N días" / meses / años, segun que tan lejos este."""
    if fecha_valor is None:
        return "sin fecha"
    dias = (datetime.date.today() - fecha_valor).days
    if dias < 0:
        dias = 0          # reloj del equipo adelantado: nunca un numero negativo
    if dias == 0:
        return "hoy"
    if dias == 1:
        return "ayer"
    if dias < 31:
        return f"hace {dias} días"
    if dias < 365:
        meses = min(11, dias // 30)
        return f"hace {meses} mes" + ("" if meses == 1 else "es")
    anios = dias // 365
    return f"hace {anios} año" + ("" if anios == 1 else "s")


def texto(fecha_valor):
    """La linea completa que va junto al boton ACTUALIZAR."""
    return f"Última actualización: {relativa(fecha_valor)}"


def fecha_larga(fecha_valor):
    """La fecha exacta, en castellano, para el tooltip."""
    if fecha_valor is None:
        return "No se conoce una fecha de actualización confiable."
    return (f"{fecha_valor.day} de {MESES[fecha_valor.month - 1]} de "
            f"{fecha_valor.year}")
