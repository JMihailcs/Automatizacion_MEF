#!/usr/bin/env python3
"""El filtro de canon gasifero y las tablas derivadas.

El filtro se recupero de los parquet del tablero (PLAN.md 14.1) y es la regla
de la que cuelgan todas las cifras de canon. Si se rompe, el tablero muestra
otra cosa sin avisar.
"""
import os, sys, tempfile, shutil

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import pyarrow as pa, pyarrow.parquet as pq
import conjuntos, derivadas

fallos = []


def ok(cond, que):
    print(f"  {'OK  ' if cond else 'FALLA'}  {que}")
    if not cond:
        fallos.append(que)


def gasto_falso(rubro_texto=False):
    """Seis filas: dos de canon, cuatro que NO lo son por distintos motivos."""
    rubro = ["18", "18", "18", "09", "18", "13"]
    return pa.table({
        "ANO_EJE": [2024] * 6,
        "MES_EJE": [1, 2, 1, 1, 1, 1],
        "RUBRO": pa.array(rubro, pa.string()) if rubro_texto
                 else pa.array([int(r) for r in rubro], pa.int64()),
        # 'A' no es gasifero; el '7' bajo rubro 09 y 13 es OTRA COSA
        "TIPO_RECURSO": ["N", "M", "A", "7", "7", "7"],
        "MONTO_DEVENGADO": [100.0, 200.0, 999.0, 999.0, 400.0, 999.0],
        "PRODUCTO_PROYECTO": ["2001621"] * 6,
    })


def main():
    tmp = tempfile.mkdtemp(prefix="mefderiv")
    try:
        # --- el filtro ------------------------------------------------------
        t = derivadas._canon(gasto_falso())
        ok(t.num_rows == 3, "toma los tipos 7, 8, M y N bajo el rubro 18")
        ok(sum(t["MONTO_DEVENGADO"].to_pylist()) == 700.0,
           "suma 100+200+400 y deja fuera los 999")
        ok(derivadas._canon(gasto_falso(rubro_texto=True)).num_rows == 3,
           "acepta RUBRO como texto ('08' y '8' valen lo mismo)")
        ok("A" not in derivadas._canon(gasto_falso())["TIPO_RECURSO"].to_pylist(),
           "descarta un TIPO_RECURSO que no es gasifero")
        # el caso que importa: el mismo codigo bajo otro rubro es otra cosa
        solo7 = gasto_falso().filter(
            pa.compute.equal(gasto_falso()["TIPO_RECURSO"], "7"))
        ok(derivadas._canon(solo7).num_rows == 1,
           "el tipo '7' solo cuenta bajo el rubro 18, no bajo el 09 ni el 13")
        ok(set(conjuntos.TIPO_RECURSO_GASIFERO) == {"7", "8", "M", "N"}
           and conjuntos.RUBRO_CANON == 18,
           "las constantes son las verificadas contra el tablero")

        # --- devengado por anio --------------------------------------------
        g = os.path.join(tmp, "g.parquet")
        pq.write_table(gasto_falso(), g)
        d = os.path.join(tmp, "d.parquet")
        t = derivadas.devengado_anio(g, d, avisar=lambda *_: None)
        ok(t.num_rows == 1 and t["Suma_Devengado"][0].as_py() == 700.0,
           "devengado_anio agrupa por anio con el filtro de canon")
        t = derivadas.devengado_anio(g, d, extra={"2007": 55.0},
                                     avisar=lambda *_: None)
        ok(t["AÑO"].to_pylist() == [2007, 2024],
           "los anios del clasificador viejo entran por 'extra', ordenados")
        t = derivadas.devengado_anio(g, d, extra={"2024": 1.0},
                                     avisar=lambda *_: None)
        ok(t["Suma_Devengado"].to_pylist() == [700.0],
           "un extra que pisa un anio ya calculado se ignora")
        md = pq.ParquetFile(d).schema_arrow.metadata or {}
        ok(b"RUBRO=18" in md.get(b"devengado", b""),
           "el parquet lleva escrita la regla con la que se armo")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if fallos:
        print(f"{len(fallos)} prueba(s) fallaron.")
        return 1
    print("todas las pruebas pasan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
