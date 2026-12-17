#!/usr/bin/env python3
"""Filtra Cusco del CSV del MEF y escribe el .parquet que lee Power BI.

Sirve para ingreso y para gasto: recibe un Conjunto (ver conjuntos.py) y no
sabe cual de los dos es. Las decisiones y su razon:

  - Se filtra por CODIGO de departamento ('08'), nunca por nombre: el nombre
    viaja como texto y un cambio de encoding haria que el filtro devuelva cero
    EN SILENCIO.
  - En gasto basta que UNA de las dos columnas de departamento sea Cusco. Hay
    gasto dirigido a Cusco ejecutado desde Lima; filtrar solo por ejecutora lo
    dejaria afuera.
  - Se valida el encabezado completo y se aborta si el MEF cambio el esquema.
    Mejor fallar ruidoso que escribir un parquet con las columnas corridas.
  - Los codigos quedan como TEXTO. '08' tiene que seguir siendo '08': si Power
    BI los lee como numero pierde el cero y deja de cruzar con todo lo demas.
  - Se agrega MONTO_PIM_VIGENTE, el acumulado de MONTO_PIM dentro de la clave
    natural. MONTO_PIM es el AJUSTE DEL MES, no el presupuesto vigente (hay
    meses negativos: anulaciones). Sin esa columna el tablero repite el error
    que encontro el diagnostico.
  - La escritura es atomica: .tmp y os.replace. Si Power BI tiene el parquet
    abierto, Windows bloquea el reemplazo; se reintenta y, si no cede, se deja
    el parquet ANTERIOR intacto. Un tablero con el dato de ayer es mucho mejor
    que uno con el dato a medias.
"""
import csv, datetime, os, time
import pyarrow as pa
import pyarrow.parquet as pq

import tema
from cancelar import revisar
from conjuntos import DEPTO_CUSCO


def num(s):
    s = s.strip()
    if s in ("", "-"):
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def entero(s, defecto=0):
    try:
        return int(s.strip())
    except ValueError:
        return defecto


def leer_cusco(ruta_csv, conjunto, avisar=print, cancelado=None):
    """Una pasada por el CSV. Devuelve las filas de Cusco y un resumen."""
    # avisar puede llegar en None desde el flujo multi-anio, que silencia
    # los mensajes por anio. Se normaliza aca y no se protege cada llamada.
    avisar = avisar or (lambda *_: None)
    cols = conjunto.columnas
    idx_depto = conjunto.idx_depto
    i_ejec = conjunto.indice("EJECUTORA_NOMBRE")
    filas, tot, malformadas, ilegibles = [], 0, 0, 0

    with open(ruta_csv, encoding="utf-8", errors="replace", newline="") as f:
        lector = csv.reader(f)
        cab = next(lector)
        if cab != cols:
            faltan = [c for c in cols if c not in cab]
            sobran = [c for c in cab if c not in cols]
            # 2007 y 2008 no son un cambio del MEF: son el clasificador
            # presupuestario ANTERIOR a la reforma de 2009. Traen 54 columnas
            # con la taxonomia vieja (PROGRAMA / SUBPROGRAMA / ACTIVIDAD_PROYECTO
            # / COMPONENTE, GENERICA_GASTO / MODALIDAD_GASTO / ELEMENTO_GASTO) y
            # no tienen PRODUCTO_PROYECTO, que es donde vive el CUI.
            previo = ("ACTIVIDAD_PROYECTO" in cab or "ELEMENTO_GASTO" in cab)
            motivo = ("es el clasificador presupuestario anterior a la reforma "
                      "de 2009, no un cambio del MEF" if previo else
                      "el MEF cambio el esquema")
            raise RuntimeError(
                f"ABORTA: {motivo} ({conjunto.clave}).\n"
                f"  columnas esperadas: {len(cols)}, recibidas: {len(cab)}\n"
                f"  faltan: {faltan or 'ninguna'}\n"
                f"  sobran: {sobran or 'ninguna'}\n"
                + ("La serie del MEF llega hasta 2004, pero antes de 2009 hay "
                   "que mapear las columnas viejas. Ver PLAN.md seccion 17."
                   if previo else
                   "Revisar app/conjuntos.py antes de volver a generar el parquet."))
        for fila in lector:
            tot += 1
            if len(fila) != len(cols):
                malformadas += 1
                continue
            if not any(fila[k].strip() == DEPTO_CUSCO for k in idx_depto):
                continue
            if "�" in fila[i_ejec]:
                ilegibles += 1
            filas.append(fila)
            if tot % 200_000 == 0:
                revisar(cancelado)
                if avisar and tot % 1_000_000 == 0:
                    avisar(f"  leidas {tema.miles(tot)} filas, {tema.miles(len(filas))} de Cusco...")

    if not filas:
        raise RuntimeError(
            f"ABORTA: cero filas de Cusco en {conjunto.clave}. O la descarga "
            f"quedo truncada, o el MEF cambio el codigo de departamento "
            f"(se busco '{DEPTO_CUSCO}' en {conjunto.cols_depto}).")
    if malformadas:
        avisar(f"AVISO: {tema.miles(malformadas)} filas con numero de columnas distinto; se omitieron.")
    if ilegibles:
        avisar(f"AVISO: {tema.miles(ilegibles)} filas con texto ilegible en EJECUTORA_NOMBRE. "
               "El CSV puede haber dejado de ser UTF-8.")
    return filas, {"filas_csv": tot, "filas_cusco": len(filas),
                   "malformadas": malformadas, "ilegibles": ilegibles}


def pim_vigente(filas, conjunto):
    """Acumulado de MONTO_PIM por clave natural, en orden de mes.

    Se recorre por mes y no en el orden del archivo porque el MEF no garantiza
    ese orden: regenera el archivo entero cada dia.
    """
    i_mes = conjunto.indice(conjunto.col_mes)
    i_pim = conjunto.indice("MONTO_PIM")
    i_clave = [conjunto.indice(c) for c in conjunto.clave_natural]

    acum = [0.0] * len(filas)
    corriendo = {}
    orden = sorted(range(len(filas)), key=lambda k: entero(filas[k][i_mes]))
    for k in orden:
        fila = filas[k]
        clave = tuple(fila[j] for j in i_clave)
        corriendo[clave] = corriendo.get(clave, 0.0) + num(fila[i_pim])
        acum[k] = corriendo[clave]
    return acum


def armar_tabla(filas, info_corte, conjunto):
    """Las columnas del MEF mas las derivadas, con los tipos correctos."""
    i_ano = conjunto.indice(conjunto.col_ano)
    i_mes = conjunto.indice(conjunto.col_mes)
    montos = set(conjunto.idx_montos)
    cols = {}

    for j, nombre in enumerate(conjunto.columnas):
        if j == i_ano:
            cols[nombre] = pa.array([entero(f[j]) for f in filas], pa.int16())
        elif j == i_mes:
            cols[nombre] = pa.array([entero(f[j]) for f in filas], pa.int8())
        elif j in montos:
            cols[nombre] = pa.array([num(f[j]) for f in filas], pa.float64())
        else:
            # codigos y nombres: TEXTO, para no perder los ceros a la izquierda
            cols[nombre] = pa.array([f[j] for f in filas], pa.string())

    cols["MONTO_PIM_VIGENTE"] = pa.array(pim_vigente(filas, conjunto), pa.float64())
    cols["FECHA"] = pa.array(
        [datetime.date(entero(f[i_ano], 1900),
                       max(1, min(12, entero(f[i_mes], 1))), 1) for f in filas],
        pa.date32())
    corte = info_corte.get("fecha_corte")
    cols["FECHA_CORTE"] = pa.array([corte] * len(filas), pa.timestamp("s", tz="UTC"))
    cols["ARCHIVO_ORIGEN"] = pa.array([info_corte.get("nombre", "")] * len(filas),
                                      pa.string())
    if len(conjunto.cols_depto) > 1:
        # para poder separar "lo ejecuta Cusco" de "apunta a Cusco"
        i_e = conjunto.indice("DEPARTAMENTO_EJECUTORA")
        i_m = conjunto.indice("DEPARTAMENTO_META")
        cols["CUSCO_POR"] = pa.array(
            ["ambos" if f[i_e] == DEPTO_CUSCO and f[i_m] == DEPTO_CUSCO
             else "ejecutora" if f[i_e] == DEPTO_CUSCO else "meta"
             for f in filas], pa.string())

    tabla = pa.table(cols)
    return tabla.replace_schema_metadata({
        "fuente": "MEF - Presupuesto y Ejecucion (datos abiertos)",
        "conjunto": conjunto.clave,
        "filtro": f"{' o '.join(conjunto.cols_depto)} = '{DEPTO_CUSCO}'",
        "archivo_origen": info_corte.get("nombre", ""),
        "corte_mef": info_corte.get("modificado", ""),
        "etag_mef": info_corte.get("etag", ""),
        "generado": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    })


def resumir(tabla, conjunto):
    """Los numeros que el tablero deberia reproducir."""
    import collections
    ano = tabla.column(conjunto.col_ano).to_pylist()
    mes = tabla.column(conjunto.col_mes).to_pylist()
    pia = tabla.column("MONTO_PIA").to_pylist()
    pim = tabla.column("MONTO_PIM").to_pylist()
    pri = tabla.column(conjunto.principal).to_pylist()

    # la clave es (anio, mes): ver la nota en registro.py
    por_mes = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    for y, m, a, i, r in zip(ano, mes, pia, pim, pri):
        v = por_mes[(y, m)]
        v[0] += 1; v[1] += a; v[2] += i; v[3] += r

    totales = {m: sum(tabla.column(m).to_pylist()) for m in conjunto.montos}
    return {"conjunto": conjunto.clave,
            "filas": tabla.num_rows,
            "anio": tabla.column(conjunto.col_ano).to_pylist()[0] if tabla.num_rows else 0,
            "mes_max": max(m for _, m in por_mes) if por_mes else 0,
            "pia": totales.get("MONTO_PIA", 0.0),
            "pim_vigente": totales.get("MONTO_PIM", 0.0),
            "principal": totales.get(conjunto.principal, 0.0),
            "etiqueta_principal": conjunto.etiqueta_principal,
            "totales": totales,
            "por_mes": {m: v for m, v in sorted(por_mes.items())}}


def escribir(tabla, destino, avisar=print, intentos=5, espera=3):
    """Escritura atomica. Si Power BI tiene el archivo tomado, no toca el viejo."""
    os.makedirs(os.path.dirname(destino) or ".", exist_ok=True)
    tmp = destino + ".tmp"
    # snappy y no zstd: es lo que todas las versiones de Power BI leen sin drama
    pq.write_table(tabla, tmp, compression="snappy")
    return reemplazar(tmp, destino, avisar, intentos, espera)


def reemplazar(tmp, destino, avisar=print, intentos=5, espera=3):
    """Pone tmp en el lugar de destino, o deja el destino anterior intacto."""
    # avisar puede llegar en None desde el flujo multi-anio, que silencia
    # los mensajes por anio. Se normaliza aca y no se protege cada llamada.
    avisar = avisar or (lambda *_: None)
    os.makedirs(os.path.dirname(destino) or ".", exist_ok=True)
    for i in range(1, intentos + 1):
        try:
            os.replace(tmp, destino)
            avisar(f"parquet escrito: {destino} ({tema.miles(os.path.getsize(destino))} bytes)")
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
