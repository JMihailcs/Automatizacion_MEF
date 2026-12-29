#!/usr/bin/env python3
"""Poblacion por distrito: se descarga del INEI y se arma sola.

Cada tramo de años es UNA descarga con su direccion y su huella (SHA-256)
revisada. Agregar un tramo es agregar una entrada a FUENTES con su lector; el
resto del armado no cambia. Si falta un tramo, o un año de un tramo, no se
escribe nada: nunca una tabla a medias.

Hay dos tramos:

  - 2007-2017: no tiene un archivo oficial descargable, asi que se publico en
    el repositorio (datos/publicados/poblacion_inei_2007_2017.parquet), con
    aprobacion. Sale de la copia del Observatorio (poblacion_inei.parquet):
      * 2007-2015 coincide con el Boletin Especial N° 18 del INEI: se
        compararon los 1 089 valores de sus 13 provincias y 108 distritos con
        el texto del PDF, fila por fila. Los 8 distritos que el boletin no
        trae (creados despues) figuran con 0, que aca se lee como vacio.
      * 2016 es el promedio de 2015 y 2017: una ESTIMACION, no una cifra del
        INEI. La copia habia perdido el punto decimal donde el promedio
        terminaba en ,5 (valor x10); esas celdas se corrigieron una por una
        con corregir_2016 antes de publicar.
      * 2017 viene de la copia del Observatorio; no se localizo su fuente
        oficial.
  - 2018-2026: el cuadro que el INEI publica en gob.pe. Comparado celda por
    celda contra la copia del Observatorio: 1 149 de 1 161 celdas de Cusco
    iguales; las 12 restantes son los cuatro distritos creados en 2021, que
    el INEI marca "Distrito creado en 2021" y la copia ponia en 0.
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
        # ruta -> [(ubigeo6, nombre, anio, poblacion[, fuente de la fila])]
        self.leer = leer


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


# De donde sale cada año del tramo 2007-2017 (columna FUENTE).
ORIGEN_2007_2017 = {
    **{a: "inei_boletin_18" for a in range(2007, 2016)},
    2016: "estimacion_promedio_2015_2017",
    2017: "copia_observatorio",
}


def leer_publicada_2007_2017(ruta):
    """La tabla publicada en el repositorio: UBIGEO (6), PROVINCIA, DISTRITO
    (vacio en las filas de provincia), ANIO, POBLACION.

    Un 0 es un distrito que todavia no figuraba: se lee como vacio, igual que
    el texto «Distrito creado en 2021» del cuadro 2018-2026.
    """
    import pyarrow.parquet as pq
    filas = []
    for r in pq.read_table(ruta).to_pylist():
        nombre = r["DISTRITO"] if r["DISTRITO"] else r["PROVINCIA"]
        pob = r["POBLACION"]
        filas.append((r["UBIGEO"], nombre, int(r["ANIO"]),
                      None if not pob else float(pob),
                      ORIGEN_2007_2017.get(int(r["ANIO"]), "")))
    return filas


_P0717 = fuentes.PUBLICADAS["poblacion_2007_2017"]

FUENTES = [
    Fuente("poblacion_2007_2017",
           "INEI · Boletín Especial N° 18 (2007-2015); 2016 estimado; 2017 "
           "de la copia del Observatorio",
           "https://proyectos.inei.gob.pe/web/biblioineipub/bancopub/est/"
           "lib0842/libro.pdf",
           _P0717.url, _P0717.sha256, _P0717.archivo,
           range(2007, 2018),
           leer_publicada_2007_2017),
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
# La copia del Observatorio (tramo 2007-2017) escribe ASHÁNINKA a secas.
ALIAS = {"QUISPICANCHI": "QUISPICANCHIS", "KIMBIRI": "QUIMBIRI",
         "ASHANINKA": "UNION ASHANINKA"}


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
    de las filas de provincia del mismo cuadro, por ubigeo. Si una descarga
    falla, o a un tramo le falta un año, se detiene SIN escribir: el canon
    per capita no debe quedar con años sin poblacion sin que nadie lo note.
    """
    import pyarrow as pa, pyarrow.parquet as pq
    avisar = avisar or (lambda *_: None)
    filas = []
    for fu in (fuentes_ or FUENTES):
        ruta = fuentes.bajar(fu.url, os.path.join(crudos, fu.archivo),
                             fu.sha256, avisar=avisar, cancelado=cancelado)
        leidas = fu.leer(ruta)
        provincias = {ub[:4]: nombre_mef(n) for ub, n, *_ in leidas
                      if ub.endswith("00") and not ub.endswith("0000")}
        n = 0
        vistos = set()
        for ub, nombre, anio, pob, *origen in leidas:
            if not ub.startswith("08") or ub.endswith("00"):
                continue
            filas.append((anio, ubigeo_mef(ub), provincias.get(ub[:4], ""),
                          nombre_mef(nombre), pob,
                          origen[0] if origen else fu.clave))
            vistos.add(anio)
            n += 1
        faltan = sorted(set(fu.anios) - vistos)
        if faltan:
            raise RuntimeError(
                f"{fu.clave}: faltan los años {faltan} en "
                f"{os.path.basename(ruta)}. No se escribe una población a "
                f"medias.")
        avisar(f"     {fu.clave}: {n:,} filas de distrito de Cusco")
    if not filas:
        raise RuntimeError("ninguna fila de distrito de Cusco en las fuentes")
    anios = sorted({f[0] for f in filas})
    if anios != list(range(anios[0], anios[-1] + 1)):
        raise RuntimeError(f"la población tiene huecos: {anios}")
    filas.sort(key=lambda f: (f[0], f[1]))
    t = pa.table({
        "ANIO": pa.array([f[0] for f in filas], pa.int64()),
        "UBIGEO": pa.array([f[1] for f in filas], pa.string()),
        "PROVINCIA": pa.array([f[2] for f in filas], pa.string()),
        "DISTRITO": pa.array([f[3] for f in filas], pa.string()),
        "POBLACION": pa.array([f[4] for f in filas], pa.float64()),
        "FUENTE": pa.array([f[5] for f in filas], pa.string()),
    }).replace_schema_metadata({
        "que_es": "poblacion al 30 de junio por distrito de Cusco "
                  "(estimaciones y proyecciones del INEI; 2016 promediado)",
        "fuentes": "; ".join(f"{fu.clave}: {fu.pagina}"
                             for fu in (fuentes_ or FUENTES)),
        "generado": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    os.makedirs(os.path.dirname(os.path.abspath(destino)) or ".", exist_ok=True)
    pq.write_table(t, destino + ".tmp", compression="snappy")
    os.replace(destino + ".tmp", destino)
    avisar(f"     {os.path.basename(destino)}: {t.num_rows} filas, "
           f"{anios[0]}-{anios[-1]}")
    return t
