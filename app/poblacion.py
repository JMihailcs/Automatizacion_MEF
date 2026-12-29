#!/usr/bin/env python3
"""Poblacion por distrito: se descarga del INEI y se arma sola.

Cada tramo de años es UNA fuente oficial con su direccion y su huella
(SHA-256) revisada. Agregar un tramo -por ejemplo 2007-2017, cuando haya una
fuente aprobada- es agregar una entrada a FUENTES con su lector; el resto del
armado no cambia.

Hoy hay un solo tramo: 2018-2026, del cuadro que el INEI publica en gob.pe.
Comparado celda por celda contra la copia del Observatorio
(poblacion_inei.parquet, diciembre de 2026): 1 149 de 1 161 celdas de Cusco
iguales; las 12 restantes son los cuatro distritos creados en 2021, que el
INEI marca "Distrito creado en 2021" y la copia ponia en 0.
"""
import datetime, os, re, unicodedata

import fuentes

COLS_SALIDA = ("ANIO", "UBIGEO", "PROVINCIA", "DISTRITO", "POBLACION", "FUENTE")


class Fuente:
    def __init__(self, clave, titulo, pagina, url, sha256, archivo, anios,
                 leer):
        self.clave = clave
        self.titulo = titulo
        self.pagina = pagina      # la pagina oficial, para citarla
        self.url = url            # el archivo
        self.sha256 = sha256
        self.archivo = archivo    # nombre con que se guarda en crudos/
        self.anios = tuple(anios)
        self.leer = leer          # ruta -> [(ubigeo6, nombre, anio, poblacion)]


# ------------------------------------------------------------------ lectores
def leer_cuadro_inei(ruta, anios):
    """El «Cuadro N° 01» del INEI: UBIGEO, nombre, y una columna por año.

    Las filas de departamento, provincia y distrito vienen mezcladas y se
    distinguen por el ubigeo (080000, 080100, 080101). Un distrito que no
    existia ese año trae un texto («Distrito creado en 2021») en vez de un
    numero: queda como poblacion vacia, no como cero.
    """
    import xlsx
    filas = []
    for hoja in xlsx.hojas(ruta).values():
        cab = None
        for f in hoja:
            if cab is None:
                # la fila de años: tiene todos los años del tramo como texto
                textos = [str(v).strip() if v is not None else "" for v in f]
                if all(str(a) in textos for a in anios):
                    cab = {a: textos.index(str(a)) for a in anios}
                continue
            if not f or not f[0] or not re.fullmatch(r"\d{6}", str(f[0]).strip()):
                continue
            ub = str(f[0]).strip()
            for a, i in cab.items():
                v = f[i] if i < len(f) else None
                v = str(v).strip() if v is not None else ""
                filas.append((ub, f[1], a,
                              float(v) if re.fullmatch(r"\d+(\.\d+)?", v) else None))
        if cab is not None:
            break
    if not filas:
        raise RuntimeError(f"{os.path.basename(ruta)}: no se encontró la fila "
                           f"de años {anios[0]}-{anios[-1]} ni filas con ubigeo.")
    return filas


FUENTES = [
    Fuente("inei_2018_2026",
           "INEI · Perú: Población total proyectada al 30 de junio de cada "
           "año, según departamento, provincia y distrito, 2018-2026",
           "https://www.gob.pe/institucion/inei/informes-publicaciones/6894980",
           "https://cdn.www.gob.pe/uploads/document/file/8261096/6894980-peru-"
           "poblacion-total-proyectada-al-30-de-junio-de-cada-ano-segun-"
           "departamento-provincia-y-distrito-2018-2026.xlsx?v=1768402069",
           "9436df29b883fd4a9db3705040a6668ff4efe7047c2643249b6b6bedd90d5c8b",
           "inei_poblacion_2018_2026.xlsx",
           range(2018, 2027),
           lambda ruta: leer_cuadro_inei(ruta, list(range(2018, 2027)))),
]


# ------------------------------------------------------------------- nombres
# El INEI y el MEF escriben distinto algunos nombres. Se usa el del MEF, que
# es el que llevan Dim_provincia, Dim_distrito y todas las tablas del gasto:
# asi un segmentador de distrito filtra tambien la poblacion. El cruce de
# verdad es por UBIGEO; el nombre es para leer.
ALIAS = {"QUISPICANCHI": "QUISPICANCHIS", "KIMBIRI": "QUIMBIRI"}


def nombre_mef(nombre):
    """'KOSÑIPATA' -> 'KOSNIPATA', 'LA CONVENCIÓN' -> 'LA CONVENCION',
    'KIMBIRI 13/ 14/' -> 'QUIMBIRI', 'UNIÓN ASHÁNINKA  16/' -> 'UNION ASHANINKA'.
    """
    s = re.sub(r"\s*\d+/", " ", str(nombre or ""))          # llamadas 12/
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = " ".join(s.upper().split())
    return ALIAS.get(s, s)


def ubigeo_mef(ub6):
    """'080101' -> '80101': el mismo formato que panel_municipal."""
    return str(int(ub6))


# ------------------------------------------------------------- correccion 2016
def corregir_2016(valores):
    """Arregla el 2016 de la copia del Observatorio, con su propia evidencia.

    `valores`: {(clave, anio): poblacion}. En esa copia el 2016 es el promedio
    de 2015 y 2017, y donde el promedio terminaba en ,5 se perdio el punto:
    quedo multiplicado por 10 (Paucartambo: 13 190 y 13 419 -> 133 045 en vez
    de 13 304,5). Solo se divide la celda que cumple EXACTAMENTE eso; las
    demas no se tocan. Devuelve (corregido, claves corregidas).
    """
    salida = dict(valores)
    tocadas = []
    for (k, a), v in valores.items():
        if a != 2016 or v is None:
            continue
        v15, v17 = valores.get((k, 2015)), valores.get((k, 2017))
        if v15 is None or v17 is None:
            continue
        media = (v15 + v17) / 2
        if media % 1 == 0.5 and v == media * 10:
            salida[(k, a)] = media
            tocadas.append(k)
    return salida, tocadas


# ----------------------------------------------------------------- el armado
def construir(destino, crudos, avisar=print, cancelado=None, fuentes_=None):
    """Baja cada fuente (si falta), la lee y escribe poblacion_distrital.parquet.

    Solo Cusco y solo filas de distrito. La provincia de cada distrito sale
    de las filas de provincia del mismo cuadro, por ubigeo.
    """
    import pyarrow as pa, pyarrow.parquet as pq
    avisar = avisar or (lambda *_: None)
    filas = []
    for fu in (fuentes_ or FUENTES):
        ruta = fuentes.bajar(fu.url, os.path.join(crudos, fu.archivo),
                             fu.sha256, avisar=avisar, cancelado=cancelado)
        leidas = fu.leer(ruta)
        provincias = {ub[:4]: nombre_mef(n) for ub, n, _, _ in leidas
                      if ub.endswith("00") and not ub.endswith("0000")}
        n = 0
        for ub, nombre, anio, pob in leidas:
            if not ub.startswith("08") or ub.endswith("00"):
                continue
            filas.append((anio, ubigeo_mef(ub), provincias.get(ub[:4], ""),
                          nombre_mef(nombre), pob, fu.clave))
            n += 1
        avisar(f"     {fu.clave}: {n:,} filas de distrito de Cusco")
    if not filas:
        raise RuntimeError("ninguna fila de distrito de Cusco en las fuentes")
    filas.sort(key=lambda f: (f[0], f[1]))
    t = pa.table({
        "ANIO": pa.array([f[0] for f in filas], pa.int64()),
        "UBIGEO": pa.array([f[1] for f in filas], pa.string()),
        "PROVINCIA": pa.array([f[2] for f in filas], pa.string()),
        "DISTRITO": pa.array([f[3] for f in filas], pa.string()),
        "POBLACION": pa.array([f[4] for f in filas], pa.float64()),
        "FUENTE": pa.array([f[5] for f in filas], pa.string()),
    }).replace_schema_metadata({
        "que_es": "poblacion proyectada al 30 de junio por distrito de Cusco",
        "fuentes": "; ".join(f"{fu.clave}: {fu.pagina}"
                             for fu in (fuentes_ or FUENTES)),
        "generado": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    os.makedirs(os.path.dirname(os.path.abspath(destino)) or ".", exist_ok=True)
    pq.write_table(t, destino + ".tmp", compression="snappy")
    os.replace(destino + ".tmp", destino)
    anios = sorted({f[0] for f in filas})
    avisar(f"     {os.path.basename(destino)}: {t.num_rows} filas, "
           f"{anios[0]}-{anios[-1]}")
    return t
