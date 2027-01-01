#!/usr/bin/env python3
"""La pantalla DATOS: conteos por tema y el boton de cada ficha segun la carpeta."""
import csv, datetime, gc, hashlib, io, os, re, shutil, sys, tempfile, threading, urllib.error

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import pyarrow as pa
import pyarrow.parquet as pq
from PySide6.QtCore import QEvent, QThread, Signal
from PySide6.QtWidgets import QApplication, QLabel

import actualizado, catalogo, flujo, fuentes, interfaz_qt, poblacion, rutas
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


def probar_relativa():
    """Hace cuanto, en castellano: hoy, ayer, dias, meses, años, sin fecha."""
    hoy = datetime.date.today()

    def hace(dias):
        return hoy - datetime.timedelta(days=dias)

    ok(actualizado.relativa(None) == "sin fecha",
       "sin fecha guardada: «sin fecha»")
    ok(actualizado.relativa(hoy) == "hoy", "la fecha de hoy: «hoy»")
    ok(actualizado.relativa(hace(1)) == "ayer", "un dia atras: «ayer»")
    ok(actualizado.relativa(hace(2)) == "hace 2 días",
       "dos dias atras, en plural")
    ok(actualizado.relativa(hace(20)) == "hace 20 días",
       "el ejemplo del pedido: «hace 20 días»")
    ok(actualizado.relativa(hace(30)) == "hace 30 días",
       "treinta dias siguen contandose como dias, no como «1 mes»")
    ok(actualizado.relativa(hace(31)) == "hace 1 mes",
       "treinta y un dias ya es «1 mes», en singular")
    ok(actualizado.relativa(hace(90)) == "hace 3 meses",
       "noventa dias: «3 meses», en plural")
    ok(actualizado.relativa(hace(364)) != "hace 1 año",
       "un año menos un dia todavia no es «1 año»")
    ok(actualizado.relativa(hace(366)) == "hace 1 año",
       "un año y un dia: «1 año», en singular")
    ok(actualizado.relativa(hace(800)) == "hace 2 años",
       "mas de dos años: «2 años», en plural")
    futura = hoy + datetime.timedelta(days=3)
    ok(actualizado.relativa(futura) == "hoy",
       "una fecha futura (reloj adelantado) nunca da un numero negativo")
    ok(actualizado.texto(hace(20)) == "Última actualización: hace 20 días",
       "el texto completo lleva el rotulo delante")
    ok(actualizado.fecha_larga(None).startswith("No se conoce"),
       "sin fecha, el tooltip lo dice en vez de mostrar una fecha falsa")
    ok(actualizado.fecha_larga(datetime.date(2026, 12, 11))
       == "11 de diciembre de 2026",
       "el tooltip lleva la fecha exacta, en castellano")


def _escribir_registro(ruta, fecha_ejecucion, filas_por_mes):
    """Un registro_cortes_<clave>.csv sintetico, con las columnas de registro.py."""
    import registro
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=registro.CAMPOS)
        w.writeheader()
        for (anio, mes), n in filas_por_mes.items():
            w.writerow({"fecha_ejecucion": fecha_ejecucion, "archivo": "x",
                        "corte_mef": "c", "etag": "e", "anio": anio, "mes": mes,
                        "filas": n, "pia": 0, "pim_vigente": 0, "principal": 0})


def probar_fallback_fechas():
    """Sin sidecar (una tabla que trajo la 1.9.0 o anterior): de donde sale."""
    tmp = tempfile.mkdtemp(prefix="actualizadofallback")
    try:
        # --- una calculada: sin sidecar cae al "generado" de su metadata ----
        d_canon = catalogo.POR_CLAVE["canon_per_capita"]
        ruta_canon = catalogo.ruta(d_canon, tmp)
        pq.write_table(pa.table({"a": [1, 2]}).replace_schema_metadata(
            {"generado": "2026-01-01T00:00:00-05:00"}), ruta_canon)
        ok(actualizado.para_ficha(d_canon, tmp) == datetime.date(2026, 1, 1),
           "sin sidecar, una tabla calculada cae al «generado» de su metadata")

        # --- el sidecar, si existe, manda sobre "generado" ------------------
        actualizado.marcar(ruta_canon, datetime.date(2026, 6, 15))
        ok(actualizado.para_ficha(d_canon, tmp) == datetime.date(2026, 6, 15),
           "con sidecar, el sidecar manda sobre «generado»: no se mezclan")

        # --- la poblacion y el MTPE tambien caen al "generado" --------------
        d_mtpe = catalogo.POR_CLAVE["mtpe_empleo"]
        ruta_mtpe = catalogo.ruta(d_mtpe, tmp)
        pq.write_table(pa.table({"a": [1]}).replace_schema_metadata(
            {"generado": "2026-03-03T00:00:00-05:00"}), ruta_mtpe)
        ok(actualizado.para_ficha(d_mtpe, tmp) == datetime.date(2026, 3, 3),
           "sin sidecar, el empleo del MTPE tambien cae al «generado»")

        # --- ingreso y gasto NUNCA usan "generado": cae al registro ---------
        d_ing = catalogo.POR_CLAVE["ingreso"]
        ruta_ing = catalogo.ruta(d_ing, tmp)
        pq.write_table(pa.table({"a": [1, 2, 3]}).replace_schema_metadata(
            {"generado": "2020-01-01T00:00:00-05:00"}), ruta_ing)
        reg = os.path.join(tmp, "registro_ingreso.csv")
        original_ruta_registro = rutas.ruta_registro
        rutas.ruta_registro = lambda clave="ingreso": reg
        try:
            ok(actualizado.para_ficha(d_ing, tmp) is None,
               "ingreso sin sidecar y sin registro: sin fecha, nunca el "
               "«generado» viejo del cache de un año")

            # el registro de la ultima corrida SI coincide con el parquet
            _escribir_registro(reg, "2026-12-20T10:00:00-05:00",
                               {(2024, 1): 2, (2024, 2): 1})
            ok(actualizado.para_ficha(d_ing, tmp) == datetime.date(2026, 12, 20),
               "con el registro de la ultima corrida, y coincide en filas "
               "(2+1=3): esa es la fecha, no el «generado» del cache")

            # una corrida MAS VIEJA, con un total que YA NO coincide: se ignora
            _escribir_registro(reg, "2025-01-01T00:00:00-05:00",
                                {(2024, 1): 2, (2024, 2): 1})
            with open(reg, "a", encoding="utf-8", newline="") as f:
                import registro
                w = csv.DictWriter(f, fieldnames=registro.CAMPOS)
                for (anio, mes), n in {(2024, 1): 2, (2024, 2): 1,
                                       (2024, 3): 1}.items():
                    w.writerow({"fecha_ejecucion": "2026-12-25T10:00:00-05:00",
                                "archivo": "x", "corte_mef": "c", "etag": "e",
                                "anio": anio, "mes": mes, "filas": n,
                                "pia": 0, "pim_vigente": 0, "principal": 0})
            ok(actualizado.para_ficha(d_ing, tmp) is None,
               "la corrida mas reciente del registro ya no coincide en filas "
               "(2+1+1=4 contra 3 en el parquet): queda sin fecha, no se usa "
               "una corrida anterior que si hubiera coincidido")
        finally:
            rutas.ruta_registro = original_ruta_registro

        # --- sin sidecar, sin "generado" y sin registro: sin fecha ----------
        d_prov = catalogo.POR_CLAVE["Dim_provincia"]
        ruta_prov = catalogo.ruta(d_prov, tmp)
        pq.write_table(pa.table({"a": [1]}), ruta_prov)
        ok(actualizado.para_ficha(d_prov, tmp) is None,
           "sin sidecar, sin «generado» y sin registro: sin fecha")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


class TrabajadorFalso(QThread):
    """Ocupa el lugar de los hilos de la ventana: termina cuando se le dice."""
    avance = Signal(str)
    avance_frac = Signal(object)
    avance_poblacion = Signal(object, object)
    log = Signal(str)
    paso = Signal(int, str, str)
    progreso = Signal(object, object)
    listo = Signal(object)
    fallo = Signal(str)
    cancelado = Signal()
    creados = []

    def __init__(self, *args, **kw):
        self.pedido = kw
        self.nueva = args[0]
        super().__init__(next(a for a in args
                              if isinstance(a, interfaz_qt.Ventana)))
        self.seguir = threading.Event()
        self.final = None
        TrabajadorFalso.creados.append(self)

    def run(self):
        self.seguir.wait(10)
        senal, args = self.final
        getattr(self, senal).emit(*args)


def terminar(app, hilo, senal, *args):
    hilo.final = (senal, args)
    hilo.seguir.set()
    hilo.wait(10000)
    app.processEvents()
    app.processEvents()


def probar_ventana(app, tmp):
    """El boton de DATOS mientras corre algo, en la ventana de verdad."""
    originales = {n: getattr(interfaz_qt, n) for n in
                  ("Trabajador", "TrabajadorDerivadas", "TrabajadorPublicada",
                   "TrabajadorMTPE", "Descargador")}
    pregunta = interfaz_qt.QMessageBox.question
    config, critico = flujo.CONFIG, interfaz_qt.QMessageBox.critical
    aviso, avisos = interfaz_qt.QMessageBox.warning, []
    info, informes = interfaz_qt.QMessageBox.information, []
    buscar = interfaz_qt.Ventana._buscar_actualizacion
    flujo.CONFIG = os.path.join(tmp, "config.json")
    salida = os.path.join(tmp, "salida")
    os.makedirs(salida)
    flujo.guardar_carpeta(salida)
    for n in originales:
        setattr(interfaz_qt, n, TrabajadorFalso)
    interfaz_qt.QMessageBox.critical = lambda *_: None
    interfaz_qt.QMessageBox.warning = lambda _v, _t, texto: avisos.append(texto)
    interfaz_qt.QMessageBox.information = (
        lambda _v, _t, texto: informes.append(texto))
    interfaz_qt.Ventana._buscar_actualizacion = lambda *_: None
    hilos = TrabajadorFalso.creados
    derivadas_ok = {"hechas": [("canon_per_capita", 1)], "filas": 1,
                    "omitidas": [], "avisos": []}
    v = interfaz_qt.Ventana()
    try:
        boton = v.datos.btn_act
        v.datos.elegir("canon_per_capita")
        ok(boton.isEnabled(), "sin nada corriendo, el boton esta habilitado")

        boton.click()
        ok(len(hilos) == 1 and not boton.isEnabled(),
           "al arrancar una automatizacion, el boton de DATOS se deshabilita")
        with open(flujo.ruta_parquet("ingreso", v.cfg), "wb") as f:
            f.write(b"x")
        habilitado = []
        siguiente = v._siguiente
        v._siguiente = lambda: (habilitado.append(boton.isEnabled()),
                                siguiente())
        mef_ok = {"pia": 0, "pim_vigente": 0, "principal": 0, "filas": 0,
                  "etiqueta_principal": "x", "corte": "x", "parquet": "x"}
        terminar(app, hilos[0], "listo", mef_ok)
        ok(len(hilos) == 2 and habilitado == [False]
           and not boton.isEnabled(),
           "sigue deshabilitado entre un paso y el siguiente de la cola")
        terminar(app, hilos[1], "listo", derivadas_ok)
        ok(boton.isEnabled(), "y se habilita al terminar el ultimo")
        ok(v.lbl_estado.text() == "LISTO" and not avisos,
           "sin omitidas, termina en LISTO y sin avisos")

        intacto = "NO SE TOCÓ EL PARQUET ANTERIOR"
        v._cambiar_conjunto(interfaz_qt.CLAVE_DERIVADAS)
        antes = len(hilos)
        v.arrancar()
        ok(len(hilos) == antes and v.pie_res.text() == intacto,
           "si falta generar el gasto, dice que no se toco nada")

        with open(flujo.ruta_parquet("gasto", v.cfg), "wb") as f:
            f.write(b"x")
        for terminadas in (0, 1):
            v.arrancar()
            for paso in range(1, terminadas + 1):
                hilos[-1].paso.emit(paso, "hecho", "1 filas")
            hilos[-1].paso.emit(terminadas + 1, "curso", "x")
            terminar(app, hilos[-1], "fallo", "x")
            ok((v.pie_res.text() == intacto) == (terminadas == 0),
               f"derivadas que fallan con {terminadas} tabla(s) terminada(s): "
               f"el pie dice la verdad")
        v.arrancar()
        terminar(app, hilos[-1], "listo", {
            "hechas": [("Dim_anio", 1)], "filas": 1,
            "omitidas": [("poblacion_distrital", "no hay red")],
            "avisos": []})
        ok(v.lbl_estado.text() != "LISTO"
           and "poblacion_distrital" in v.pie_res.text()
           and avisos == ["poblacion_distrital: no hay red"],
           "con omitidas no dice LISTO: nombra la tabla y el motivo")

        for clave, segundo in (("canon_per_capita", "derivadas"),
                               ("Dim_anio", "gasto")):
            with open(os.path.join(salida, clave + ".parquet"), "wb") as f:
                f.write(b"x")
            v.datos.elegir(clave)
            antes = len(hilos)
            boton.click()
            terminar(app, hilos[-1], "listo", mef_ok)
            corrieron = len(hilos) - antes
            hilos[-1].paso.emit(1, "curso", "x")
            terminar(app, hilos[-1], "fallo", "x")
            ok(corrieron == 2 and v.lbl_estado.text() == "FALLÓ"
               and v.pie_res.text() != intacto,
               f"{clave}: ingreso ya se reemplazó y falla {segundo}: el pie "
               f"no dice que no se toco nada")

        def pedido_de(clave):
            v.datos.elegir(clave)
            boton.click()
            while v._cola:
                terminar(app, hilos[-1], "listo", mef_ok)
            pedido = hilos[-1].pedido
            terminar(app, hilos[-1], "cancelado")
            return pedido

        ok(pedido_de("banco_inversiones") == {"tablas": ["banco_inversiones"]},
           "DESCARGAR el Banco no pide refrescar")
        for clave in ("banco_inversiones", "ultimos proyectos"):
            pq.write_table(pa.table({"CUI": ["2001"]}),
                           os.path.join(salida, clave + ".parquet"))
        ok(pedido_de("banco_inversiones") ==
           {"tablas": ["banco_inversiones"], "refrescar_banco": True},
           "ACTUALIZAR en la ficha del Banco si lo pide")
        ok(pedido_de("ultimos proyectos") == {"tablas": ["ultimos proyectos"]},
           "ACTUALIZAR en otra ficha no refresca el Banco")
        v._cambiar_conjunto(interfaz_qt.CLAVE_DERIVADAS)
        v.arrancar()
        ok(hilos[-1].pedido == {}, "ni la corrida completa de derivadas")
        avisos.clear()
        terminar(app, hilos[-1], "listo", dict(derivadas_ok, avisos=["3 no"]))
        ok(v.lbl_estado.text() == "INCOMPLETO" and avisos == ["3 no"],
           "si hubo proyectos sin actualizar, el cierre lo dice")

        v._cambiar_conjunto("ingreso")
        v.arrancar()
        hilos[-1].paso.emit(1, "hecho", "x")
        hilos[-1].paso.emit(2, "curso", "x")
        terminar(app, hilos[-1], "fallo", "x")
        ok(v.pie_res.text() == intacto,
           "ingreso que falla a mitad: el parquet anterior no se toco")
        for senal, args in (("fallo", ("x",)), ("cancelado", ())):
            v.arrancar()
            ocupado = not boton.isEnabled()
            terminar(app, hilos[-1], senal, *args)
            ok(ocupado and boton.isEnabled(),
               f"si termina en «{senal}», tambien se habilita")

        v.datos.elegir("renamu_transparencia")
        boton.click()
        publicada = hilos[-1]
        v.arrancar()
        auto = hilos[-1]
        terminar(app, auto, "cancelado")
        ok(auto is not publicada and not boton.isEnabled(),
           "con una tabla del repositorio bajando, sigue deshabilitado")
        terminar(app, publicada, "listo", "x")
        ok(boton.isEnabled(), "y se habilita cuando esa descarga termina")

        # --- el MTPE: ahi mismo, con avance y DETENER ------------------------
        detener = v.datos.btn_detener
        v.datos.elegir("mtpe_empleo")
        ok(boton.text() == "DESCARGAR" and detener.isHidden(),
           "el MTPE que falta: DESCARGAR, sin DETENER")
        antes, pantalla = len(hilos), v.pila.currentIndex()
        boton.click()
        mt = hilos[-1]
        ok(len(hilos) == antes + 1 and not boton.isEnabled()
           and not detener.isHidden() and detener.isEnabled()
           and v.pila.currentIndex() == pantalla,
           "al bajarlo: boton ocupado, DETENER a la vista, sin cambiar de "
           "pantalla")
        mt.avance.emit("MTPE · MES 2021-03 · 15 DE 72 · 40 %")
        app.processEvents()
        ok(v.datos.lbl_detalle.text() == "MTPE · MES 2021-03 · 15 DE 72 · 40 %",
           "el detalle, en su propia linea, dice por que mes va")
        v.datos.elegir("renamu_transparencia")
        ok(detener.isHidden(), "DETENER solo aparece en la ficha del MTPE")

        # --- solo ocupa su ficha; la carpeta no se cambia --------------------
        ok(boton.isEnabled() and "MTPE" not in v.datos.lbl_nota.text()
           and not v.btn_ruta.isEnabled(),
           "con el MTPE bajando, otra ficha se puede usar y la carpeta no se "
           "puede cambiar")
        antes = len(hilos)
        boton.click()
        ok(len(hilos) == antes + 1 and not boton.isEnabled(),
           "DESCARGAR en otra ficha arranca su descarga")
        terminar(app, hilos[-1], "listo", "x")
        ok(boton.isEnabled() and not v.btn_ruta.isEnabled(),
           "al terminar esa, su boton vuelve y la carpeta sigue bloqueada")
        v.datos.elegir("ingreso")
        boton.click()
        auto = hilos[-1]
        ok(len(hilos) == antes + 2 and auto.isRunning(),
           "una automatizacion tambien arranca")
        terminar(app, auto, "listo", mef_ok)
        ok(not v.btn_ruta.isEnabled() and v.boton.isEnabled(),
           "y al terminar no libera la carpeta: el MTPE sigue")
        v.ir_a("datos")
        v.datos.elegir("mtpe_empleo")
        antes = len(hilos)
        boton.click()
        v._actualizar_desde_datos()
        ok(not boton.isEnabled() and len(hilos) == antes and mt.isRunning()
           and not detener.isHidden() and detener.isEnabled()
           and v.datos.lbl_detalle.text() ==
           "MTPE · MES 2021-03 · 15 DE 72 · 40 %",
           "la ficha del MTPE sigue ocupada, con su avance y DETENER, y no "
           "arranca una segunda descarga")
        detener.click()
        ok(mt.isInterruptionRequested() and not detener.isEnabled(),
           "DETENER pide cortar")
        terminar(app, mt, "cancelado")
        ok(boton.isEnabled() and detener.isHidden()
           and v.datos.lbl_nota.text() != "MTPE · DETENIENDO…",
           "detenido, el boton vuelve y DETENER se va")
        ok(v.btn_ruta.isEnabled(), "y la carpeta se puede volver a cambiar")
        boton.click()
        mt = hilos[-1]
        v.arrancar()
        auto = hilos[-1]
        terminar(app, mt, "listo", {
            "filas": 9, "meses": 3, "primero": "202001", "ultimo": "202003",
            "descargados": 1, "previos": 0, "al_dia": False,
            "sin_listar": ["202001"], "no_reconocidos": ["Recurso raro"]})
        ok("202001" in informes[-1].split("ya no lista")[-1]
           and "Recurso raro" in informes[-1],
           "el cierre nombra los meses sin listar y lo no reconocido")
        ok(not v.btn_ruta.isEnabled(),
           "si termina el MTPE con una automatizacion corriendo, la carpeta "
           "sigue bloqueada")
        terminar(app, auto, "cancelado")
        ok(v.btn_ruta.isEnabled(), "y se libera al terminar la ultima")
        v.datos.elegir("mtpe_empleo")
        boton.click()
        terminar(app, hilos[-1], "fallo", "sin red")
        ok(boton.isEnabled() and detener.isHidden(),
           "si falla, tambien se libera")

        # --- la poblacion: barra y detalle, con y sin tamanio conocido -------
        nodo = interfaz_qt.NODO_POBLACION
        v.datos.elegir("poblacion_distrital")
        boton.click()
        pob = hilos[-1]
        pob.progreso.emit(5_000, 10_000)
        ok(v.barra.value() == 50 and v.stepper.detalles[0].endswith("CUI")
           and v.stepper.detalles[1] == "" and v.stepper.avances[1] is None,
           "los CUI del Banco avanzan su nodo y no tocan el siguiente")
        pob.paso.emit(nodo, "curso", "poblacion_distrital")
        pob.avance_poblacion.emit(1_000_000, 4_000_000)
        ok(not v.barra.isHidden() and v.barra.maximum() == 100
           and v.barra.value() == 25
           and v.stepper.detalles[nodo - 1] == "1,0 de 4,0 MB",
           "la poblacion muestra la barra al 25 % y cuanto lleva")
        pob.avance_poblacion.emit(2_000_000, None)
        ok(not v.barra.isHidden() and v.barra.maximum() == 0
           and v.stepper.detalles[nodo - 1] == "2,0 MB",
           "sin tamanio conocido: barra indeterminada y lo ya bajado")
        pob.paso.emit(nodo, "hecho", "1 filas")
        ok(v.barra.maximum() == 100,
           "al pasar de paso, la barra deja de ser indeterminada")
        pob.avance_poblacion.emit(2_000_000, None)
        terminar(app, pob, "fallo", "sin red")
        ok(v.barra.maximum() == 100, "y tampoco queda asi si falla")

        # --- la version nueva: su avance se ve en la banda -------------------
        interfaz_qt.QMessageBox.question = (
            lambda *_: interfaz_qt.QMessageBox.StandardButton.Yes)
        v._mostrar_banda({"version": "9.9.9", "bytes": 80_000_000})
        normal = v.lbl_nueva.text()
        v.btn_nueva.click()
        desc = hilos[-1]
        desc.progreso.emit(20_000_000, 80_000_000)
        ok(v.lbl_nueva.text()
           == "Descargando la versión 9.9.9 · 20 de 80 MB · 25 %",
           "la banda dice cuanto va de la version nueva")
        v._avance_version(30_000_000, 0)
        ok(v.lbl_nueva.text() == "Descargando la versión 9.9.9 · 30 MB",
           "sin tamanio conocido, solo lo que ya se bajo")
        terminar(app, desc, "fallo", "sin red")
        ok(v.lbl_nueva.text() == normal,
           "si falla, la banda vuelve a su texto")
        ok(v.btn_nueva.isEnabled() and v.boton.isEnabled()
           and v.barra.isHidden(),
           "y se puede reintentar o correr una automatizacion")

        v.datos.elegir("poblacion_distrital")
        boton.click()
        auto = hilos[-1]
        auto.avance_poblacion.emit(1_000_000, 4_000_000)
        v.btn_nueva.click()
        terminar(app, hilos[-1], "fallo", "sin red")
        ok(v.btn_nueva.isEnabled() and not v.boton.isEnabled()
           and not v.barra.isHidden(),
           "con una automatizacion corriendo, su boton y su barra no cambian")
        terminar(app, auto, "cancelado")
    finally:
        for h in hilos:
            h.final = h.final or ("fallo", ("x",))
            h.seguir.set()
            h.wait(10000)
        hilos.clear()
        v.close()
        v.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        flujo.CONFIG = config
        interfaz_qt.QMessageBox.critical = critico
        interfaz_qt.QMessageBox.question = pregunta
        interfaz_qt.QMessageBox.warning = aviso
        interfaz_qt.QMessageBox.information = info
        interfaz_qt.Ventana._buscar_actualizacion = buscar
        for n, clase in originales.items():
            setattr(interfaz_qt, n, clase)


def main():
    probar_relativa()
    probar_fallback_fechas()
    app = QApplication.instance() or QApplication([])
    # Contados a mano sobre la lista de temas aprobada.
    todas = {"PRESUPUESTO Y CANON": 4, "PROYECTOS DE INVERSIÓN": 3,
             "POBLACIÓN": 1, "EMPLEO": 2,
             "GESTIÓN MUNICIPAL": 1, "REFERENCIA": 3}
    actualizables = {"PRESUPUESTO Y CANON": 4, "PROYECTOS DE INVERSIÓN": 3,
                     "EMPLEO": 1, "REFERENCIA": 3}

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

        # --- la nota de "hace cuanto", junto al boton ACTUALIZAR -----------
        ruta_ingreso = os.path.join(tmp, "cusco_ingresos.parquet")
        ok(not panel.lbl_actualizado.isHidden()
           and panel.lbl_actualizado.text() == "Última actualización: sin fecha",
           "un archivo que no vino de la app: «sin fecha», nunca su mtime")
        hace_20 = datetime.date.today() - datetime.timedelta(days=20)
        actualizado.marcar(ruta_ingreso, hace_20)
        panel.refrescar()
        ok(panel.lbl_actualizado.text() == "Última actualización: hace 20 días",
           "con la marca de la app, la nota dice hace cuanto")
        ok(panel.lbl_actualizado.toolTip() == actualizado.fecha_larga(hace_20),
           "el tooltip lleva la fecha exacta, no el texto relativo")
        ok(panel.minimumSizeHint().width() <= 1100,
           "la nota no empuja la ventana mas alla de los 1100 px")
        panel.resize(1100, panel.height() or 650)
        app.processEvents()
        ok(panel.width() == 1100 and not panel.lbl_actualizado.isHidden()
           and panel.lbl_actualizado.width() > 0,
           "a 1100 px, la nota sigue a la vista junto al boton")
        os.remove(os.path.join(tmp, "cusco_ingresos.parquet"))
        panel.refrescar()
        ok(boton() == "DESCARGAR",
           "si se borra el archivo, vuelve a DESCARGAR")
        ok(panel.lbl_actualizado.isHidden(),
           "con DESCARGAR, sin el archivo, la nota de fecha no se muestra")

        # --- una fija: DESCARGAR -> sin boton -----------------------------
        panel.elegir("renamu_transparencia")
        ok(boton() == "DESCARGAR", "la tabla fija que falta: DESCARGAR")
        ok(any("Advertencia: este índice fue elaborado" in t
               for t in textos(panel)), "la ficha RENAMU muestra la advertencia")
        for clave in ("renamu_transparencia", "empleo_formal_informal"):
            p = fuentes.PUBLICADAS[clave]
            local = os.path.join(tmp, p.archivo)
            panel.elegir(clave)
            poner(p.archivo)
            panel.refrescar()
            ok(boton() == "DESCARGAR"
               and panel.lbl_nota.text() ==
               "EL ARCHIVO DE LA CARPETA NO ES EL REVISADO",
               f"{clave}: un archivo alterado con ese nombre no cuenta")
            shutil.copy(os.path.join(RAIZ, p.ruta_repo), local)
            panel.refrescar()
            ok(boton() is None,
               f"{clave}: ya descargada y estática, el boton desaparece")
            os.remove(local)
            panel.refrescar()
            ok(boton() == "DESCARGAR",
               f"{clave}: y si se borra, vuelve DESCARGAR")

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
        local = os.path.join(tmp, "poblacion_distrital.parquet")
        pq.write_table(pa.table({
            "ANIO": [2015, 2016, 2017], "PROVINCIA": ["PAUCARTAMBO"] * 3,
            "DISTRITO": ["PAUCARTAMBO"] * 3,
            "POBLACION": [13190.0, 133045.0, 13419.0],
            "UBIGEO": ["081101"] * 3}), local)
        panel.refrescar()
        ok(boton() == "DESCARGAR",
           "la poblacion que dejo la v1.6.1, con el 2016 x10: DESCARGAR")
        with open(local, "wb") as f:
            f.write(b"no es un parquet")
        panel.refrescar()
        ok(boton() == "DESCARGAR", "un archivo ilegible: DESCARGAR")
        abrir, reales = fuentes._abrir, poblacion.FUENTES
        try:
            fuentes._abrir = lambda url: io.BytesIO(b"cuadro")
            poblacion.FUENTES = [poblacion.Fuente(
                "prueba", "t", "http://pagina", "http://x/c",
                hashlib.sha256(b"cuadro").hexdigest(), "c.bin", [2018],
                lambda _: [("080100", "CUSCO", 2018, 9.0),
                           ("080101", "CUSCO", 2018, 5.0)])]
            poblacion.construir(local, os.path.join(tmp, "crudos"),
                                avisar=None)
            panel.refrescar()
            ok(boton() is None,
               "la poblacion es fija: recien calculada, sin boton")
        finally:
            fuentes._abrir, poblacion.FUENTES = abrir, reales
        panel.refrescar()
        ok(boton() == "DESCARGAR",
           "si se armo con otros archivos de origen: DESCARGAR")

        # --- el Banco: fecha de la ultima actualizacion y cuanto tarda ------
        panel.elegir("banco_inversiones")
        ok(boton() == "DESCARGAR"
           and not any("sin fecha" in t for t in textos(panel)),
           "el Banco que falta: DESCARGAR, sin hablar de fechas")
        local = os.path.join(tmp, "banco_inversiones.parquet")
        poner("banco_inversiones.parquet")
        panel.refrescar()
        ok(boton() == "ACTUALIZAR" and "25 MINUTOS" in panel.lbl_nota.text()
           and any(t.startswith("sin fecha") for t in textos(panel)),
           "sin fecha guardada lo dice, y avisa cuanto tarda")
        ok(panel.lbl_actualizado.text() == "Última actualización: sin fecha",
           "el Banco sin «refrescado»: la nota tambien dice sin fecha")
        pq.write_table(pa.table({"a": [1]}).replace_schema_metadata(
            {"refrescado": "2026-12-30"}), local)
        panel.refrescar()
        ok("2026-12-30" in textos(panel),
           "con fecha, muestra la de la ultima actualizacion completa")
        ok(panel.lbl_actualizado.text() == "Última actualización: ayer",
           "la nota junto al boton usa la MISMA fecha que la fila de la ficha")

        # --- cambiar de carpeta re-evalua -----------------------------------
        with tempfile.TemporaryDirectory(prefix="otra") as otra:
            carpeta["ruta"] = otra
            panel.refrescar()
            ok(boton() == "DESCARGAR",
               "en otra carpeta sin el archivo, vuelve a DESCARGAR")
            carpeta["ruta"] = tmp

        # --- el MTPE: DESCARGAR -> ACTUALIZAR, solo lo nuevo -----------------
        panel.elegir("mtpe_empleo")
        ok(boton() == "DESCARGAR" and "116 GB" in panel.lbl_nota.text(),
           "el MTPE que falta: DESCARGAR, y avisa cuanto pesa")
        poner("ultimo empleo formal.parquet")
        panel.refrescar()
        ok(boton() == "ACTUALIZAR"
           and panel.lbl_nota.text() ==
           "BAJA SOLO LOS MESES NUEVOS O REPUBLICADOS",
           "ya en la carpeta: ACTUALIZAR, solo los meses nuevos")
        ok(panel.btn_detener.isHidden(), "sin descarga corriendo, sin DETENER")
        os.remove(os.path.join(tmp, "ultimo empleo formal.parquet"))

        # --- mientras descarga, no se puede volver a apretar ---------------
        panel.elegir("renamu_transparencia")
        panel.ocupar(True)
        ok(boton() == "DESCARGAR" and not panel.btn_act.isEnabled(),
           "mientras trabaja, el boton queda deshabilitado")
        panel.ocupar(False)
        ok(panel.btn_act.isEnabled(), "y se habilita al terminar")

        # --- la barra de progreso EN la tarjeta (MTPE y repositorio) -------
        panel.elegir("mtpe_empleo")
        ok(panel.barra.isHidden(), "sin descarga, la barra esta escondida")
        panel.ocupar_mtpe(True)
        ok(not panel.barra.isHidden() and panel.barra.minimum() == 0
           and panel.barra.maximum() == 0,
           "al arrancar, sin fraccion todavia: barra indeterminada")
        panel.poner_avance_frac(0.3)
        ok(panel.barra.maximum() == 1000
           and panel.barra.value() == 300, "con fraccion, barra determinada")
        panel.poner_avance("MTPE · DESCARGANDO 202001 (1 DE 2) · 30 %")
        ok(panel.lbl_detalle.text() == "MTPE · DESCARGANDO 202001 (1 DE 2) · 30 %"
           and not panel.lbl_detalle.isHidden(),
           "el detalle, en su propia linea de ancho completo, trae la fase "
           "y el resto del texto")
        ok("DESCARGANDO 202001 (1 DE 2) · 30 %" in panel.lbl_detalle.toolTip(),
           "y al pasar el mouse se lee entero aunque salga cortado")
        ok(panel.lbl_nota.text() == "AVANCE TOTAL · 30 %",
           "la nota de siempre dice AVANCE TOTAL: no se confunde con el "
           "porcentaje del mes, en el detalle de abajo")

        # cambiar de ficha y volver: la barra y el texto siguen como estaban
        panel.elegir("renamu_transparencia")
        ok(panel.barra.isHidden() and panel.lbl_detalle.isHidden(),
           "en otra ficha no se ve la barra ni el detalle de una descarga ajena")
        panel.elegir("mtpe_empleo")
        ok(not panel.barra.isHidden() and panel.barra.value() == 300
           and panel.lbl_detalle.text() ==
           "MTPE · DESCARGANDO 202001 (1 DE 2) · 30 %",
           "al volver a la ficha, la barra y el detalle siguen correctos")
        panel.poner_avance_frac(0.7)
        ok(panel.barra.value() == 700, "sigue avanzando sin retroceder")
        panel.ocupar_mtpe(False)
        ok(panel.barra.isHidden() and panel.lbl_detalle.isHidden(),
           "al terminar, la barra y el detalle se van")

        # --- una tabla del repositorio: progreso por bytes, con clave propia
        panel.elegir("renamu_transparencia")
        panel.ocupar_en_tarjeta("renamu_transparencia", True)
        ok(not panel.barra.isHidden() and panel.barra.minimum() == 0
           and panel.barra.maximum() == 0,
           "al arrancar una tabla del repositorio: barra indeterminada")
        panel.avanzar_en_tarjeta("renamu_transparencia", 0.5)
        ok(panel.barra.value() == 500
           and panel.lbl_nota.text() == "TRABAJANDO… · 50 %",
           "con Content-Length, barra determinada y el texto trae el porcentaje")
        panel.elegir("mtpe_empleo")
        ok(panel.barra.isHidden(),
           "en otra ficha no se ve la barra de la descarga del repositorio")
        panel.elegir("renamu_transparencia")
        ok(panel.barra.value() == 500,
           "al volver, la tabla del repositorio sigue con su avance")
        panel.ocupar_en_tarjeta("renamu_transparencia", False)
        ok(panel.barra.isHidden(), "y al terminar tambien se va")

        # --- cada avance NO vuelve a mirar el disco (solo arrancar/terminar)
        panel.elegir("mtpe_empleo")
        panel.ocupar_mtpe(True)
        llamadas = []
        original_accion = catalogo.accion
        catalogo.accion = lambda *a, **k: (llamadas.append(1), original_accion(*a, **k))[1]
        try:
            antes = len(llamadas)
            for i in range(5):
                panel.poner_avance_frac(i / 5)
                panel.poner_avance(f"MTPE · paso {i}")
            ok(len(llamadas) == antes,
               "cada avance (fraccion y texto) no toca catalogo.accion")
        finally:
            catalogo.accion = original_accion
        panel.ocupar_mtpe(False)

        # --- capturas a 1100 px, para revisar la nota a simple vista --------
        # No son parte del veredicto (fallos/OK): solo quedan en disco para
        # que alguien las mire. Nunca dentro del repositorio.
        destino_capturas = os.environ.get("CEE_CAPTURAS_ACTUALIZADO")
        if destino_capturas:
            os.makedirs(destino_capturas, exist_ok=True)
            ruta_ingreso = os.path.join(tmp, "cusco_ingresos.parquet")

            def capturar(nombre):
                # el resize va DESPUES de elegir/refrescar: cada ficha tiene
                # su propio ancho minimo, y el de una ficha anterior no debe
                # arrastrarse a la siguiente captura.
                panel.resize(1100, panel.height() or 650)
                app.processEvents()
                panel.grab().save(
                    os.path.join(destino_capturas, f"actualizado_{nombre}.png"))

            casos = [
                ("hoy", 0), ("ayer", 1), ("dias_20", 20),
                ("mes_1", 31), ("meses_3", 90), ("anio_1", 366),
            ]
            for nombre, dias in casos:
                poner("cusco_ingresos.parquet")
                actualizado.marcar(
                    ruta_ingreso,
                    datetime.date.today() - datetime.timedelta(days=dias))
                panel.elegir("ingreso")
                panel.refrescar()
                app.processEvents()
                capturar(nombre)
                os.remove(ruta_ingreso)
                os.remove(ruta_ingreso + ".actualizado")
            # sin fecha confiable: un archivo que no vino de la app
            poner("cusco_ingresos.parquet")
            panel.elegir("ingreso")
            panel.refrescar()
            app.processEvents()
            capturar("sin_fecha")
            os.remove(ruta_ingreso)
            panel.elegir("mtpe_empleo")
            panel.refrescar()
            app.processEvents()
            capturar("descargar")

        panel.close()

        def sin_red(_url):
            raise urllib.error.URLError("getaddrinfo failed")

        abrir, fuentes._abrir, mensajes = fuentes._abrir, sin_red, []
        try:
            hilo = interfaz_qt.TrabajadorPublicada("renamu_transparencia", tmp)
            hilo.fallo.connect(mensajes.append)
            hilo.run()
        finally:
            fuentes._abrir = abrir
        ok(len(mensajes) == 1 and "raw.githubusercontent.com" in mensajes[0]
           and "renamu_indice_transparencia.parquet" in mensajes[0]
           and "MEF" not in mensajes[0],
           "sin red, el error nombra el archivo y GitHub, no el MEF")

        # --- el texto de bytes de una tabla fija, con y sin Content-Length --
        ok(interfaz_qt._texto_avance_bytes(2_300_000, 5_100_000)
           == "descargando 2,3 de 5,1 MB",
           "con Content-Length, dice cuanto de cuanto")
        ok(interfaz_qt._texto_avance_bytes(2_300_000, 0)
           == "descargando 2,3 MB",
           "sin Content-Length, dice al menos lo bajado, en MB")
        ok(interfaz_qt._texto_avance_bytes(1_200, 0) == "descargando 1,2 KB",
           "sin Content-Length y menos de un MB, en KB")

        probar_ventana(app, tmp)
        gc.collect()

    print()
    if fallos:
        print(f"{len(fallos)} prueba(s) fallaron.")
        return 1
    print("todas las pruebas pasan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
