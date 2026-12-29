#!/usr/bin/env python3
"""La pantalla DATOS: conteos por tema y el boton de cada ficha segun la carpeta."""
import os, re, sys, tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import pyarrow as pa
import pyarrow.parquet as pq
from PySide6.QtWidgets import QApplication, QLabel

from panel_datos import PanelDatos

fallos = []


def ok(cond, que):
    print(f"  {'OK  ' if cond else 'FALLA'}  {que}")
    if not cond:
        fallos.append(que)


def conteos(panel):
    """{tema: numero que muestra su cabecera}, de los grupos a la vista."""
    r = {}
    for g in panel.grupos:
        if not g.isHidden():
            m = re.search(r"([A-ZÁÉÍÓÚ].*?)\s+\((\d+)\)$", g.cabecera.text())
            r[m.group(1)] = int(m.group(2))
    return r


def textos(panel):
    return [e.text() for e in panel.ficha.findChildren(QLabel)]


def main():
    app = QApplication.instance() or QApplication([])
    # Contados a mano sobre la lista de temas aprobada.
    todas = {"PRESUPUESTO Y CANON": 4, "PROYECTOS DE INVERSIÓN": 3,
             "POBLACIÓN": 1, "EMPLEO": 2,
             "GESTIÓN MUNICIPAL": 1, "REFERENCIA": 3}
    actualizables = {"PRESUPUESTO Y CANON": 4, "PROYECTOS DE INVERSIÓN": 3,
                     "REFERENCIA": 3}

    with tempfile.TemporaryDirectory(prefix="panel") as tmp:
        carpeta = {"ruta": tmp}
        panel = PanelDatos("Consolas", "Segoe UI", lambda: carpeta["ruta"])
        ok(conteos(panel) == todas, "al crearla, cada tema cuenta sus fichas")
        panel.show()
        app.processEvents()
        ok(conteos(panel) == todas, "al mostrarla, los conteos siguen")

        panel.grupos[0].cabecera.click()
        ok(conteos(panel) == todas, "plegar un tema no cambia su conteo")
        panel.btn_solo_act.click()
        ok(conteos(panel) == actualizables,
           "el filtro cuenta solo las que se actualizan, aun plegado")
        panel.btn_todas.click()
        ok(conteos(panel) == todas, "volver a «todas» recupera los conteos")

        def boton():
            """Lo que ve el usuario: el texto del boton, o None si no hay."""
            return panel.btn_act.text() if not panel.btn_act.isHidden() else None

        def poner(nombre):
            pq.write_table(pa.table({"a": [1, 2, 3]}), os.path.join(tmp, nombre))

        # --- una que se actualiza: DESCARGAR -> ACTUALIZAR -> DESCARGAR ----
        panel.elegir("ingreso")
        ok(boton() == "DESCARGAR",
           "sin el archivo en la carpeta, el boton dice DESCARGAR")
        ok("cusco_ingresos.parquet (no está en la carpeta de salida)"
           in textos(panel), "y la ficha dice que no está")
        poner("cusco_ingresos.parquet")
        panel.refrescar()
        ok(boton() == "ACTUALIZAR",
           "con el archivo, y si la fuente puede cambiar: ACTUALIZAR")
        ok("cusco_ingresos.parquet" in textos(panel) and "3" in textos(panel),
           "con el archivo, muestra su nombre y sus filas")
        os.remove(os.path.join(tmp, "cusco_ingresos.parquet"))
        panel.refrescar()
        ok(boton() == "DESCARGAR",
           "si se borra el archivo, vuelve a DESCARGAR")

        # --- una fija: DESCARGAR -> sin boton -----------------------------
        panel.elegir("renamu_transparencia")
        ok(boton() == "DESCARGAR", "la tabla fija que falta: DESCARGAR")
        ok(any("Advertencia: este índice fue elaborado" in t
               for t in textos(panel)), "la ficha RENAMU muestra la advertencia")
        poner("renamu_indice_transparencia.parquet")
        panel.refrescar()
        ok(boton() is None, "ya descargada y estática, el boton desaparece")
        os.remove(os.path.join(tmp, "renamu_indice_transparencia.parquet"))
        panel.refrescar()
        ok(boton() == "DESCARGAR", "y si se borra, vuelve DESCARGAR")

        # --- una calculada sigue la misma regla ---------------------------
        panel.elegir("canon_per_capita")
        ok(boton() == "DESCARGAR" and
           panel.lbl_nota.text() == "SE DESCARGA LO QUE FALTE Y SE CALCULA",
           "la calculada que falta: DESCARGAR, y baja lo que le falte")
        ok(any(t.startswith("Del ingreso: NIVEL_GOBIERNO = M")
               for t in textos(panel)), "la ficha muestra cómo se obtiene")
        poner("canon_per_capita.parquet")
        panel.refrescar()
        ok(boton() == "ACTUALIZAR", "ya calculada: ACTUALIZAR")
        panel.elegir("poblacion_distrital")
        ok(boton() == "DESCARGAR", "la poblacion que falta: DESCARGAR")
        poner("poblacion_distrital.parquet")
        panel.refrescar()
        ok(boton() is None, "la poblacion es fija: ya calculada, sin boton")

        # --- cambiar de carpeta re-evalua -----------------------------------
        with tempfile.TemporaryDirectory(prefix="otra") as otra:
            carpeta["ruta"] = otra
            panel.refrescar()
            ok(boton() == "DESCARGAR",
               "en otra carpeta sin el archivo, vuelve a DESCARGAR")
            carpeta["ruta"] = tmp

        # --- el MTPE: sin descarga falsa ------------------------------------
        panel.elegir("mtpe_empleo")
        ok(boton() is None, "el MTPE todavia no tiene boton")

        # --- mientras descarga, no se puede volver a apretar ---------------
        panel.elegir("renamu_transparencia")
        panel.ocupar(True)
        ok(boton() == "DESCARGAR" and not panel.btn_act.isEnabled(),
           "mientras trabaja, el boton queda deshabilitado")
        panel.ocupar(False)
        ok(panel.btn_act.isEnabled(), "y se habilita al terminar")
        panel.close()

    print()
    if fallos:
        print(f"{len(fallos)} prueba(s) fallaron.")
        return 1
    print("todas las pruebas pasan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
