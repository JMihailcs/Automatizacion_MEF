#!/usr/bin/env python3
"""El empleo formal del MTPE contra un servidor que imita a datosabiertos.gob.pe.

Todo es SINTETICO: los identificadores son inventados (T0001, E01...). La
tabla real tiene una fila por trabajador y no se usa ni se copia aca.

Lo que se prueba es lo que dejaria una tabla equivocada sin dar error:

  - solo quedan las filas de CUSCO, con las 19 columnas del informe
  - la remuneracion vacia queda nula, como en la tabla anterior
  - ACTUALIZAR no baja nada si el MTPE no publico nada nuevo
  - ACTUALIZAR baja solo el mes nuevo y el republicado
  - borrado el cache, los meses salen del archivo final y no de la red
  - si algo falla (columnas cambiadas, fila ilegible, mes que da 404), el
    archivo anterior queda intacto y no queda un .tmp
  - una conexion cortada a mitad se reanuda y no pierde filas
  - un error de lectura no muestra la fila (son datos de personas)
  - la tabla que ya estaba en la carpeta (la del equipo, sin registro por
    mes) no se tira: se reutiliza cada mes cuya fecha de procesamiento es la
    que publica hoy el MTPE, y solo se bajan los que faltan o cambiaron
  - en disco queda a lo sumo el CSV del mes que se esta bajando

  python pruebas/probar_mtpe.py
"""
import json, os, shutil, sys, tempfile, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import pyarrow.compute as pc
import pyarrow.parquet as pq
import catalogo, descargar, mtpe
from cancelar import Cancelado

fallos = []


def ok(cond, que):
    print(f"  {'OK  ' if cond else 'FALLA'}  {que}")
    if not cond:
        fallos.append(que)


CAB = ";".join(mtpe.COLUMNAS_FUENTE)


def fila(mes, trab, emp, depto, rem, fecha="20260722"):
    return ";".join([
        fecha, trab, emp, mes, "MUJER", "25 a 29",
        "EDUCACIÓN SECUNDARIA COMPLETA", "POR NECESIDADES DE MERCADO",
        "PRIVADO GENERAL (D. LEG. 728)", "ESSALUD REGULAR (EXCLUSIVAMENTE)",
        "SISTEMA PRIVADO DE PENSIONES (SPP)", "JEFES Y EMPLEADOS DE OFICINA",
        "COMERCIO AL POR MAYOR Y AL POR MENOR, REP. VEHÍC. AUTOM.",
        "DE 1 A 10 TRABAJADORES", depto, rem])


def csv_mes(mes, n_cusco=3, extra="", fecha="20260722"):
    """CRLF, como el del MTPE. T0001 tiene dos empleadores en Cusco."""
    filas = [CAB,
             fila(mes, "T0001", "E01", "CUSCO", "1025", fecha),
             fila(mes, "T0001", "E02", "CUSCO", "", fecha),
             fila(mes, "T0002", "E01", "LIMA", "2000", fecha)]
    for i in range(n_cusco - 2):
        filas.append(fila(mes, f"T1{i:03d}", "E03", "CUSCO", "930.5", fecha))
    filas.append(fila(mes, "T0003", "E04", "AREQUIPA", "1500", fecha))
    return ("\r\n".join(filas) + "\r\n" + extra).encode("utf-8")


def corta(mes, trab, depto):
    """Un registro de 14 campos, como el de 2024-06: le faltan dos."""
    campos = fila(mes, trab, "E99", depto, "1500").split(";")
    del campos[13:15]           # TAMAÑO_EMPRESA y DEPARTAMENTO
    if depto == "CUSCO":        # que lo diga en otro campo
        campos[12] = depto
    return ";".join(campos) + "\r\n"


def probar_malformado(tmp):
    """2024-06: un registro de 14 campos sin CUSCO queda fuera; el resto del
    mes sale igual que sin el."""
    limpio = os.path.join(tmp, "limpio.csv")
    sucio = os.path.join(tmp, "sucio.csv")
    with open(limpio, "wb") as f:
        f.write(csv_mes("202406", n_cusco=4))
    with open(sucio, "wb") as f:
        f.write(csv_mes("202406", n_cusco=4,
                        extra=corta("202406", "T9999", "LIMA")))
    a, pais_a, mal_a = mtpe.leer_mes(limpio, "202406")
    b, pais_b, mal_b = mtpe.leer_mes(sucio, "202406")
    ok(mal_a == 0 and mal_b == 1 and pais_a == pais_b == 6,
       "un registro mal formado sin CUSCO se cuenta y queda fuera")
    ok(a.equals(b), "y las filas de Cusco salen iguales que sin el")


def nombre(mes):
    return (f"Empleo en el sector formal privado - {mes} [Ministerio de "
            f"Trabajo y Promoción del Empleo - MTPE]")


class Portal:
    """La API y los CSV. Cada archivo tiene su ETag; se cuentan los GET."""

    def __init__(self):
        self.archivos = {}          # mes -> (bytes, etag)
        self.faltan = set()         # meses listados que dan 404
        self.cortar_una_vez = set() # meses que se cortan a mitad una vez
        self.gets = []              # descargas (sin tope de bytes)
        self.cabezas = []           # pedidos de los primeros KB
        padre = self

        class Mano(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def log_message(self, *a): pass

            def _mes(self):
                n = urllib.parse.unquote(self.path.rsplit("/", 1)[-1])
                m = mtpe.RECURSO.search(n)
                return m.group(1) + m.group(2) if m else None

            def _cab(self, code, largo, etag=None, rango=None):
                self.send_response(code)
                self.send_header("Content-Length", str(largo))
                if etag:
                    self.send_header("ETag", f'"{etag}"')
                if rango:
                    self.send_header("Content-Range", rango)
                self.end_headers()

            def _404(self):
                self._cab(404, 0)

            def do_HEAD(self):
                mes = self._mes()
                if mes not in padre.archivos or mes in padre.faltan:
                    return self._404()
                cuerpo, etag = padre.archivos[mes]
                self._cab(200, len(cuerpo), etag)

            def do_GET(self):
                if self.path.startswith("/api"):
                    res = [{"name": "Diccionario de datos",
                            "url": f"{padre.base}/files/d.xlsx"}]
                    for mes in sorted(padre.archivos):
                        res.append({"name": nombre(mes),
                                    "url": f"{padre.base}/files/"
                                           + urllib.parse.quote(nombre(mes))
                                           + ".csv"})
                    cuerpo = json.dumps({"success": True, "result": [
                        {"resources": res}]}).encode()
                    self._cab(200, len(cuerpo))
                    self.wfile.write(cuerpo)
                    return
                mes = self._mes()
                if mes not in padre.archivos or mes in padre.faltan:
                    return self._404()
                cuerpo, etag = padre.archivos[mes]
                r = self.headers.get("Range")
                desde, hasta = 0, len(cuerpo) - 1
                if r:
                    a, b = r.split("=")[1].split("-")
                    desde = int(a)
                    if b:
                        hasta = min(int(b), hasta)
                (padre.cabezas if r and r.split("-")[1] else
                 padre.gets).append(mes)
                trozo = cuerpo[desde:hasta + 1]
                if r:
                    self._cab(206, len(trozo), etag,
                              f"bytes {desde}-{hasta}/{len(cuerpo)}")
                else:
                    self._cab(200, len(trozo), etag)
                if mes in padre.cortar_una_vez:
                    padre.cortar_una_vez.discard(mes)
                    self.wfile.write(trozo[:len(trozo) // 2])
                    self.wfile.flush()
                    self.close_connection = True
                    return
                self.wfile.write(trozo)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Mano)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def poner(self, mes, cuerpo, etag):
        self.archivos[mes] = (cuerpo, etag)


def huella_archivo(ruta):
    with open(ruta, "rb") as f:
        return f.read()


def tabla_del_equipo(ruta, meses, columnas=None):
    """Una tabla como la del equipo: las 19 columnas, sin registro por mes.

    Lleva el ruido de coma flotante que tiene la real en la remuneracion,
    para ver que sus filas se conservan tal cual.
    """
    import pyarrow as pa
    filas = []
    for mes in meses:
        for trab, emp, rem in (("T0001", "E01", "842.1900000000001"),
                               ("T0001", "E02", None), ("T0007", "E07", "1")):
            filas.append(["20260722", trab, emp, mes, "MUJER", "25 a 29",
                          "x", "x", "x", "x", "x", "x", "x", "x", "CUSCO", rem,
                          f"{mes[:4]}-{mes[4:]}", mes[:4], mes[4:]])
    cols = columnas or mtpe.COLUMNAS
    t = pa.table({c: pa.array([f[i] for f in filas], pa.string())
                  for i, c in enumerate(cols)})
    pq.write_table(t, ruta)


def probar_tabla_previa(portal, callar):
    """ACTUALIZAR sobre la tabla del equipo: reusa sus meses, baja el resto."""
    tmp = tempfile.mkdtemp(prefix="mtpe_previa")
    final = mtpe.destino(tmp)
    try:
        portal.archivos.clear()
        # 202001: el MTPE publica el mismo procesamiento que la tabla.
        # 202002: lo republico con otro corte. 202003: la tabla no lo tiene.
        portal.poner("202001", csv_mes("202001"), "a")
        portal.poner("202002", csv_mes("202002", fecha="20261101"), "b")
        portal.poner("202003", csv_mes("202003"), "c")
        tabla_del_equipo(final, ["202001", "202002"])
        d = catalogo.POR_CLAVE["mtpe_empleo"]
        ok(catalogo.accion(d, tmp) == catalogo.ACTUALIZAR,
           "con la tabla del equipo en la carpeta: ACTUALIZAR")
        portal.gets, portal.cabezas = [], []
        r = mtpe.obtener(tmp, **callar)
        t = pq.read_table(final)
        ene = t.filter(pc.equal(t["MES"], "202001"))
        ok(portal.gets == ["202002", "202003"]
           and sorted(set(portal.cabezas)) == ["202001", "202002"],
           "tabla del equipo: baja solo lo republicado y lo que falta; del "
           "resto pide solo los primeros KB")
        ok(r["previos"] == 1 and r["descargados"] == 2 and r["meses"] == 3,
           "el resumen dice cuantos meses salieron de la tabla que estaba")
        ok(ene.num_rows == 3 and "842.1900000000001" in
           ene["REMUNERACION"].to_pylist(),
           "los meses reutilizados conservan las filas de la tabla, tal cual")
        ok(set(t.filter(pc.equal(t["MES"], "202002"))["FECHA_PROCESAMIENTO"]
               .to_pylist()) == {"20261101"},
           "el mes republicado se reemplaza por el nuevo")

        portal.gets, portal.cabezas = [], []
        r = mtpe.obtener(tmp, **callar)
        ok(r["al_dia"] and portal.gets == [] and portal.cabezas == [],
           "la vez siguiente ya tiene registro por mes: no pide nada")

        # una tabla con otras columnas no se usa, pero tampoco rompe nada
        shutil.rmtree(tmp)
        os.makedirs(tmp)
        otras = mtpe.COLUMNAS[:-1] + ["anio"]
        tabla_del_equipo(final, ["202001"], columnas=otras)
        portal.gets = []
        r = mtpe.obtener(tmp, **callar)
        ok(sorted(portal.gets) == ["202001", "202002", "202003"]
           and r["previos"] == 0
           and pq.read_table(final).column_names == mtpe.COLUMNAS,
           "una tabla con otras columnas no se reutiliza: se baja todo")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    portal = Portal()
    api, dormir = mtpe.API, descargar._dormir
    mtpe.API = portal.base + "/api"
    descargar._dormir = lambda *_a, **_k: None     # los reintentos, sin esperar
    tmp = tempfile.mkdtemp(prefix="mtpe")
    final = mtpe.destino(tmp)
    callar = dict(avisar=None)
    try:
        # --- la lista de meses sale de la API --------------------------------
        portal.poner("202001", csv_mes("202001"), "a1")
        portal.poner("202002", csv_mes("202002", n_cusco=4), "b1")
        meses = mtpe.meses_publicados()
        ok([m["mes"] for m in meses] == ["202001", "202002"],
           "lista los CSV mensuales, en orden, y no el diccionario")

        # --- la fecha de procesamiento, con solo los primeros KB ---------------
        import io

        class Cabeza(io.BytesIO):
            def __init__(self, b, pedidos):
                super().__init__(b)
                self.pedidos = pedidos

        def abrir_con(cuerpo):
            pedidos = []
            def abrir(url, cab=None):
                pedidos.append(cab)
                return Cabeza(cuerpo, pedidos)
            return abrir, pedidos

        conc = csv_mes("202408").replace(
            b"COMERCIO AL POR MAYOR Y AL POR MENOR, REP.",
            b'"COMERCIO; AL POR MAYOR Y AL POR MENOR, REP.', 1).replace(
            b"AUTOM.;", b'AUTOM.";', 1)
        abrir, pedidos = abrir_con(conc)
        ok(mtpe.fecha_publicada("u", abrir) == ("20260722", "202408")
           and pedidos[0] == {"Range": "bytes=0-16383"},
           "lee la fecha de la primera fila aunque un campo entre comillas "
           "lleve «;», pidiendo solo 16 KB")
        abrir, _ = abrir_con(CAB.encode() + b"\r\n20260722;T1;E")
        ok(mtpe.fecha_publicada("u", abrir) is None,
           "sin una primera fila completa, no inventa una fecha")

        # --- DESCARGAR ---------------------------------------------------------
        catalogo_dato = catalogo.POR_CLAVE["mtpe_empleo"]
        ok(catalogo.accion(catalogo_dato, tmp) == catalogo.DESCARGAR,
           "sin el archivo: DESCARGAR")
        vistos = []
        r = mtpe.obtener(tmp, en_mes=lambda i, n, m: vistos.append((i, n, m)),
                         **callar)
        t = pq.read_table(final)
        ok(t.column_names == mtpe.COLUMNAS and len(t.column_names) == 19,
           "las 19 columnas del informe, en su orden")
        ok(all(str(f.type) == "string" for f in t.schema),
           "todas como texto, como la tabla anterior")
        ok(set(t["DEPARTAMENTO"].to_pylist()) == {"CUSCO"} and t.num_rows == 7,
           "solo quedan las filas de Cusco")
        ok(r["filas"] == 7 and r["meses"] == 2 and r["descargados"] == 2
           and vistos == [(1, 2, "202001"), (2, 2, "202002")],
           "el resumen cuenta filas, meses y descargas")
        ene = t.filter(pc.equal(t["MES"], "202001"))
        ok(ene.num_rows == 3 and
           len(pc.unique(ene["UUID_TRABAJADOR"])) == 2,
           "una persona con dos empleadores son dos filas y un trabajador")
        ok(ene["REMUNERACION"].null_count == 1
           and "1025" in ene["REMUNERACION"].to_pylist(),
           "la remuneracion vacia queda nula y la demas, como texto")
        ok(set(ene["periodo_mes"].to_pylist()) == {"2020-01"}
           and set(ene["año"].to_pylist()) == {"2020"}
           and set(ene["mesnumero"].to_pylist()) == {"01"},
           "periodo_mes, año y mesnumero salen de MES")
        crudos = os.path.join(tmp, "crudos")
        ok(not [f for f in os.listdir(crudos) if f.endswith(".csv")],
           "los CSV del pais se borran despues de filtrar")
        ok(sorted(os.listdir(mtpe.carpeta_meses(final))) ==
           ["202001.parquet", "202002.parquet"],
           "queda un parquet chico por mes")
        ok(catalogo.accion(catalogo_dato, tmp) == catalogo.ACTUALIZAR,
           "con el archivo: ACTUALIZAR")

        # --- ACTUALIZAR sin novedades ------------------------------------------
        antes, portal.gets = huella_archivo(final), []
        r = mtpe.obtener(tmp, **callar)
        ok(r["al_dia"] and r["descargados"] == 0 and portal.gets == [],
           "sin novedades del MTPE, no baja nada")
        ok(huella_archivo(final) == antes, "y no reescribe el archivo")

        # --- ACTUALIZAR: un mes nuevo y uno republicado ------------------------
        portal.poner("202002", csv_mes("202002", n_cusco=5), "b2")
        portal.poner("202003", csv_mes("202003"), "c1")
        portal.gets = []
        r = mtpe.obtener(tmp, **callar)
        t = pq.read_table(final)
        ok(sorted(portal.gets) == ["202002", "202003"],
           "baja solo el mes nuevo y el republicado")
        ok(r["meses"] == 3 and t.num_rows == 3 + 5 + 3,
           "y el archivo tiene los tres meses, con lo republicado")

        # --- sin cache, los meses salen del archivo final ----------------------
        shutil.rmtree(mtpe.carpeta_meses(final))
        portal.poner("202004", csv_mes("202004"), "d1")
        portal.gets = []
        r = mtpe.obtener(tmp, **callar)
        ok(portal.gets == ["202004"] and r["filas"] == 3 + 5 + 3 + 3,
           "borrado el cache, solo baja el mes nuevo; el resto sale del final")

        # --- lo que falla deja el archivo anterior -----------------------------
        bueno = huella_archivo(final)

        def falla_y_queda(que, preparar, buscar=None, prohibido=None):
            preparar()
            try:
                mtpe.obtener(tmp, **callar)
                ok(False, f"{que}: tenia que fallar")
                return
            except Exception as e:
                msg = str(e)
            ok(huella_archivo(final) == bueno
               and not os.path.exists(final + ".tmp"),
               f"{que}: el archivo anterior queda intacto")
            if buscar:
                ok(buscar in msg, f"{que}: el error lo dice ({buscar!r})")
            if prohibido:
                ok(prohibido not in msg,
                   f"{que}: el error no muestra la fila de la persona")

        falla_y_queda(
            "columnas cambiadas",
            lambda: portal.poner("202005", csv_mes("202005").replace(
                b"REMUNERACION", b"SUELDO", 1), "e1"),
            buscar="cambió las columnas")
        falla_y_queda(
            "fila ilegible (no es UTF-8)",
            lambda: portal.poner("202005", csv_mes("202005") + fila(
                "202005", "T9999", "E99", "CUSCO", "1").encode()
                .replace(b"MUJER", b"MUJ\xffER") + b"\r\n", "e2"),
            buscar="no se puede leer", prohibido="T9999")
        falla_y_queda(
            "registro mal formado que dice CUSCO",
            lambda: portal.poner("202005", csv_mes(
                "202005", extra=corta("202005", "T9999", "CUSCO")), "e2b"),
            buscar="mal formado", prohibido="T9999")
        falla_y_queda(
            "demasiados registros mal formados",
            lambda: portal.poner("202005", csv_mes(
                "202005", extra=corta("202005", "T9999", "LIMA")
                * (mtpe.MALFORMADOS_MAX + 1)), "e2c"),
            buscar=f"más de {mtpe.MALFORMADOS_MAX}", prohibido="T9999")
        falla_y_queda(
            "fila de otro mes",
            lambda: portal.poner("202005", csv_mes("202005") +
                                 fila("202006", "T5", "E5", "CUSCO",
                                      "1").encode() + b"\r\n", "e3"),
            buscar="otros meses")

        def sin_archivo():
            portal.poner("202005", csv_mes("202005"), "e4")
            portal.faltan.add("202005")
        falla_y_queda("un mes listado que da 404", sin_archivo)
        portal.faltan.clear()

        # --- detener: el anterior queda, lo procesado tambien ------------------
        portal.poner("202005", csv_mes("202005"), "e5")
        portal.poner("202006", csv_mes("202006"), "f1")
        llamadas = []

        def cortar_en_202006():
            llamadas.append(1)
            return any(m == "202006" for _i, _n, m in vistos_ultimo)
        vistos_ultimo = []
        try:
            mtpe.obtener(tmp, cancelado=cortar_en_202006,
                         en_mes=lambda i, n, m: vistos_ultimo.append((i, n, m)),
                         **callar)
            ok(False, "detener: tenia que cortarse")
        except Cancelado:
            pass
        ok(huella_archivo(final) == bueno,
           "detenido, el archivo anterior queda intacto")
        ok(os.path.exists(os.path.join(mtpe.carpeta_meses(final),
                                       "202005.parquet")),
           "y lo ya procesado queda para la proxima vez")

        # --- una conexion cortada a mitad se reanuda ---------------------------
        portal.cortar_una_vez.add("202006")
        portal.gets = []
        r = mtpe.obtener(tmp, **callar)
        t = pq.read_table(final)
        jun = t.filter(pc.equal(t["MES"], "202006"))
        ok(portal.gets == ["202006", "202006"] and jun.num_rows == 3,
           "cortada a mitad, se reanuda y no pierde filas")
        ok(r["meses"] == 6 and r["descargados"] == 1,
           "y 202005 sale del cache, sin volver a bajarse")
        md = pq.ParquetFile(final).schema_arrow.metadata
        ok(md[b"fuente"].decode() == mtpe.PAGINA
           and set(json.loads(md[b"mtpe_meses"])) ==
           {"202001", "202002", "202003", "202004", "202005", "202006"},
           "el archivo dice su fuente y la version de cada mes")

        ok(not [f for f in os.listdir(crudos) if f.startswith("mtpe_")],
           "al terminar no queda ningun CSV temporal")

        probar_tabla_previa(portal, callar)
        probar_malformado(tmp)

        # --- la ficha -------------------------------------------------------------
        d = catalogo.POR_CLAVE["mtpe_empleo"]
        ok(d.obtener == catalogo.POR_MTPE and d.actualiza == catalogo.AUTOMATICA
           and d.archivo == mtpe.ARCHIVO == "ultimo empleo formal.parquet"
           and d.url == mtpe.PAGINA,
           "la ficha del MTPE baja de la fuente oficial, al mismo archivo")
    finally:
        mtpe.API, descargar._dormir = api, dormir
        portal.srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if fallos:
        print(f"{len(fallos)} prueba(s) fallaron.")
        return 1
    print("todas las pruebas pasan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
