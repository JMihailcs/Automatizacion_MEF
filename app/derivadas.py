#!/usr/bin/env python3
"""Las tablas que el tablero NO toma del MEF directo, sino que calcula.

Hasta ahora estas tablas se armaban a mano y nadie habia escrito con que
criterio. Este modulo las reconstruye desde los parquet base, de forma que la
definicion viva en el codigo y no en la memoria de quien las hizo.

  python app/derivadas.py scatter   --gasto G.parquet --empleo E.parquet
  python app/derivadas.py devengado --gasto G.parquet [--extra viejos.json]

Reglas medidas, no supuestas (ver PLAN.md seccion 14).
"""
import datetime, os, sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import conjuntos  # noqa: E402


def _canon(tabla, col_rubro="RUBRO", col_tipo="TIPO_RECURSO"):
    """Filtra a canon gasifero. Acepta RUBRO como texto o entero.

    El filtro esta verificado contra la tabla del tablero: reproduce sus
    56.550 claves (anio, proyecto) sin una sola diferencia.
    """
    import pyarrow as pa, pyarrow.compute as pc
    rubro = tabla[col_rubro]
    if not pa.types.is_integer(rubro.type):
        rubro = pc.cast(rubro, pa.int64())   # '08' y '8' castean al mismo 8
    return tabla.filter(pc.and_(
        pc.equal(rubro, conjuntos.RUBRO_CANON),
        pc.is_in(tabla[col_tipo],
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
