#!/usr/bin/env python3
"""Descargas con huella, la poblacion del INEI y la correccion de 2016.

Ninguna prueba sale a la red: `fuentes._abrir` se reemplaza por uno que
devuelve bytes armados aca.
"""
import hashlib, io, os, shutil, sys, tempfile, zipfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import pyarrow.parquet as pq
import fuentes, poblacion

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
        ok(sorted(n for n in os.listdir(pub) if n.endswith(".parquet")) ==
           sorted(p.archivo for p in fuentes.PUBLICADAS.values()),
           "en el repositorio hay exactamente las dos tablas aprobadas")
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

        ok(len(poblacion.FUENTES) == 1
           and poblacion.FUENTES[0].anios == tuple(ANIOS)
           and poblacion.FUENTES[0].url.startswith("https://cdn.www.gob.pe/"),
           "la unica fuente aprobada hoy es el cuadro 2018-2026 de gob.pe")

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
