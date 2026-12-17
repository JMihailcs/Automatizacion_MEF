#!/usr/bin/env python3
"""Las tablas que el tablero NO toma del MEF directo, sino que calcula.

Hasta ahora estas tablas se armaban a mano y nadie habia escrito con que
criterio. Este modulo las reconstruye desde los parquet base, de forma que la
definicion viva en el codigo y no en la memoria de quien las hizo.

  python app/derivadas.py scatter --gasto G.parquet --empleo E.parquet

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
    print(f"tabla desconocida: {args[0]}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_cli())
