#!/usr/bin/env python3
"""El catalogo y la metodologia: la documentacion que vive en la app.

Existen para que alguien pueda entender y arreglar esto sin quien lo hizo.
Si se desincronizan del codigo, enganan — que es peor que no estar.
"""
import os, re, sys, tempfile, shutil

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import catalogo, derivadas, documentar, metodologia

fallos = []


def ok(cond, que):
    print(f"  {'OK  ' if cond else 'FALLA'}  {que}")
    if not cond:
        fallos.append(que)


def main():
    # --- el catalogo esta completo ---------------------------------------
    for d in catalogo.TODOS:
        ok(bool(d.que_es and d.unidad and d.periodo and d.campos),
           f"{d.clave}: tiene que_es, unidad, periodo y campos")
    ok(all(d.actualiza in catalogo.ESTADOS for d in catalogo.TODOS),
       "todos los estados son conocidos")
    ok(all(d.tema in catalogo.TEMAS for d in catalogo.TODOS),
       "todas las fichas tienen un tema conocido")
    ok(catalogo.FIJA in catalogo.ESTADOS, "el estado Fija existe")
    ok(len({d.clave for d in catalogo.TODOS}) == len(catalogo.TODOS),
       "no hay claves repetidas")

    # --- el filtro "solo las que se actualizan" excluye Fija y No conectada
    for d in catalogo.TODOS:
        if d.actualiza in (catalogo.FIJA, catalogo.NO_CONECTADA):
            ok(not catalogo.actualizable(d),
               f"{d.clave}: {d.actualiza} queda fuera del filtro de actualizables")
        else:
            ok(catalogo.actualizable(d),
               f"{d.clave}: {d.actualiza} queda dentro del filtro de actualizables")

    # --- lo que la app GENERA tiene que estar en el catalogo --------------
    genera = {n for n, _, _ in derivadas.TABLAS}
    catalogadas = {d.clave for d in catalogo.TODOS}
    faltan = genera - catalogadas
    ok(not faltan, f"toda tabla generada esta catalogada (faltan: {faltan})")

    # --- la metodologia cubre las automatizaciones ------------------------
    import conjuntos
    esperadas = set(conjuntos.TODOS) | {"derivadas"}
    ok(set(metodologia.POR_CLAVE) == esperadas,
       "hay metodologia para cada automatizacion")
    for m in metodologia.TODOS:
        ok(bool(m.pasos and m.reglas and m.produce and m.falla and m.codigo),
           f"{m.clave}: pasos, reglas, salidas, fallas y codigo")
        ok(all(len(r) == 3 and all(r) for r in m.reglas),
           f"{m.clave}: cada regla trae su porque y su evidencia")

    # --- los archivos de codigo que cita la metodologia EXISTEN ----------
    for m in metodologia.TODOS:
        for archivo, _ in m.codigo:
            ok(os.path.exists(os.path.join(RAIZ, archivo)),
               f"{m.clave}: {archivo} existe")

    # --- el diccionario sale del catalogo, no de una copia ---------------
    tmp = tempfile.mkdtemp(prefix="meddoc")
    try:
        doc = documentar.escribir(tmp, {}, avisar=lambda *_: None)
        texto = open(doc, encoding="utf-8").read()
        for d in catalogo.TODOS:
            ok(d.titulo in texto, f"el diccionario incluye «{d.titulo[:28]}»")
        ok("NO pueden responder" in texto,
           "y dice que NO se puede contestar con estos datos")
        ok("CÓMO FUNCIONA" in texto,
           "y remite a la metodologia dentro de la app")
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
