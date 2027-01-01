#!/usr/bin/env python3
"""Empleo formal del MTPE: la planilla electronica, filtrada a Cusco.

La fuente es el conjunto oficial «Puestos de trabajo registrados en el sector
formal asalariado privado» de la Plataforma Nacional de Datos Abiertos
(datosabiertos.gob.pe). Publica UN CSV POR MES, de enero de 2020 en adelante,
con el esquema completo: los dos identificadores anonimos separados
(`UUID_TRABAJADOR` y `UUID_EMPRESA`) y `TIPO_CONTRATO`. Medido el 2026-12-30
contra 12 meses de la tabla del informe: mismas filas, mismos trabajadores y mismas
empresas (ver PLAN.md §36.2).

Lo que hay que saber antes de tocarlo:

  - Cada mes pesa 1,1 a 1,9 GB y trae TODO el pais. De eso, Cusco es menos
    del 2 %. Por eso el CSV se baja a `crudos/`, se filtra en bloques (nunca
    entero en memoria), queda un parquet chico del mes en `mtpe_meses/` y el
    CSV se borra en el acto.
  - El servidor corta la conexion a mitad de la transferencia, y un CSV
    truncado NO da error: da menos filas. La descarga es la de
    descargar.bajar: reanudable con Range y verificada contra
    Content-Length.
  - ACTUALIZAR solo baja los meses nuevos o los que el MTPE republico (otro
    ETag o tamanio). Los demas salen del parquet de cada mes, o del archivo
    final si ese cache se borro.
  - Un mes que ya estaba en el archivo y el portal deja de listar se conserva
    y se nombra en el resumen. Un recurso que no se reconoce tambien se nombra.
  - El archivo final se escribe al final de todo, atomico (.tmp y
    os.replace). Si algo falla o se cancela antes, el anterior queda intacto
    y los meses ya procesados se conservan para la proxima vez.
  - El esquema es el de la tabla que usa el informe: las 16 columnas del
    MTPE, como texto, mas periodo_mes, año y mesnumero. Si el MTPE cambia
    sus columnas, se aborta en vez de escribir algo distinto.
  - Son filas por trabajador. Este archivo vive solo en la carpeta de quien
    lo descarga: nunca se sube al repositorio, ni como prueba.
"""
import csv, datetime, http.client, io, json, os, re, ssl, sys, urllib.error
import urllib.parse

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import descargar, rutas, tema  # noqa: E402
from cancelar import revisar  # noqa: E402

CONJUNTO = ("puestos-de-trabajo-registrados-en-el-sector-formal-asalariado-"
            "privado-periodo-primer-0")
SERVIDOR = "www.datosabiertos.gob.pe"
PAGINA = f"https://{SERVIDOR}/dataset/{CONJUNTO}"
# La plataforma responde la API de CKAN: la lista de recursos sale de aca y
# no de leer el HTML de la pagina.
API = f"https://{SERVIDOR}/api/3/action/package_show?id={CONJUNTO}"
FUENTE = "el MTPE"

ARCHIVO = "ultimo empleo formal.parquet"
DEPARTAMENTO = "CUSCO"

# El conjunto trae tambien un diccionario (xlsx) y metadatos (docx).
DOCUMENTOS = (".xlsx", ".docx")

# "Empleo en el sector formal privado - 202001 [Ministerio de ...]"
RECURSO = re.compile(r"Empleo en el sector formal privado - (\d{4})(\d{2})\b")

COLUMNAS_FUENTE = [
    "FECHA_PROCESAMIENTO", "UUID_TRABAJADOR", "UUID_EMPRESA", "MES", "SEXO",
    "RANGO_EDAD", "NIVEL_EDUCATIVO", "TIPO_CONTRATO", "REGIMEN_LABORAL",
    "REGIMEN_SALUD", "REGIMEN_PENSION", "GRUPO_OCUPACION", "SECTOR_ECONOMICO",
    "TAMAÑO_EMPRESA", "DEPARTAMENTO", "REMUNERACION",
]
# Las tres que agrego quien armo la tabla del informe. Se calculan de MES.
COLUMNAS = COLUMNAS_FUENTE + ["periodo_mes", "año", "mesnumero"]

BLOQUE = 16 << 20      # bytes del CSV por bloque leido
# Registros con otro numero de campos que se dejan fuera antes de dar el
# archivo por dañado (2024-06 trae uno entre 4 millones).
MALFORMADOS_MAX = 100


def destino(carpeta):
    return os.path.join(carpeta, ARCHIVO)


def carpeta_meses(final):
    """Cache de un parquet chico por mes, al lado del archivo final.

    Igual que los `anios/` del MEF: lo ya procesado no se vuelve a bajar.
    """
    return os.path.join(os.path.dirname(os.path.abspath(final)), "mtpe_meses")


def explicar(e):
    """Una falla de red o de disco, en algo que se pueda accionar."""
    if isinstance(e, urllib.error.HTTPError):
        return (f"La Plataforma de Datos Abiertos respondió {e.code} "
                f"({e.reason}). Puede estar en mantenimiento: volver a "
                f"intentar más tarde. Lo ya procesado se conserva.")
    if isinstance(e, (urllib.error.URLError, http.client.HTTPException,
                      TimeoutError, ConnectionError, ssl.SSLError)):
        motivo = getattr(e, "reason", e)
        return (f"No se pudo conectar con {SERVIDOR} ({motivo}). Revisa la "
                f"conexión a internet. Si desde otra red sí funciona, hay "
                f"que pedir que habiliten {SERVIDOR} por el puerto 443. Lo ya "
                f"procesado se conserva: el botón sigue desde ahí.")
    if isinstance(e, OSError):
        return (f"No se pudo leer o escribir un archivo en este equipo ({e}). "
                f"Revisa que haya espacio en el disco, que la carpeta de "
                f"salida permita escribir y que ningún otro programa tenga "
                f"abierto el archivo. Lo ya procesado se conserva.")
    return str(e)


# --------------------------------------------------------------- la fuente
def meses_publicados(abrir=None):
    """(meses, no_reconocidos) de lo que lista el portal.

    meses: [{'mes': 'AAAAMM', 'url': ...}] de los CSV, en orden.
    no_reconocidos: nombres de los recursos que no son ni un CSV mensual ni
    la documentacion del conjunto.
    """
    abrir = abrir or descargar._abrir
    with abrir(API) as r:
        crudo = r.read()
    try:
        datos = json.loads(crudo.decode("utf-8"))
        res = datos["result"]
        res = res[0] if isinstance(res, list) else res
        recursos = res["resources"]
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise RuntimeError(
            f"La Plataforma de Datos Abiertos no devolvió la lista de "
            f"archivos del MTPE ({type(e).__name__}). Revisar la página del "
            f"conjunto: {PAGINA}") from None
    por_mes, no_reconocidos = {}, []
    for r in recursos:
        nombre = r.get("name") or ""
        m = RECURSO.search(nombre)
        url = r.get("url") or ""
        if m and url.lower().endswith(".csv") and 1 <= int(m.group(2)) <= 12:
            por_mes[m.group(1) + m.group(2)] = url
        elif m or not url.lower().endswith(DOCUMENTOS):
            no_reconocidos.append(
                nombre or os.path.basename(urllib.parse.unquote(url))
                or "(sin nombre)")
    if not por_mes:
        raise RuntimeError(
            f"La página del conjunto del MTPE ya no lista ningún CSV mensual. "
            f"Puede que lo hayan reemplazado por otro: revisar {PAGINA}")
    return ([{"mes": k, "url": por_mes[k]} for k in sorted(por_mes)],
            no_reconocidos)


def _consultar(item, avisar=None, cancelado=None):
    return descargar.cabecera_remota(
        os.path.basename(urllib.parse.unquote(item["url"])), avisar=avisar,
        cancelado=cancelado, url=item["url"], fuente=FUENTE)


def _huella(info):
    return {"etag": info.get("etag") or "", "bytes": int(info.get("bytes") or 0),
            "modificado": info.get("modificado") or ""}


def _misma(a, b):
    """Mismo archivo del MTPE: mismo ETag y mismo tamanio. Sin ETag, no se sabe."""
    return bool(a and b and a.get("etag")) and (
        a.get("etag") == b.get("etag") and a.get("bytes") == b.get("bytes"))


# ------------------------------------------------------------ leer un mes
def _cabecera_csv(ruta):
    # Solo la primera linea, en binario: en modo texto se decodificaria un
    # bloque entero, y un byte malo en una fila tumbaria la cabecera.
    with open(ruta, "rb") as f:
        linea = f.readline(1 << 16)
    return (linea.decode("utf-8-sig", errors="replace")
            .rstrip("\r\n").split(";"))


def _filas_fisicas(ruta, cancelado=None):
    """Lineas con datos del CSV, sin la cabecera y sin interpretar comillas."""
    n = 0
    with open(ruta, "rb") as f:
        while lineas := f.readlines(BLOQUE):
            revisar(cancelado)
            n += sum(1 for x in lineas if x.strip(b"\r\n"))
    return n - 1


def leer_mes(ruta_csv, mes, cancelado=None):
    """Las filas de Cusco del CSV de un mes, con las columnas del informe.

    Devuelve (tabla, filas_del_pais, malformados). Lee por bloques: el CSV
    entero no pasa nunca por la memoria.

    Un registro con otro numero de campos (en 2024-06 el MTPE publico uno con
    14 en vez de 16: le faltan el tamaño de empresa y el departamento) no se
    puede ubicar en sus columnas. Se deja fuera, como en la tabla del equipo
    (2024-06 coincide con ella fila por fila asi), si su texto no dice CUSCO.
    Si lo dice, si abarca varias lineas (una comilla sin cerrar se traga las
    filas siguientes) o si son mas de MALFORMADOS_MAX, el archivo no es
    confiable y no se escribe nada. Tampoco si las filas leidas no son tantas
    como las lineas del archivo, o si no queda ninguna de Cusco. El texto de
    un registro nunca se muestra: son datos de personas.
    """
    import pyarrow as pa, pyarrow.csv as pcsv, pyarrow.compute as pc

    cab = _cabecera_csv(ruta_csv)
    if cab != COLUMNAS_FUENTE:
        faltan = [c for c in COLUMNAS_FUENTE if c not in cab]
        sobran = [c for c in cab if c not in COLUMNAS_FUENTE]
        raise RuntimeError(
            f"ABORTA: el MTPE cambió las columnas del CSV de {mes}.\n"
            f"  esperadas: {len(COLUMNAS_FUENTE)}, recibidas: {len(cab)}\n"
            f"  faltan: {faltan or 'ninguna'}\n"
            f"  sobran: {sobran or 'ninguna'}\n"
            f"No se escribe nada: la tabla del informe tiene que seguir "
            f"teniendo las mismas columnas.")

    texto = pa.string()
    esquema = pa.schema([(c, texto) for c in COLUMNAS_FUENTE])
    partes, del_pais = [], 0
    malformados, motivo = [0], []
    comillas = (f"El CSV de {mes} tiene comillas sin cerrar que juntan varias "
                f"filas en una. No se escribe nada. Si se repite al volver a "
                f"intentar, el MTPE publicó un archivo dañado.")

    def malformado(fila):
        if "\n" in fila.text or "\r" in fila.text:
            motivo.append(comillas)
            return "error"
        if DEPARTAMENTO in fila.text:
            motivo.append(
                f"El CSV de {mes} tiene un registro mal formado "
                f"({fila.actual_columns} campos en vez de "
                f"{fila.expected_columns}) que dice {DEPARTAMENTO}: no se "
                f"puede ubicar en sus columnas. No se escribe nada.")
            return "error"
        malformados[0] += 1
        if malformados[0] > MALFORMADOS_MAX:
            motivo.append(
                f"El CSV de {mes} tiene más de {MALFORMADOS_MAX} registros "
                f"mal formados. No se escribe nada. Si se repite al volver a "
                f"intentar, el MTPE publicó un archivo dañado.")
            return "error"
        return "skip"

    try:
        # El archivo lo abre y lo cierra este `with`: en Windows, un CSV que
        # el lector todavia tiene abierto no se puede borrar despues.
        with open(ruta_csv, "rb") as f:
            lector = pcsv.open_csv(
                f,
                read_options=pcsv.ReadOptions(block_size=BLOQUE,
                                              encoding="utf8"),
                parse_options=pcsv.ParseOptions(
                    delimiter=";", invalid_row_handler=malformado),
                convert_options=pcsv.ConvertOptions(
                    column_types={c: texto for c in COLUMNAS_FUENTE},
                    strings_can_be_null=False))
            for lote in lector:
                revisar(cancelado)
                del_pais += lote.num_rows
                filtro = pc.equal(lote.column("DEPARTAMENTO"), DEPARTAMENTO)
                cusco = lote.filter(filtro)
                if cusco.num_rows:
                    partes.append(cusco)
            del lector
    except (pa.ArrowInvalid, UnicodeDecodeError):
        # El mensaje de pyarrow copia la fila que fallo, y esas filas son de
        # personas: no se muestra.
        if motivo:
            raise RuntimeError(motivo[0]) from None
        raise RuntimeError(
            f"El CSV de {mes} tiene una fila que no se puede leer. No se "
            f"escribe nada. Si se repite al volver a intentar, el MTPE "
            f"publicó un archivo dañado.") from None

    if del_pais + malformados[0] != _filas_fisicas(ruta_csv, cancelado):
        raise RuntimeError(comillas)

    t = pa.Table.from_batches(partes, schema=esquema)
    if not t.num_rows:
        raise RuntimeError(
            f"El CSV de {mes} no trae ninguna fila de {DEPARTAMENTO}: está "
            f"dañado o el MTPE cambió cómo escribe el departamento. No se "
            f"escribe nada.")
    distintos = [m for m in pc.unique(t["MES"]).to_pylist() if m != mes]
    if distintos:
        raise RuntimeError(
            f"ABORTA: el CSV de {mes} trae filas de otros meses "
            f"({', '.join(sorted(distintos)[:4])}). No se escribe nada.")

    # Como la tabla del informe: sin remuneracion es nulo, no texto vacio.
    rem = t["REMUNERACION"]
    t = t.set_column(t.schema.get_field_index("REMUNERACION"), "REMUNERACION",
                     pc.if_else(pc.equal(rem, ""), pa.scalar(None, texto), rem))
    n = t.num_rows
    anio, num = mes[:4], mes[4:]
    t = t.append_column("periodo_mes", pa.array([f"{anio}-{num}"] * n, texto))
    t = t.append_column("año", pa.array([anio] * n, texto))
    t = t.append_column("mesnumero", pa.array([num] * n, texto))
    return t, del_pais, malformados[0]


# ------------------------------------------------------------ cache por mes
def _cache(final, mes):
    return os.path.join(carpeta_meses(final), f"{mes}.parquet")


def _leer_huella(ruta, clave):
    """El JSON guardado en los metadatos del parquet bajo `clave`, o None."""
    if not os.path.exists(ruta):
        return None
    try:
        import pyarrow.parquet as pq
        md = pq.ParquetFile(ruta).schema_arrow.metadata or {}
        crudo = md.get(clave.encode())
        return json.loads(crudo.decode()) if crudo else None
    except PermissionError:
        raise
    except Exception:
        return None


def huellas_del_final(final):
    """{mes: huella} con que se armo el archivo final, o {}."""
    return _leer_huella(final, "mtpe_meses") or {}


def _escribir_cache(tabla, ruta, huella):
    import pyarrow.parquet as pq
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    md = dict(tabla.schema.metadata or {})
    md[b"mtpe_mes"] = json.dumps(huella).encode()
    pq.write_table(tabla.replace_schema_metadata(md), ruta + ".tmp",
                   compression="snappy")
    os.replace(ruta + ".tmp", ruta)


def _borrar(*rutas_):
    for r in rutas_:
        try:
            os.remove(r)
        except OSError:
            pass


def _borrar_csv(crudos, salvo=None):
    """Borra los CSV del MTPE que hayan quedado en crudos/, salvo `salvo`.

    Un mes son casi 2 GB: en disco queda a lo sumo el que se esta bajando.
    """
    if not os.path.isdir(crudos):
        return
    for n in os.listdir(crudos):
        if n.startswith("mtpe_") and (n.endswith(".csv")
                                      or n.endswith(".csv.meta.json")):
            if salvo and n.startswith(os.path.basename(salvo)):
                continue
            _borrar(os.path.join(crudos, n))


# ------------------------------------------- la tabla que ya estaba en la carpeta
# La carpeta puede traer un «ultimo empleo formal.parquet» que esta app no
# escribio: el que armo el equipo (2020-01 a 2025-02). Sus meses no tienen
# ETag guardado, pero NO se tiran ni se vuelven a bajar: cada uno se reutiliza
# si pasa estas pruebas, y solo se baja si no las pasa.
#
#   1. el archivo tiene las 19 columnas del informe, todas texto;
#   2. ese mes tiene filas, todas de CUSCO y con ese MES;
#   3. su FECHA_PROCESAMIENTO es una sola, y es la MISMA que trae la primera
#      fila del CSV que publica hoy el MTPE para ese mes. Para saberlo basta
#      pedir los primeros 16 KB del CSV (Range), no el archivo entero.
#
# La fecha de procesamiento es la del corte de la planilla con que el MTPE
# armo el archivo: si republica el mes con otro corte, cambia y el mes se baja.
# Comprobado contra los CSV oficiales en 12 meses repartidos de la tabla del
# equipo: mismas filas, trabajadores, empresas y columnas (PLAN.md §36).
CABEZA = 16 << 10


def fecha_publicada(url, abrir=None, cancelado=None, intentos=4):
    """(FECHA_PROCESAMIENTO, MES) de la primera fila del CSV publicado, o None.

    Lee solo los primeros KB. No devuelve nada mas de esa fila: trae
    identificadores de personas. None es que el CSV no tiene ese esquema; una
    falla de red se reintenta y, si sigue, se lanza.
    """
    abrir = abrir or descargar._abrir
    for intento in range(1, intentos + 1):
        try:
            with abrir(url, {"Range": f"bytes=0-{CABEZA - 1}"}) as r:
                crudo = r.read(CABEZA)
            lineas = crudo.decode("utf-8", errors="replace") \
                          .lstrip("\ufeff").split("\n")
            if len(lineas) < 3:      # hace falta la segunda linea COMPLETA
                raise ConnectionError("la respuesta llegó cortada")
            break
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, OSError, http.client.HTTPException):
            if intento == intentos:
                raise
            descargar._dormir(descargar.ESPERA_MIN * intento, cancelado)
    # Con el modulo csv y no con split: hay campos entre comillas que llevan
    # un «;» adentro (2024-08, por ejemplo).
    filas = list(csv.reader(io.StringIO(lineas[0] + "\n" + lineas[1] + "\n"),
                            delimiter=";"))
    if len(filas) != 2:
        return None
    cab, fila = filas
    if cab != COLUMNAS_FUENTE or len(fila) != len(cab):
        return None
    return (fila[cab.index("FECHA_PROCESAMIENTO")], fila[cab.index("MES")])


def _leer_tabla(final, **que):
    """Lo pedido del archivo de la carpeta si pasa la prueba 1; si no, None."""
    import pyarrow as pa, pyarrow.parquet as pq
    try:
        esquema = pq.ParquetFile(final).schema_arrow
        if esquema.names != COLUMNAS or any(
                f.type != pa.string() for f in esquema):
            return None
        return pq.read_table(final, **que)
    except PermissionError:
        raise
    except Exception:
        return None


def _mes_de_la_tabla(final, mes):
    """Las filas de ese mes en el archivo de la carpeta, si pasa las pruebas
    1 y 2; si no, None."""
    import pyarrow.compute as pc
    t = _leer_tabla(final, filters=[("MES", "=", mes)])
    if t is None or not t.num_rows:
        return None
    if set(pc.unique(t["DEPARTAMENTO"]).to_pylist()) != {DEPARTAMENTO} or \
            set(pc.unique(t["MES"]).to_pylist()) != {mes}:
        return None
    return t.replace_schema_metadata(None)


def _meses_sin_listar(final, listados):
    """Los meses validos del archivo de la carpeta que el portal no lista."""
    import pyarrow.compute as pc
    if not os.path.exists(final):
        return []
    t = _leer_tabla(final, columns=["MES"])
    if t is None:
        return []
    return sorted(m for m in pc.unique(t["MES"]).to_pylist()
                  if m and m not in listados
                  and re.fullmatch(r"\d{6}", m)
                  and _mes_de_la_tabla(final, m) is not None)


def procesar_mes(item, info, final, avisar=print, progreso=None,
                 cancelado=None, fase=None):
    """Deja el parquet de Cusco de ese mes en el cache.

    Devuelve (ruta, como, huella). La huella es la de lo que quedo guardado:
    antes de bajar se vuelve a consultar, porque `info` puede tener horas.

    `como` es 'cache', 'final' (sacado del archivo final que armo esta app),
    'previo' (del archivo que ya estaba en la carpeta, ver arriba) o
    'descargado'.

    `fase(nombre)`: antes de cada paso ('cache', 'final', 'previo',
    'descargando', 'procesando'), para que quien llama pueda mostrar el
    avance general sin tener que adivinar en que paso esta.
    """
    import pyarrow.parquet as pq, pyarrow.compute as pc
    avisar = avisar or (lambda *_: None)
    fase = fase or (lambda *_: None)
    mes = item["mes"]
    huella = _huella(info)
    cache = _cache(final, mes)

    if _misma(_leer_huella(cache, "mtpe_mes"), huella):
        fase("cache")
        return cache, "cache", huella
    if _misma(huellas_del_final(final).get(mes), huella):
        fase("final")
        t = pq.read_table(final, filters=[("MES", "=", mes)])
        _escribir_cache(t.replace_schema_metadata(None), cache, huella)
        return cache, "final", huella
    if os.path.exists(final) and mes not in huellas_del_final(final):
        previo = _mes_de_la_tabla(final, mes)
        fechas = ([] if previo is None else
                  pc.unique(previo["FECHA_PROCESAMIENTO"]).to_pylist())
        if len(fechas) == 1 and fechas[0] and fecha_publicada(
                item["url"], cancelado=cancelado) == (fechas[0], mes):
            fase("previo")
            _escribir_cache(previo, cache, dict(huella, origen="previo"))
            avisar(f"  {mes}: se reutiliza el de la tabla que ya estaba "
                   f"(misma fecha de procesamiento que publica el MTPE).")
            return cache, "previo", huella

    fase("descargando")
    crudos = rutas.carpeta_crudos(final)
    ruta_csv = os.path.join(crudos, f"mtpe_{mes}.csv")
    _borrar_csv(crudos, salvo=ruta_csv)
    info = _consultar(item, avisar, cancelado)
    huella = _huella(info)
    if descargar.ya_esta_al_dia(ruta_csv, info):
        avisar(f"  {mes}: el CSV ya está en disco y es esa versión.")
    else:
        avisar(f"  {mes}: descargando {tema.miles(info['bytes'] / 1e6)} MB...")
        descargar.bajar(info, ruta_csv, avisar=avisar, progreso=progreso,
                        cancelado=cancelado)
    fase("procesando")
    try:
        tabla, del_pais, malformados = leer_mes(ruta_csv, mes, cancelado)
    except RuntimeError:
        _borrar(ruta_csv, ruta_csv + ".meta.json")
        raise
    _escribir_cache(tabla, cache, huella)
    _borrar(ruta_csv, ruta_csv + ".meta.json")
    avisar(f"  {mes}: {tema.miles(tabla.num_rows)} filas de Cusco de "
           f"{tema.miles(del_pais)} del país."
           + (f" {malformados} registro(s) mal formado(s) sin {DEPARTAMENTO} "
              f"quedaron fuera, como en la tabla del equipo."
              if malformados else ""))
    return cache, "descargado", huella


# Pesos del avance general, en segundos aproximados: un mes reutilizado
# (cache, del archivo final o de la tabla que ya estaba) tarda unos pocos
# segundos; uno que se descarga tarda segun su tamanio. Medido: un CSV de
# 1,7 GB toma entre 12 y 20 minutos. No hace falta medir tiempos exactos,
# solo que un mes no cuente como el otro.
PESO_REUTILIZADO = 2.5
SEG_POR_MB_DESCARGA = 0.6      # 1700 MB * 0.6 = 1020 s =~ 17 min


def _peso_descarga(bytes_):
    return max(PESO_REUTILIZADO, (bytes_ or 0) / 1e6 * SEG_POR_MB_DESCARGA)


def _meses_presentes(final):
    """Los valores distintos de MES en el archivo final, leyendo SOLO esa
    columna: barato, y de sobra para clasificar pesos (ver _peso_mes_inicial).
    Vacio si el archivo no tiene el esquema que procesar_mes reutiliza.

    _mes_de_la_tabla lee las 19 columnas y valida DEPARTAMENTO y MES fila por
    fila; llamarla una vez por mes para solo estimar un peso tardaba, medido
    sobre la tabla real de 62 meses, unos 0,6 s cada vez (unos 40 s en total,
    sin ningun texto de avance mientras tanto). Si un mes resulta no ser
    valido de verdad, procesar_mes lo nota al procesarlo y `obtener` reestima
    su peso entonces (ver el llamado a fase() mas abajo).
    """
    import pyarrow.compute as pc
    if not os.path.exists(final):
        return set()
    t = _leer_tabla(final, columns=["MES"])
    return set() if t is None else set(pc.unique(t["MES"]).to_pylist())


def _peso_mes_inicial(mes, huella, previas, final, meses_presentes):
    """Peso esperado de un mes ANTES de procesarlo, solo con lo que ya se
    sabe localmente (sin salir de nuevo a la red): si su huella ya coincide
    con la del cache o la del archivo anterior, o si el mes esta en la tabla
    que ya estaba en la carpeta (el caso 'previo' de procesar_mes, que
    todavia no se comprobo contra la fecha que publica hoy el MTPE), se
    espera que se reutilice; si no, se espera que se descargue, con el
    tamanio real que ya se consulto (Content-Length del HEAD).

    `huella` es la de `mes` ya consultada (o None si el portal no lo lista).
    `previas` es huellas_del_final(final): si no trae metadata por mes (la
    tabla del equipo, por ejemplo), sale {} y no decide nada por si sola; el
    tercer caso cubre igual ese mes por estar presente en la tabla (segun
    _meses_presentes, no segun la validacion completa de _mes_de_la_tabla).

    Si la suposicion de reutilizable falla (la fecha no coincidio y hace
    falta bajarlo, o el mes presente no era valido), `obtener` reestima el
    peso de ese mes cuando pasa; el clamp de `general` evita que eso haga
    retroceder la barra.
    """
    if huella and _misma(_leer_huella(_cache(final, mes), "mtpe_mes"), huella):
        return PESO_REUTILIZADO
    if huella and _misma(previas.get(mes), huella):
        return PESO_REUTILIZADO
    if mes not in previas and mes in meses_presentes:
        return PESO_REUTILIZADO
    return _peso_descarga(huella.get("bytes") if huella else 0)


# --------------------------------------------------------------- el todo
def obtener(carpeta, avisar=print, progreso=None, cancelado=None, en_mes=None,
           general=None):
    """Deja en `carpeta` la tabla de empleo formal de Cusco, al dia.

    progreso(hechos, total): bytes del CSV que se esta bajando.
    en_mes(i, n, 'AAAAMM'): antes de cada mes, para mostrar por donde va.
    general(fraccion, texto): avance GENERAL de toda la corrida, 0..1 y nunca
    hacia atras; fraccion es None mientras no se puede medir (barra
    indeterminada). Un mes que se reutiliza no avanza lo mismo que uno que se
    descarga (ver PESO_REUTILIZADO y _peso_descarga). `texto` ya viene listo
    para mostrar (la fase y el detalle), sin el prefijo "MTPE ·".
    Devuelve un resumen. Si algo falla, el archivo anterior queda intacto.
    """
    import pyarrow as pa, pyarrow.parquet as pq
    import procesar
    avisar = avisar or (lambda *_: None)
    general_cruda = general or (lambda *_: None)
    # El peso de un mes se reestima si la suposicion inicial (reutilizable,
    # por estar en la tabla previa) no se confirma: eso puede achicar la
    # fraccion que DARIA el nuevo peso total. El clamp evita que la barra
    # retroceda pase lo que pase adentro: nunca entrega menos de lo ya
    # mostrado, solo se detiene hasta que el avance de verdad la supera.
    ultimo_frac = [0.0]

    def general(frac, texto):
        if frac is not None:
            frac = max(frac, ultimo_frac[0])
            ultimo_frac[0] = frac
        general_cruda(frac, texto)

    final = destino(carpeta)
    os.makedirs(carpeta, exist_ok=True)

    avisar(f"Consultando qué publica {FUENTE} en {SERVIDOR}...")
    general(None, "consultando qué publica el MTPE…")
    meses, no_reconocidos = meses_publicados()
    n_meses = len(meses)
    avisar(f"  {n_meses} meses publicados: {meses[0]['mes']} a "
           f"{meses[-1]['mes']}.")
    if no_reconocidos:
        avisar(f"  AVISO: recurso(s) del portal que no se reconocen y no se "
               f"usan: {'; '.join(no_reconocidos)}.")

    infos = []
    for i, item in enumerate(meses, 1):
        revisar(cancelado)
        general(None, f"consultando mes {i} de {n_meses}")
        infos.append(_consultar(item, avisar, cancelado))
    huellas = {it["mes"]: _huella(i) for it, i in zip(meses, infos)}

    previas = huellas_del_final(final)
    sin_listar = _meses_sin_listar(final, huellas)
    todos = sorted([*huellas, *sin_listar])
    resumen = {"archivo": final, "meses": len(todos), "primero": todos[0],
               "ultimo": todos[-1], "sin_listar": sin_listar,
               "no_reconocidos": no_reconocidos}
    if sin_listar:
        avisar(f"  AVISO: el portal ya no lista {', '.join(sin_listar)}; se "
               f"conservan los del archivo que ya estaba.")
    if os.path.exists(final) and all(
            _misma(previas.get(m), huellas[m]) for m in huellas):
        avisar(f"{ARCHIVO} ya tiene esos {len(huellas)} meses, sin cambios: "
               f"no hace falta bajar nada.")
        general(1.0, "al día: no hace falta bajar nada")
        import actualizado
        actualizado.marcar(final)
        return dict(resumen, filas=pq.read_metadata(final).num_rows,
                    descargados=0, previos=0, al_dia=True)

    caches, descargados, previos = {}, 0, 0
    for mes in sin_listar:
        caches[mes] = _cache(final, mes)
        huella = previas.get(mes) or {}
        _escribir_cache(_mes_de_la_tabla(final, mes), caches[mes], huella)
        if huella:
            huellas[mes] = huella

    # Pesos de cada mes, calculados ANTES de procesar (ver _peso_mes_inicial).
    meses_presentes = _meses_presentes(final)
    pesos = {mes: _peso_mes_inicial(mes, huellas.get(mes), previas, final,
                                    meses_presentes)
             for mes in todos}
    peso_total = [sum(pesos.values()) + 1.0]   # +1: unir el archivo final
    peso_hecho = [sum(pesos[m] for m in sin_listar)]

    def avanzar(mes, frac_mes, texto):
        frac = (peso_hecho[0] + pesos[mes] * frac_mes) / peso_total[0]
        general(min(frac, 0.999), texto)

    for i, (item, info) in enumerate(zip(meses, infos), 1):
        revisar(cancelado)
        if en_mes:
            en_mes(i, len(meses), item["mes"])
        mes = item["mes"]
        etiqueta = f"{mes[:4]}-{mes[4:]} ({i} de {n_meses})"

        def fase(nombre, _mes=mes, _etiqueta=etiqueta, _info=info):
            if nombre in ("cache", "final", "previo"):
                avanzar(_mes, 1.0, f"reutilizando {_etiqueta}")
            elif nombre == "descargando":
                if pesos[_mes] == PESO_REUTILIZADO:
                    # se esperaba reutilizar (estaba en la tabla previa) y
                    # la fecha no coincidio: pesa como una descarga real.
                    nuevo = _peso_descarga(_info.get("bytes"))
                    peso_total[0] += nuevo - pesos[_mes]
                    pesos[_mes] = nuevo
                avanzar(_mes, 0.0, f"descargando {_etiqueta}")
            elif nombre == "procesando":
                avanzar(_mes, 1.0, f"procesando {_etiqueta}")

        def avance_bytes(hecho, total, _mes=mes, _etiqueta=etiqueta):
            hecho, total = int(hecho), int(total)
            frac_mes = hecho / max(total, 1)
            avanzar(_mes, frac_mes,
                   f"descargando {_etiqueta} · {tema.miles(hecho/1e6)} de "
                   f"{tema.miles(total/1e6)} MB · {int(100 * frac_mes)} %")
            if progreso:
                progreso(hecho, total)

        caches[mes], como, huellas[mes] = procesar_mes(
            item, info, final, avisar, avance_bytes, cancelado, fase=fase)
        descargados += como == "descargado"
        previos += como == "previo"
        peso_hecho[0] += pesos[mes]

    revisar(cancelado)
    columnas = pa.schema([(c, pa.string()) for c in COLUMNAS])
    esquema = columnas.with_metadata({
        "que_es": "empleo formal asalariado privado de Cusco, un trabajador "
                  "en un mes (planilla electronica del MTPE)",
        "fuente": PAGINA,
        "empleo": "DISTINCTCOUNT(UUID_TRABAJADOR) por mes, no el conteo de "
                  "filas",
        "mtpe_meses": json.dumps(huellas),
        "generado": datetime.datetime.now().astimezone().isoformat(
            timespec="seconds"),
    })
    tmp = final + ".tmp"
    filas = 0
    n_todos = len(todos)
    try:
        with pq.ParquetWriter(tmp, esquema, compression="snappy") as w:
            for j, mes in enumerate(todos, 1):
                revisar(cancelado)
                general((peso_hecho[0] + j / n_todos) / peso_total[0],
                       f"uniendo el archivo final ({j} de {n_todos})")
                t = pq.read_table(caches[mes]).select(COLUMNAS).cast(columnas)
                w.write_table(t)
                filas += t.num_rows
        try:
            procesar.reemplazar(tmp, final, avisar)
        except PermissionError:
            raise RuntimeError(
                f"No se pudo reemplazar {final}: otro programa lo tiene "
                f"abierto. Los meses ya procesados se conservan. Cierra "
                f"Power BI y vuelve a presionar el botón.") from None
    except BaseException:
        _borrar(tmp)
        raise
    _borrar_csv(rutas.carpeta_crudos(final))
    import actualizado
    actualizado.marcar(final)
    general(1.0, "listo")
    avisar(f"Listo: {tema.miles(filas)} filas de Cusco, {len(todos)} meses "
           f"({todos[0]} a {todos[-1]}); "
           f"{descargados} bajado(s) del MTPE"
           + (f", {previos} de la tabla que ya estaba." if previos else "."))
    return dict(resumen, filas=filas, descargados=descargados,
                previos=previos, al_dia=False)


if __name__ == "__main__":
    carpeta = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(
        rutas.parquet_por_defecto())
    def barra(hecho, total):
        print(f"\r    {100 * hecho // max(total, 1):3d} %", end="", flush=True)
    r = obtener(carpeta, progreso=barra,
                en_mes=lambda i, n, m: print(f"\n[{i}/{n}] {m}"))
    print()
    print(r["archivo"])
