#!/usr/bin/env python3
"""Las tablas que el tablero NO toma del MEF directo, sino que calcula.

Hasta ahora estas tablas se armaban a mano y nadie habia escrito con que
criterio. Este modulo las reconstruye desde los parquet base, de forma que la
definicion viva en el codigo y no en la memoria de quien las hizo.

  python app/derivadas.py scatter   --gasto G.parquet --empleo E.parquet
  python app/derivadas.py devengado --gasto G.parquet [--extra viejos.json]
  python app/derivadas.py todas     --ingreso I.parquet --gasto G.parquet [--banco B.parquet]
  python app/derivadas.py panel     --gasto G.parquet

Reglas medidas, no supuestas (ver PLAN.md seccion 14).
"""
import datetime, os, sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import conjuntos, tema  # noqa: E402


def _codigo_entero(col):
    """Un codigo del MEF como entero, sin reventar con lo que venga sucio.

    El CSV crudo escribe los rubros con cero ('00', '09', '18') y hay filas
    con el codigo en blanco o con espacios: en 2007 y 2012 aparece
    DEPARTAMENTO_EJECUTORA = ' '. Castear de frente tira ArrowInvalid y se
    cae la corrida entera por un punado de filas sucias.

    Lo no numerico queda en nulo, que no coincide con ningun filtro: esas
    filas simplemente no entran, que es lo correcto.
    """
    import pyarrow as pa, pyarrow.compute as pc
    if pa.types.is_integer(col.type):
        return col
    limpio = pc.utf8_trim_whitespace(pc.cast(col, pa.string()))
    numerico = pc.match_substring_regex(limpio, "^[0-9]+$")
    return pc.cast(pc.if_else(numerico, limpio, None), pa.int64())


def _canon(tabla, col_rubro="RUBRO", col_tipo="TIPO_RECURSO"):
    """Filtra a canon gasifero. Acepta RUBRO como texto o entero.

    El filtro esta verificado contra la tabla del tablero: reproduce sus
    56.550 claves (anio, proyecto) sin una sola diferencia.
    """
    import pyarrow as pa, pyarrow.compute as pc
    rubro = _codigo_entero(tabla[col_rubro])
    return tabla.filter(pc.and_(
        pc.equal(rubro, conjuntos.RUBRO_CANON),
        pc.is_in(pc.utf8_trim_whitespace(pc.cast(tabla[col_tipo], pa.string())),
                 value_set=pa.array(conjuntos.TIPO_RECURSO_GASIFERO))))


def scatter_mes_anio(ruta_gasto, ruta_empleo, destino, avisar=print):
    """Empleo formal contra devengado de canon gasifero, por mes.

    CORRECCION del 2026-12-17. La tabla anterior usaba el devengado de TODOS
    los rubros, no el del canon: en enero 2020 decia 202.256.931 cuando el
    canon gasifero de ese mes fue 19.638.600. El grafico se llamaba
    "correlacion canon-empleo" y correlacionaba el gasto publico total.

    Empleo es DISTINCTCOUNT de UUID_TRABAJADOR, no el conteo de filas: hay
    gente con dos empleadores el mismo mes, y contar filas lo infla 0,6 %.
    """
    import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc

    avisar("Leyendo el gasto...")
    g = pq.read_table(ruta_gasto, columns=["ANO_EJE", "MES_EJE",
                                           "MONTO_DEVENGADO", "RUBRO",
                                           "TIPO_RECURSO"])
    antes = g.num_rows
    g = _canon(g)
    avisar(f"  canon gasifero: {g.num_rows:,} de {antes:,} filas")
    dev = g.group_by(["ANO_EJE", "MES_EJE"]).aggregate([("MONTO_DEVENGADO", "sum")])
    por_mes = {(int(a), int(m)): v for a, m, v in zip(
        dev["ANO_EJE"].to_pylist(), dev["MES_EJE"].to_pylist(),
        dev["MONTO_DEVENGADO_sum"].to_pylist())}

    avisar("Leyendo el empleo...")
    e = pq.read_table(ruta_empleo, columns=["año", "mesnumero", "UUID_TRABAJADOR"])
    clave = pc.binary_join_element_wise(e["año"], e["mesnumero"], "-")
    emp = pa.table({"k": clave, "u": e["UUID_TRABAJADOR"]}).group_by("k") \
            .aggregate([("u", "count_distinct")])
    del e

    filas = []
    sin_gasto = []
    for k, n in zip(emp["k"].to_pylist(), emp["u_count_distinct"].to_pylist()):
        anio, mes = k.split("-")
        v = por_mes.get((int(anio), int(mes)))
        if v is None:
            sin_gasto.append(k)
            v = 0.0
        filas.append((anio, n, float(v), mes, f"{mes}/{anio}"))
    filas.sort(key=lambda f: (f[3], f[0]))       # como estaba: por mes, luego anio
    if sin_gasto:
        avisar(f"  AVISO: {len(sin_gasto)} mes(es) con empleo y sin gasto de "
               f"canon: {', '.join(sin_gasto[:6])}")

    tabla = pa.table({
        "año":             pa.array([f[0] for f in filas], pa.string()),
        "Total_Empleos":   pa.array([f[1] for f in filas], pa.int64()),
        "Total_Devengado": pa.array([f[2] for f in filas], pa.float64()),
        "mesnumero":       pa.array([f[3] for f in filas], pa.string()),
        "DATE":            pa.array([f[4] for f in filas], pa.string()),
    }).replace_schema_metadata({
        "que_es": "empleo formal contra devengado de canon gasifero, por mes",
        "empleo": "DISTINCTCOUNT(UUID_TRABAJADOR)",
        "devengado": (f"SUM(MONTO_DEVENGADO) con RUBRO={conjuntos.RUBRO_CANON} "
                      f"y TIPO_RECURSO en {conjuntos.TIPO_RECURSO_GASIFERO}"),
        "corrige": ("la version anterior sumaba TODOS los rubros, no solo "
                    "canon gasifero"),
        "generado": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    os.makedirs(os.path.dirname(os.path.abspath(destino)) or ".", exist_ok=True)
    pq.write_table(tabla, destino + ".tmp", compression="snappy")
    os.replace(destino + ".tmp", destino)
    avisar(f"Escrito: {destino}  ({tabla.num_rows} meses)")
    return tabla


def devengado_anio(ruta_gasto, destino, extra=None, avisar=print):
    """Devengado de canon gasifero por anio.

    Mismo filtro verificado que el scatter. Reemplaza a la tabla anterior del
    tablero, que no se pudo reproducir con ningun filtro: sus cifras difieren
    de las del gasto en los DOS sentidos (2017 y 2018 por arriba, el resto por
    abajo), y eso no lo explica un filtro sino una extraccion mas vieja, de
    antes de que el MEF revisara los meses cerrados.

    `extra`: dict {anio: monto} para anios que no esten en el parquet. 2007 y
    2008 existen en el MEF pero con el clasificador presupuestario viejo
    (54 columnas, sin PRODUCTO_PROYECTO), asi que se calculan aparte.
    """
    import pyarrow as pa, pyarrow.parquet as pq

    avisar("Leyendo el gasto...")
    g = pq.read_table(ruta_gasto, columns=["ANO_EJE", "MONTO_DEVENGADO",
                                          "RUBRO", "TIPO_RECURSO"])
    antes = g.num_rows
    g = _canon(g)
    avisar(f"  canon gasifero: {g.num_rows:,} de {antes:,} filas")
    a = g.group_by("ANO_EJE").aggregate([("MONTO_DEVENGADO", "sum")])
    por_anio = {int(k): float(v or 0.0) for k, v in
                zip(a["ANO_EJE"].to_pylist(), a["MONTO_DEVENGADO_sum"].to_pylist())}

    for k, v in (extra or {}).items():
        if int(k) in por_anio:
            avisar(f"  AVISO: {k} ya estaba en el parquet, se ignora el extra.")
            continue
        por_anio[int(k)] = float(v)
        avisar(f"  {k}: {v:,.0f} (clasificador viejo, calculado aparte)")

    anios = sorted(por_anio)
    tabla = pa.table({
        "AÑO":            pa.array(anios, pa.int64()),
        "Suma_Devengado": pa.array([por_anio[x] for x in anios], pa.float64()),
    }).replace_schema_metadata({
        "que_es": "devengado de canon gasifero por anio, Cusco",
        "devengado": (f"SUM(MONTO_DEVENGADO) con RUBRO={conjuntos.RUBRO_CANON} "
                      f"y TIPO_RECURSO en {conjuntos.TIPO_RECURSO_GASIFERO}"),
        "corrige": ("la tabla anterior no se pudo reproducir con ningun filtro; "
                    "sus cifras son de una extraccion anterior del MEF"),
        "generado": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    os.makedirs(os.path.dirname(os.path.abspath(destino)) or ".", exist_ok=True)
    pq.write_table(tabla, destino + ".tmp", compression="snappy")
    os.replace(destino + ".tmp", destino)
    avisar(f"Escrito: {destino}  ({tabla.num_rows} años: "
           f"{anios[0]}-{anios[-1]})")
    return tabla


# --------------------------------------------------------------- dimensiones
def _unicos(rutas_cols, orden=True):
    """Valores distintos de una columna, leyendo varios parquet."""
    import pyarrow.parquet as pq, pyarrow.compute as pc
    vistos = set()
    for ruta, col in rutas_cols:
        if not ruta or not os.path.exists(ruta):
            continue
        t = pq.read_table(ruta, columns=[col])
        vistos.update(v for v in pc.unique(t[col].combine_chunks()).to_pylist()
                      if v is not None and str(v).strip() != "")
    return sorted(vistos) if orden else list(vistos)


def _escribir(tabla, destino, avisar):
    import pyarrow.parquet as pq
    os.makedirs(os.path.dirname(os.path.abspath(destino)) or ".", exist_ok=True)
    pq.write_table(tabla, destino + ".tmp", compression="snappy")
    os.replace(destino + ".tmp", destino)
    avisar(f"     {os.path.basename(destino)}: {tabla.num_rows} filas")
    return tabla


def _meta(regla):
    return {"que_es": regla,
            "generado": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}


def dim_anio(ingreso, gasto, destino, extra=(), avisar=print):
    """Los años con dato. 26 referencias en 10 visuales: es la mas usada."""
    import pyarrow as pa
    anios = sorted(set(_unicos([(ingreso, "ANO_DOC"), (gasto, "ANO_EJE")]))
                   | {int(a) for a in extra})
    t = pa.table({"ANIO": pa.array([int(a) for a in anios], pa.int64())}) \
          .replace_schema_metadata(_meta("años con dato en ingreso o gasto"))
    return _escribir(t, destino, avisar)


def dim_provincia(ingreso, gasto, destino, avisar=print):
    import pyarrow as pa
    v = _unicos([(ingreso, "PROVINCIA_EJECUTORA_NOMBRE"),
                 (gasto, "PROVINCIA_EJECUTORA_NOMBRE")])
    t = pa.table({"PROVINCIA": pa.array(v, pa.string())}) \
          .replace_schema_metadata(_meta("provincias con unidad ejecutora en Cusco"))
    return _escribir(t, destino, avisar)


def dim_distrito(ingreso, gasto, destino, avisar=print):
    import pyarrow as pa
    v = _unicos([(ingreso, "DISTRITO_EJECUTORA_NOMBRE"),
                 (gasto, "DISTRITO_EJECUTORA_NOMBRE")])
    t = pa.table({"DISTRITO": pa.array(v, pa.string())}) \
          .replace_schema_metadata(_meta("distritos con unidad ejecutora en Cusco"))
    return _escribir(t, destino, avisar)


# ------------------------------------------------------------------ proyectos
# Las 7 columnas que vienen del Banco de Inversiones y NO del MEF. Si hay un
# parquet local con ellas se cruzan por CUI; si no, la tabla sale igual con
# esas columnas vacias y las 13 del MEF completas.
COLS_BANCO = ("ESTADO", "NOMBRE_PROYECTO_BI", "TIPO_FORMATO", "SITUACION",
              "COSTO_VIABLE", "COSTO_ACTUALIZADO", "REGISTRO_CIERRE")


def ultimos_proyectos(gasto, destino, banco=None, avisar=print):
    """Un renglon por (año, proyecto, ejecutora, funcion) del canon gasifero.

    Las 13 columnas que salen del MEF estan verificadas: el MONTO_TOTAL
    reproduce el del tablero en 56.550 de 56.550 claves (PLAN.md 14.1), y
    ESTADO_EJECUCION es MONTO_TOTAL > 0 sin una sola excepcion (14.2).
    """
    import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc

    g = pq.read_table(gasto, columns=[
        "ANO_EJE", "PRODUCTO_PROYECTO", "PRODUCTO_PROYECTO_NOMBRE",
        "PROVINCIA_EJECUTORA_NOMBRE", "DISTRITO_EJECUTORA_NOMBRE",
        "NIVEL_GOBIERNO_NOMBRE", "EJECUTORA_NOMBRE", "FUNCION_NOMBRE",
        "MONTO_DEVENGADO", "RUBRO", "TIPO_RECURSO"])
    g = _canon(g)
    g = g.filter(pc.starts_with(g["PRODUCTO_PROYECTO"], conjuntos.PREFIJO_PROYECTO))
    avisar(f"     canon gasifero, solo proyectos: {g.num_rows:,} filas")

    llaves = ["ANO_EJE", "PRODUCTO_PROYECTO", "PRODUCTO_PROYECTO_NOMBRE",
              "PROVINCIA_EJECUTORA_NOMBRE", "DISTRITO_EJECUTORA_NOMBRE",
              "NIVEL_GOBIERNO_NOMBRE", "EJECUTORA_NOMBRE", "FUNCION_NOMBRE"]
    ag = g.group_by(llaves).aggregate([("MONTO_DEVENGADO", "sum")])
    monto = ag["MONTO_DEVENGADO_sum"]
    cols = {
        "ANIO":            ag["ANO_EJE"],
        "CUI":             ag["PRODUCTO_PROYECTO"],
        "NOMBRE_PROYECTO": ag["PRODUCTO_PROYECTO_NOMBRE"],
        "PROVINCIA":       ag["PROVINCIA_EJECUTORA_NOMBRE"],
        "DISTRITO":        ag["DISTRITO_EJECUTORA_NOMBRE"],
        "NIVEL_GOBIERNO":  ag["NIVEL_GOBIERNO_NOMBRE"],
        "EJECUTORA":       ag["EJECUTORA_NOMBRE"],
        "FUNCION":         ag["FUNCION_NOMBRE"],
        "MONTO_TOTAL":     monto,
        "ESTADO_EJECUCION": pc.if_else(pc.greater(monto, 0),
                                       "CON EJECUCIÓN", "SIN EJECUCIÓN"),
    }
    t = pa.table(cols)

    # las columnas del Banco de Inversiones, si hay de donde sacarlas
    mapa, faltan = {}, 0
    if banco and os.path.exists(banco):
        b = pq.read_table(banco)
        disponibles = [c for c in COLS_BANCO if c in b.column_names]
        clave = "CUI" if "CUI" in b.column_names else None
        if clave and disponibles:
            filas = b.select([clave] + disponibles).to_pylist()
            mapa = {str(f[clave]): f for f in filas}
            avisar(f"     Banco de Inversiones: {len(mapa):,} CUI desde "
                   f"{os.path.basename(banco)}")
    for c in COLS_BANCO:
        if mapa:
            vals = []
            for cui in t["CUI"].to_pylist():
                f = mapa.get(str(cui))
                if f is None:
                    faltan += 1
                vals.append(None if f is None else
                            (f.get(c) if c != "NOMBRE_PROYECTO_BI"
                             else f.get("NOMBRE") or f.get("NOMBRE_PROYECTO_BI")))
            t = t.append_column(c, pa.array([None if v is None else str(v) for v in vals],
                                            pa.string()))
        else:
            t = t.append_column(c, pa.array([None] * t.num_rows, pa.string()))
    if mapa and faltan:
        avisar(f"     AVISO: {faltan // len(COLS_BANCO):,} proyecto(s) sin par "
               f"en el Banco de Inversiones; sus columnas quedan vacias.")
    if not mapa:
        avisar("     AVISO: sin archivo del Banco de Inversiones; las 7 columnas "
               "registrales quedan vacias. Las otras 13 salen igual del MEF.")

    t = t.replace_schema_metadata(_meta(
        "proyectos de canon gasifero por año; MONTO_TOTAL = devengado, "
        "ESTADO_EJECUCION = MONTO_TOTAL > 0"))
    return _escribir(t, destino, avisar)


def cui_coincidentes(gasto, banco, destino, avisar=print):
    """Los CUI del gasto que tambien estan en el Banco de Inversiones.

    Verificado: son exactamente la interseccion, 17.895 de 25.963.
    """
    import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc
    if not (banco and os.path.exists(banco)):
        avisar("     CUI_Coincidentes: se omite, falta el archivo del Banco "
               "de Inversiones.")
        return None
    g = pq.read_table(gasto, columns=["PRODUCTO_PROYECTO"])
    gc = {v for v in pc.unique(g["PRODUCTO_PROYECTO"].combine_chunks()).to_pylist() if v}
    b = pq.read_table(banco, columns=["CUI"])
    bc = {str(v) for v in b["CUI"].to_pylist() if v is not None}
    v = sorted(gc & bc)
    avisar(f"     interseccion: {len(v):,} de {len(gc):,} CUI del gasto")
    t = pa.table({"PRODUCTO_PROYECTO": pa.array(v, pa.string())}) \
          .replace_schema_metadata(_meta(
              "CUI presentes en el gasto del MEF y en el Banco de Inversiones"))
    return _escribir(t, destino, avisar)


# ------------------------------------------------------------------ poblacion
def poblacion_distrital(origen, destino, avisar=print):
    """Poblacion por distrito y anio, quedandose SOLO con las filas distritales.

    Arregla un error que inflaba la poblacion de Cusco un 52 % en 2007 y un
    60 % en 2017. La tabla que usaba el tablero tomaba, para los 8 distritos
    que se llaman igual que su provincia (Cusco, Anta, Calca, Acomayo,
    Espinar, Paruro, Paucartambo, Urubamba), la poblacion de la PROVINCIA
    entera. El distrito de Cusco figuraba con 390.059 habitantes, mas que toda
    su provincia.

    El origen trae las dos cosas marcadas en una columna TIPO. Basta quedarse
    con 'DISTRITO'. Ver PLAN.md 24.1.
    """
    import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc
    avisar = avisar or (lambda *_: None)
    t = pq.read_table(origen)
    faltan = [c for c in ("TIPO", "AÑO", "PROVINCIA", "DISTRITO", "POBLACIÓN")
              if c not in t.column_names]
    if faltan:
        raise RuntimeError(
            f"ABORTA: a {os.path.basename(origen)} le faltan las columnas "
            f"{faltan}. Se esperaba la tabla de poblacion con TIPO "
            f"('DISTRITO'/'PROVINCIA'), AÑO, PROVINCIA, DISTRITO y POBLACIÓN.")

    antes = t.num_rows
    t = t.filter(pc.equal(pc.utf8_upper(pc.cast(t["TIPO"], pa.string())), "DISTRITO"))
    avisar(f"     {t.num_rows:,} filas distritales de {antes:,} "
           f"({antes - t.num_rows:,} eran totales de provincia)")
    if not t.num_rows:
        raise RuntimeError("ABORTA: ninguna fila con TIPO='DISTRITO'.")

    anios = pc.cast(t["AÑO"], pa.int64())
    pobl = pc.cast(t["POBLACIÓN"], pa.float64())
    cols = {"ANIO": anios,
            "PROVINCIA": pc.cast(t["PROVINCIA"], pa.string()),
            "DISTRITO": pc.cast(t["DISTRITO"], pa.string()),
            "POBLACION": pobl}
    if "UBIGEO" in t.column_names:
        cols["UBIGEO"] = pc.cast(t["UBIGEO"], pa.string())
    out = pa.table(cols).sort_by([("ANIO", "ascending"), ("PROVINCIA", "ascending"),
                                  ("DISTRITO", "ascending")])

    # control: el total por anio tiene que ser creible
    a = out.group_by("ANIO").aggregate([("POBLACION", "sum")]).sort_by("ANIO")
    pares = list(zip(a["ANIO"].to_pylist(), a["POBLACION_sum"].to_pylist()))
    avisar(f"     Cusco: {pares[0][1]:,.0f} hab en {pares[0][0]} -> "
           f"{pares[-1][1]:,.0f} en {pares[-1][0]}")
    # el censo 2007 dio 1.171.403; una proyeccion razonable no se va al doble
    primero = pares[0][1]
    if primero > 1_600_000:
        avisar(f"     AVISO: {primero:,.0f} habitantes en {pares[0][0]} es "
               f"demasiado para Cusco (censo 2007: 1.171.403). Revisar si se "
               f"colaron filas de provincia.")

    out = out.replace_schema_metadata(_meta(
        "poblacion por distrito y anio, solo filas TIPO='DISTRITO'; las de "
        "PROVINCIA se descartan porque inflaban a los distritos homonimos"))
    return _escribir(out, destino, avisar)


# ------------------------------------------------------------- panel distrital
# Solo gobiernos locales. Mezclar niveles rompe la comparacion: WANCHAQ
# encabezaria con 746 millones, pero eso es el Gobierno Regional, que esta
# registrado ahi. Ver PLAN.md 22.5.
NIVEL_LOCAL = "M"


def panel_distrital(gasto, destino, anios=None, avisar=print):
    """Una fila por distrito y anio: cuanto recibio y que hizo con el.

    Misma granularidad que la tabla del RENAMU, asi que entra en los mismos
    visuales sin tocar relaciones ni segmentadores.

    OJO con la tasa de ejecucion. El PIM del canon se registra SIN desagregar
    (TIPO_RECURSO '0', "CANON") y la ejecucion SI se desagrega por subcuenta.
    O sea que no existe un "% de ejecucion del canon gasifero": dividiria un
    devengado real entre un PIM de cero. Por eso PIM y PCT_EJECUTADO son de
    TODO el rubro 18, y el gasifero va aparte en DEVENGADO_GASIFERO.
    Ver PLAN.md 22.1.
    """
    import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc
    import collections
    avisar = avisar or (lambda *_: None)

    g = pq.read_table(gasto, columns=[
        "ANO_EJE", "MES_EJE", "PROVINCIA_EJECUTORA_NOMBRE",
        "DISTRITO_EJECUTORA_NOMBRE", "NIVEL_GOBIERNO", "MONTO_PIM",
        "MONTO_DEVENGADO", "RUBRO", "TIPO_RECURSO", "PRODUCTO_PROYECTO"])
    g = g.filter(pc.and_(pc.equal(_codigo_entero(g["RUBRO"]), conjuntos.RUBRO_CANON),
                         pc.equal(g["NIVEL_GOBIERNO"], NIVEL_LOCAL)))
    if anios:
        g = g.filter(pc.is_in(g["ANO_EJE"], value_set=pa.array(list(anios))))
    avisar(f"     canon de gobiernos locales: {g.num_rows:,} filas")

    gasif = set(conjuntos.TIPO_RECURSO_GASIFERO)
    acc = collections.defaultdict(
        lambda: {"pim": 0.0, "dev": 0.0, "dic": 0.0, "gas": 0.0,
                 "prov": "", "proy": set(), "con": set()})
    for anio, mes, prov, dist, pim, dev, tipo, cui in zip(
            g["ANO_EJE"].to_pylist(), g["MES_EJE"].to_pylist(),
            g["PROVINCIA_EJECUTORA_NOMBRE"].to_pylist(),
            g["DISTRITO_EJECUTORA_NOMBRE"].to_pylist(),
            g["MONTO_PIM"].to_pylist(), g["MONTO_DEVENGADO"].to_pylist(),
            g["TIPO_RECURSO"].to_pylist(), g["PRODUCTO_PROYECTO"].to_pylist()):
        if not dist:
            continue
        x = acc[(int(anio), dist)]
        x["prov"] = prov or x["prov"]
        x["pim"] += pim or 0.0
        d = dev or 0.0
        x["dev"] += d
        if mes == 12:
            x["dic"] += d
        if (tipo or "").strip() in gasif:
            x["gas"] += d
        if cui and cui.startswith(conjuntos.PREFIJO_PROYECTO):
            x["proy"].add(cui)
            if d > 0:
                x["con"].add(cui)

    filas = []
    for (anio, dist), x in sorted(acc.items()):
        n = len(x["proy"])
        sin = n - len(x["con"])
        filas.append({
            "ANIO": anio, "PROVINCIA": x["prov"], "DISTRITO": dist,
            "PIM": x["pim"], "DEVENGADO": x["dev"],
            "PCT_EJECUTADO": round(100 * x["dev"] / x["pim"], 2) if x["pim"] > 0 else None,
            "DEVENGADO_GASIFERO": x["gas"],
            "DEVENGADO_DICIEMBRE": x["dic"],
            # un anio parejo pondria 8,3 % en diciembre (1/12)
            "PCT_DICIEMBRE": round(100 * x["dic"] / x["dev"], 2) if x["dev"] > 0 else None,
            "PROYECTOS": n, "PROYECTOS_SIN_EJECUCION": sin,
            "PCT_SIN_EJECUCION": round(100 * sin / n, 2) if n else None,
        })

    tipos = {"ANIO": pa.int64(), "PROVINCIA": pa.string(), "DISTRITO": pa.string(),
             "PIM": pa.float64(), "DEVENGADO": pa.float64(),
             "PCT_EJECUTADO": pa.float64(), "DEVENGADO_GASIFERO": pa.float64(),
             "DEVENGADO_DICIEMBRE": pa.float64(), "PCT_DICIEMBRE": pa.float64(),
             "PROYECTOS": pa.int64(), "PROYECTOS_SIN_EJECUCION": pa.int64(),
             "PCT_SIN_EJECUCION": pa.float64()}
    t = pa.table({c: pa.array([f[c] for f in filas], tp) for c, tp in tipos.items()})
    t = t.replace_schema_metadata(_meta(
        "una fila por distrito y anio: canon recibido y ejecutado, solo "
        "gobiernos locales. PIM y PCT_EJECUTADO son del rubro 18 completo "
        "porque el presupuesto del canon no se desagrega por subcuenta."))
    d = len({f["DISTRITO"] for f in filas})
    avisar(f"     {len(filas):,} filas: {d} distritos x "
           f"{len({f['ANIO'] for f in filas})} anio(s)")
    return _escribir(t, destino, avisar)


# ------------------------------------------------------------ panel municipal
def _ubigeo(tabla, col_prov="PROVINCIA_EJECUTORA", col_dist="DISTRITO_EJECUTORA"):
    """Ubigeo de 5 digitos: 8 + provincia(2) + distrito(2).

    Los codigos hay que RELLENARLOS con ceros. Quien lee los CSV del MEF con
    pandas los convierte a entero y pierde el cero, asi que el mismo archivo
    puede traer '01' y '1' para la misma provincia segun el anio. Construir el
    ubigeo sin rellenar da '811' en vez de '80101' y no cruza con nada.
    """
    import pyarrow as pa, pyarrow.compute as pc
    return pc.binary_join_element_wise(
        pa.array(["8"] * tabla.num_rows),
        pc.utf8_lpad(pc.cast(tabla[col_prov], pa.string()), 2, "0"),
        pc.utf8_lpad(pc.cast(tabla[col_dist], pa.string()), 2, "0"), "")


def panel_municipal(gasto, destino, avisar=print):
    """Presupuesto y ejecucion de cada municipalidad distrital, TODOS los rubros.

    No es lo mismo que panel_distrital: aquel mira solo el canon (rubro 18),
    este mira el presupuesto municipal completo.

    Regla verificada contra la tabla del tablero sobre 1.897 filas de
    2009-2025: PIA coincide en 1.897 de 1.897. PIM en el 97,8 % y devengado en
    el 93,3 %; las diferencias que quedan son de centesimas de punto y
    corresponden a meses que el MEF reviso despues de que se armara aquella.
    Ver PLAN.md 28.
    """
    import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc
    avisar = avisar or (lambda *_: None)
    g = pq.read_table(gasto, columns=[
        "ANO_EJE", "NIVEL_GOBIERNO", "PROVINCIA_EJECUTORA", "DISTRITO_EJECUTORA",
        "PROVINCIA_EJECUTORA_NOMBRE", "DISTRITO_EJECUTORA_NOMBRE",
        "MONTO_PIA", "MONTO_PIM", "MONTO_DEVENGADO"])
    g = g.filter(pc.equal(g["NIVEL_GOBIERNO"], NIVEL_LOCAL))
    avisar(f"     gobiernos locales: {g.num_rows:,} filas")

    t = pa.table({"UBIGEO": _ubigeo(g), "ANIO": g["ANO_EJE"],
                  "PROVINCIA": g["PROVINCIA_EJECUTORA_NOMBRE"],
                  "DISTRITO": g["DISTRITO_EJECUTORA_NOMBRE"],
                  "PIA": g["MONTO_PIA"], "PIM": g["MONTO_PIM"],
                  "DEVENGADO": g["MONTO_DEVENGADO"]})
    a = t.group_by(["UBIGEO", "ANIO", "PROVINCIA", "DISTRITO"]).aggregate(
        [("PIA", "sum"), ("PIM", "sum"), ("DEVENGADO", "sum")])

    pim = pc.cast(a["PIM_sum"], pa.float64())
    dev = pc.cast(a["DEVENGADO_sum"], pa.float64())
    out = pa.table({
        "UBIGEO": a["UBIGEO"], "ANIO": pc.cast(a["ANIO"], pa.int64()),
        "PROVINCIA": a["PROVINCIA"], "DISTRITO": a["DISTRITO"],
        "PIA": pc.cast(a["PIA_sum"], pa.float64()), "PIM": pim, "DEVENGADO": dev,
        "PCT_EJECUCION": pc.if_else(pc.greater(pim, 0),
                                    pc.round(pc.multiply(pc.divide(dev, pim), 100), 2),
                                    pa.scalar(None, pa.float64())),
    }).sort_by([("ANIO", "ascending"), ("UBIGEO", "ascending")])
    out = out.replace_schema_metadata(_meta(
        "presupuesto y ejecucion por municipalidad distrital, todos los rubros; "
        "ubigeo = 8 + provincia(2) + distrito(2)"))
    avisar(f"     {out.num_rows:,} filas: "
           f"{len(set(out['UBIGEO'].to_pylist()))} distritos")
    return _escribir(out, destino, avisar)


# --------------------------------------------------------- proyectos con canon
def proyectos_canon(gasto, destino, avisar=print):
    """Proyectos de canon gasifero de las municipalidades, por distrito y año.

    Reemplaza a «Proyectos_Todos (CON CONTEO EJECUTADO», que se armaba a mano.
    La regla se recupero comparando con esa copia (diciembre de 2026):

      gasto, RUBRO 18, TIPO_RECURSO 7/8/M/N, NIVEL_GOBIERNO 'M',
      PRODUCTO_PROYECTO que empieza en 2; una fila por
      (CUI, año, provincia, distrito de la ejecutora).

    Reproduce sus 54 915 filas (las mismas claves, ni una de mas ni de menos)
    y TIPOS_RECURSO en las 54 915. MONTO_TOTAL coincide al centimo en 54 625
    (99,47 %); las 290 restantes difieren poco y se concentran en 2024 y
    2013, lo que es consistente con meses que el MEF reviso despues.

    El Banco de Inversiones no hace falta para armarla: los 17 895 CUI de la
    copia estan todos en el gasto con rubro 18 y en el Banco, y filtrar por el
    Banco no cambia ni una fila.
    """
    import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc
    import collections
    avisar = avisar or (lambda *_: None)
    g = pq.read_table(gasto, columns=[
        "ANO_EJE", "MES_EJE", "NIVEL_GOBIERNO", "PRODUCTO_PROYECTO",
        "PRODUCTO_PROYECTO_NOMBRE", "PROVINCIA_EJECUTORA_NOMBRE",
        "DISTRITO_EJECUTORA_NOMBRE", "MONTO_DEVENGADO", "RUBRO",
        "TIPO_RECURSO", "TIPO_RECURSO_NOMBRE"])
    g = _canon(g)
    g = g.filter(pc.and_(pc.equal(g["NIVEL_GOBIERNO"], NIVEL_LOCAL),
                         pc.starts_with(g["PRODUCTO_PROYECTO"],
                                        conjuntos.PREFIJO_PROYECTO)))
    avisar(f"     canon gasifero municipal, solo proyectos: {g.num_rows:,} filas")

    acc = collections.defaultdict(lambda: [0.0, set(), (-1, -1), None])
    for anio, mes, cui, nom, prov, dist, monto, tipo in zip(
            g["ANO_EJE"].to_pylist(), g["MES_EJE"].to_pylist(),
            g["PRODUCTO_PROYECTO"].to_pylist(),
            g["PRODUCTO_PROYECTO_NOMBRE"].to_pylist(),
            g["PROVINCIA_EJECUTORA_NOMBRE"].to_pylist(),
            g["DISTRITO_EJECUTORA_NOMBRE"].to_pylist(),
            g["MONTO_DEVENGADO"].to_pylist(),
            g["TIPO_RECURSO_NOMBRE"].to_pylist()):
        x = acc[(cui, int(anio), prov, dist)]
        x[0] += monto or 0.0
        if tipo:
            x[1].add(tipo.strip())
        # el nombre del mes mas reciente: el MEF a veces lo corrige en el año
        if (int(anio), int(mes or 0)) >= x[2]:
            x[2], x[3] = (int(anio), int(mes or 0)), nom
    claves = sorted(acc, key=lambda k: (k[1], k[2] or "", k[3] or "", k[0]))
    montos = [acc[k][0] for k in claves]
    t = pa.table({
        "CUI": pa.array([k[0] for k in claves], pa.string()),
        "NOMBRE_PROYECTO": pa.array([acc[k][3] for k in claves], pa.string()),
        "PROVINCIA": pa.array([k[2] for k in claves], pa.string()),
        "DISTRITO": pa.array([k[3] for k in claves], pa.string()),
        "MONTO_TOTAL": pa.array(montos, pa.float64()),
        "TIPOS_RECURSO": pa.array([", ".join(sorted(acc[k][1])) for k in claves],
                                  pa.string()),
        "AÑO": pa.array([k[1] for k in claves], pa.int64()),
        "ESTADO_EJECUCION": pa.array(["CON EJECUCIÓN" if m > 0 else "SIN EJECUCIÓN"
                                      for m in montos], pa.string()),
    }).replace_schema_metadata(_meta(
        "proyectos de canon gasifero municipal por CUI, año y distrito; "
        "MONTO_TOTAL = devengado de RUBRO 18 y TIPO_RECURSO 7/8/M/N, "
        "NIVEL_GOBIERNO M; ESTADO_EJECUCION = MONTO_TOTAL > 0"))
    avisar(f"     {len({k[0] for k in claves}):,} proyectos distintos")
    return _escribir(t, destino, avisar)


# ---------------------------------------------------------- canon per capita
def canon_per_capita(ingreso, poblacion, destino, avisar=print):
    """Canon gasifero que recibio cada municipalidad, entre su poblacion.

    Solo dinero municipal y sin los saldos del año anterior:
      ingreso, NIVEL_GOBIERNO 'M', RUBRO 18, TIPO_RECURSO_NOMBRE que contiene
      'CANON GASIFERO', GENERICA_NOMBRE distinta de SALDOS DE BALANCE;
      suma de MONTO_RECAUDADO por distrito y año.

    Los saldos de balance son plata de años anteriores que se vuelve a
    registrar como ingreso: contarlos sumaria dos veces el mismo canon.

    La poblacion se cruza por UBIGEO (8 + provincia + distrito), no por
    nombre: el INEI y el MEF escriben distinto seis nombres. Donde no hay
    poblacion de ese año (antes del primer tramo descargado, o un distrito
    que todavia no existia) la poblacion y el per capita quedan vacios.

    Verificado contra los valores esperados de 2025, en soles por persona:
    Cusco 286, Wanchaq 130, Santa Ana 1 687, Calca 670.
    """
    import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc
    import collections
    avisar = avisar or (lambda *_: None)
    t = pq.read_table(ingreso, columns=[
        "ANO_DOC", "NIVEL_GOBIERNO", "RUBRO", "TIPO_RECURSO_NOMBRE",
        "GENERICA_NOMBRE", "PROVINCIA_EJECUTORA", "DISTRITO_EJECUTORA",
        "PROVINCIA_EJECUTORA_NOMBRE", "DISTRITO_EJECUTORA_NOMBRE",
        "MONTO_RECAUDADO"])
    t = t.filter(pc.and_(
        pc.and_(pc.equal(t["NIVEL_GOBIERNO"], NIVEL_LOCAL),
                pc.equal(_codigo_entero(t["RUBRO"]), conjuntos.RUBRO_CANON)),
        pc.match_substring(pc.fill_null(t["TIPO_RECURSO_NOMBRE"], ""),
                           "CANON GASIFERO")))
    t = t.filter(pc.invert(pc.match_substring(
        pc.fill_null(t["GENERICA_NOMBRE"], ""), "SALDOS DE BALANCE")))
    avisar(f"     canon gasifero municipal, sin saldos de balance: "
           f"{t.num_rows:,} filas")

    monto = collections.defaultdict(float)
    nombres = {}
    for anio, ub, prov, dist, m in zip(
            t["ANO_DOC"].to_pylist(), _ubigeo(t).to_pylist(),
            t["PROVINCIA_EJECUTORA_NOMBRE"].to_pylist(),
            t["DISTRITO_EJECUTORA_NOMBRE"].to_pylist(),
            t["MONTO_RECAUDADO"].to_pylist()):
        monto[(int(anio), ub)] += m or 0.0
        nombres[ub] = (prov, dist)

    p = pq.read_table(poblacion, columns=["ANIO", "UBIGEO", "POBLACION"])
    pob = {(int(a), str(u)): v for a, u, v in zip(
        p["ANIO"].to_pylist(), p["UBIGEO"].to_pylist(),
        p["POBLACION"].to_pylist())}

    claves = sorted(monto)
    sin = sum(1 for k in claves if not pob.get(k))
    filas = []
    for k in claves:
        hab = pob.get(k)
        filas.append((k[0], k[1], nombres[k[1]][0], nombres[k[1]][1],
                      monto[k], hab, monto[k] / hab if hab else None))
    out = pa.table({
        "ANIO": pa.array([f[0] for f in filas], pa.int64()),
        "UBIGEO": pa.array([f[1] for f in filas], pa.string()),
        "PROVINCIA": pa.array([f[2] for f in filas], pa.string()),
        "DISTRITO": pa.array([f[3] for f in filas], pa.string()),
        "MONTO_CANON": pa.array([f[4] for f in filas], pa.float64()),
        "POBLACION": pa.array([f[5] for f in filas], pa.float64()),
        "CANON_PER_CAPITA": pa.array([f[6] for f in filas], pa.float64()),
    }).replace_schema_metadata(_meta(
        "canon gasifero municipal por habitante; MONTO_CANON = MONTO_RECAUDADO "
        "con NIVEL_GOBIERNO M, RUBRO 18, TIPO_RECURSO_NOMBRE con 'CANON "
        "GASIFERO' y sin GENERICA 'SALDOS DE BALANCE'; POBLACION del INEI "
        "cruzada por UBIGEO"))
    if sin:
        avisar(f"     {sin:,} fila(s) sin poblacion de ese año: per capita vacío")
    return _escribir(out, destino, avisar)


# ------------------------------------------------------- hallar los insumos
# Lector de la copia de poblacion del Observatorio (columnas TIPO, AÑO,
# PROVINCIA, DISTRITO, POBLACIÓN). El flujo ya NO la busca: la poblacion se
# descarga del INEI (poblacion.py). Se conserva para leer esa copia si se
# decide usarla como tramo 2007-2017.
COLS_POBLACION = {"TIPO", "AÑO", "PROVINCIA", "DISTRITO", "POBLACIÓN"}


def _buscar(carpeta, requiere, excluir=()):
    """Primer .parquet de la carpeta cuyo esquema tenga esas columnas."""
    import pyarrow.parquet as pq
    if not carpeta or not os.path.isdir(carpeta):
        return None
    for nombre in sorted(os.listdir(carpeta)):
        if not nombre.endswith(".parquet") or nombre in excluir:
            continue
        try:
            cols = set(pq.read_schema(os.path.join(carpeta, nombre)).names)
        except Exception:
            continue
        if requiere <= cols:
            return os.path.join(carpeta, nombre)
    return None


def hallar_poblacion(carpeta):
    """El archivo de poblacion del INEI que haya en la carpeta, si hay."""
    return _buscar(carpeta, COLS_POBLACION,
                   excluir={"poblacion_distrital.parquet"})


# ------------------------------------------------------------------ el flujo
# Solo tablas que usa el informe de Power BI. Las demas no se generan.
# El numero es cuantas referencias tiene en los 105 visuales (la de la tabla
# que reemplaza, si es nueva).
TABLAS = [
    ("banco_inversiones",         0, "Banco de Inversiones (consulta publica)"),
    ("Dim_anio",                 26, "MEF"),
    ("Dim_provincia",            19, "MEF"),
    ("Dim_distrito",             16, "MEF"),
    ("ultimos proyectos",         3, "MEF + Banco de Inversiones"),
    ("proyectos_canon",           0, "MEF (reemplaza a Proyectos_Todos)"),
    ("panel_municipal",           1, "MEF (presupuesto municipal)"),
    ("poblacion_distrital",       1, "INEI (descarga de gob.pe)"),
    ("canon_per_capita",         11, "MEF + INEI"),
]

# Que necesita cada tabla: los parquet del MEF y otras tablas de esta lista,
# que se calculan antes en la misma corrida.
DEPENDE = {
    "banco_inversiones":   ({"gasto"}, ()),
    "Dim_anio":            ({"ingreso", "gasto"}, ()),
    "Dim_provincia":       ({"ingreso", "gasto"}, ()),
    "Dim_distrito":        ({"ingreso", "gasto"}, ()),
    "ultimos proyectos":   ({"gasto"}, ("banco_inversiones",)),
    "proyectos_canon":     ({"gasto"}, ()),
    "panel_municipal":     ({"gasto"}, ()),
    "poblacion_distrital": (set(), ()),
    "canon_per_capita":    ({"ingreso"}, ("poblacion_distrital",)),
}


def que_correr(pedidas=None):
    """Las tablas a calcular, con sus dependencias, en el orden de TABLAS."""
    todas = [n for n, _, _ in TABLAS]
    if not pedidas:
        return todas
    quiero = set()

    def agregar(n):
        if n in quiero:
            return
        quiero.add(n)
        for dep in DEPENDE[n][1]:
            agregar(dep)

    for n in pedidas:
        agregar(n)
    return [n for n in todas if n in quiero]


def insumos(pedidas=None):
    """Los parquet del MEF ('ingreso', 'gasto') que hacen falta."""
    r = set()
    for n in que_correr(pedidas):
        r |= DEPENDE[n][0]
    return r


def correr(ingreso, gasto, carpeta=None, banco=None, avisar=print, paso=None,
           cancelado=None, progreso=None, consultar_banco=True, tablas=None):
    """Regenera las tablas derivadas desde los parquet del MEF.

    `tablas`: solo esas (y lo que necesiten); None = todas. Lo unico que sale
    a la red es el Banco de Inversiones y, la primera vez, el cuadro de
    poblacion del INEI.
    """
    from cancelar import revisar
    avisar = avisar or (lambda *_: None)
    carpeta = carpeta or os.path.dirname(os.path.abspath(gasto or ingreso))
    os.makedirs(carpeta, exist_ok=True)
    elegidas = que_correr(tablas)
    faltan = [n for n, r in (("ingreso", ingreso), ("gasto", gasto))
              if n in insumos(tablas) and not (r and os.path.exists(r))]
    if faltan:
        raise RuntimeError("Falta generar " + " y ".join(faltan) + ": las "
                           "tablas pedidas se calculan a partir de su parquet.")

    def marcar(n, estado, detalle=""):
        if paso:
            paso(n, estado, detalle)

    def ruta(nombre):
        return os.path.join(carpeta, nombre + ".parquet")

    # El Banco de Inversiones va PRIMERO porque «ultimos proyectos» lo
    # consume. La primera vez son ~20.000 consultas, cerca de hora y media;
    # despues solo los CUI nuevos del mes.
    # consultar_banco decide si se SALE A PREGUNTAR, no si se usa el archivo.
    # Si ya esta en la carpeta de corridas anteriores, se usa igual.
    if not banco:
        banco = ruta("banco_inversiones")

    def traer_banco():
        import banco as bi
        import pyarrow.parquet as pq, pyarrow.compute as pc
        if not consultar_banco:
            avisar("     se omite la consulta; se usa el archivo que haya.")
            return None
        t = pq.read_table(gasto, columns=["PRODUCTO_PROYECTO"])
        cuis = sorted(v for v in pc.unique(
            t["PRODUCTO_PROYECTO"].combine_chunks()).to_pylist()
            if v and str(v).startswith(conjuntos.PREFIJO_PROYECTO))
        avisar(f"     {len(cuis):,} CUI de proyecto en el gasto")
        bi.traer(cuis, banco, avisar=avisar, progreso=progreso,
                 cancelado=cancelado)
        return pq.read_table(banco)

    hechas, omitidas = [], []
    trabajos = [
        ("banco_inversiones", traer_banco),
        ("Dim_anio",         lambda: dim_anio(ingreso, gasto, ruta("Dim_anio"),
                                              avisar=avisar)),
        ("Dim_provincia",    lambda: dim_provincia(ingreso, gasto,
                                                   ruta("Dim_provincia"), avisar=avisar)),
        ("Dim_distrito",     lambda: dim_distrito(ingreso, gasto,
                                                  ruta("Dim_distrito"), avisar=avisar)),
        ("ultimos proyectos", lambda: ultimos_proyectos(gasto,
                                                        ruta("ultimos proyectos"),
                                                        banco=banco, avisar=avisar)),
        ("proyectos_canon",  lambda: proyectos_canon(gasto, ruta("proyectos_canon"),
                                                     avisar=avisar)),
        ("panel_municipal",  lambda: panel_municipal(gasto,
                                                     ruta("panel_municipal"),
                                                     avisar=avisar)),
        ("poblacion_distrital", lambda: __import__("poblacion").construir(
            ruta("poblacion_distrital"), os.path.join(carpeta, "crudos"),
            avisar=avisar, cancelado=cancelado)),
        ("canon_per_capita", lambda: canon_per_capita(
            ingreso, ruta("poblacion_distrital"), ruta("canon_per_capita"),
            avisar=avisar)),
    ]
    numero = {n: i for i, (n, _, _) in enumerate(TABLAS, 1)}
    trabajos = [(n, h) for n, h in trabajos if n in elegidas]
    for k, (nombre, hacer) in enumerate(trabajos, 1):
        revisar(cancelado)
        i = numero[nombre]
        marcar(i, "curso", nombre)
        avisar(f"{k}/{len(trabajos)}  {nombre}")
        t = hacer()
        if t is None:
            omitidas.append(nombre)
            marcar(i, "hecho", "omitida")
        else:
            hechas.append((nombre, t.num_rows))
            marcar(i, "hecho", f"{tema.miles(t.num_rows)} filas")
    # El diccionario se escribe SIEMPRE, aunque alguna tabla se haya omitido:
    # tambien sirve saber que existe y por que falta.
    import documentar
    documentar.escribir(carpeta, dict(hechas), avisar=avisar)

    avisar("")
    avisar(f"Listo: {len(hechas)} tabla(s) en {carpeta}")
    if omitidas:
        avisar(f"Omitidas por falta de fuente: {', '.join(omitidas)}")
    return {"carpeta": carpeta, "hechas": hechas, "omitidas": omitidas,
            "filas": sum(n for _, n in hechas)}


def _cli():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    def opcion(nombre, defecto=None):
        return args[args.index(nombre) + 1] if nombre in args else defecto
    if args[0] == "scatter":
        gasto = opcion("--gasto")
        empleo = opcion("--empleo")
        destino = opcion("--destino", "Scatter_MesAnio.parquet")
        if not (gasto and empleo):
            print("faltan --gasto y --empleo", file=sys.stderr)
            return 2
        scatter_mes_anio(gasto, empleo, destino)
        return 0
    if args[0] == "todas":
        ing, gas = opcion("--ingreso"), opcion("--gasto")
        if not (ing and gas):
            print("faltan --ingreso y --gasto", file=sys.stderr)
            return 2
        correr(ing, gas, opcion("--carpeta"), opcion("--banco"))
        return 0
    if args[0] == "panel":
        gas = opcion("--gasto")
        if not gas:
            print("falta --gasto", file=sys.stderr)
            return 2
        panel_distrital(gas, opcion("--destino", "panel_distrital.parquet"))
        return 0
    if args[0] == "devengado":
        gasto = opcion("--gasto")
        destino = opcion("--destino", "Tabla_Devengado_Anio.parquet")
        extra = opcion("--extra")      # JSON: {"2007": 123, "2008": 456}
        if not gasto:
            print("falta --gasto", file=sys.stderr)
            return 2
        import json
        devengado_anio(gasto, destino,
                       json.load(open(extra)) if extra else None)
        return 0
    print(f"tabla desconocida: {args[0]}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_cli())
