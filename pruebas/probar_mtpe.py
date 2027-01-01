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
  - una comilla sin cerrar o un mes sin filas de Cusco no pasan por buenos
  - un mes que el portal deja de listar se conserva y se nombra
  - si el MTPE republica un mes durante la corrida, no se baja sin fin
  - en disco queda a lo sumo el CSV del mes que se esta bajando

  python pruebas/probar_mtpe.py
"""
import datetime, json, os, shutil, sys, tempfile, threading, urllib.error, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import pyarrow.compute as pc
import pyarrow.parquet as pq
import actualizado, catalogo, descargar, mtpe, procesar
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


def con_comillas(mes, donde):
    """Un mes con 10 filas de Cusco y una comilla suelta en las de `donde`."""
    lineas = csv_mes(mes, n_cusco=10).decode().split("\r\n")
    for i in donde:
        lineas[i] = lineas[i].replace(";MUJER;", ';"MUJER;', 1)
    return "\r\n".join(lineas).encode()


def nombre(mes):
    return (f"Empleo en el sector formal privado - {mes} [Ministerio de "
            f"Trabajo y Promoción del Empleo - MTPE]")


class Portal:
    """La API y los CSV. Cada archivo tiene su ETag; se cuentan los GET."""

    def __init__(self):
        self.archivos = {}          # mes -> (bytes, etag)
        self.faltan = set()         # meses listados que dan 404
        self.cortar_una_vez = set() # meses que se cortan a mitad una vez
        self.cortar_cabeza = {}     # mes -> veces que se corta el pedido de KB
        self.sin_listar = set()     # meses que la API no lista
        self.extra = []             # otros recursos que lista la API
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
                    res += padre.extra
                    for mes in sorted(set(padre.archivos) - padre.sin_listar):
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
                if r and r.split("-")[1] and padre.cortar_cabeza.get(mes):
                    padre.cortar_cabeza[mes] -= 1
                    self.close_connection = True
                    return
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


def probar_red_y_portal(portal, callar):
    """Lo que cambia o falla del lado del portal no borra ni rebaja meses."""
    tmp = tempfile.mkdtemp(prefix="mtpe_portal")
    final = mtpe.destino(tmp)
    try:
        portal.archivos.clear()
        for mes in ("202001", "202002", "202003"):
            portal.poner(mes, csv_mes(mes), mes)

        # --- la lectura de los primeros KB falla -------------------------------
        tabla_del_equipo(final, ["202001", "202002"])
        antes = huella_archivo(final)
        portal.gets, portal.cortar_cabeza = [], {"202001": 99}
        try:
            mtpe.obtener(tmp, **callar)
            ok(False, "sin poder leer la fecha publicada: tenia que fallar")
        except Exception as e:
            ok("conexión a internet" in mtpe.explicar(e)
               and portal.gets == [] and huella_archivo(final) == antes,
               "si la fecha publicada no se puede leer, falla por la red y no "
               "baja el mes")
        portal.cortar_cabeza = {"202001": 1}
        r = mtpe.obtener(tmp, **callar)
        ok(portal.gets == ["202003"] and r["previos"] == 2,
           "un corte al leer la fecha se reintenta: el mes no se baja")

        # --- meses que el portal deja de listar --------------------------------
        portal.sin_listar = {"202001"}
        antes, portal.gets = huella_archivo(final), []
        r = mtpe.obtener(tmp, **callar)
        ok(r["al_dia"] and r["sin_listar"] == ["202001"] and r["meses"] == 3
           and huella_archivo(final) == antes,
           "un mes sin listar y nada nuevo: se nombra y no se reescribe")
        portal.poner("202004", csv_mes("202004"), "202004")
        r = mtpe.obtener(tmp, **callar)
        t = pq.read_table(final)
        ok(r["sin_listar"] == ["202001"] and r["primero"] == "202001"
           and r["meses"] == 4 and portal.gets == ["202004"]
           and t["MES"].to_pylist().count("202001") == 3,
           "al agregar un mes nuevo, el que ya no se lista se conserva")
        portal.sin_listar, portal.gets = set(), []
        r = mtpe.obtener(tmp, **callar)
        ok(r["al_dia"] and r["sin_listar"] == [] and portal.gets == [],
           "si el portal lo vuelve a listar igual, no se baja")

        os.remove(final)
        shutil.rmtree(mtpe.carpeta_meses(final))
        tabla_del_equipo(final, ["202001", "202002"])
        portal.sin_listar = {"202001"}
        r = mtpe.obtener(tmp, **callar)
        ene = pq.read_table(final, filters=[("MES", "=", "202001")])
        ok(r["sin_listar"] == ["202001"] and ene.num_rows == 3
           and "842.1900000000001" in ene["REMUNERACION"].to_pylist(),
           "tambien se conserva un mes de la tabla del equipo, tal cual")
        portal.sin_listar = set()

        # --- recursos que no se reconocen --------------------------------------
        portal.extra = [
            {"name": "Empleo formal 2026 enero", "url": "http://x/a.csv"},
            {"name": nombre("202005"), "url": "http://x/b.zip"},
            {"name": "Metadatos", "url": "http://x/m.docx"}]
        portal.poner("202006", csv_mes("202006"), "202006")
        r = mtpe.obtener(tmp, **callar)
        ok(r["no_reconocidos"] == ["Empleo formal 2026 enero",
                                   nombre("202005")]
           and r["descargados"] == 1 and r["ultimo"] == "202006",
           "un recurso que no se reconoce se nombra y el resto se procesa")

        antes, portal.sin_listar = huella_archivo(final), set(portal.archivos)
        for extra in (portal.extra, []):
            portal.extra = extra
            try:
                mtpe.obtener(tmp, **callar)
                ok(False, "sin ningun mes en la lista: tenia que fallar")
            except RuntimeError:
                ok(huella_archivo(final) == antes,
                   f"sin ningun mes y {len(extra)} recurso(s) mas: aborta y el "
                   f"archivo queda intacto")
        portal.sin_listar = set()

        # --- republicado despues de la primera consulta ------------------------
        for que, n in (("mas grande", 6), ("mas chico", 2)):
            portal.poner("202006", csv_mes("202006", n_cusco=4), que + " 1")
            portal.gets = []

            def republicar(_i, _n, mes):
                if mes == "202006":
                    portal.poner(mes, csv_mes(mes, n_cusco=n), que + " 2")
            r = mtpe.obtener(tmp, en_mes=republicar, **callar)
            jun = pq.read_table(final, filters=[("MES", "=", "202006")])
            ok(portal.gets == ["202006"] and jun.num_rows == n
               and mtpe.obtener(tmp, **callar)["al_dia"],
               f"republicado {que} durante la corrida: se baja una vez y queda "
               f"con la version nueva")

        # --- un CSV rechazado no se queda en disco -----------------------------
        def en_crudos():
            return [f for f in os.listdir(os.path.join(tmp, "crudos"))
                    if f.startswith("mtpe_")]
        sano = csv_mes("202007")
        portal.poner("202007", sano.replace(b"CUSCO", b"Cusco"), "igual")
        portal.gets = []
        try:
            mtpe.obtener(tmp, **callar)
            ok(False, "CSV rechazado: tenia que fallar")
        except RuntimeError:
            ok(portal.gets == ["202007"] and en_crudos() == [],
               "un CSV rechazado se borra de crudos/, con su registro")
        portal.poner("202007", sano, "igual")
        portal.gets = []
        hace_20 = datetime.date.today() - datetime.timedelta(days=20)
        actualizado.marcar(final, hace_20)
        try:
            mtpe.obtener(tmp, cancelado=lambda: bool(portal.gets), **callar)
            ok(False, "detener al bajar: tenia que cortarse")
        except Cancelado:
            ok("mtpe_202007.csv" in en_crudos(),
               "detenida, la descarga queda en disco para reanudar")
            ok(actualizado.fecha(final) == hace_20,
               "detenida a medias, no cuenta como una actualizacion")
        portal.gets = []
        r = mtpe.obtener(tmp, **callar)
        jul = pq.read_table(final, filters=[("MES", "=", "202007")])
        ok(portal.gets == ["202007"] and r["descargados"] == 1
           and jul.num_rows == 3,
           "al reintentar se baja otra vez, aun con el mismo ETag y tamaño")

        # --- el archivo final tomado por otro programa -------------------------
        portal.poner("202006", csv_mes("202006"), "tomado")
        antes = huella_archivo(final)
        reemplazo, dormir = os.replace, procesar.time.sleep

        def tomado(a, b):
            if b == final:
                raise PermissionError(13, "Permission denied", b)
            return reemplazo(a, b)
        os.replace, procesar.time.sleep = tomado, lambda _s: None
        try:
            mtpe.obtener(tmp, **callar)
            ok(False, "archivo tomado: tenia que fallar")
        except Exception as e:
            msg = mtpe.explicar(e)
            ok("Cierra Power BI" in msg and "internet" not in msg
               and ".tmp" not in msg and huella_archivo(final) == antes
               and not os.path.exists(final + ".tmp"),
               "con el archivo tomado dice que se cierre Power BI, no que se "
               "revise la red, y no nombra un .tmp que ya no esta")
        finally:
            os.replace, procesar.time.sleep = reemplazo, dormir
        ok("internet" not in mtpe.explicar(OSError(28, "No space left"))
           and "internet" in mtpe.explicar(
               urllib.error.URLError(OSError(10051, "red caida")))
           and "internet" in mtpe.explicar(ConnectionResetError()),
           "un disco lleno no se explica como falla de red, y la red si")
    finally:
        portal.sin_listar, portal.extra, portal.cortar_cabeza = set(), [], {}
        shutil.rmtree(tmp, ignore_errors=True)


def probar_avance_general(portal, callar):
    """El avance GENERAL (`general`) de mtpe.obtener: fases, texto y pesos.

    Un mes reutilizado no cuenta como uno descargado (ver PESO_REUTILIZADO y
    PESO_DESCARGA), la fraccion nunca retrocede y nunca se inventa un
    porcentaje mientras solo se esta consultando.
    """
    tmp = tempfile.mkdtemp(prefix="mtpe_general")
    final = mtpe.destino(tmp)
    try:
        portal.archivos.clear()
        portal.poner("202001", csv_mes("202001"), "g1")
        portal.poner("202002", csv_mes("202002"), "g2")

        avances = []
        r = mtpe.obtener(tmp, general=lambda f, t: avances.append((f, t)),
                         **callar)
        fracciones = [f for f, _t in avances if f is not None]
        ok(bool(avances) and fracciones,
           "la descarga completa deja avances con fraccion")
        ok(all(a <= b for a, b in zip(fracciones, fracciones[1:])),
           "la fraccion general nunca retrocede")
        ok(fracciones[0] >= 0.0 and fracciones[-1] == 1.0,
           "empieza en 0 o mas y termina exactamente en 1.0")
        ok(any(f is None for f, _t in avances[:3]),
           "mientras solo consulta, la fraccion es None (indeterminada)")
        textos = [t for _f, t in avances]
        ok(any("descargando" in t and "%" in t for t in textos),
           "al bajar un mes, el texto trae el detalle en bytes y porcentaje")
        ok(any("procesando" in t for t in textos),
           "hay una fase de procesando, despues de bajar el CSV")
        ok(any("uniendo el archivo final" in t for t in textos),
           "al final se avisa que se une el archivo")
        ok(textos[-1] == "listo", "la ultima fase dice listo")

        # --- ACTUALIZAR sin novedades: al dia, sin pretender trabajo ---------
        avances2 = []
        r2 = mtpe.obtener(tmp, general=lambda f, t: avances2.append((f, t)),
                          **callar)
        ok(r2["al_dia"] and avances2 and avances2[-1] == (1.0, "al día: no "
           "hace falta bajar nada"),
           "al dia: una sola fraccion, en 1.0, sin fases de descarga")

        # --- un mes nuevo junto a los ya reutilizables -----------------------
        portal.poner("202003", csv_mes("202003"), "g3")
        avances3 = []
        mtpe.obtener(tmp, general=lambda f, t: avances3.append((f, t)),
                     **callar)
        textos3 = [t for _f, t in avances3]
        ok(any("reutilizando" in t for t in textos3),
           "los meses que ya estaban se marcan como reutilizando")
        ok(any("descargando" in t for t in textos3),
           "el mes nuevo se marca como descargando")
        fracciones3 = [f for f, _t in avances3 if f is not None]
        ok(all(a <= b for a, b in zip(fracciones3, fracciones3[1:]))
           and fracciones3[-1] == 1.0,
           "con una mezcla de reutilizados y nuevos, la fraccion sigue sin "
           "retroceder y llega a 1.0")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def probar_pesos_tabla_previa_sin_huellas(portal, callar):
    """El caso real: la tabla del equipo no trae huella por mes.

    `previas` (huellas_del_final) sale vacia para cada uno de sus meses, asi
    que no alcanza con comparar huellas para saber que se va a reutilizar: hay
    que mirar tambien si el mes esta en esa tabla (el caso 'previo'). Si no se
    clasifican bien, la barra saltaria a ~86% apenas terminan los 'previo' y
    se quedaria ahi horas: lo que se reporto y hay que evitar.
    """
    tmp = tempfile.mkdtemp(prefix="mtpe_pesos_previa")
    final = mtpe.destino(tmp)
    try:
        portal.archivos.clear()
        meses_previos = [f"2020{m:02d}" for m in range(1, 11)]   # 10 meses
        for mes in meses_previos:
            portal.poner(mes, csv_mes(mes), f"fijo-{mes}")
        # sin metadata mtpe_meses: como la tabla del equipo de verdad
        tabla_del_equipo(final, meses_previos)
        portal.poner("202011", csv_mes("202011"), "nuevo-1")   # 1 mes nuevo

        # el peso en si, ANTES de bajar nada (obtener() reescribe `final` con
        # los 11 meses al terminar, asi que esto tiene que mirarse antes: una
        # vez reescrito, "202011" ya estaria en la tabla y dejaria de ser el
        # caso que se quiere probar). Con un tamanio real (1,7 GB) y no el de
        # estos CSV sinteticos (de unos pocos cientos de bytes): sin esto, 10
        # meses 'descarga' terminarian antes que uno real y la barra
        # saltaria a ~86% apenas se reutilizan, para quedarse ahi horas.
        presentes = mtpe._meses_presentes(final)
        ok(presentes == set(meses_previos),
           "_meses_presentes lee solo la columna MES, sin validar cada mes")
        original_validar = mtpe._mes_de_la_tabla
        llamadas = []
        mtpe._mes_de_la_tabla = lambda *a, **k: (
            llamadas.append(1), original_validar(*a, **k))[1]
        try:
            pesos = {mes: mtpe._peso_mes_inicial(mes, None, {}, final, presentes)
                     for mes in meses_previos}
        finally:
            mtpe._mes_de_la_tabla = original_validar
        ok(not llamadas,
           "clasificar los pesos no vuelve a leer y validar cada mes entero "
           "(eso es lo que tardaba ~0,6 s por mes en la tabla real)")
        ok(all(p == mtpe.PESO_REUTILIZADO for p in pesos.values()),
           "cada uno de los 10 meses previos pesa como un reutilizado")

        # el CSV sintetico, tan caro de bajar como uno real de 17 minutos
        caro = 17 * 60 / (len(csv_mes("202011")) / 1e6)
        seg_por_mb, mtpe.SEG_POR_MB_DESCARGA = mtpe.SEG_POR_MB_DESCARGA, caro
        avances = []
        try:
            mtpe.obtener(tmp, general=lambda f, t: avances.append((f, t)),
                         **callar)
        finally:
            mtpe.SEG_POR_MB_DESCARGA = seg_por_mb
        al_empezar = next(f for f, t in avances
                          if t.startswith("descargando 2020-11"))
        ok(al_empezar < 0.10,
           f"con 10 meses ya reutilizados y uno de 17 minutos por bajar, la "
           f"barra sigue baja ({al_empezar:.3f}), no salta a ~86 %")
        fracciones = [f for f, _t in avances if f is not None]
        ok(all(a <= b for a, b in zip(fracciones, fracciones[1:])),
           "con una tabla previa sin huellas por mes, la fraccion sigue sin "
           "retroceder")
        ok(fracciones[-1] == 1.0, "y termina en 1.0")
        textos = [t for _f, t in avances]
        ok(sum(t.startswith("reutilizando") for t in textos) == 10,
           "los 10 meses de la tabla previa (sin huella propia) se "
           "clasifican como reutilizables, no como descargas")

        # --- los mismos meses en una tabla que no se puede reutilizar --------
        shutil.rmtree(tmp)
        os.makedirs(tmp)
        tabla_del_equipo(final, meses_previos,
                         columnas=mtpe.COLUMNAS[:-1] + ["anio"])
        avances = []
        mtpe.SEG_POR_MB_DESCARGA = caro
        try:
            mtpe.obtener(tmp, general=lambda f, t: avances.append((f, t)),
                         **callar)
        finally:
            mtpe.SEG_POR_MB_DESCARGA = seg_por_mb
        tras_uno = next(f for f, t in avances
                        if t.startswith("descargando 2020-02"))
        ok(tras_uno < 0.20,
           f"con otras columnas se bajan los 11 meses: al terminar el primero "
           f"la barra va por ~1/11 ({tras_uno:.3f})")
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
        meses, no_reconocidos = mtpe.meses_publicados()
        ok([m["mes"] for m in meses] == ["202001", "202002"]
           and no_reconocidos == [],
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
        abrir, pedidos = abrir_con(CAB.encode() + b"\r\n20260722;T1;E")
        try:
            mtpe.fecha_publicada("u", abrir)
            ok(False, "sin una primera fila completa: tenia que fallar")
        except ConnectionError:
            ok(len(pedidos) > 1,
               "sin una primera fila completa, reintenta y no inventa una "
               "fecha")
        abrir, pedidos = abrir_con(csv_mes("202408").replace(
            b"REMUNERACION", b"SUELDO", 1))
        ok(mtpe.fecha_publicada("u", abrir) is None and len(pedidos) == 1,
           "con otras columnas no hay fecha, y no se reintenta")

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
        hoy = datetime.date.today()
        ok(actualizado.fecha(final) == hoy,
           "la primera descarga completa deja la fecha de hoy")

        # --- ACTUALIZAR sin novedades ------------------------------------------
        hace_20 = hoy - datetime.timedelta(days=20)
        actualizado.marcar(final, hace_20)
        antes, portal.gets = huella_archivo(final), []
        r = mtpe.obtener(tmp, **callar)
        ok(r["al_dia"] and r["descargados"] == 0 and portal.gets == [],
           "sin novedades del MTPE, no baja nada")
        ok(huella_archivo(final) == antes, "y no reescribe el archivo")
        ok(actualizado.fecha(final) == hoy,
           "pero igual cuenta como una actualizacion de hoy, sin tocar el parquet")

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
        actualizado.marcar(final, hace_20)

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
            ok(actualizado.fecha(final) == hace_20,
               f"{que}: una corrida que falla no cuenta como actualizacion")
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
        for que, donde in (("una comilla sin cerrar", [1]),
                           ("dos comillas en filas distintas", [5, 8])):
            falla_y_queda(
                que, lambda: portal.poner(
                    "202005", con_comillas("202005", donde), f"e2d{donde}"),
                buscar="comillas sin cerrar", prohibido="T1")
        falla_y_queda(
            "un mes con solo la cabecera",
            lambda: portal.poner("202005", CAB.encode() + b"\r\n", "e2f"),
            buscar="ninguna fila de CUSCO")
        falla_y_queda(
            "el departamento escrito de otra forma",
            lambda: portal.poner("202005", csv_mes("202005").replace(
                b"CUSCO", b"Cusco"), "e2g"),
            buscar="ninguna fila de CUSCO")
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
        probar_red_y_portal(portal, callar)
        probar_malformado(tmp)
        probar_avance_general(portal, callar)
        probar_pesos_tabla_previa_sin_huellas(portal, callar)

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
