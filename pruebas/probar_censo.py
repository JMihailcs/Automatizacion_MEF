#!/usr/bin/env python3
"""El empleo distrital del censo.

Lo que esto cubre es lo que ya salio mal una vez: las dos versiones del censo
escriben la MISMA categoria de forma distinta, y compararlas en crudo mandaba
a "otro" al 49 % de los ocupados de 2017.
"""
import os, sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import censo

fallos = []


def ok(cond, que):
    print(f"  {'OK  ' if cond else 'FALLA'}  {que}")
    if not cond:
        fallos.append(que)


def main():
    # --- la agrupacion, con las dos escrituras -------------------------
    pares = [
        ("Empleado", "asalariado"), ("Empleado(a)", "asalariado"),
        ("Obrero", "asalariado"), ("Obrero(a)", "asalariado"),
        ("Trabajador independiente o por cuenta propia", "independiente"),
        ("Trabajador(a) independiente o por cuenta propia", "independiente"),
        ("Empleador o patrono", "independiente"),
        ("Empleador(a) o patrono(a)", "independiente"),
        ("Trabajador familiar no remunerado", "no remunerado"),
        ("Trabajador(a) en negocio de un familiar", "no remunerado"),
        ("Trabajador(a) del hogar", "no remunerado"),
        ("Trabajador del hogar", "no remunerado"),
    ]
    for etiqueta, esperado in pares:
        ok(censo.agrupar(etiqueta) == esperado,
           f"«{etiqueta[:42]}» -> {esperado}")
    ok(censo.agrupar("Cualquier cosa rara") == "otro",
       "lo que no encaja queda en «otro», no se fuerza")

    # --- las columnas de total no deben contarse como categoria --------
    for t in ("A1_T", "A2_T", "Total", "TOTAL", ""):
        ok(censo._es_total(t), f"«{t}» se reconoce como columna de total")
    ok(not censo._es_total("Empleado"), "y una categoria real no")

    # --- el nombre del distrito, en las dos formas ---------------------
    ok(censo._distrito("Cusco, Cusco, distrito: Ccorca") == "Ccorca",
       "saca el distrito del formato de 2017")
    ok(censo._distrito("Dpto. Cusco Prov. Cusco Dist. Ccorca") == "Ccorca",
       "y del formato de 2007")

    # --- los dos censos estan definidos --------------------------------
    ok([c.anio for c in censo.TODOS] == [2007, 2017],
       "hay dos censos con modulo de empleo, no tres")
    for c in censo.TODOS:
        ok(set(c.variables) == {"trabajo", "categoria", "tamano"},
           f"censo {c.anio}: las tres variables de empleo")
        ok(all(c.campos.get(k) for k in ("variable", "salida", "seleccion",
                                         "accion")),
           f"censo {c.anio}: los campos del formulario")

    print()
    if fallos:
        print(f"{len(fallos)} prueba(s) fallaron.")
        return 1
    print("todas las pruebas pasan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
