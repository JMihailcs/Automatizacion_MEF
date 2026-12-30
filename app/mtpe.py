#!/usr/bin/env python3
"""Empleo formal del MTPE: la planilla electronica, filtrada a Cusco.

La fuente es el conjunto oficial «Puestos de trabajo registrados en el sector
formal asalariado privado» de la Plataforma Nacional de Datos Abiertos
(datosabiertos.gob.pe). Publica UN CSV POR MES, de enero de 2020 en adelante,
con el esquema completo: los dos identificadores anonimos separados
(`UUID_TRABAJADOR` y `UUID_EMPRESA`) y `TIPO_CONTRATO`. Medido el 2026-12-30
contra la tabla del informe: mismas filas, mismos trabajadores y mismas
empresas, mes por mes (ver PLAN.md §14.5).

Lo que hay que saber antes de tocarlo:

  - Cada mes pesa 1,4 a 1,9 GB y trae TODO el pais. De eso, Cusco es menos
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
  - El archivo final se escribe al final de todo, atomico (.tmp y
    os.replace). Si algo falla o se cancela antes, el anterior queda intacto
    y los meses ya procesados se conservan para la proxima vez.
  - El esquema es el de la tabla que usa el informe: las 16 columnas del
    MTPE, como texto, mas periodo_mes, año y mesnumero. Si el MTPE cambia
    sus columnas, se aborta en vez de escribir algo distinto.
  - Son filas por trabajador. Este archivo vive solo en la carpeta de quien
    lo descarga: nunca se sube al repositorio, ni como prueba.
"""
import csv, datetime, http.client, io, json, os, re, sys, urllib.error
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
    """Una falla de red, en algo que se pueda accionar."""
    if isinstance(e, urllib.error.HTTPError):
        return (f"La Plataforma de Datos Abiertos respondió {e.code} "
                f"({e.reason}). Puede estar en mantenimiento: volver a "
                f"intentar más tarde. Lo ya procesado se conserva.")
    if isinstance(e, (urllib.error.URLError, OSError,
                      http.client.HTTPException)):
        motivo = getattr(e, "reason", e)
        return (f"No se pudo conectar con {SERVIDOR} ({motivo}). Revisa la "
                f"conexión a internet. Si desde otra red sí funciona, hay "
                f"que pedir que habiliten {SERVIDOR} por el puerto 443. Lo ya "
                f"procesado se conserva: el botón sigue desde ahí.")
    return str(e)


# --------------------------------------------------------------- la fuente
def meses_publicados(abrir=None):
    """[{'mes': 'AAAAMM', 'url': ...}] de los CSV que publica el MTPE, en orden."""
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
    por_mes = {}
    for r in recursos:
        m = RECURSO.search(r.get("name") or "")
        url = r.get("url") or ""
        if not m or not url.lower().endswith(".csv"):
            continue
        anio, mes = int(m.group(1)), int(m.group(2))
        if 1 <= mes <= 12:
            por_mes[f"{anio:04d}{mes:02d}"] = url
    if not por_mes:
        raise RuntimeError(
            f"La página del conjunto del MTPE ya no lista ningún CSV mensual. "
            f"Puede que lo hayan reemplazado por otro: revisar {PAGINA}")
    return [{"mes": k, "url": por_mes[k]} for k in sorted(por_mes)]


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


def leer_mes(ruta_csv, mes, cancelado=None):
    """Las filas de Cusco del CSV de un mes, con las columnas del informe.

    Devuelve (tabla, filas_del_pais, malformados). Lee por bloques: el CSV
    entero no pasa nunca por la memoria.

    Un registro con otro numero de campos (en 2024-06 el MTPE publico uno con
    14 en vez de 16: le faltan el tamaño de empresa y el departamento) no se
    puede ubicar en sus columnas. Se deja fuera, como en la tabla del equipo
    (2024-06 coincide con ella fila por fila asi), si ninguno de sus campos
    dice CUSCO. Si alguno lo dice, o si son mas de MALFORMADOS_MAX, el archivo
    no es confiable y no se escribe nada. Su texto nunca se muestra: son
    datos de personas.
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

    def malformado(fila):
        campos = next(csv.reader([fila.text], delimiter=";"), [])
        if DEPARTAMENTO in (c.strip() for c in campos):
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

    t = pa.Table.from_batches(partes, schema=esquema)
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


def fecha_publicada(url, abrir=None):
    """(FECHA_PROCESAMIENTO, MES) de la primera fila del CSV publicado, o None.

    Lee solo los primeros KB. No devuelve nada mas de esa fila: trae
    identificadores de personas.
    """
    abrir = abrir or descargar._abrir
    try:
        with abrir(url, {"Range": f"bytes=0-{CABEZA - 1}"}) as r:
            crudo = r.read(CABEZA)
    except (urllib.error.URLError, OSError, http.client.HTTPException):
        return None
    lineas = crudo.decode("utf-8", errors="replace").lstrip("\ufeff") \
                  .split("\n")
    if len(lineas) < 3:              # hace falta la segunda linea COMPLETA
        return None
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


def _mes_de_la_tabla(final, mes):
    """(tabla, FECHA_PROCESAMIENTO) de ese mes en el archivo de la carpeta,
    si pasa las pruebas 1 y 2; si no, None."""
    import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc
    try:
        esquema = pq.ParquetFile(final).schema_arrow
        if esquema.names != COLUMNAS or any(
                f.type != pa.string() for f in esquema):
            return None
        t = pq.read_table(final, filters=[("MES", "=", mes)])
    except Exception:
        return None
    if not t.num_rows:
        return None
    if set(pc.unique(t["DEPARTAMENTO"]).to_pylist()) != {DEPARTAMENTO} or \
            set(pc.unique(t["MES"]).to_pylist()) != {mes}:
        return None
    fechas = pc.unique(t["FECHA_PROCESAMIENTO"]).to_pylist()
    if len(fechas) != 1 or not fechas[0]:
        return None
    return t.replace_schema_metadata(None), fechas[0]


def procesar_mes(item, info, final, avisar=print, progreso=None,
                 cancelado=None):
    """Deja el parquet de Cusco de ese mes en el cache. Devuelve (ruta, como).

    `como` es 'cache', 'final' (sacado del archivo final que armo esta app),
    'previo' (del archivo que ya estaba en la carpeta, ver arriba) o
    'descargado'.
    """
    import pyarrow.parquet as pq
    avisar = avisar or (lambda *_: None)
    mes = item["mes"]
    huella = _huella(info)
    cache = _cache(final, mes)

    if _misma(_leer_huella(cache, "mtpe_mes"), huella):
        return cache, "cache"
    if _misma(huellas_del_final(final).get(mes), huella):
        t = pq.read_table(final, filters=[("MES", "=", mes)])
        _escribir_cache(t.replace_schema_metadata(None), cache, huella)
        return cache, "final"
    if os.path.exists(final) and mes not in huellas_del_final(final):
        previo = _mes_de_la_tabla(final, mes)
        if previo and fecha_publicada(item["url"]) == (previo[1], mes):
            _escribir_cache(previo[0], cache, dict(huella, origen="previo"))
            avisar(f"  {mes}: se reutiliza el de la tabla que ya estaba "
                   f"(misma fecha de procesamiento que publica el MTPE).")
            return cache, "previo"

    crudos = rutas.carpeta_crudos(final)
    ruta_csv = os.path.join(crudos, f"mtpe_{mes}.csv")
    _borrar_csv(crudos, salvo=ruta_csv)
    if descargar.ya_esta_al_dia(ruta_csv, info):
        avisar(f"  {mes}: el CSV ya está en disco y es esa versión.")
    else:
        avisar(f"  {mes}: descargando {tema.miles(info['bytes'] / 1e6)} MB...")
        descargar.bajar(info, ruta_csv, avisar=avisar, progreso=progreso,
                        cancelado=cancelado)
    tabla, del_pais, malformados = leer_mes(ruta_csv, mes, cancelado)
    _escribir_cache(tabla, cache, huella)
    _borrar(ruta_csv, ruta_csv + ".meta.json")
    avisar(f"  {mes}: {tema.miles(tabla.num_rows)} filas de Cusco de "
           f"{tema.miles(del_pais)} del país."
           + (f" {malformados} registro(s) mal formado(s) sin {DEPARTAMENTO} "
              f"quedaron fuera, como en la tabla del equipo."
              if malformados else ""))
    return cache, "descargado"


# --------------------------------------------------------------- el todo
def obtener(carpeta, avisar=print, progreso=None, cancelado=None, en_mes=None):
    """Deja en `carpeta` la tabla de empleo formal de Cusco, al dia.

    progreso(hechos, total): bytes del CSV que se esta bajando.
    en_mes(i, n, 'AAAAMM'): antes de cada mes, para mostrar por donde va.
    Devuelve un resumen. Si algo falla, el archivo anterior queda intacto.
    """
    import pyarrow as pa, pyarrow.parquet as pq
    import procesar
    avisar = avisar or (lambda *_: None)
    final = destino(carpeta)
    os.makedirs(carpeta, exist_ok=True)

    avisar(f"Consultando qué publica {FUENTE} en {SERVIDOR}...")
    meses = meses_publicados()
    avisar(f"  {len(meses)} meses publicados: {meses[0]['mes']} a "
           f"{meses[-1]['mes']}.")

    infos = []
    for item in meses:
        revisar(cancelado)
        infos.append(descargar.cabecera_remota(
            os.path.basename(urllib.parse.unquote(item["url"])),
            avisar=avisar, cancelado=cancelado, url=item["url"],
            fuente=FUENTE))
    huellas = {it["mes"]: _huella(i) for it, i in zip(meses, infos)}

    previas = huellas_del_final(final)
    if os.path.exists(final) and set(previas) == set(huellas) and all(
            _misma(previas[m], huellas[m]) for m in huellas):
        avisar(f"{ARCHIVO} ya tiene esos {len(huellas)} meses, sin cambios: "
               f"no hace falta bajar nada.")
        return {"archivo": final, "filas": pq.read_metadata(final).num_rows,
                "meses": len(huellas), "primero": meses[0]["mes"],
                "ultimo": meses[-1]["mes"], "descargados": 0, "previos": 0,
                "al_dia": True}

    caches, descargados, previos = [], 0, 0
    for i, (item, info) in enumerate(zip(meses, infos), 1):
        revisar(cancelado)
        if en_mes:
            en_mes(i, len(meses), item["mes"])
        ruta, como = procesar_mes(item, info, final, avisar, progreso,
                                  cancelado)
        descargados += como == "descargado"
        previos += como == "previo"
        caches.append(ruta)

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
    try:
        with pq.ParquetWriter(tmp, esquema, compression="snappy") as w:
            for ruta in caches:
                revisar(cancelado)
                t = pq.read_table(ruta).select(COLUMNAS).cast(columnas)
                w.write_table(t)
                filas += t.num_rows
        procesar.reemplazar(tmp, final, avisar)
    except BaseException:
        _borrar(tmp)
        raise
    _borrar_csv(rutas.carpeta_crudos(final))
    avisar(f"Listo: {tema.miles(filas)} filas de Cusco, {len(caches)} meses "
           f"({meses[0]['mes']} a {meses[-1]['mes']}); "
           f"{descargados} bajado(s) del MTPE"
           + (f", {previos} de la tabla que ya estaba." if previos else "."))
    return {"archivo": final, "filas": filas, "meses": len(caches),
            "primero": meses[0]["mes"], "ultimo": meses[-1]["mes"],
            "descargados": descargados, "previos": previos, "al_dia": False}


if __name__ == "__main__":
    carpeta = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(
        rutas.parquet_por_defecto())
    def barra(hecho, total):
        print(f"\r    {100 * hecho // max(total, 1):3d} %", end="", flush=True)
    r = obtener(carpeta, progreso=barra,
                en_mes=lambda i, n, m: print(f"\n[{i}/{n}] {m}"))
    print()
    print(r["archivo"])
