#!/usr/bin/env python3
"""Descargas con huella, la poblacion 2007-2026 y la correccion de 2016.

Ninguna prueba sale a la red: `fuentes._abrir` se reemplaza por uno que
devuelve bytes armados aca.
"""
import hashlib, io, os, shutil, sys, tempfile, zipfile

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
        ok(all(pv[(u, 2016)] == (pv[(u, 2015)] + pv[(u, 2017)]) / 2
               for u in provs | dists),
           "2016 es exactamente el promedio de 2015 y 2017 en cada fila")
        ok(poblacion.corregir_2016(pv)[1] == [],
           "la correccion de 2016 ya no encuentra nada que corregir")
        ok(pv[("081101", 2016)] == 13304.5 and pv[("080100", 2016)] % 1 == 0.5,
           "Paucartambo y la provincia de Cusco: el 2016 con su ,5")

        # armado completo, con la red simulada: 2007-2026 sin huecos
        bytes0717 = open(os.path.join(RAIZ, p0717.ruta_repo), "rb").read()
        control = xlsx_falso(CUADRO_CONTROL)
        f1826_prueba = poblacion.Fuente(
            "inei_2018_2026", "t", "http://pagina", "http://x/control.xlsx",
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
        except OSError:
            rechazo = True
        ok(rechazo and not os.path.exists(sin),
           "si 2018-2026 no baja, no queda una tabla solo con 2007-2017")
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

        # --- la correccion de 2016 -----------------------------------------
        # Paucartambo y Acomayo: el promedio termina en ,5 y quedo x10.
        # Cusco: el promedio es entero, el 2016 esta bien y no se toca.
        # Una celda x10 cuyo promedio NO termina en ,5 tampoco se toca: la
        # regla es la evidencia, no dividir todo lo grande entre diez.
        v = {("81101", 2015): 13190, ("81101", 2016): 133045, ("81101", 2017): 13419,
             ("80201", 2015): 5552, ("80201", 2016): 55745, ("80201", 2017): 5597,
             ("80101", 2015): 100, ("80101", 2016): 101, ("80101", 2017): 102,
             ("99999", 2015): 100, ("99999", 2016): 1010, ("99999", 2017): 102,
             ("00000", 2015): 0, ("00000", 2016): 0, ("00000", 2017): 0}
        c, tocadas = poblacion.corregir_2016(v)
        ok(c[("81101", 2016)] == 13304.5 and c[("80201", 2016)] == 5574.5,
           "2016 x10 con promedio en ,5 vuelve al promedio")
        ok(c[("80101", 2016)] == 101, "un 2016 correcto no se toca")
        ok(c[("99999", 2016)] == 1010,
           "sin la evidencia del ,5 no se divide: no es una division general")
        ok(sorted(tocadas) == ["80201", "81101"] and c[("00000", 2016)] == 0,
           "informa exactamente las celdas que corrigio")
        ok(all(c[k] == v[k] for k in v if k[1] != 2016),
           "los demas años quedan igual")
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
