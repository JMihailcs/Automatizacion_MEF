#!/usr/bin/env python3
"""Empleo por distrito desde los censos, via REDATAM.

Por que el censo y no una encuesta: un censo cuenta a TODOS los hogares, asi
que puede hablar por distrito. La ENAHO es una muestra disenada para ser
representativa a nivel de region; expandir sus factores hasta el distrito
produce disparates. La tabla que se venia usando daba, para 2025, un 113 % de
la poblacion trabajando, y en 33 distritos mas ocupados que vecinos.

Hay DOS censos con modulo de empleo, no tres:

  2007  REDATAM viejo  censos1.inei.gob.pe/cgibin/RpWebEngine.exe/EasyList
        campos COLVAR / OUTENT / SELECT,  BASE=CPV2007
  2017  REDATAM nuevo  censos2017.inei.gob.pe/bininei/RpWebStats.exe/AreaList
        campos VARIABLE / OUTPUT / SELECTION,  BASE=CPV2017DI
  2025  NO TIENE modulo de empleo. Su base solo trae PET (edad para
        trabajar); el cuestionario publicado salta de idiomas a fecundidad.

No es una API: es un formulario que renderiza a un archivo temporal por
sesion. Se abre sesion, se manda el POST y se lee el temporal que indica el
iframe de la respuesta.
"""
import datetime, http.client, os, re, ssl, sys, urllib.parse, urllib.request
from html import unescape

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


class Censo:
    """Un censo y como se le pregunta."""

    def __init__(self, anio, host, ruta, base, campos, variables, seleccion,
                 nivel_distrito):
        self.anio = anio
        self.host = host
        self.ruta = ruta
        self.base = base
        self.campos = campos        # nombres de los campos del formulario
        self.variables = variables  # {clave nuestra: nombre en el censo}
        self.seleccion = seleccion  # el .sel de Cusco
        self.nivel_distrito = nivel_distrito

    @property
    def url(self):
        return f"{self.host}{self.ruta}"


CENSO_2007 = Censo(
    2007, "http://censos1.inei.gob.pe", "/cgibin/RpWebEngine.exe/EasyList",
    "CPV2007",
    campos={"variable": "COLVAR", "salida": "OUTENT", "seleccion": "SELECT",
            "accion": "/cgibin/RpWebEngine.exe/OutputEasyList"},
    variables={
        "trabajo": "Poblacio.P13TRABAJO",      # trabajó al menos 1 hora
        "categoria": "Poblacio.P18CATEG",      # se desempeñó como
        "tamano": "Poblacio.P19NTRABAJ",       # en su centro laboraron
    },
    seleccion="Cusco.sel", nivel_distrito="Distrito")

CENSO_2017 = Censo(
    2017, "https://censos2017.inei.gob.pe",
    "/bininei/RpWebStats.exe/AreaList", "CPV2017DI",
    campos={"variable": "VARIABLE", "salida": "OUTPUT",
            "seleccion": "SELECTION",
            "accion": "/bininei/RpWebStats.exe/AreaList?"},
    variables={
        "trabajo": "Poblacio.C5P16",
        "categoria": "Poblacio.C5P21",
        "tamano": "Poblacio.C5P22",
    },
    seleccion="sels\\Cusco.sel", nivel_distrito="Distrito")

TODOS = [CENSO_2007, CENSO_2017]


def _contexto():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _abrir(url, datos=None, cookies=None, ctx=None):
    cab = {"User-Agent": UA}
    if cookies:
        cab["Cookie"] = cookies
    if datos:
        cab["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=datos, headers=cab)
    with urllib.request.urlopen(req, timeout=120, context=ctx or _contexto()) as r:
        galleta = r.headers.get("Set-Cookie", "")
        return r.read(), galleta.split(";")[0] if galleta else cookies


def consultar(censo, clave, avisar=print):
    """Una tabla: esa variable por distrito, solo Cusco.

    Devuelve [(ubigeo, nombre, {categoria: conteo})].
    """
    avisar = avisar or (lambda *_: None)
    ctx = _contexto()
    # 1. abrir sesion pidiendo el formulario
    cuerpo, galleta = _abrir(
        f"{censo.url}?&BASE={censo.base}&ITEM=AREAPOB&MAIN=WebServerMain.inl",
        cookies=None, ctx=ctx)

    c = censo.campos
    datos = {
        "MAIN": "WebServerMain.inl", "BASE": censo.base,
        "CODIGO": "xxUsuarioxx", "ITEM": "AREAPOB",
        c["variable"]: censo.variables[clave],
        c["salida"]: censo.nivel_distrito,
        c["seleccion"]: censo.seleccion,
        "FORMAT": "HTML", "TOTCOL": "on",
        "INLINESELECTION": "", "Submit": "Ejecutar",
    }
    if censo.anio == 2017:          # el nuevo pide algunos campos mas
        datos.update({"LANG": "ESP", "MODE": "RUN", "WEIGHT": "",
                      "UNIVERSE": "", "FILTER": "", "TEXT_FILTER": "",
                      "inputTitle": f"{clave} {censo.anio}"})
    pagina, galleta = _abrir(censo.host + c["accion"],
                             urllib.parse.urlencode(datos).encode(),
                             cookies=galleta, ctx=ctx)
    texto = pagina.decode("latin1", "replace")

    # 2. el resultado vive en un temporal que anuncia el iframe
    marco = re.search(r'<i?frame[^>]*src="([^"]+)"', texto, re.I)
    if marco:
        destino = unescape(marco.group(1))
        if destino.startswith("/"):
            destino = censo.host + destino
        # El temporal de 2007 viene con un espacio en medio de la ruta y
        # urllib lo rechaza. Se codifica dejando en paz lo que ya es sintaxis
        # de URL, o se escaparian los ? y los & del propio enlace.
        destino = urllib.parse.quote(destino.strip(), safe=":/?&=%\\~.")
        pagina, _ = _abrir(destino, cookies=galleta, ctx=ctx)
        texto = pagina.decode("latin1", "replace")
    return _leer_tabla(texto)


def _leer_tabla(html):
    """Saca de la tabla de REDATAM las filas de distrito."""
    filas = []
    cabecera = None
    for fila in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S | re.I):
        celdas = [unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", x))).strip()
                  for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", fila,
                                      re.S | re.I)]
        celdas = [c for c in celdas if c != ""] or celdas
        if not celdas:
            continue
        if cabecera is None and any("digo" in c.lower() for c in celdas):
            cabecera = celdas
            continue
        if cabecera and re.fullmatch(r"\d{6}", celdas[0] or ""):
            ubigeo = celdas[0]
            nombre = _distrito(celdas[1] if len(celdas) > 1 else "")
            valores = {}
            for i, c in enumerate(celdas[2:], start=2):
                if i >= len(cabecera):
                    continue
                etiqueta = cabecera[i]
                if _es_total(etiqueta):
                    continue          # la columna de total se recalcula sola
                n = _numero(c)
                if n is not None:
                    valores[etiqueta] = n
            filas.append((ubigeo, nombre, valores))
    return filas


def _distrito(texto):
    """El nombre del distrito, de las dos formas en que lo escriben.

      2017  "Cusco, Cusco, distrito: Ccorca"
      2007  "Dpto. Cusco Prov. Cusco Dist. Ccorca"
    """
    t = (texto or "").strip()
    for marca in ("distrito:", "Dist."):
        if marca in t:
            return t.split(marca)[-1].strip()
    return t


def _es_total(etiqueta):
    """True si esa columna es un total y no una categoria.

    REDATAM los nombra distinto segun la version: `A1_T`, `Total`, `TOTAL`.
    Dejarlos entrar duplicaria los conteos al sumar.
    """
    e = (etiqueta or "").strip().upper()
    return e in ("TOTAL", "") or bool(re.fullmatch(r"A\d+_T", e))


def _numero(s):
    s = (s or "").replace(" ", "").replace("\xa0", "").replace(",", "")
    try:
        return int(s)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# La agrupacion de las categorias de ocupacion.
#
# NO se publica un corte "formal / informal". El censo no pregunta por
# beneficios laborales ni por registro de la empresa, que es lo que define la
# informalidad: cualquier corte de ese tipo seria una convencion nuestra, y
# este proyecto ya tuvo un indice inventado que nadie pudo reproducir.
#
# Lo que si se entrega es la agrupacion DESCRIPTIVA, que no afirma nada que el
# censo no haya preguntado. Quien investigue decide su propia definicion a
# partir de las categorias y del tamano del centro de trabajo, que van en la
# misma tabla.
# "Trabajador del hogar" va aparte: es empleo domestico en casa ajena y SE
# PAGA. Meterlo en "no remunerado" contaba como trabajo sin sueldo a 8 115
# personas en 2007 y 3 167 en 2017.
GRUPOS = {
    "trabajador del hogar": ("trabajador del hogar",),
    "independiente": ("independiente", "cuenta propia", "empleador", "patrono"),
    "no remunerado": ("familiar no remunerado", "negocio de un familiar"),
    "asalariado":    ("empleado", "obrero"),
}


def _normalizar(texto):
    """Quita la marca de genero y los acentos para poder comparar.

    Los dos censos escriben distinto la MISMA categoria: 2007 dice
    "Trabajador independiente o por cuenta propia" y 2017
    "Trabajador(a) independiente o por cuenta propia". Comparar en crudo
    mandaba a "otro" al 49 % de los ocupados de 2017.
    """
    t = (texto or "").lower()
    t = re.sub(r"\(a\)|\(as\)|\(o\)|\(os\)", "", t)
    for a, b in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u")):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t).strip()


def agrupar(categoria):
    """La categoria del censo, en uno de los cuatro grupos descriptivos."""
    c = _normalizar(categoria)
    for grupo, marcas in GRUPOS.items():
        if any(_normalizar(m) in c for m in marcas):
            return grupo
    return "otro"


# Sube cuando cambia lo que se escribe en la tabla: un archivo hecho con otras
# reglas se vuelve a generar en vez de reutilizarse.
REGLAS = "2"


def guardada(destino):
    """La tabla ya generada, si sirve. None si falta, esta rota o es vieja."""
    import pyarrow as pa, pyarrow.parquet as pq
    try:
        t = pq.read_table(destino)
    except (OSError, pa.ArrowException):
        return None
    if (t.schema.metadata or {}).get(b"reglas") != REGLAS.encode():
        return None
    return t if t.num_rows else None


def traer(destino, avisar=print, cancelado=None):
    """La tabla del censo, consultando al INEI solo si hace falta.

    Un censo cerrado no cambia: con tenerlo una vez alcanza. Y si el INEI no
    responde se devuelve None, para que las demas tablas salgan igual.
    """
    avisar = avisar or (lambda *_: None)
    t = guardada(destino)
    if t is not None:
        avisar("     ya estaba descargado; un censo cerrado no cambia.")
        return t
    try:
        return tabla(destino, avisar=avisar, cancelado=cancelado)
    except (OSError, http.client.HTTPException, SinDatos) as e:
        avisar(f"     se omite: el INEI no respondió bien ({e}). "
               "Se reintenta en la próxima corrida.")
        return None


class SinDatos(Exception):
    """El INEI respondio, pero sin la tabla que se pidio."""


def tabla(destino, avisar=print, cancelado=None):
    """Una fila por distrito, anio, dimension y categoria.

    Formato largo a proposito: asi el investigador agrupa como quiera sin
    tener que deshacer una agregacion que decidimos nosotros. La columna
    DIMENSION dice si esa fila desglosa por categoria de ocupacion o por
    tamano del centro de trabajo.
    """
    import pyarrow as pa, pyarrow.parquet as pq
    from cancelar import revisar
    avisar = avisar or (lambda *_: None)
    filas = []
    for c in TODOS:
        revisar(cancelado)
        avisar(f"     censo {c.anio}: consultando REDATAM...")
        ocupados = {}
        for ubigeo, _, v in consultar(c, "trabajo", avisar=None):
            # la categoria "si trabajo" se escribe distinto en cada censo
            ocupados[ubigeo] = next(
                (n for k, n in v.items() if k.lower().startswith(("sí", "si"))),
                None)
        if not ocupados or None in ocupados.values():
            raise SinDatos(f"censo {c.anio}: ocupados por distrito")
        revisar(cancelado)
        for dim, clave in (("categoria", "categoria"), ("tamano", "tamano")):
            respuesta = consultar(c, clave, avisar=None)
            # una respuesta a medias no se guarda: quedaria como definitiva
            if ({u for u, _, v in respuesta if v} != set(ocupados)):
                raise SinDatos(f"censo {c.anio}: {clave} por distrito")
            for ubigeo, nombre, valores in respuesta:
                for categoria, personas in valores.items():
                    filas.append((c.anio, ubigeo, nombre, dim, categoria,
                                  agrupar(categoria) if dim == "categoria"
                                  else "", personas,
                                  ocupados.get(ubigeo)))
            revisar(cancelado)
        n = len({f[1] for f in filas if f[0] == c.anio})
        avisar(f"     censo {c.anio}: {n} distritos, "
               f"{sum(ocupados.values()):,} ocupados")

    col = lambda i, t: pa.array([f[i] for f in filas], t)  # noqa: E731
    t = pa.table({
        "ANIO": col(0, pa.int64()), "UBIGEO": col(1, pa.string()),
        "DISTRITO": col(2, pa.string()), "DIMENSION": col(3, pa.string()),
        "CATEGORIA": col(4, pa.string()), "GRUPO": col(5, pa.string()),
        "PERSONAS": col(6, pa.int64()),
        "OCUPADOS_DISTRITO": col(7, pa.int64()),
    }).replace_schema_metadata({
        "que_es": "ocupados por distrito, anio y categoria, de los censos",
        "fuente": "INEI, Censos Nacionales 2007 y 2017 (REDATAM)",
        "por_que_censo": ("un censo cuenta a todos los hogares, asi que puede "
                          "hablar por distrito; la ENAHO es una muestra "
                          "representativa a nivel de region, y expandirla a "
                          "distritos da conteos que superan a la poblacion"),
        "sin_formalidad": ("no se publica un corte formal/informal: el censo "
                           "no pregunta por beneficios laborales ni registro "
                           "de la empresa, que es lo que lo define. GRUPO es "
                           "una agrupacion DESCRIPTIVA de las categorias"),
        "reglas": REGLAS,
        "generado": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    os.makedirs(os.path.dirname(os.path.abspath(destino)) or ".", exist_ok=True)
    pq.write_table(t, destino + ".tmp", compression="snappy")
    os.replace(destino + ".tmp", destino)
    avisar(f"     {t.num_rows:,} filas · {os.path.basename(destino)}")
    return t


def _cli():
    if sys.argv[1:2] == ["tabla"]:
        tabla(sys.argv[2] if len(sys.argv) > 2 else "censo_empleo.parquet")
        return 0
    anio = int(sys.argv[1]) if len(sys.argv) > 1 else 2017
    clave = sys.argv[2] if len(sys.argv) > 2 else "trabajo"
    censo = next(c for c in TODOS if c.anio == anio)
    filas = consultar(censo, clave)
    print(f"{len(filas)} distritos · censo {anio} · {clave}")
    for u, n, v in filas[:6]:
        print(f"  {u}  {n[:22]:<24} {v}")
    if filas:
        tot = {}
        for _, _, v in filas:
            for k, x in v.items():
                tot[k] = tot.get(k, 0) + x
        print("  TOTAL:", tot)
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
