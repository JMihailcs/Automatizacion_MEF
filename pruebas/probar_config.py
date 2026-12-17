#!/usr/bin/env python3
"""UNA carpeta para todas las tablas, y migrar sin perder lo configurado.

Antes habia una ruta por archivo: el parquet de ingreso podia quedar en un
sitio, el de gasto en otro y las derivadas en un tercero. Ahora hay una sola
carpeta. Lo que esto cubre es que al actualizar NO se pierda la carpeta que la
persona ya habia elegido.
"""
import json, os, shutil, sys, tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import pyarrow as pa, pyarrow.parquet as pq
import conjuntos, derivadas, flujo

fallos = []


def ok(cond, que):
    print(f"  {'OK  ' if cond else 'FALLA'}  {que}")
    if not cond:
        fallos.append(que)


def con_config(datos, tmp):
    ruta = os.path.join(tmp, "config.json")
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f)
    flujo.CONFIG = ruta
    return flujo.leer_config()


def main():
    tmp = tempfile.mkdtemp(prefix="mefcfg")
    original = flujo.CONFIG
    try:
        # --- migracion desde una ruta por archivo --------------------------
        destino = os.path.join(tmp, "BI")
        os.makedirs(destino, exist_ok=True)
        cfg = con_config({"parquet": {
            "ingreso": os.path.join(destino, "cusco_ingresos.parquet"),
            "gasto":   os.path.join(destino, "cusco_gastos.parquet")}}, tmp)
        ok(cfg["carpeta"] == destino,
           "migra la carpeta desde las rutas por archivo de la version vieja")
        ok("parquet" not in cfg, "y deja de arrastrar la clave vieja")

        # el formato mas viejo todavia: una sola cadena
        cfg = con_config({"parquet": os.path.join(destino, "x.parquet")}, tmp)
        ok(cfg["carpeta"] == destino, "migra tambien desde la ruta unica")

        # --- sin configuracion previa --------------------------------------
        cfg = con_config({}, tmp)
        ok(bool(cfg.get("carpeta")), "sin configuracion, cae a una por defecto")

        # --- las rutas salen de la carpeta ---------------------------------
        cfg = con_config({"carpeta": destino}, tmp)
        for c in conjuntos.TODOS.values():
            r = flujo.ruta_parquet(c.clave, cfg)
            ok(os.path.dirname(r) == destino and os.path.basename(r) == c.parquet,
               f"{c.clave} queda en la carpeta, con su nombre de siempre")
        ok(flujo.carpeta_salida(cfg) == destino, "carpeta_salida devuelve esa")

        # --- guardar y releer ----------------------------------------------
        otra = os.path.join(tmp, "OTRA")
        flujo.guardar_carpeta(otra)
        ok(flujo.leer_config()["carpeta"] == os.path.normpath(otra),
           "guardar_carpeta persiste y se relee")

        # --- hallar los insumos por su contenido ---------------------------
        ok(derivadas.hallar_poblacion(tmp) is None,
           "sin archivo de poblacion devuelve None, no revienta")
        buena = pa.table({"TIPO": ["DISTRITO", "PROVINCIA"], "AÑO": ["2007"] * 2,
                          "PROVINCIA": ["CUSCO"] * 2, "DISTRITO": ["CUSCO", "CUSCO"],
                          "POBLACIÓN": [115867, 390059]})
        pq.write_table(buena, os.path.join(tmp, "algun_nombre_raro.parquet"))
        hallada = derivadas.hallar_poblacion(tmp)
        ok(hallada is not None and hallada.endswith("algun_nombre_raro.parquet"),
           "halla la poblacion por su esquema, no por su nombre")

        # --- y el filtro, que es el arreglo de fondo ------------------------
        sal = os.path.join(tmp, "poblacion_distrital.parquet")
        t = derivadas.poblacion_distrital(hallada, sal, avisar=lambda *_: None)
        ok(t.num_rows == 1 and t["POBLACION"][0].as_py() == 115867,
           "se queda con la fila DISTRITO (115.867) y tira la de PROVINCIA")
        ok(derivadas.hallar_poblacion(tmp) == hallada,
           "y no se elige a si mismo como insumo en la corrida siguiente")
    finally:
        flujo.CONFIG = original
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if fallos:
        print(f"{len(fallos)} prueba(s) fallaron.")
        return 1
    print("todas las pruebas pasan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
