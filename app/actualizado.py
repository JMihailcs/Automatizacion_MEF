#!/usr/bin/env python3
"""Hace cuanto se actualizo cada tabla, para la nota junto al boton ACTUALIZAR.

La fecha vive en un archivo chico al lado del parquet (`<archivo>.actualizado`,
solo la fecha ISO, nada mas): un sidecar que no toca los datos ni el esquema
de la tabla. Se escribe con marcar() al terminar una corrida CON EXITO, aunque
no haya encontrado nada nuevo; nunca con una corrida fallida, cancelada o a
medias, que no deja (ni debe dejar) rastro aca.

El Banco de Inversiones es la excepcion: su parquet ya guarda la fecha de la
ultima actualizacion COMPLETA en la metadata "refrescado" (ver
banco.ultimo_refresco), que es la misma que muestra la fila "Última
actualización" de su ficha. Para que las dos coincidan, la nota de esa ficha
lee ese campo en vez de este sidecar.
"""
import datetime
import os

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
          "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def _sidecar(ruta):
    return ruta + ".actualizado"


def marcar(ruta, momento=None):
    """Deja constancia de que `ruta` se actualizo con exito hoy (o `momento`)."""
    momento = momento or datetime.date.today()
    tmp = _sidecar(ruta) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(momento.isoformat())
    os.replace(tmp, _sidecar(ruta))


def fecha(ruta):
    """La fecha (date) de la ultima actualizacion exitosa de `ruta`, o None."""
    try:
        with open(_sidecar(ruta), encoding="utf-8") as f:
            texto = f.read().strip()
        return datetime.date.fromisoformat(texto[:10])
    except (OSError, ValueError):
        return None


def para_ficha(d, carpeta):
    """La fecha de ultima actualizacion de `d` para su ficha, o None.

    Solo mira metadata (o el sidecar, que es igual de chico): nunca abre las
    filas del parquet, para no volver lenta la pantalla de DATOS.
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
    return fecha(ruta)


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
        meses = max(1, round(dias / 30.44))
        return f"hace {meses} mes" + ("" if meses == 1 else "es")
    anios = max(1, round(dias / 365.25))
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
