#!/usr/bin/env python3
"""El cache tiene que vivir AL LADO del parquet y reutilizarse entre corridas.

El bug que esto cubre: antes la carpeta del cache dependia de si la app corria
instalada o desde el codigo. La misma maquina tenia dos caches que no se veian,
asi que al cambiar de una forma de ejecutar a la otra volvia a descargar todo.
"""
import os, sys, tempfile, shutil

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import pyarrow as pa, pyarrow.parquet as pq
import conjuntos, flujo, rutas

fallos = []


def ok(cond, que):
    print(f"  {'OK  ' if cond else 'FALLA'}  {que}")
    if not cond:
        fallos.append(que)


def main():
    tmp = tempfile.mkdtemp(prefix="mefcache")
    try:
        destino = os.path.join(tmp, "salida", "cusco_ingresos.parquet")
        c = conjuntos.TODOS["ingreso"]

        # --- 1. las carpetas cuelgan del parquet, no del sistema -----------
        ok(rutas.carpeta_crudos(destino) == os.path.join(tmp, "salida", "crudos"),
           "los CSV crudos quedan en crudos/ al lado del parquet")
        ok(rutas.carpeta_anios(destino) == os.path.join(tmp, "salida", "anios"),
           "el cache por anio queda en anios/ al lado del parquet")
        ok(rutas.carpeta_crudos() != rutas.carpeta_crudos(destino),
           "sin destino sigue cayendo a la ubicacion de siempre")

        # --- 2. el ETag sobrevive a escribir y releer el parquet ------------
        cache = flujo._cache_anio(c, 2024, destino)
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        t = pa.table({"x": [1, 2]}).replace_schema_metadata(
            {"etag_mef": "17aba496-662534e8a9994"})
        pq.write_table(t, cache, compression="snappy")
        ok(flujo._etag_guardado(cache) == "17aba496-662534e8a9994",
           "el ETag del MEF se recupera del parquet del anio")
        ok(flujo._etag_guardado(os.path.join(tmp, "no_existe.parquet")) is None,
           "un cache inexistente no finge tener ETag")

        # --- 3. mismo ETag => se reutiliza, no se descarga ------------------
        llamadas = []
        import descargar
        original = descargar.bajar
        descargar.bajar = lambda *a, **k: llamadas.append(1)
        try:
            info = {"nombre": "2024-Ingreso-Mensual.csv", "bytes": 1,
                    "etag": "17aba496-662534e8a9994", "modificado": ""}
            ruta, venia = flujo._procesar_anio(c, 2024, info, None, None, None,
                                               False, destino)
            ok(venia and not llamadas,
               "con el mismo ETag reutiliza el cache y NO descarga")

            # --- 4. ETag distinto => si descarga ---------------------------
            info["etag"] = "otro-etag-distinto"
            try:
                flujo._procesar_anio(c, 2024, info, None, None, None, False,
                                     destino)
            except Exception:
                pass          # falla al leer el CSV falso, da igual
            ok(bool(llamadas), "si el MEF republico, vuelve a descargar")
        finally:
            descargar.bajar = original

        # --- 5. la mudanza del cache viejo ---------------------------------
        viejo = rutas._legado_anios()
        os.makedirs(viejo, exist_ok=True)
        marca = os.path.join(viejo, "ingreso_1999.parquet")
        pq.write_table(t, marca, compression="snappy")
        destino2 = os.path.join(tmp, "otra", "cusco_ingresos.parquet")
        os.makedirs(os.path.dirname(destino2), exist_ok=True)
        movidos = rutas.migrar_cache(destino2)
        ok(movidos >= 1, "migrar_cache mueve lo que habia en la ubicacion vieja")
        ok(os.path.exists(os.path.join(tmp, "otra", "anios",
                                       "ingreso_1999.parquet")),
           "el archivo mudado aparece al lado del parquet nuevo")
        ok(not os.path.exists(marca), "y ya no esta en la ubicacion vieja")
        ok(rutas.migrar_cache(destino2) == 0, "correrla de nuevo no hace nada")

        # --- 6. una descarga A MEDIAS hecha por la version anterior ---------
        # El caso real: el usuario esta bajando con la version vieja cuando
        # actualiza. El CSV a medias y su .meta.json tienen que viajar JUNTOS,
        # porque sin el meta se pierde el ETag y la descarga vuelve a empezar.
        import descargar, json
        viejo_c = rutas._legado_crudos()
        os.makedirs(viejo_c, exist_ok=True)
        csv = os.path.join(viejo_c, "2026-Ingreso-Mensual.csv")
        with open(csv, "wb") as f:
            f.write(b"x" * 4096)                      # pedazo bajado
        info = {"nombre": "2026-Ingreso-Mensual.csv", "bytes": 999999,
                "etag": "17aba496-662534e8a9994", "modificado": ""}
        with open(csv + ".meta.json", "w") as f:
            json.dump({"etag": info["etag"], "completo": False}, f)

        destino3 = os.path.join(tmp, "tercera", "cusco_ingresos.parquet")
        os.makedirs(os.path.dirname(destino3), exist_ok=True)
        rutas.migrar_cache(destino3)
        nuevo_csv = os.path.join(tmp, "tercera", "crudos",
                                 "2026-Ingreso-Mensual.csv")
        ok(os.path.exists(nuevo_csv), "el CSV a medias se muda con la app")
        ok(os.path.exists(nuevo_csv + ".meta.json"),
           "y su .meta.json se muda con el")
        ok(os.path.getsize(nuevo_csv) == 4096, "llega entero, no truncado")
        ok(descargar._se_puede_reanudar(nuevo_csv, info),
           "despues de mudarse la descarga SIGUE desde donde iba")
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
