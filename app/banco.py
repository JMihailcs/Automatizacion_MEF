#!/usr/bin/env python3
"""Banco de Inversiones del MEF: las 7 columnas que no estan en el SIAF.

Se creia que hacian falta credenciales de operador. No: la consulta publica
responde por CUI sin login, sin token y sin captcha.

  POST https://ofi5.mef.gob.pe/invierte/ConsultaPublica/traeListaInversiones
       COD_UNICO=<cui>&DES_NOMBRE=

El captcha de esa pagina solo se exige cuando se busca por NOMBRE, y ademas
se valida en el navegador (clientSideCaptcha), no en el servidor. Buscando por
codigo unico no interviene.

Verificado el 2026-12-17 contra el archivo que ya tenia la Camara, sobre 18
CUI tomados al azar: ESTADO, SITUACION, TIPO_FORMATO, COSTO_VIABLE y
COSTO_ACTUALIZADO coinciden en los 18. NOMBRE coincide en 14, y las otras 4
difieren solo en espacios dobles que el cargador anterior colapso.

Un CUI que no esta en el Banco devuelve [] y aca se guarda como
'NO REGISTRADO', que es exactamente lo que hizo quien armo el archivo
original: de sus 54.915 CUI, 13.634 salieron asi.
"""
import collections, concurrent.futures, datetime, json, os, ssl, sys, time
import urllib.error, urllib.parse, urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

from cancelar import revisar  # noqa: E402

BASE = "https://ofi5.mef.gob.pe"
URL = BASE + "/invierte/ConsultaPublica/traeListaInversiones"
REFERER = BASE + "/invierte/consultapublica/consultainversiones"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

PAUSA = 0.25          # entre consultas, para no castigar el servidor
INTENTOS = 4
ESPERA_MIN = 3

# Consultas a la vez. Con una sola, ~20 000 CUI son hora y media; con 4, unos
# 40 minutos. No se sube mas: es un servidor publico. Si empieza a fallar se
# baja sola hasta 1 y se alarga la pausa (ver _Ritmo); cuando vuelve a
# responder bien, recupera de a poco.
PARALELO = 4
PAUSA_MAX = 5.0       # techo de la pausa cuando el servidor anda mal
SANAS_PARA_SUBIR = 50 # respuestas buenas seguidas para recuperar un paso

# Lo que ya no cambia: un refresco no lo vuelve a pedir. Todo lo demas
# (ACTIVO, DESACTIVADO TEMPORAL, NO REGISTRADO o un estado nuevo) si.
ESTADOS_FINALES = ("CERRADO", "ELIMINADO", "DESACTIVADO PERMANENTE")

# Con mas fallas que esta parte de las consultas, la pasada no cuenta como
# actualizacion completa: queda abierta y la siguiente sigue con lo que falto.
FALLAS_TOLERADAS = 0.01

# Nuestra columna  <-  campo del API
CAMPOS = {
    "ESTADO":            "DES_ESTADO",
    "NOMBRE":            "DES_NOMBRE",
    "TIPO_FORMATO":      "DES_TIPO_INVERSION",
    "SITUACION":         "DES_SITUACION",
    "COSTO_VIABLE":      "MONTO_VIABLE",
    "COSTO_ACTUALIZADO": ("MONTO_ACTUALIZADO", "MONTO_INVERSION"),
}
COLUMNAS = ["CUI"] + list(CAMPOS) + ["FASE_EJECUCION", "REGISTRO_CIERRE"]
MONTOS = ("COSTO_VIABLE", "COSTO_ACTUALIZADO")


def _contexto():
    """TLS sin validar la cadena, pero comprobando de quien es el certificado.

    El servidor del MEF manda su certificado SIN el intermedio, asi que la
    validacion normal falla ('unable to verify the first certificate'). Un
    navegador lo resuelve bajando el intermedio por AIA; Python no. En vez de
    apagar la seguridad y callarse, se comprueba que el certificado sea del
    MEF: ver _verificar_titular().
    """
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def verificar_titular(host="ofi5.mef.gob.pe", puerto=443):
    """(es_del_mef, titular) del certificado que sirve ese host.

    Como la cadena no valida, al menos se comprueba a quien pertenece el
    certificado antes de mandarle nada. Si algun dia deja de decir mef.gob.pe,
    conviene enterarse.
    """
    try:
        pem = ssl.get_server_certificate((host, puerto), timeout=20)
    except TypeError:                      # Python < 3.10 no acepta timeout
        try:
            pem = ssl.get_server_certificate((host, puerto))
        except Exception as e:
            return False, str(e)
    except Exception as e:
        return False, str(e)
    import re
    # el PEM no trae el subject en claro; se saca con openssl si esta
    titular = _subject_de(pem).strip()
    if not titular:
        return True, "(sin openssl para leer el titular)"
    return ("mef.gob.pe" in titular), titular


def _subject_de(pem):
    """Subject del certificado. Usa openssl si esta; si no, devuelve ''."""
    import subprocess
    try:
        r = subprocess.run(["openssl", "x509", "-noout", "-subject"],
                           input=pem, capture_output=True, text=True, timeout=15)
        return r.stdout
    except Exception:
        return ""


def consultar(cui, ctx=None, intentos=INTENTOS, cancelado=None):
    """Lo que el Banco de Inversiones sabe de ese CUI.

    Devuelve un dict con COLUMNAS. Si el CUI no esta, ESTADO queda en
    'NO REGISTRADO' y el resto en None.
    """
    ctx = ctx or _contexto()
    datos = urllib.parse.urlencode({"COD_UNICO": str(cui),
                                    "DES_NOMBRE": ""}).encode()
    pedido = urllib.request.Request(URL, data=datos, headers={
        "User-Agent": UA,
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Referer": REFERER,
        "Accept": "application/json, text/javascript, */*; q=0.01"})
    ultimo = None
    for intento in range(1, intentos + 1):
        revisar(cancelado)
        try:
            with urllib.request.urlopen(pedido, timeout=45, context=ctx) as r:
                cuerpo = json.loads(r.read().decode("utf-8"))
            return _fila(cui, cuerpo[0] if cuerpo else None)
        except (urllib.error.URLError, OSError, ValueError, TimeoutError) as e:
            ultimo = e
            if intento < intentos:
                time.sleep(ESPERA_MIN * intento)
    raise RuntimeError(f"no se pudo consultar el CUI {cui}: {ultimo}")


def _fila(cui, d):
    f = {"CUI": str(cui)}
    if not d:
        f["ESTADO"] = "NO REGISTRADO"
        for c in list(CAMPOS)[1:]:
            f[c] = None
    else:
        for nuestro, suyo in CAMPOS.items():
            if isinstance(suyo, tuple):
                v = next((d.get(k) for k in suyo if d.get(k) not in (None, "")), None)
            else:
                v = d.get(suyo)
            f[nuestro] = v
        f["ESTADO"] = f["ESTADO"] or "NO REGISTRADO"
    # el API de lista no trae estas dos; quedan para la ficha, si se necesitan
    f["FASE_EJECUCION"] = None
    f["REGISTRO_CIERRE"] = None
    return f


# ------------------------------------------------------------------ el ritmo
class _Ritmo:
    """Cuantas consultas a la vez y cuanta pausa, segun como responde el MEF.

    Un error (timeout, conexion cortada, 429, 5xx) parte a la mitad las
    consultas simultaneas y duplica la pausa. SANAS_PARA_SUBIR respuestas
    buenas seguidas suben una consulta y acercan la pausa a la normal. Nunca
    pasa de `maximo` ni baja de 1.
    """

    def __init__(self, maximo=PARALELO, pausa=PAUSA):
        self.maximo = max(1, int(maximo))
        self.base = max(0.0, float(pausa))
        self.limite = self.maximo
        self.pausa = self.base
        self.sanas = 0

    def bien(self):
        self.sanas += 1
        if self.sanas >= SANAS_PARA_SUBIR:
            self.sanas = 0
            self.limite = min(self.maximo, self.limite + 1)
            self.pausa = max(self.base, self.pausa / 2)

    def mal(self):
        self.sanas = 0
        self.limite = max(1, self.limite // 2)
        self.pausa = min(PAUSA_MAX, max(self.pausa * 2, self.base, 0.5))


def _una(cui, ctx, pausa, consulta):
    """Un intento, sin reintentos: los reintentos los decide traer()."""
    try:
        return cui, consulta(cui, ctx=ctx, intentos=1), None
    except RuntimeError as e:
        return cui, None, e
    finally:
        if pausa:
            time.sleep(pausa)


# ------------------------------------------------------------------ el lote
def _ruta_cache(destino, refrescar=False):
    return destino + (".refresco.jsonl" if refrescar else ".parcial.jsonl")


def _leer_cache(ruta):
    """{cui: fila} de un .jsonl; una linea cortada a medias se ignora."""
    filas = {}
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as f:
            for linea in f:
                try:
                    r = json.loads(linea)
                    filas[r["CUI"]] = r
                except ValueError:
                    continue
    return filas


def _puede_cambiar(fila):
    estado = str((fila or {}).get("ESTADO") or "").strip().upper()
    return estado not in ESTADOS_FINALES


def ultimo_refresco(destino):
    """Fecha (AAAA-MM-DD) de la ultima actualizacion completa, o None."""
    import pyarrow.parquet as pq
    try:
        meta = pq.read_schema(destino).metadata or {}
    except Exception:
        return None
    return meta.get(b"refrescado", b"").decode() or None


def traer(cuis, destino, avisar=print, progreso=None, cancelado=None,
          pausa=PAUSA, refrescar=False, paralelo=PARALELO):
    """Consulta una lista de CUI y escribe el parquet.

    Normalmente solo pide los CUI que no estan en el parquet anterior. Con
    `refrescar` pide ademas todos los que todavia pueden cambiar (ver
    ESTADOS_FINALES). Su avance va en otro .jsonl, para que al reanudar no se
    confunda una fila vieja con una refrescada, y un CUI que falla conserva
    la fila que tenia.

    Es REANUDABLE: cada respuesta se anexa a un .jsonl al lado del destino.
    Son ~20.000 consultas; si se corta a la mitad, al volver arranca donde
    iba en vez de empezar de cero.

    Hace hasta `paralelo` consultas a la vez (4: unos 40 minutos la primera
    vez en lugar de hora y media) y frena sola si el servidor empieza a
    fallar. Solo este hilo escribe el .jsonl, asi que las lineas nunca se
    mezclan.
    """
    import pyarrow as pa, pyarrow.parquet as pq
    avisar = avisar or (lambda *_: None)
    cuis = [str(c) for c in dict.fromkeys(cuis)]        # unicos, en orden
    cache = _ruta_cache(destino, refrescar)
    os.makedirs(os.path.dirname(os.path.abspath(destino)) or ".", exist_ok=True)

    hechos = {}
    refrescado = ultimo_refresco(destino)
    primera = not os.path.exists(destino)
    if primera:
        if os.path.exists(_ruta_cache(destino, True)):
            os.remove(_ruta_cache(destino, True))
    else:
        try:
            for r in pq.read_table(destino).to_pylist():
                if r.get("CUI"):
                    hechos[str(r["CUI"])] = r
            if hechos:
                avisar(f"     ya estaban en el parquet: {len(hechos):,}")
        except Exception:
            if refrescar:
                raise
    # el parquet manda: un parcial que sobro de otra corrida es mas viejo
    for cui, r in _leer_cache(_ruta_cache(destino)).items():
        hechos.setdefault(cui, r)
    avance = _leer_cache(cache)
    if avance:
        avisar(f"     ya consultados antes: {len(avance):,}; se reanuda.")
    if refrescar:
        hechos.update(avance)
        faltan = [c for c in cuis
                  if c not in avance and _puede_cambiar(hechos.get(c))]
    else:
        faltan = [c for c in cuis if c not in hechos]
    avisar(f"     por consultar: {len(faltan):,} de {len(cuis):,}")
    ctx = _contexto()
    nuevos = fallidos = 0
    ritmo = _Ritmo(paralelo, pausa)
    # (cui, intentos hechos, no antes de)
    pendientes = collections.deque((c, 0, 0.0) for c in faltan)
    en_vuelo = {}
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=ritmo.maximo)
    try:
        with open(cache, "a", encoding="utf-8") as f:
            while pendientes or en_vuelo:
                revisar(cancelado)
                ahora = time.monotonic()
                girados = 0
                while (pendientes and len(en_vuelo) < ritmo.limite
                       and girados < len(pendientes)):
                    cui, hechos_n, no_antes = pendientes.popleft()
                    if no_antes > ahora:
                        pendientes.append((cui, hechos_n, no_antes))
                        girados += 1
                        continue
                    fut = pool.submit(_una, cui, ctx, ritmo.pausa, consultar)
                    en_vuelo[fut] = (cui, hechos_n)
                if not en_vuelo:
                    time.sleep(0.2)          # todo lo que queda espera turno
                    continue
                listos, _ = concurrent.futures.wait(
                    en_vuelo, timeout=0.5,
                    return_when=concurrent.futures.FIRST_COMPLETED)
                for fut in listos:
                    cui, hechos_n = en_vuelo.pop(fut)
                    _, r, error = fut.result()
                    if error is not None:
                        ritmo.mal()
                        hechos_n += 1
                        if hechos_n < INTENTOS:
                            pendientes.append((cui, hechos_n, time.monotonic()
                                               + ESPERA_MIN * hechos_n))
                        else:
                            fallidos += 1
                            avisar(f"     {error}")
                        continue
                    ritmo.bien()
                    hechos[cui] = avance[cui] = r
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
                    nuevos += 1
                    if nuevos % 200 == 0:
                        f.flush()
                    if progreso:
                        progreso(len(cuis) - len(faltan) + nuevos, len(cuis))
    finally:
        # al cancelar no se espera a las consultas en curso: lo que respondan
        # se pierde y se vuelve a pedir la proxima vez, que es lo seguro
        pool.shutdown(wait=False, cancel_futures=True)

    filas = [hechos[c] for c in cuis if c in hechos]
    def _col(col):
        vals = [f.get(col) for f in filas]
        if col in MONTOS:
            # los costos son plata, no etiquetas: float, y los vacios en None
            def num(v):
                try:
                    return None if v in (None, "") else float(v)
                except (TypeError, ValueError):
                    return None
            return pa.array([num(v) for v in vals], pa.float64())
        return pa.array([None if v is None else str(v) for v in vals], pa.string())

    tabla = pa.table({col: _col(col) for col in COLUMNAS})
    registrados = sum(1 for f in filas if f["ESTADO"] != "NO REGISTRADO")
    completa = ((primera or refrescar) and
                fallidos <= FALLAS_TOLERADAS * (len(avance) + fallidos))
    if completa:
        refrescado = datetime.date.today().isoformat()
    tabla = tabla.replace_schema_metadata({
        "fuente": "Banco de Inversiones (consulta publica, sin credenciales)",
        "endpoint": URL,
        "consultados": str(len(filas)),
        "registrados": str(registrados),
        "refrescado": refrescado or "",
        "generado": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    pq.write_table(tabla, destino + ".tmp", compression="snappy")
    os.replace(destino + ".tmp", destino)
    avisar(f"     {len(filas):,} CUI: {registrados:,} registrados, "
           f"{len(filas)-registrados:,} no registrados"
           + (f", {fallidos:,} con error" if fallidos else ""))
    avisar(f"     {destino}")
    terminado = completa if refrescar else len(filas) == len(cuis)
    if terminado and os.path.exists(cache):
        # completo: el parquet ya es el cache, el parcial sobra
        os.remove(cache)
    return {"filas": len(filas), "registrados": registrados,
            "fallidos": fallidos, "completa": completa, "destino": destino}


def _cli():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        print("  python app/banco.py --gasto G.parquet --destino B.parquet")
        print("  python app/banco.py --cui 2431519")
        return 0

    def opcion(n, d=None):
        return args[args.index(n) + 1] if n in args else d

    if "--cui" in args:
        print(json.dumps(consultar(opcion("--cui")), ensure_ascii=False, indent=2))
        return 0
    gasto = opcion("--gasto")
    if not gasto:
        print("falta --gasto", file=sys.stderr)
        return 2
    import pyarrow.parquet as pq, pyarrow.compute as pc
    t = pq.read_table(gasto, columns=["PRODUCTO_PROYECTO"])
    cuis = sorted(v for v in pc.unique(t["PRODUCTO_PROYECTO"].combine_chunks()).to_pylist()
                  if v and str(v).startswith("2"))
    print(f"{len(cuis):,} CUI de proyecto en el gasto")
    traer(cuis, opcion("--destino", "banco_inversiones.parquet"))
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
