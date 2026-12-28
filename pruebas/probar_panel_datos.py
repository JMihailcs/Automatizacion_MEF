#!/usr/bin/env python3
"""La pantalla DATOS: conteos por tema y fichas con o sin su archivo."""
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
    todas = {"PRESUPUESTO Y CANON": 8, "PROYECTOS DE INVERSIÓN": 4,
             "POBLACIÓN Y BIENESTAR": 4, "EMPLEO": 3,
             "GESTIÓN MUNICIPAL": 2, "REFERENCIA": 4}
    actualizables = {"PRESUPUESTO Y CANON": 4, "PROYECTOS DE INVERSIÓN": 3,
                     "POBLACIÓN Y BIENESTAR": 1, "EMPLEO": 1,
                     "REFERENCIA": 3}

    with tempfile.TemporaryDirectory(prefix="panel") as tmp:
        panel = PanelDatos("Consolas", "Segoe UI", lambda: tmp)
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

        nombre = "TABLA NBIS.parquet"
        panel.elegir("nbi_distrital")
        ok(f"{nombre} (no está en la carpeta de salida)" in textos(panel),
           "sin el archivo, la ficha lo dice y no falla")
        ok(any(t.startswith("Origen no documentado.") for t in textos(panel)),
           "la ficha muestra la fuente completa")
        pq.write_table(pa.table({"a": [1, 2, 3]}), os.path.join(tmp, nombre))
        panel.refrescar()
        ok(nombre in textos(panel) and "3" in textos(panel),
           "con el archivo, muestra su nombre y sus filas")
        panel.close()

    print()
    if fallos:
        print(f"{len(fallos)} prueba(s) fallaron.")
        return 1
    print("todas las pruebas pasan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
