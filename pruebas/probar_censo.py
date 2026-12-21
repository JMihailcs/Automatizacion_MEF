#!/usr/bin/env python3
"""El empleo distrital del censo.

Lo que esto cubre es lo que ya salio mal una vez: las dos versiones del censo
escriben la MISMA categoria de forma distinta, y compararlas en crudo mandaba
a "otro" al 49 % de los ocupados de 2017.
"""
import os, shutil, sys, tempfile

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
        ("Trabajador(a) del hogar", "trabajador del hogar"),
        ("Trabajador del hogar", "trabajador del hogar"),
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

    # --- traer(): se baja una vez, y una caida del INEI no tumba nada ---
    llamadas = []

    def inei(c, clave, avisar=None):
        llamadas.append(clave)
        v = {"trabajo": {"Sí, trabajó": 5, "No trabajó": 3},
             "categoria": {"Obrero(a)": 4, "Trabajador(a) del hogar": 1},
             "tamano": {"De 1 a 5 personas": 5}}[clave]
        return [("080101", "Cusco", v), ("080102", "Ccorca", v)]

    def caido(c, clave, avisar=None):
        raise OSError("sin conexion")

    def a_medias(c, clave, avisar=None):
        r = inei(c, clave)
        return r[:1] if clave == "tamano" else r

    real, tmp = censo.consultar, tempfile.mkdtemp()
    destino = os.path.join(tmp, "censo_empleo.parquet")
    nada = lambda *_: None  # noqa: E731
    try:
        for falla, que in ((caido, "INEI caido"),
                           (lambda *a, **k: [], "respuesta vacia"),
                           (a_medias, "faltan distritos")):
            censo.consultar = falla
            ok(censo.traer(destino, avisar=nada) is None
               and not os.path.exists(destino),
               f"{que}: se omite y no deja archivo")
        censo.consultar = inei
        t = censo.traer(destino, avisar=nada)
        ok(t.num_rows == 12, "con el INEI arriba, arma la tabla")
        n = len(llamadas)
        ok(censo.traer(destino, avisar=nada).num_rows == 12
           and len(llamadas) == n, "la segunda vez no vuelve a preguntar")
        reglas, censo.REGLAS = censo.REGLAS, "otras"
        censo.traer(destino, avisar=nada)
        ok(len(llamadas) > n, "si cambian las reglas, la rehace")
        censo.REGLAS = reglas
    finally:
        censo.consultar = real
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if fallos:
        print(f"{len(fallos)} prueba(s) fallaron.")
        return 1
    print("todas las pruebas pasan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
