#!/usr/bin/env python3
"""Filtra Cusco del CSV del MEF y escribe el .parquet que lee Power BI.

Decisiones y su razon (PLAN.md §3, §4, §5):

  - Se filtra por DEPARTAMENTO_EJECUTORA == '08', EL CODIGO. Nunca por nombre:
    el nombre viaja como texto y un cambio de encoding haria que el filtro
    devuelva cero EN SILENCIO.
  - Se valida el encabezado completo contra las 36 columnas esperadas y se
    aborta si el MEF cambio el esquema. Mejor fallar ruidoso que escribir un
    parquet con columnas corridas.
  - Los codigos quedan como TEXTO. '08' tiene que seguir siendo '08': si Power
    BI los lee como numero pierde el cero y deja de cruzar con todo lo demas.
  - Se agrega MONTO_PIM_VIGENTE, el acumulado de MONTO_PIM dentro de la clave
    natural. MONTO_PIM es el AJUSTE DEL MES, no el presupuesto vigente (hay
    meses negativos: anulaciones). Sin esta columna el tablero repite el error
    que el diagnostico encontro.
  - La escritura es atomica: .tmp y os.replace. Si Power BI tiene el parquet
    abierto, Windows bloquea el reemplazo; se reintenta y, si no cede, se deja
    el parquet ANTERIOR intacto. Un tablero con el dato de ayer es mucho mejor
    que uno con el dato a medias.
"""
import csv, os, time
import pyarrow as pa
import pyarrow.parquet as pq

DEPTO_CUSCO = "08"

COLUMNAS = [
    "ANO_DOC", "MES_DOC",
    "NIVEL_GOBIERNO", "NIVEL_GOBIERNO_NOMBRE",
    "SECTOR", "SECTOR_NOMBRE",
    "PLIEGO", "PLIEGO_NOMBRE",
    "SEC_EJEC", "EJECUTORA", "EJECUTORA_NOMBRE",
    "DEPARTAMENTO_EJECUTORA", "DEPARTAMENTO_EJECUTORA_NOMBRE",
    "PROVINCIA_EJECUTORA", "PROVINCIA_EJECUTORA_NOMBRE",
    "DISTRITO_EJECUTORA", "DISTRITO_EJECUTORA_NOMBRE",
    "FUENTE_FINANCIAMIENTO", "FUENTE_FINANCIAMIENTO_NOMBRE",
    "RUBRO", "RUBRO_NOMBRE",
    "TIPO_RECURSO", "TIPO_RECURSO_NOMBRE",
    "GENERICA", "GENERICA_NOMBRE",
    "SUBGENERICA", "SUBGENERICA_NOMBRE",
    "SUBGENERICA_DET", "SUBGENERICA_DET_NOMBRE",
    "ESPECIFICA", "ESPECIFICA_NOMBRE",
    "ESPECIFICA_DET", "ESPECIFICA_DET_NOMBRE",
    "MONTO_PIA", "MONTO_PIM", "MONTO_RECAUDADO",
]
I_ANO, I_MES, I_DEPTO = 0, 1, 11
I_PIA, I_PIM, I_REC = 33, 34, 35
CLAVE = slice(2, 33)   # clave natural: todo menos ANO, MES y los tres montos


def num(s):
    s = s.strip()
    if s in ("", "-"):
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def entero(s, defecto=0):
    s = s.strip()
    try:
        return int(s)
    except ValueError:
        return defecto


def leer_cusco(ruta_csv, avisar=print):
    """Una pasada por el CSV. Devuelve las filas de Cusco y un resumen."""
    filas, tot, malformadas, ilegibles = [], 0, 0, 0
    with open(ruta_csv, encoding="utf-8", errors="replace", newline="") as f:
        lector = csv.reader(f)
        cab = next(lector)
        if cab != COLUMNAS:
            faltan = [c for c in COLUMNAS if c not in cab]
            sobran = [c for c in cab if c not in COLUMNAS]
            raise RuntimeError(
                "ABORTA: el MEF cambio el esquema del CSV.\n"
                f"  columnas esperadas: {len(COLUMNAS)}, recibidas: {len(cab)}\n"
                f"  faltan: {faltan or 'ninguna'}\n"
                f"  sobran: {sobran or 'ninguna'}\n"
                "Revisar PLAN.md §3 antes de volver a generar el parquet.")
        for fila in lector:
            tot += 1
            if len(fila) != len(COLUMNAS):
                malformadas += 1
                continue
            if fila[I_DEPTO].strip() != DEPTO_CUSCO:
                continue
            if "�" in fila[10]:
                ilegibles += 1
            filas.append(fila)
            if avisar and tot % 200_000 == 0:
                avisar(f"  leidas {tot:,} filas, {len(filas):,} de Cusco...")

    if not filas:
        raise RuntimeError(
            "ABORTA: cero filas de Cusco. O la descarga quedo truncada, o el MEF "
            f"cambio el codigo de departamento (se busco '{DEPTO_CUSCO}').")
    if malformadas:
        avisar(f"AVISO: {malformadas:,} filas con numero de columnas distinto; se omitieron.")
    if ilegibles:
        avisar(f"AVISO: {ilegibles:,} filas con texto ilegible en EJECUTORA_NOMBRE. "
               "El CSV puede haber dejado de ser UTF-8.")
    return filas, {"filas_csv": tot, "filas_cusco": len(filas),
                   "malformadas": malformadas, "ilegibles": ilegibles}


def pim_vigente(filas):
    """Acumulado de MONTO_PIM por clave natural, en orden de mes.

    El resultado de la ultima fila de cada clave es su PIM vigente. Se recorre
    por mes y no en el orden del archivo porque el MEF no garantiza ese orden
    (PLAN.md §2: cambia cada dia al regenerarse).
    """
    acum = [0.0] * len(filas)
    corriendo = {}
    orden = sorted(range(len(filas)), key=lambda i: entero(filas[i][I_MES]))
    for i in orden:
        k = tuple(filas[i][CLAVE])
        corriendo[k] = corriendo.get(k, 0.0) + num(filas[i][I_PIM])
        acum[i] = corriendo[k]
    return acum


def armar_tabla(filas, info_corte):
    """Las 36 columnas del MEF mas cuatro derivadas, con los tipos correctos."""
    import datetime
    cols, campos = {}, []

    for j, nombre in enumerate(COLUMNAS):
        if j == I_ANO:
            cols[nombre] = pa.array([entero(f[j]) for f in filas], pa.int16())
        elif j == I_MES:
            cols[nombre] = pa.array([entero(f[j]) for f in filas], pa.int8())
        elif j in (I_PIA, I_PIM, I_REC):
            cols[nombre] = pa.array([num(f[j]) for f in filas], pa.float64())
        else:
            # codigos y nombres: TEXTO, para no perder los ceros a la izquierda
            cols[nombre] = pa.array([f[j] for f in filas], pa.string())

    cols["MONTO_PIM_VIGENTE"] = pa.array(pim_vigente(filas), pa.float64())
    cols["FECHA"] = pa.array(
        [datetime.date(entero(f[I_ANO], 1900), max(1, min(12, entero(f[I_MES], 1))), 1)
         for f in filas], pa.date32())
    corte = info_corte.get("fecha_corte")
    cols["FECHA_CORTE"] = pa.array([corte] * len(filas), pa.timestamp("s", tz="UTC"))
    cols["ARCHIVO_ORIGEN"] = pa.array([info_corte.get("nombre", "")] * len(filas), pa.string())

    tabla = pa.table(cols)
    return tabla.replace_schema_metadata({
        "fuente": "MEF - Presupuesto y Ejecucion de Ingreso (datos abiertos)",
        "filtro": f"DEPARTAMENTO_EJECUTORA = '{DEPTO_CUSCO}' (Cusco)",
        "significado": "ingresos de unidades ejecutoras registradas en Cusco",
        "archivo_origen": info_corte.get("nombre", ""),
        "corte_mef": info_corte.get("modificado", ""),
        "etag_mef": info_corte.get("etag", ""),
        "generado": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    })


def resumir(tabla):
    """Los numeros que el tablero deberia reproducir."""
    import collections
    mes = tabla.column("MES_DOC").to_pylist()
    pia = tabla.column("MONTO_PIA").to_pylist()
    pim = tabla.column("MONTO_PIM").to_pylist()
    rec = tabla.column("MONTO_RECAUDADO").to_pylist()
    por_mes = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    for m, a, i, r in zip(mes, pia, pim, rec):
        v = por_mes[m]
        v[0] += 1; v[1] += a; v[2] += i; v[3] += r
    return {"filas": tabla.num_rows,
            "anio": tabla.column("ANO_DOC").to_pylist()[0] if tabla.num_rows else 0,
            "mes_max": max(por_mes) if por_mes else 0,
            "pia": sum(pia), "pim_vigente": sum(pim), "recaudado": sum(rec),
            "por_mes": {m: v for m, v in sorted(por_mes.items())}}


def escribir(tabla, destino, avisar=print, intentos=5, espera=3):
    """Escritura atomica. Si Power BI tiene el archivo tomado, no toca el viejo."""
    os.makedirs(os.path.dirname(destino) or ".", exist_ok=True)
    tmp = destino + ".tmp"
    # snappy y no zstd: es lo que todas las versiones de Power BI leen sin drama
    pq.write_table(tabla, tmp, compression="snappy")

    for i in range(1, intentos + 1):
        try:
            os.replace(tmp, destino)
            avisar(f"parquet escrito: {destino} ({os.path.getsize(destino):,} bytes)")
            return destino
        except PermissionError:
            if i == intentos:
                break
            avisar(f"el parquet esta tomado por otro programa (Power BI abierto?); "
                   f"reintento {i}/{intentos} en {espera} s...")
            time.sleep(espera)

    raise PermissionError(
        f"no se pudo reemplazar {destino}: otro programa lo tiene abierto.\n"
        f"El parquet ANTERIOR quedo intacto, el tablero sigue funcionando con el\n"
        f"dato del corte pasado. El dato nuevo quedo en:\n  {tmp}\n"
        f"Cierra Power BI y vuelve a presionar el boton.")
