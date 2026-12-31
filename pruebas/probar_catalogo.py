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
    ok(len({d.clave for d in catalogo.TODOS}) == len(catalogo.TODOS),
       "no hay claves repetidas")

    # --- solo lo que usa el informe de Power BI ---------------------------
    esperado = ["ingreso", "gasto", "canon_per_capita", "panel_municipal",
                "banco_inversiones", "ultimos proyectos", "proyectos_canon",
                "poblacion_distrital", "mtpe_empleo", "empleo_formal_informal",
                "renamu_transparencia", "Dim_anio", "Dim_provincia",
                "Dim_distrito"]
    ok([d.clave for d in catalogo.TODOS] == esperado,
       "el catalogo es exactamente la lista de tablas del informe")
    fuera = {"nbi_distrital", "pobreza_monetaria", "luminosidad_nocturna",
             "renamu_centros_poblados", "lorenz_canon",
             "ficha_tecnica_indicadores", "censo_empleo", "CUI_Coincidentes",
             "panel_distrital", "canon_poblacion", "canon_ingreso_percapita",
             "canon_percapita", "canon_gasifero_distrito"}
    ok(not fuera & set(catalogo.POR_CLAVE), "las tablas retiradas no figuran")

    # --- nadie deja archivos a mano ---------------------------------------
    ok(set(catalogo.ESTADOS) == {catalogo.AUTOMATICA, catalogo.FIJA}
       and not hasattr(catalogo, "ARCHIVO")
       and not hasattr(catalogo, "NO_CONECTADA")
       and not hasattr(catalogo, "EN_PREPARACION"),
       "ya no existen «Llega como archivo», «No conectada» ni «En "
       "preparación»")
    textos = []
    for d in catalogo.TODOS:
        textos += [d.que_es, d.fuente, d.metodo, d.periodo, *d.sirve_para,
                   *d.cuidado, *d.no_responde]
    textos += [e[1] for e in catalogo.ESTADOS.values()]
    manual = re.compile(r"dej(ar|a|e)[^.]{0,30}archivo|llega como archivo|"
                        r"no conectada|copia cerrada", re.I)
    ok(not [t for t in textos if manual.search(t)],
       "ningun texto pide dejar un archivo en la carpeta")
    ok(all(d.obtener for d in catalogo.TODOS),
       "todas las fichas tienen como obtenerse, el MTPE incluido")
    mtpe_d = catalogo.POR_CLAVE["mtpe_empleo"]
    ok(mtpe_d.obtener == catalogo.POR_MTPE
       and mtpe_d.actualiza == catalogo.AUTOMATICA
       and "datosabiertos.gob.pe" in mtpe_d.url,
       "el MTPE se baja de datosabiertos.gob.pe y se actualiza")
    ok(any("DISTINTOS" in c for c in mtpe_d.cuidado)
       and any("116 GB" in c for c in mtpe_d.cuidado),
       "la ficha del MTPE avisa como contar empleos y cuanto pesa")
    for d in catalogo.TODOS:
        ok(bool(d.metodo and d.fuente), f"{d.clave}: dice origen y metodo")
    for clave in ("ingreso", "gasto", "banco_inversiones",
                  "poblacion_distrital", "mtpe_empleo"):
        ok(catalogo.POR_CLAVE[clave].url.startswith("https://"),
           f"{clave}: enlaza a la fuente oficial")
    for clave in ("empleo_formal_informal", "renamu_transparencia"):
        d = catalogo.POR_CLAVE[clave]
        ok("no documentado" in d.metodo and "no documentado" in d.fuente,
           f"{clave}: dice «no documentado» donde no esta probado")
    ok(catalogo.ADVERTENCIA_RENAMU ==
       "Advertencia: este índice fue elaborado por el equipo y no es una "
       "estadística oficial del INEI. Su método de cálculo no está "
       "documentado y presenta valores atípicos: en 2017 todos los distritos "
       "tienen el mismo valor. Úselo solo como referencia."
       and catalogo.ADVERTENCIA_RENAMU in
       catalogo.POR_CLAVE["renamu_transparencia"].cuidado,
       "la ficha RENAMU lleva la advertencia, palabra por palabra")
    pob = catalogo.POR_CLAVE["poblacion_distrital"]
    ok(catalogo.POBLACION_2016 in pob.cuidado
       and "ESTIMACIÓN" in catalogo.POBLACION_2016
       and "promedio de 2015 y 2017" in catalogo.POBLACION_2016,
       "la ficha de poblacion dice que 2016 es un promedio, una estimacion")
    ok(catalogo.POBLACION_2017 in pob.cuidado
       and "no se localizó su fuente oficial" in catalogo.POBLACION_2017,
       "y que la fuente oficial de 2017 no se localizo")
    ok(catalogo.POBLACION_2007_2017 in pob.cuidado
       and "Boletín Especial N° 18" in catalogo.POBLACION_2007_2017
       and "1 089" in catalogo.POBLACION_2007_2017,
       "y que 2007-2015 coincide con el Boletin N° 18, con lo comprobado")
    ok(pob.periodo == "2007 – 2026", "la poblacion cubre 2007-2026")
    pcap = catalogo.POR_CLAVE["proyectos_canon"]
    ok(any("290" in c for c in pcap.cuidado),
       "proyectos con canon documenta las 290 diferencias")
    import fuentes
    for d in catalogo.TODOS:
        if d.obtener == catalogo.POR_REPOSITORIO:
            ok(d.archivo == fuentes.PUBLICADAS[d.clave].archivo,
               f"{d.clave}: la ficha y la descarga usan el mismo archivo")

    # --- lo que la app GENERA tiene que estar en el catalogo --------------
    genera = {n for n, _, _ in derivadas.TABLAS}
    catalogadas = {d.clave for d in catalogo.TODOS}
    faltan = genera - catalogadas
    ok(not faltan, f"toda tabla generada esta catalogada (faltan: {faltan})")
    calculadas = {d.clave for d in catalogo.TODOS
                  if d.obtener == catalogo.POR_CALCULO}
    ok(calculadas == genera,
       "y toda ficha calculada la genera derivadas, y nada mas")
    for d in catalogo.TODOS:
        if d.obtener == catalogo.POR_CALCULO:
            ok(d.archivo == d.clave + ".parquet",
               f"{d.clave}: la ficha mira el archivo que escribe derivadas")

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
        doc = documentar.escribir(tmp, avisar=lambda *_: None)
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
