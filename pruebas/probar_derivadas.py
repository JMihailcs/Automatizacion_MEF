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

        # --- Banco de Inversiones: el mapeo y el caso "no esta" -------------
        import banco
        f = banco._fila("2431519", {
            "DES_ESTADO": "ACTIVO", "DES_NOMBRE": "ALGO",
            "DES_TIPO_INVERSION": "IOARR", "DES_SITUACION": "APROBADO",
            "MONTO_VIABLE": 291416.01, "MONTO_INVERSION": 377358.03})
        ok(f["ESTADO"] == "ACTIVO" and f["SITUACION"] == "APROBADO"
           and f["TIPO_FORMATO"] == "IOARR",
           "mapea DES_ESTADO/DES_SITUACION/DES_TIPO_INVERSION")
        ok(f["COSTO_VIABLE"] == 291416.01,
           "COSTO_VIABLE sale de MONTO_VIABLE")
        ok(f["COSTO_ACTUALIZADO"] == 377358.03,
           "sin MONTO_ACTUALIZADO cae a MONTO_INVERSION")
        f2 = banco._fila("2431519", {"MONTO_ACTUALIZADO": 9.0,
                                     "MONTO_INVERSION": 1.0})
        ok(f2["COSTO_ACTUALIZADO"] == 9.0,
           "con MONTO_ACTUALIZADO, ese manda")
        vacio = banco._fila("2001621", None)
        ok(vacio["ESTADO"] == "NO REGISTRADO" and vacio["SITUACION"] is None,
           "un CUI que el Banco no tiene queda como NO REGISTRADO")
        # --- panel distrital ------------------------------------------------
        g2 = pa.table({
            "ANO_EJE": [2025]*6, "MES_EJE": [1, 12, 12, 3, 1, 1],
            "PROVINCIA_EJECUTORA_NOMBRE": ["CUSCO"]*6,
            "DISTRITO_EJECUTORA_NOMBRE": ["CUSCO"]*5 + ["OTRO"],
            "NIVEL_GOBIERNO": ["M"]*5 + ["R"],      # el regional NO entra
            "MONTO_PIM": [1000.0, 0.0, 0.0, 0.0, 0.0, 9999.0],
            "MONTO_DEVENGADO": [0.0, 300.0, 100.0, 100.0, 0.0, 9999.0],
            "RUBRO": [18]*5 + [18],
            "TIPO_RECURSO": ["0", "N", "H", "N", "N", "N"],
            "PRODUCTO_PROYECTO": ["3000", "2001", "2002", "2001", "2003", "2009"],
        })
        gp = os.path.join(tmp, "g2.parquet")
        pq.write_table(g2, gp)
        pp = os.path.join(tmp, "panel.parquet")
        t = derivadas.panel_distrital(gp, pp, avisar=lambda *_: None)
        ok(t.num_rows == 1 and t["DISTRITO"][0].as_py() == "CUSCO",
           "deja fuera los niveles que no son gobierno local")
        r = t.to_pylist()[0]
        ok(r["PIM"] == 1000.0 and r["DEVENGADO"] == 500.0,
           "suma el PIM del rubro completo y todo el devengado")
        ok(r["PCT_EJECUTADO"] == 50.0, "la tasa es devengado sobre PIM del rubro")
        ok(r["DEVENGADO_GASIFERO"] == 400.0,
           "el gasifero va aparte: no cuenta el canon minero")
        ok(r["PCT_DICIEMBRE"] == 80.0, "concentracion en diciembre: 400 de 500")
        ok(r["PROYECTOS"] == 3 and r["PROYECTOS_SIN_EJECUCION"] == 1,
           "cuenta proyectos unicos; el 2003 no devengo nada")
        ok(abs(r["PCT_SIN_EJECUCION"] - 33.33) < 0.01,
           "y el porcentaje sin ejecucion sale de ahi")

        # --- panel municipal: el ubigeo con ceros ---------------------------
        # El error que esto cubre: construir el ubigeo sin rellenar da '811'
        # en vez de '80101'. El mismo archivo del MEF trae '01' y '1' para la
        # misma provincia segun el anio, porque pandas pierde el cero.
        g3 = pa.table({
            "ANO_EJE": [2021]*4,
            "NIVEL_GOBIERNO": ["M", "M", "R", "M"],   # el regional NO entra
            "PROVINCIA_EJECUTORA": ["01", "1", "01", "13"],
            "DISTRITO_EJECUTORA": ["01", "1", "01", "05"],
            "PROVINCIA_EJECUTORA_NOMBRE": ["CUSCO"]*3 + ["URUBAMBA"],
            "DISTRITO_EJECUTORA_NOMBRE": ["CUSCO"]*3 + ["MARAS"],
            "MONTO_PIA": [100.0, 50.0, 999.0, 10.0],
            "MONTO_PIM": [200.0, 100.0, 999.0, 40.0],
            "MONTO_DEVENGADO": [150.0, 90.0, 999.0, 10.0],
        })
        gm = os.path.join(tmp, "g3.parquet")
        pq.write_table(g3, gm)
        pm = os.path.join(tmp, "pm.parquet")
        t = derivadas.panel_municipal(gm, pm, avisar=lambda *_: None)
        filas = {r["UBIGEO"]: r for r in t.to_pylist()}
        ok(set(filas) == {"80101", "81305"},
           "el ubigeo se rellena con ceros: '1'/'1' y '01'/'01' son el mismo")
        ok(filas["80101"]["PIA"] == 150.0 and filas["80101"]["PIM"] == 300.0,
           "y por eso las dos escrituras del mismo distrito se SUMAN")
        ok(filas["80101"]["DEVENGADO"] == 240.0,
           "sin colarse el nivel regional, que comparte ubigeo")
        ok(filas["80101"]["PCT_EJECUCION"] == 80.0, "240 sobre 300 es 80 %")
        ok(filas["81305"]["PCT_EJECUCION"] == 25.0, "y 10 sobre 40 es 25 %")

        # --- canon per capita: los cuatro valores de control de 2025 -------
        # Montos y poblacion reales de 2025 (ingreso del MEF y cuadro del
        # INEI). Cada distrito trae ademas filas que NO deben contar: saldos
        # de balance, otro nivel de gobierno, otro canon, otro rubro.
        reales = [("01", "01", "CUSCO", "CUSCO", 34223082.87, 119732),
                  ("01", "08", "CUSCO", "WANCHAQ", 8015330.08, 61650),
                  ("09", "01", "LA CONVENCION", "SANTA ANA", 48753885.13, 28908),
                  ("04", "01", "CALCA", "CALCA", 16207121.38, 24188)]
        filas_ing = []
        for prov, dist, pn, dn, monto, _ in reales:
            base = {"ANO_DOC": 2025, "PROVINCIA_EJECUTORA": prov,
                    "DISTRITO_EJECUTORA": dist,
                    "PROVINCIA_EJECUTORA_NOMBRE": pn,
                    "DISTRITO_EJECUTORA_NOMBRE": dn}
            filas_ing += [
                dict(base, NIVEL_GOBIERNO="M", RUBRO="18",
                     TIPO_RECURSO_NOMBRE="SUB CUENTA - CANON GASIFERO, REGALIAS",
                     GENERICA_NOMBRE="DONACIONES Y TRANSFERENCIAS",
                     MONTO_RECAUDADO=monto * 0.75),
                dict(base, NIVEL_GOBIERNO="M", RUBRO="18",
                     TIPO_RECURSO_NOMBRE="SUB CUENTA - CANON GASIFERO, RENTA",
                     GENERICA_NOMBRE="DONACIONES Y TRANSFERENCIAS",
                     MONTO_RECAUDADO=monto * 0.25),
                dict(base, NIVEL_GOBIERNO="M", RUBRO="18",
                     TIPO_RECURSO_NOMBRE="SUB CUENTA - CANON GASIFERO, REGALIAS",
                     GENERICA_NOMBRE="SALDOS DE BALANCE",
                     MONTO_RECAUDADO=9e8),
                dict(base, NIVEL_GOBIERNO="R", RUBRO="18",
                     TIPO_RECURSO_NOMBRE="SUB CUENTA - CANON GASIFERO, RENTA",
                     GENERICA_NOMBRE="DONACIONES Y TRANSFERENCIAS",
                     MONTO_RECAUDADO=9e8),
                dict(base, NIVEL_GOBIERNO="M", RUBRO="18",
                     TIPO_RECURSO_NOMBRE="SUB CUENTA - CANON MINERO",
                     GENERICA_NOMBRE="DONACIONES Y TRANSFERENCIAS",
                     MONTO_RECAUDADO=9e8),
                dict(base, NIVEL_GOBIERNO="M", RUBRO="07",
                     TIPO_RECURSO_NOMBRE="CANON GASIFERO",
                     GENERICA_NOMBRE="DONACIONES Y TRANSFERENCIAS",
                     MONTO_RECAUDADO=9e8),
            ]
        # un año sin poblacion: el monto queda, el per capita no
        filas_ing.append(dict(filas_ing[0], ANO_DOC=2012))
        ing = os.path.join(tmp, "ing.parquet")
        pq.write_table(pa.Table.from_pylist(filas_ing), ing)
        pob = os.path.join(tmp, "pob.parquet")
        pq.write_table(pa.table({
            "ANIO": [2025] * 4,
            "UBIGEO": ["8" + p + d for p, d, *_ in reales],
            "PROVINCIA": [r[2] for r in reales],
            "DISTRITO": [r[3] for r in reales],
            "POBLACION": [float(r[5]) for r in reales]}), pob)
        pc_ = os.path.join(tmp, "canon_per_capita.parquet")
        t = derivadas.canon_per_capita(ing, pob, pc_, avisar=lambda *_: None)
        por = {(r["ANIO"], r["DISTRITO"]): r for r in t.to_pylist()}
        esperado = {"CUSCO": 286, "WANCHAQ": 130, "SANTA ANA": 1687, "CALCA": 670}
        for dist, soles in esperado.items():
            r = por[(2025, dist)]
            ok(round(r["CANON_PER_CAPITA"]) == soles,
               f"canon per capita 2025 de {dist}: {soles} soles por persona")
        ok(abs(por[(2025, "CUSCO")]["MONTO_CANON"] - 34223082.87) < 0.01,
           "sin saldos de balance, sin el regional, sin otro canon ni rubro")
        ok(por[(2025, "WANCHAQ")]["UBIGEO"] == "80108"
           and por[(2025, "WANCHAQ")]["POBLACION"] == 61650.0,
           "trae el monto, la poblacion y el ubigeo con que se cruzaron")
        ok(por[(2012, "CUSCO")]["MONTO_CANON"] > 0
           and por[(2012, "CUSCO")]["POBLACION"] is None
           and por[(2012, "CUSCO")]["CANON_PER_CAPITA"] is None,
           "sin poblacion de ese año, el per capita queda vacio, no en cero")

        # --- proyectos con canon por distrito -------------------------------
        g4 = pa.table({
            "ANO_EJE": [2024, 2024, 2024, 2024, 2024, 2024, 2024],
            "MES_EJE": [1, 5, 3, 1, 1, 1, 1],
            "NIVEL_GOBIERNO": ["M", "M", "M", "R", "M", "M", "M"],
            "PRODUCTO_PROYECTO": ["2001", "2001", "2002", "2001", "3000",
                                  "2003", "2001"],
            "PRODUCTO_PROYECTO_NOMBRE": ["VIEJO", "NUEVO", "B", "R", "ACC",
                                         "C", "X"],
            "PROVINCIA_EJECUTORA_NOMBRE": ["CUSCO"] * 6 + ["CALCA"],
            "DISTRITO_EJECUTORA_NOMBRE": ["CUSCO"] * 6 + ["CALCA"],
            "MONTO_DEVENGADO": [10.0, 5.0, 0.0, 99.0, 99.0, 99.0, 7.0],
            "RUBRO": ["18", "18", "18", "18", "18", "18", "18"],
            "TIPO_RECURSO": ["N", "M", "N", "N", "N", "A", "N"],
            "TIPO_RECURSO_NOMBRE": ["SUB CUENTA - CANON GASIFERO, REGALIAS",
                                    "SUB CUENTA - CANON GASIFERO, RENTA",
                                    "SUB CUENTA - CANON GASIFERO, REGALIAS",
                                    "x", "x", "REGALIAS MINERAS",
                                    "SUB CUENTA - CANON GASIFERO, REGALIAS"],
        })
        gpc = os.path.join(tmp, "g4.parquet")
        pq.write_table(g4, gpc)
        t = derivadas.proyectos_canon(gpc, os.path.join(tmp, "pc.parquet"),
                                      avisar=lambda *_: None)
        ok(t.column_names == ["CUI", "NOMBRE_PROYECTO", "PROVINCIA",
                              "DISTRITO", "MONTO_TOTAL", "TIPOS_RECURSO",
                              "AÑO", "ESTADO_EJECUCION"],
           "proyectos_canon tiene las columnas de la tabla que reemplaza")
        filas = {(r["CUI"], r["DISTRITO"]): r for r in t.to_pylist()}
        ok(set(filas) == {("2001", "CUSCO"), ("2002", "CUSCO"),
                          ("2001", "CALCA")},
           "solo municipal, solo proyectos, solo canon gasifero; por distrito")
        r = filas[("2001", "CUSCO")]
        ok(r["MONTO_TOTAL"] == 15.0 and r["TIPOS_RECURSO"] ==
           "SUB CUENTA - CANON GASIFERO, REGALIAS, SUB CUENTA - CANON GASIFERO, RENTA",
           "suma el devengado y lista los tipos de recurso, ordenados")
        ok(r["NOMBRE_PROYECTO"] == "NUEVO", "el nombre es el del mes mas reciente")
        ok(filas[("2002", "CUSCO")]["ESTADO_EJECUCION"] == "SIN EJECUCIÓN"
           and r["ESTADO_EJECUCION"] == "CON EJECUCIÓN",
           "ESTADO_EJECUCION es MONTO_TOTAL > 0")

        # --- que se corre para cada tabla ----------------------------------
        ok(derivadas.que_correr(["canon_per_capita"]) ==
           ["poblacion_distrital", "canon_per_capita"],
           "canon per capita arrastra a la poblacion")
        ok(derivadas.insumos(["poblacion_distrital"]) == set(),
           "la poblacion no necesita los parquet del MEF")
        ok(derivadas.insumos(["canon_per_capita"]) == {"ingreso"}
           and derivadas.insumos(["proyectos_canon"]) == {"gasto"},
           "cada tabla pide solo el parquet que usa")
        ok(derivadas.que_correr(["ultimos proyectos"]) ==
           ["banco_inversiones", "ultimos proyectos"],
           "«ultimos proyectos» consulta antes el Banco de Inversiones")
        nombres = [n for n, _, _ in derivadas.TABLAS]
        ok(not {"CUI_Coincidentes", "censo_empleo", "panel_distrital"}
           & set(nombres),
           "CUI_Coincidentes, el censo y el panel distrital ya no se generan")

        ok(set(banco.COLUMNAS) == {"CUI", "ESTADO", "NOMBRE", "TIPO_FORMATO",
                                   "SITUACION", "COSTO_VIABLE",
                                   "COSTO_ACTUALIZADO", "FASE_EJECUCION",
                                   "REGISTRO_CIERRE"},
           "las columnas son las que el tablero espera")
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
