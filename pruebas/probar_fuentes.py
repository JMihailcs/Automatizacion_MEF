#!/usr/bin/env python3
"""Descargas con huella, la poblacion 2007-2026 y su 2016.

Ninguna prueba sale a la red: `fuentes._abrir` se reemplaza por uno que
devuelve bytes armados aca.
"""
import hashlib, io, os, re, shutil, sys, tempfile, urllib.error, zipfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import pyarrow as pa, pyarrow.parquet as pq
import derivadas, fuentes, poblacion

fallos = []


def ok(cond, que):
    print(f"  {'OK  ' if cond else 'FALLA'}  {que}")
    if not cond:
        fallos.append(que)


class Red:
    """Reemplazo de fuentes._abrir: sirve bytes y cuenta las llamadas."""

    def __init__(self, contenido):
        self.contenido = contenido
        self.llamadas = []

    def __call__(self, url):
        self.llamadas.append(url)
        return io.BytesIO(self.contenido)


class RedPorUrl:
    """Como Red, pero cada URL tiene su propio contenido."""

    def __init__(self, por_url):
        self.por_url = por_url
        self.llamadas = []

    def __call__(self, url):
        self.llamadas.append(url)
        return io.BytesIO(self.por_url[url])


class RespuestaConTamanio(io.BytesIO):
    """Como la respuesta real de urllib: trae `.headers` con Content-Length."""

    def __init__(self, contenido):
        super().__init__(contenido)
        self.headers = {"Content-Length": str(len(contenido))}


class RedConTamanio:
    """Sirve bytes con Content-Length, para probar el avance por bytes."""

    def __init__(self, contenido):
        self.contenido = contenido

    def __call__(self, url):
        return RespuestaConTamanio(self.contenido)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def xlsx_falso(filas):
    """Un .xlsx minimo, con celdas de texto en linea: lo que lee app/xlsx.py."""
    def col(i):
        return chr(65 + i)
    xml_filas = []
    for n, fila in enumerate(filas, 1):
        celdas = "".join(
            f'<c r="{col(i)}{n}" t="inlineStr"><is><t>{v}</t></is></c>'
            for i, v in enumerate(fila) if v is not None)
        xml_filas.append(f'<row r="{n}">{celdas}</row>')
    m = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml",
                   f'<workbook xmlns="{m}" xmlns:r="{r}"><sheets>'
                   f'<sheet name="POB" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/relationships"><Relationship Id="rId1" '
                   'Target="worksheets/sheet1.xml" Type="x"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml",
                   f'<worksheet xmlns="{m}"><sheetData>{"".join(xml_filas)}'
                   f'</sheetData></worksheet>')
    return buf.getvalue()


ANIOS = list(range(2018, 2027))

# Poblacion REAL de 2025 de los cuatro distritos de control (cuadro del INEI),
# repetida en todos los años del tramo 2018-2026.
CUADRO_CONTROL = [
    [None, None] + [str(a) for a in ANIOS],
    ["080100", "CUSCO"] + ["9"] * 9,
    ["080101", "CUSCO"] + ["119732"] * 9,
    ["080108", "WANCHAQ"] + ["61650"] * 9,
    ["080400", "CALCA"] + ["9"] * 9,
    ["080401", "CALCA"] + ["24188"] * 9,
    ["080900", "LA CONVENCIÓN"] + ["9"] * 9,
    ["080901", "SANTA ANA"] + ["28908"] * 9,
]
CUADRO = [
    ["CUADRO N° 01"],
    ["UBIGEO", "Departamento, provincia y distrito", "Población proyectada  1/"],
    [None, None] + [str(a) for a in ANIOS],
    ["080000", "CUSCO"] + ["1"] * 9,
    ["080100", "CUSCO"] + ["9"] * 9,
    ["080101", "CUSCO"] + [str(100 + i) for i in range(9)],
    ["081100", "PAUCARTAMBO"] + ["9"] * 9,
    ["081106", "KOSÑIPATA"] + ["7"] * 9,
    ["081200", "QUISPICANCHI"] + ["9"] * 9,
    ["081201", "URCOS"] + ["5"] * 9,
    ["080900", "LA CONVENCIÓN"] + ["9"] * 9,
    ["080907", "KIMBIRI 13/ 14/"] + ["8"] * 9,
    ["080918", "UNIÓN ASHÁNINKA  16/"]
        + ["Distrito creado en 2021"] * 3 + ["4"] * 6,
    ["150101", "LIMA"] + ["3"] * 9,     # otro departamento: no entra
]


def filas_en_diccionario(carpeta):
    """{archivo: filas} segun las fichas de DICCIONARIO.md."""
    with open(os.path.join(carpeta, "DICCIONARIO.md"), encoding="utf-8") as f:
        texto = f.read()
    return {m.group(1): int(m.group(2).replace(" ", ""))
            for m in re.finditer(r"\| Archivo \| `(.+?)` \|\n"
                                 r"\| Filas \| ([\d ]+) \|", texto)}


def probar_corrida(tmp, ing, f0717, f1826, bytes0717, control):
    """La poblacion que falla: corriendo todas se omite; pedida, falla."""
    gas = os.path.join(tmp, "gas.parquet")
    pq.write_table(pa.Table.from_pylist([{
        "ANO_EJE": 2025, "MES_EJE": 1, "NIVEL_GOBIERNO": "M",
        "NIVEL_GOBIERNO_NOMBRE": "GOBIERNOS LOCALES",
        "PRODUCTO_PROYECTO": "2001", "PRODUCTO_PROYECTO_NOMBRE": "PISTA",
        "PROVINCIA_EJECUTORA": "01", "DISTRITO_EJECUTORA": d,
        "PROVINCIA_EJECUTORA_NOMBRE": "CUSCO",
        "DISTRITO_EJECUTORA_NOMBRE": n, "EJECUTORA_NOMBRE": n,
        "FUNCION_NOMBRE": "TRANSPORTE", "MONTO_PIA": 1.0, "MONTO_PIM": 2.0,
        "MONTO_DEVENGADO": 1.0, "RUBRO": "18", "TIPO_RECURSO": "N",
        "TIPO_RECURSO_NOMBRE": "SUB CUENTA - CANON GASIFERO, REGALIAS"}
        for d, n in (("01", "CUSCO"), ("08", "WANCHAQ"))]), gas)
    corto = poblacion.Fuente(
        f1826.clave, "t", "http://pagina", f1826.url, f1826.sha256,
        f1826.archivo, range(2018, 2028), f1826.leer)

    def sin_red(url):
        if url == f1826.url:
            raise urllib.error.URLError("getaddrinfo failed")
        return io.BytesIO(bytes0717)

    con_red = {f0717.url: bytes0717, f1826.url: control}
    casos = [
        ("sin red", sin_red, [f0717, f1826], "cdn.www.gob.pe"),
        ("huella distinta", RedPorUrl({**con_red, f1826.url: control + b"x"}),
         [f0717, f1826], "no es el que se revisó"),
        ("falta un año", RedPorUrl(con_red), [f0717, corto], "2027"),
    ]
    las_dos = ("poblacion_distrital", "canon_per_capita")
    otras = {"Dim_anio", "Dim_provincia", "Dim_distrito", "ultimos proyectos",
             "proyectos_canon", "panel_municipal"}
    reales = poblacion.FUENTES
    try:
        for k, (caso, red, fuentes_, motivo) in enumerate(casos):
            fuentes._abrir, poblacion.FUENTES = red, fuentes_
            carpeta = os.path.join(tmp, f"corrida{k}")
            os.makedirs(carpeta)
            previos = [os.path.join(carpeta, n + ".parquet") for n in las_dos]
            for p in previos:
                with open(p, "wb") as f:
                    f.write(b"anterior")
            log = []
            r = derivadas.correr(ing, gas, carpeta, avisar=log.append,
                                 consultar_banco=False)
            omitidas = dict(r["omitidas"])
            ok({n for n, _ in r["hechas"]} == otras
               and set(las_dos) <= set(omitidas),
               f"{caso}: corriendo todas, las otras tablas se terminan")
            ok(motivo in omitidas["poblacion_distrital"]
               and "poblacion_distrital" in omitidas["canon_per_capita"]
               and any("canon_per_capita" in x for x in log[-2:])
               and any(motivo in x for x in log[-3:]),
               f"{caso}: el cierre nombra las omitidas y dice por que")
            ok(filas_en_diccionario(carpeta).get("Dim_distrito.parquet", 0) > 0,
               f"{caso}: el diccionario se escribe igual")
            for pedida in las_dos:
                try:
                    derivadas.correr(ing, gas, carpeta, avisar=None,
                                     tablas=[pedida])
                    fallo = ""
                except RuntimeError as e:
                    fallo = str(e)
                ok(motivo in fallo, f"{caso}: pedida {pedida}, la corrida falla")
            ok(all(open(p, "rb").read() == b"anterior" for p in previos),
               f"{caso}: los archivos anteriores quedan como estaban")

        fuentes._abrir, poblacion.FUENTES = RedPorUrl(con_red), [f0717, f1826]
        carpeta = os.path.join(tmp, "corrida_bien")
        r = derivadas.correr(ing, gas, carpeta, avisar=None,
                             consultar_banco=False)
        ok({n for n, _ in r["hechas"]} == otras | set(las_dos),
           "con la poblacion disponible se generan todas")
        antes = filas_en_diccionario(carpeta)
        derivadas.correr(ing, gas, carpeta, avisar=None, tablas=["Dim_anio"])
        ok(antes["panel_municipal.parquet"] == 2 and len(antes) == 8
           and filas_en_diccionario(carpeta) == antes,
           "recalcular una sola tabla no borra las filas de las demas")
    finally:
        poblacion.FUENTES = reales


def main():
    tmp = tempfile.mkdtemp(prefix="fuentes")
    original = fuentes._abrir
    try:
        # --- la huella -----------------------------------------------------
        bueno = b"contenido revisado"
        red = Red(bueno)
        fuentes._abrir = red
        dest = os.path.join(tmp, "a.bin")
        fuentes.bajar("http://x/a", dest, sha(bueno), avisar=None)
        ok(open(dest, "rb").read() == bueno and len(red.llamadas) == 1,
           "con la huella correcta, el archivo queda en la carpeta")
        fuentes.bajar("http://x/a", dest, sha(bueno), avisar=None)
        ok(len(red.llamadas) == 1,
           "si ya esta y coincide, no vuelve a salir a la red")

        fuentes._abrir = Red(b"otra cosa")
        malo = os.path.join(tmp, "b.bin")
        try:
            fuentes.bajar("http://x/b", malo, sha(bueno), avisar=None)
            rechazo = False
        except fuentes.HuellaDistinta:
            rechazo = True
        ok(rechazo, "con otra huella, se rechaza")
        ok(not os.path.exists(malo) and not os.path.exists(malo + ".parcial"),
           "y no deja nada en la carpeta, ni el temporal")

        # un archivo viejo distinto al revisado se reemplaza, no se usa
        open(malo, "wb").write(b"viejo")
        fuentes._abrir = Red(bueno)
        fuentes.bajar("http://x/b", malo, sha(bueno), avisar=None)
        ok(open(malo, "rb").read() == bueno,
           "un archivo local que no coincide se vuelve a bajar")

        # --- avance por bytes: con Content-Length y sin el --------------------
        grande = b"x" * (3 * fuentes.AVISO_CADA)
        destino_grande = os.path.join(tmp, "c.bin")
        fuentes._abrir = RedConTamanio(grande)
        avances = []
        fuentes.bajar("http://x/c", destino_grande, sha(grande), avisar=None,
                      progreso=lambda h, t: avances.append((h, t)))
        ok(bool(avances) and all(t == len(grande) for _h, t in avances)
           and avances[-1][0] == len(grande),
           "con Content-Length, el avance trae el total en bytes")
        ok(all(avances[i][0] <= avances[i + 1][0]
               for i in range(len(avances) - 1)),
           "el avance por bytes nunca retrocede")

        os.remove(destino_grande)
        fuentes._abrir = Red(grande)     # io.BytesIO puro, sin .headers
        avances_sin_total = []
        fuentes.bajar("http://x/c", destino_grande, sha(grande), avisar=None,
                      progreso=lambda h, t: avances_sin_total.append((h, t)))
        ok(bool(avances_sin_total)
           and all(t is None for _h, t in avances_sin_total),
           "sin Content-Length, el avance no inventa un total")

        fuentes._abrir = RedConTamanio(bueno)
        otro = os.path.join(tmp, "d.bin")
        avances_chico = []
        fuentes.bajar("http://x/d", otro, sha(bueno), avisar=None,
                      progreso=lambda h, t: avances_chico.append((h, t)))
        ok(avances_chico and avances_chico[-1] == (len(bueno), len(bueno)),
           "un archivo mas chico que AVISO_CADA igual avisa al terminar")

        # --- las tablas del repositorio ------------------------------------
        pub = os.path.join(RAIZ, "datos", "publicados")
        ok(sorted(os.listdir(pub)) ==
           sorted(p.archivo for p in fuentes.PUBLICADAS.values())
           and len(fuentes.PUBLICADAS) == 3,
           "en el repositorio hay exactamente las tres tablas aprobadas")
        for p in fuentes.PUBLICADAS.values():
            ok(fuentes.huella(os.path.join(RAIZ, p.ruta_repo)) == p.sha256,
               f"{p.archivo}: la huella del codigo es la del archivo publicado")
            ok(p.url.startswith("https://raw.githubusercontent.com/"),
               f"{p.archivo}: se baja del repositorio")
        p = fuentes.PUBLICADAS["renamu_transparencia"]
        contenido = open(os.path.join(RAIZ, p.ruta_repo), "rb").read()
        fuentes._abrir = Red(contenido)
        carpeta = os.path.join(tmp, "salida")
        fuentes.bajar_publicada("renamu_transparencia", carpeta, avisar=None)
        ok(os.path.exists(os.path.join(carpeta, p.archivo)),
           "bajar_publicada deja la tabla con su nombre en la carpeta")
        fuentes._abrir = Red(contenido + b"x")
        os.remove(os.path.join(carpeta, p.archivo))
        try:
            fuentes.bajar_publicada("renamu_transparencia", carpeta, avisar=None)
            rechazo = False
        except fuentes.HuellaDistinta:
            rechazo = True
        ok(rechazo and not os.path.exists(os.path.join(carpeta, p.archivo)),
           "una tabla del repositorio alterada se rechaza")

        # --- nombres: como los escribe el MEF ------------------------------
        casos = {"KOSÑIPATA": "KOSNIPATA", "QUIÑOTA": "QUINOTA",
                 "LA CONVENCIÓN": "LA CONVENCION",
                 "QUISPICANCHI": "QUISPICANCHIS",
                 "KIMBIRI 13/ 14/": "QUIMBIRI",
                 "UNIÓN ASHÁNINKA  16/": "UNION ASHANINKA",
                 "VILCABAMBA    ": "VILCABAMBA"}
        for ine, mef in casos.items():
            ok(poblacion.nombre_mef(ine) == mef, f"«{ine.strip()}» -> {mef}")
        ok(poblacion.ubigeo_mef("080101") == "80101",
           "el ubigeo queda como en panel_municipal: 80101")

        # --- el cuadro del INEI, armado ------------------------------------
        cuadro = xlsx_falso(CUADRO)
        fu = poblacion.Fuente("prueba", "t", "http://pagina", "http://x/c.xlsx",
                              sha(cuadro), "c.xlsx", ANIOS,
                              lambda r: poblacion.leer_cuadro_inei(r, ANIOS))
        fuentes._abrir = Red(cuadro)
        sal = os.path.join(tmp, "poblacion_distrital.parquet")
        t = poblacion.construir(sal, os.path.join(tmp, "crudos"), avisar=None,
                                fuentes_=[fu])
        filas = t.to_pylist()
        ok(t.column_names == list(poblacion.COLS_SALIDA),
           "las columnas son ANIO, UBIGEO, PROVINCIA, DISTRITO, POBLACION, FUENTE")
        ok({f["UBIGEO"] for f in filas} == {"80101", "81106", "81201", "80907",
                                             "80918"},
           "solo distritos de Cusco: sin departamento, provincias ni Lima")
        ok(len(filas) == 5 * 9, "un año por columna: 5 distritos x 9 años")
        por = {(f["UBIGEO"], f["ANIO"]): f for f in filas}
        ok(por[("80101", 2025)]["POBLACION"] == 107.0,
           "toma el valor del año correcto (2025 -> 107)")
        ok(por[("81201", 2020)]["PROVINCIA"] == "QUISPICANCHIS"
           and por[("80907", 2020)]["PROVINCIA"] == "LA CONVENCION",
           "la provincia sale de las filas de provincia, con nombre del MEF")
        ok(por[("80907", 2020)]["DISTRITO"] == "QUIMBIRI"
           and por[("81106", 2020)]["DISTRITO"] == "KOSNIPATA",
           "el distrito con nombre del MEF")
        ok(por[("80918", 2019)]["POBLACION"] is None
           and por[("80918", 2021)]["POBLACION"] == 4.0,
           "«Distrito creado en 2021» queda vacio, no en cero")
        ok(set(f["FUENTE"] for f in filas) == {"prueba"},
           "cada fila dice de que fuente sale")

        fuentes._abrir = Red(cuadro + b"!")
        os.remove(os.path.join(tmp, "crudos", "c.xlsx"))
        try:
            poblacion.construir(os.path.join(tmp, "p2.parquet"),
                                os.path.join(tmp, "crudos"), avisar=None,
                                fuentes_=[fu])
            rechazo = False
        except fuentes.HuellaDistinta:
            rechazo = True
        ok(rechazo and not os.path.exists(os.path.join(tmp, "p2.parquet")),
           "un cuadro del INEI con otra huella no produce tabla")

        # --- los dos tramos: 2007-2017 del repositorio, 2018-2026 del INEI --
        p0717 = fuentes.PUBLICADAS["poblacion_2007_2017"]
        f0717, f1826 = poblacion.FUENTES
        ok(len(poblacion.FUENTES) == 2
           and f0717.anios == tuple(range(2007, 2018))
           and (f0717.url, f0717.sha256, f0717.archivo)
           == (p0717.url, p0717.sha256, p0717.archivo)
           and f1826.anios == tuple(ANIOS)
           and f1826.url.startswith("https://cdn.www.gob.pe/"),
           "dos tramos: 2007-2017 del repositorio y 2018-2026 de gob.pe")

        # la tabla publicada: solo totales, Cusco, provincias y distritos
        pub0717 = pq.read_table(os.path.join(RAIZ, p0717.ruta_repo))
        ok(pub0717.column_names == ["UBIGEO", "PROVINCIA", "DISTRITO", "ANIO",
                                    "POBLACION"],
           "2007-2017 publicada: ubigeo, nombres, año y poblacion, nada mas")
        pf = pub0717.to_pylist()
        ok(sorted({r["ANIO"] for r in pf}) == list(range(2007, 2018))
           and all(r["UBIGEO"].startswith("08") for r in pf),
           "2007-2017 publicada: solo esos años y solo Cusco")
        provs = {r["UBIGEO"] for r in pf if r["UBIGEO"].endswith("00")}
        dists = {r["UBIGEO"] for r in pf if not r["UBIGEO"].endswith("00")}
        ok(len(provs) == 13 and len(dists) == 116,
           "2007-2017 publicada: 13 provincias y 116 distritos")
        pv = {(r["UBIGEO"], r["ANIO"]): r["POBLACION"] for r in pf}
        x10 = [u for u in provs | dists
               if pv[(u, 2016)] > 5 * (pv[(u, 2015)] + pv[(u, 2017)]) / 2]
        ok(x10 == [], "2016: ningun distrito ni provincia queda multiplicado "
                      "por 10")
        con_dato = {u for u in provs | dists
                    if pv[(u, 2015)] and pv[(u, 2017)]}
        ok(len(con_dato) == 121
           and all(pv[(u, 2016)] == (pv[(u, 2015)] + pv[(u, 2017)]) / 2
                   for u in con_dato),
           "2016 es el promedio donde 2015 y 2017 tienen dato")
        sin_2015 = {"080911": 5082, "080912": 2401, "080913": 2140,
                    "080914": 8396}
        ok(all(pv[(u, 2015)] == 0 and pv[(u, 2016)] == 0
               and pv[(u, 2017)] == p17 for u, p17 in sin_2015.items()),
           "los cuatro distritos sin 2015 tampoco tienen 2016, y si 2017")
        ok(pv[("081101", 2016)] == 13304.5 and pv[("080100", 2016)] % 1 == 0.5,
           "Paucartambo y la provincia de Cusco: el 2016 con su ,5")

        # armado completo, con la red simulada: 2007-2026 sin huecos
        bytes0717 = open(os.path.join(RAIZ, p0717.ruta_repo), "rb").read()
        control = xlsx_falso(CUADRO_CONTROL)
        f1826_prueba = poblacion.Fuente(
            "inei_2018_2026", "t", "http://pagina", "https://cdn.www.gob.pe/control.xlsx",
            sha(control), "control.xlsx", ANIOS,
            lambda r: poblacion.leer_cuadro_inei(r, ANIOS))
        dos = [f0717, f1826_prueba]
        red = RedPorUrl({f0717.url: bytes0717, f1826_prueba.url: control})
        fuentes._abrir = red
        crudos2 = os.path.join(tmp, "crudos2")
        pob = os.path.join(tmp, "poblacion_2007_2026.parquet")
        t = poblacion.construir(pob, crudos2, avisar=None, fuentes_=dos)
        filas = t.to_pylist()
        ok(sorted(red.llamadas) == sorted([f0717.url, f1826_prueba.url]),
           "baja los dos tramos, cada uno con su huella")
        por = {(f["UBIGEO"], f["ANIO"]): f for f in filas}
        ok(all((u, a) in por for u in ("80101", "80108", "80401", "80901")
               for a in range(2007, 2027)),
           "2007-2026 continuo: cada distrito tiene los 20 años")
        ok(sorted({f["ANIO"] for f in filas}) == list(range(2007, 2027)),
           "la tabla va de 2007 a 2026 sin huecos")
        ok(por[("80101", 2009)]["FUENTE"] == "inei_boletin_18"
           and por[("80101", 2016)]["FUENTE"] == "estimacion_promedio_2015_2017"
           and por[("80101", 2017)]["FUENTE"] == "copia_observatorio"
           and por[("80101", 2025)]["FUENTE"] == "inei_2018_2026",
           "cada fila dice de donde sale")
        ok(por[("80918", 2010)]["POBLACION"] is None
           and por[("80918", 2010)]["DISTRITO"] == "UNION ASHANINKA",
           "un distrito que no figuraba queda vacio, con el nombre del MEF")
        ok(por[("81101", 2016)]["POBLACION"] == 13304.5
           and por[("81101", 2016)]["PROVINCIA"] == "PAUCARTAMBO",
           "el 2016 corregido llega a la tabla final")
        ok(all(por[(u[1:], 2016)]["POBLACION"] is None
               and por[(u[1:], 2017)]["POBLACION"] == p17
               for u, p17 in sin_2015.items()),
           "sin dato de 2015, el 2016 queda vacio, no en la mitad de 2017")

        # el canon per capita con esa poblacion: 2025 igual, y desde 2009
        reales = [("01", "01", "CUSCO", "CUSCO", 34223082.87),
                  ("01", "08", "CUSCO", "WANCHAQ", 8015330.08),
                  ("09", "01", "LA CONVENCION", "SANTA ANA", 48753885.13),
                  ("04", "01", "CALCA", "CALCA", 16207121.38)]
        ing_filas = [{"ANO_DOC": anio, "NIVEL_GOBIERNO": "M", "RUBRO": "18",
                      "TIPO_RECURSO_NOMBRE": "SUB CUENTA - CANON GASIFERO, "
                                             "REGALIAS",
                      "GENERICA_NOMBRE": "DONACIONES Y TRANSFERENCIAS",
                      "PROVINCIA_EJECUTORA": p, "DISTRITO_EJECUTORA": d,
                      "PROVINCIA_EJECUTORA_NOMBRE": pn,
                      "DISTRITO_EJECUTORA_NOMBRE": dn, "MONTO_RECAUDADO": m}
                     for p, d, pn, dn, m in reales for anio in (2009, 2025)]
        ing_filas += [dict(ing_filas[0], ANO_DOC=anio, PROVINCIA_EJECUTORA="09",
                           DISTRITO_EJECUTORA=u[4:],
                           PROVINCIA_EJECUTORA_NOMBRE="LA CONVENCION",
                           DISTRITO_EJECUTORA_NOMBRE=u,
                           MONTO_RECAUDADO=100.0 * p17)
                      for u, p17 in sin_2015.items() for anio in (2016, 2017)]
        ing = os.path.join(tmp, "ing.parquet")
        pq.write_table(pa.Table.from_pylist(ing_filas), ing)
        cpc = derivadas.canon_per_capita(
            ing, pob, os.path.join(tmp, "cpc.parquet"), avisar=None)
        cp = {(r["ANIO"], r["DISTRITO"]): r for r in cpc.to_pylist()}
        for dist, soles in {"CUSCO": 286, "WANCHAQ": 130, "SANTA ANA": 1687,
                            "CALCA": 670}.items():
            ok(round(cp[(2025, dist)]["CANON_PER_CAPITA"]) == soles,
               f"con la poblacion 2007-2026, {dist} 2025 sigue en {soles}")
        ok(all(cp[(2009, d)]["CANON_PER_CAPITA"] is not None
               for _, _, _, d, _ in reales)
           and cp[(2009, "CUSCO")]["POBLACION"] == pv[("080101", 2009)],
           "2009 ya tiene poblacion y per capita")
        ok(all(cp[(2016, u)]["MONTO_CANON"] == 100.0 * p17
               and cp[(2016, u)]["CANON_PER_CAPITA"] is None
               and cp[(2017, u)]["CANON_PER_CAPITA"] == 100.0
               for u, p17 in sin_2015.items()),
           "sin poblacion de 2016 el per capita queda vacio, no duplicado")

        # si falta un tramo, no se escribe nada a medias
        sin = os.path.join(tmp, "sin.parquet")
        fuentes._abrir = RedPorUrl({f0717.url: bytes0717 + b"x",
                                    f1826_prueba.url: control})
        try:
            poblacion.construir(sin, os.path.join(tmp, "crudos3"), avisar=None,
                                fuentes_=dos)
            rechazo = False
        except fuentes.HuellaDistinta:
            rechazo = True
        ok(rechazo and not os.path.exists(sin),
           "2007-2017 alterado: se rechaza por la huella y no hay tabla")
        def caida(url):
            if url == f1826_prueba.url:
                raise OSError("sin red")
            return io.BytesIO(bytes0717)
        fuentes._abrir = caida
        try:
            poblacion.construir(sin, os.path.join(tmp, "crudos4"), avisar=None,
                                fuentes_=dos)
            rechazo = False
        except RuntimeError as e:
            rechazo = "control.xlsx" in str(e) and "cdn.www.gob.pe" in str(e)
        ok(rechazo and not os.path.exists(sin),
           "si 2018-2026 no baja, dice que archivo y servidor, y no queda una "
           "tabla solo con 2007-2017")
        corto = poblacion.Fuente(
            "corto", "t", "http://pagina", f1826_prueba.url, sha(control),
            "control.xlsx", range(2017, 2027),
            lambda r: poblacion.leer_cuadro_inei(r, ANIOS))
        fuentes._abrir = Red(control)
        try:
            poblacion.construir(sin, os.path.join(tmp, "crudos5"), avisar=None,
                                fuentes_=[corto])
            rechazo = False
        except RuntimeError as e:
            rechazo = "2017" in str(e)
        ok(rechazo and not os.path.exists(sin),
           "un tramo al que le falta un año no produce tabla")

        probar_corrida(tmp, ing, f0717, f1826_prueba, bytes0717, control)

    finally:
        fuentes._abrir = original
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if fallos:
        print(f"{len(fallos)} prueba(s) fallaron.")
        return 1
    print("todas las pruebas pasan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
