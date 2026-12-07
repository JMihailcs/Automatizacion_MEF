#!/usr/bin/env python3
"""Ventana en PySide6. El proceso se ve como un grafo de pasos que avanza.

Por que Qt y no Tkinter: Tk dibuja los widgets con su propio motor y se nota
en el foco, el scroll y el texto. Qt deja controlar cada pixel, que es lo que
hace falta para el grafo de pasos.

El trabajo pesado corre en un QThread y se comunica por senales. Si corriera
en el hilo de la ventana, Windows la pintaria como "no responde" durante los
minutos que toma descargar el archivo del MEF.
"""
import datetime, os, sys, traceback

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QFont, QFontDatabase, QIcon
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QLabel, QMessageBox,
                               QProgressBar, QPlainTextEdit, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

import actualizar, conjuntos, descargar, flujo, tema, version
from cancelar import Cancelado
from stepper import Stepper


# ----------------------------------------------------------------- hilo
class Trabajador(QThread):
    log = Signal(str)
    paso = Signal(int, str, str)
    # object y no int: Signal(int) mapea al int de C++, de 32 bits, y el
    # archivo de gasto son 9,5 GB. Con int, 9.491.964.776 llega como
    # 902.030.184 y el avance se vuelve negativo al pasar los 2 GB.
    progreso = Signal(object, object)
    listo = Signal(dict)
    fallo = Signal(str)
    cancelado = Signal()

    def __init__(self, destino, conjunto, anios, padre=None):
        super().__init__(padre)
        self.destino = destino
        self.conjunto = conjunto
        self.anios = anios

    def run(self):
        try:
            r = flujo.correr(self.destino, conjunto=self.conjunto,
                             anios=self.anios,
                             avisar=self.log.emit,
                             progreso=lambda h, t: self.progreso.emit(h, t),
                             paso=lambda n, e, d: self.paso.emit(n, e, d),
                             cancelado=self.isInterruptionRequested)
            self.listo.emit(r)
        except Cancelado:
            self.cancelado.emit()
        except ImportError as e:
            self.fallo.emit(f"Falta una dependencia: {e}")
        except Exception as e:
            self.fallo.emit(descargar.explicar(e))
            if os.environ.get("MEF_DEBUG"):
                self.log.emit(traceback.format_exc())


class Buscador(QThread):
    """Consulta si hay version nueva, en segundo plano.

    Definida a nivel de modulo y no dentro del metodo: Shiboken maneja mal el
    ciclo de vida de los tipos QObject creados dentro de una funcion, y el
    cierre de la aplicacion los recorre uno por uno.
    """
    encontrada = Signal(dict)

    def run(self):
        n = actualizar.hay_nueva()
        if n:
            self.encontrada.emit(n)


class Descargador(QThread):
    progreso = Signal(object, object)   # ver la nota de Trabajador.progreso
    listo = Signal(str)
    fallo = Signal(str)

    def __init__(self, nueva, padre=None):
        super().__init__(padre)
        self.nueva = nueva

    def run(self):
        try:
            self.listo.emit(actualizar.descargar(
                self.nueva, progreso=lambda h, t: self.progreso.emit(h, t)))
        except Exception as e:
            self.fallo.emit(str(e))


# --------------------------------------------------------------- piezas
def regla():
    f = QFrame()
    f.setFrameShape(QFrame.Shape.HLine)
    f.setFixedHeight(1)
    f.setStyleSheet(f"background:{tema.LINEA}; border:none;")
    return f


class Metrica(QWidget):
    """Una cifra de control: etiqueta chica arriba, numero grande abajo."""

    def __init__(self, etiqueta, mono, sans, destacado=False):
        super().__init__()
        c = QVBoxLayout(self)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(6)

        f_et = QFont(mono, 8)
        f_et.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.0)
        self.et = QLabel(etiqueta.upper())
        self.et.setFont(f_et)
        self.et.setStyleSheet(f"color:{tema.TINTA_TENUE};")

        f_val = QFont(sans, 19)
        f_val.setWeight(QFont.Weight.DemiBold)
        f_val.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 96)
        self.val = QLabel("—")
        self.val.setFont(f_val)
        self.val.setStyleSheet(
            f"color:{tema.AZUL if destacado else tema.TINTA};")

        c.addWidget(self.et)
        c.addWidget(self.val)

    def poner(self, texto):
        self.val.setText(texto)

    def poner_etiqueta(self, texto):
        self.et.setText(texto.upper())


# --------------------------------------------------------------- ventana
class Ventana(QWidget):
    def __init__(self):
        super().__init__()
        self.cfg = flujo.leer_config()
        self.conjunto = conjuntos.POR_DEFECTO
        self.trabajador = None
        self.nueva = None

        familias = set(QFontDatabase.families())
        self.sans = tema.primera(familias, tema.SANS)
        self.mono = tema.primera(familias, tema.MONO)

        self.setWindowTitle(f"{version.NOMBRE} · {version.VERSION}")
        self.setMinimumSize(940, 760)
        self.resize(1040, 880)
        ico = os.path.join(RAIZ, "empaquetar", "icono.ico")
        if os.path.exists(ico):
            self.setWindowIcon(QIcon(ico))
        self.setObjectName("raiz")
        self.setStyleSheet(self._qss())

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)
        raiz.addWidget(self._barra_superior())
        raiz.addWidget(regla())
        self.banda = self._banda_actualizacion()
        raiz.addWidget(self.banda)
        self.banda.hide()

        cuerpo = QVBoxLayout()
        cuerpo.setContentsMargins(44, 30, 44, 26)
        cuerpo.setSpacing(0)
        cuerpo.addWidget(self._selector())
        cuerpo.addSpacing(22)
        cuerpo.addWidget(self._titular())
        cuerpo.addSpacing(26)
        cuerpo.addWidget(regla())
        cuerpo.addSpacing(22)
        cuerpo.addWidget(self._grafo())
        cuerpo.addSpacing(6)
        cuerpo.addWidget(self._barra_avance())
        cuerpo.addSpacing(20)
        cuerpo.addWidget(self._resultados())
        cuerpo.addSpacing(20)
        cuerpo.addWidget(self._acciones())
        cuerpo.addSpacing(18)
        cuerpo.addWidget(regla())
        cuerpo.addSpacing(10)
        cuerpo.addWidget(self._registro(), 1)   # con estirado: al abrir el
        raiz.addLayout(cuerpo)                 # registro no desborda

        self._aplicar_conjunto()
        QTimer.singleShot(1500, self._buscar_actualizacion)

    # ------------------------------------------------------------- estilo
    def _qss(self):
        return f"""
        /* sin background global: pintaba un rectangulo blanco debajo de
           cada etiqueta y se veian cajas sobre la tarjeta gris */
        QWidget {{ color:{tema.TINTA_MED}; font-family:"{self.sans}"; }}
        QWidget#raiz {{ background:{tema.FONDO}; }}
        QLabel {{ background:transparent; border:none; }}
        QPushButton#principal {{
            background:{tema.AZUL}; color:#FFFFFF; border:none;
            border-radius:7px; padding:13px 28px;
            font-size:10pt; font-weight:600; letter-spacing:0.6px; }}
        QPushButton#principal:hover  {{ background:{tema.AZUL_HOV}; }}
        QPushButton#principal:pressed {{ background:{tema.AZUL_PRE}; }}
        QPushButton#principal:disabled {{ background:{tema.LINEA_FUERTE}; color:#FFFFFF; }}
        QPushButton#plano {{
            background:transparent; color:{tema.TINTA_SUAVE};
            border:1px solid {tema.LINEA}; border-radius:6px;
            padding:9px 16px; font-family:"{self.mono}"; font-size:8pt;
            letter-spacing:0.8px; }}
        QPushButton#plano:hover {{ border-color:{tema.AZUL};
                                   color:{tema.AZUL}; background:{tema.AZUL_SUAVE}; }}
        QPushButton#plano:disabled {{ color:{tema.TINTA_TENUE};
                                      border-color:{tema.LINEA}; background:transparent; }}
        QPushButton#tab {{
            background:transparent; border:none;
            border-bottom:2px solid transparent; border-radius:0;
            padding:8px 2px; margin-right:26px;
            color:{tema.TINTA_TENUE}; font-family:"{self.mono}";
            font-size:9pt; letter-spacing:1.2px; }}
        QPushButton#tab:hover {{ color:{tema.TINTA}; }}
        QPushButton#tab:checked {{ color:{tema.AZUL};
                                   border-bottom:2px solid {tema.AZUL};
                                   font-weight:700; }}
        QComboBox#periodo {{
            background:{tema.FONDO}; color:{tema.TINTA};
            border:1px solid {tema.LINEA}; border-radius:6px;
            padding:6px 10px; margin:0 12px 0 8px;
            font-family:"{self.mono}"; font-size:8pt; min-width:150px; }}
        QComboBox#periodo:hover {{ border-color:{tema.AZUL}; }}
        QComboBox#periodo::drop-down {{ border:none; width:22px; }}
        QComboBox#periodo QAbstractItemView {{
            background:{tema.FONDO}; color:{tema.TINTA};
            border:1px solid {tema.LINEA};
            selection-background-color:{tema.AZUL_SUAVE};
            selection-color:{tema.TINTA}; outline:none; }}
        QFrame#tarjeta {{ background:{tema.FONDO_ALT};
                          border:1px solid {tema.LINEA}; border-radius:10px; }}
        QFrame#banda {{ background:{tema.AZUL_SUAVE};
                        border-bottom:1px solid {tema.LINEA}; }}
        QProgressBar {{ background:{tema.LINEA}; border:none;
                        border-radius:2px; height:4px; text-align:center; }}
        QProgressBar::chunk {{ background:{tema.AZUL}; border-radius:2px; }}
        QPlainTextEdit {{ background:{tema.FONDO_ALT};
                          border:1px solid {tema.LINEA}; border-radius:8px;
                          padding:12px; color:{tema.TINTA_MED};
                          font-family:"{self.mono}"; font-size:8pt;
                          selection-background-color:{tema.AZUL_SUAVE}; }}
        QScrollBar:vertical {{ background:transparent; width:9px; margin:4px; }}
        QScrollBar::handle:vertical {{ background:{tema.LINEA_FUERTE};
                                       border-radius:4px; min-height:30px; }}
        QScrollBar::handle:vertical:hover {{ background:{tema.TINTA_TENUE}; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height:0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; }}
        """

    def _mono(self, texto, tam=8, color=None, espaciado=1.0, peso=None):
        l = QLabel(texto)
        f = QFont(self.mono, tam)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, espaciado)
        if peso:
            f.setWeight(peso)
        l.setFont(f)
        l.setStyleSheet(f"color:{color or tema.TINTA_TENUE};")
        return l

    # ------------------------------------------------------------- bloques
    def _barra_superior(self):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(44, 14, 44, 14)
        h.addWidget(self._mono("CÁMARA DE COMERCIO DEL CUSCO",
                               color=tema.TINTA, peso=QFont.Weight.DemiBold))
        h.addStretch(1)
        h.addWidget(self._mono("PRESUPUESTO Y EJECUCIÓN · MEF"))
        h.addStretch(1)
        h.addWidget(self._mono(f"v{version.VERSION}"))
        return w

    def _selector(self):
        """Las pestanas de conjunto. Ingreso y gasto miden cosas distintas y
        cada uno tiene su parquet, su registro y su archivo en el MEF."""
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.tabs = {}
        for c in conjuntos.TODOS.values():
            b = QPushButton(c.clave.upper() + "S")
            b.setObjectName("tab")
            b.setCheckable(True)
            b.setChecked(c.clave == self.conjunto.clave)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=c.clave: self._cambiar_conjunto(k))
            self.tabs[c.clave] = b
            h.addWidget(b)
        h.addStretch(1)
        h.addWidget(self._mono("PERIODO"))
        self.periodo = QComboBox()
        self.periodo.setObjectName("periodo")
        self.periodo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.periodo.currentIndexChanged.connect(self._cambiar_periodo)
        h.addWidget(self.periodo)
        self.lbl_peso = self._mono("")
        h.addWidget(self.lbl_peso)
        return w

    def _anios_elegidos(self):
        """Lista de años segun la opcion elegida."""
        hoy = datetime.date.today().year
        desde = self.periodo.currentData()
        return list(range(desde, hoy + 1))

    def _llenar_periodos(self):
        """Las opciones dependen del año en curso, no van escritas a mano."""
        hoy = datetime.date.today().year
        self.periodo.blockSignals(True)
        self.periodo.clear()
        self.periodo.addItem(f"Solo {hoy}", hoy)
        self.periodo.addItem(f"Desde {hoy - 4}", hoy - 4)
        self.periodo.addItem(f"Todo · {conjuntos.ANIO_INICIAL}–{hoy}",
                             conjuntos.ANIO_INICIAL)
        self.periodo.blockSignals(False)

    def _cambiar_periodo(self):
        """Actualiza el aviso de cuanto hay que descargar la primera vez."""
        if not hasattr(self, "lbl_peso"):
            return
        n = len(self._anios_elegidos())
        mb = n * self.conjunto.mb_por_anio
        texto = (f"{n} AÑO(S) · ≈ {tema.miles(mb/1000, 1)} GB" if mb >= 1000
                 else f"{n} AÑO(S) · ≈ {tema.miles(mb)} MB")
        # con mas de un año solo pesa asi la PRIMERA vez: despues se reutiliza
        if n > 1:
            texto += " LA PRIMERA VEZ"
        self.lbl_peso.setText(texto)
        grande = mb >= 20000
        self.lbl_peso.setStyleSheet(
            f"color:{tema.AVISO if grande else tema.TINTA_TENUE};")

    def _cambiar_conjunto(self, clave):
        if self.trabajador and self.trabajador.isRunning():
            for k, b in self.tabs.items():
                b.setChecked(k == self.conjunto.clave)
            return
        self.conjunto = conjuntos.TODOS[clave]
        for k, b in self.tabs.items():
            b.setChecked(k == clave)
        self._aplicar_conjunto()

    def _aplicar_conjunto(self):
        c = self.conjunto
        self._llenar_periodos()
        self._cambiar_periodo()
        l1, l2 = c.titulo.split("\n")
        self.t1.setText(l1)
        self.t2.setText(l2)
        self.sub.setText(c.subtitulo)
        self.m_pri.poner_etiqueta(c.etiqueta_principal)
        for m in (self.m_pia, self.m_pim, self.m_pri, self.m_filas):
            m.poner("—")
        self.pie_res.setText("ESPERANDO LA PRIMERA ACTUALIZACIÓN")
        self.pie_res.setStyleSheet(f"color:{tema.TINTA_TENUE};")
        self.stepper.reiniciar()
        self.barra.hide()
        self.log.clear()
        r = self.cfg["parquet"][c.clave]
        self.lbl_ruta.setText(self._corta(r))
        self.lbl_ruta.setToolTip(r)

    def _titular(self):
        w = QWidget()
        c = QVBoxLayout(w)
        c.setContentsMargins(0, 0, 0, 0)

        # QLabel ignora line-height de CSS, asi que el titular va en dos
        # etiquetas con separacion negativa para apretar el interlineado
        f = QFont(self.sans, 34)
        f.setWeight(QFont.Weight.Bold)
        f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 93)
        l1, l2 = self.conjunto.titulo.split("\n")
        linea1, linea2 = QLabel(l1), QLabel(l2)
        self.t1, self.t2 = linea1, linea2
        for l in (linea1, linea2):
            l.setFont(f)
            l.setStyleSheet(f"color:{tema.TINTA};")
            l.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(0)
        c.addWidget(linea1)
        c.addSpacing(-14)
        c.addWidget(linea2)
        c.addSpacing(14)

        s = QLabel(self.conjunto.subtitulo)
        s.setFont(QFont(self.sans, 10))
        s.setStyleSheet(f"color:{tema.TINTA_SUAVE};")
        s.setWordWrap(True)
        self.sub = s
        c.addWidget(s)
        return w

    def _grafo(self):
        self.stepper = Stepper(flujo.PASOS, self.mono, self.sans)
        return self.stepper

    def _barra_avance(self):
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        self.barra.setFixedHeight(4)
        self.barra.setRange(0, 100)
        self.barra.setValue(0)
        self.barra.hide()
        return self.barra

    def _resultados(self):
        caja = QFrame()
        caja.setObjectName("tarjeta")
        g = QGridLayout(caja)
        g.setContentsMargins(26, 22, 26, 22)
        g.setHorizontalSpacing(34)
        g.setVerticalSpacing(16)

        self.m_pia = Metrica("PIA", self.mono, self.sans)
        self.m_pim = Metrica("PIM vigente", self.mono, self.sans, destacado=True)
        self.m_pri = Metrica(self.conjunto.etiqueta_principal, self.mono, self.sans)
        self.m_filas = Metrica("Filas de Cusco", self.mono, self.sans)
        for i, m in enumerate((self.m_pia, self.m_pim, self.m_pri, self.m_filas)):
            g.addWidget(m, 0, i)

        self.pie_res = self._mono("ESPERANDO LA PRIMERA ACTUALIZACIÓN", tam=8)
        g.addWidget(self.pie_res, 1, 0, 1, 4)
        return caja

    def _acciones(self):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)

        self.boton = QPushButton("ACTUALIZAR DATOS")
        self.boton.setObjectName("principal")
        self.boton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton.clicked.connect(self.arrancar)
        h.addWidget(self.boton)

        # con gasto la descarga puede durar dos horas: tiene que poder cortarse
        self.btn_cancelar = QPushButton("CANCELAR")
        self.btn_cancelar.setObjectName("plano")
        self.btn_cancelar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancelar.clicked.connect(self.cancelar)
        self.btn_cancelar.hide()
        h.addWidget(self.btn_cancelar)

        col = QVBoxLayout()
        col.setSpacing(3)
        col.addWidget(self._mono("ARCHIVO QUE LEE POWER BI"))
        self.lbl_ruta = QLabel("")
        self.lbl_ruta.setFont(QFont(self.mono, 8))
        self.lbl_ruta.setStyleSheet(f"color:{tema.TINTA};")
        col.addWidget(self.lbl_ruta)
        h.addLayout(col)
        h.addStretch(1)

        self.btn_ruta = QPushButton("CAMBIAR")
        self.btn_ruta.setObjectName("plano")
        self.btn_ruta.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ruta.clicked.connect(self.elegir_ruta)
        h.addWidget(self.btn_ruta)

        self.btn_carpeta = QPushButton("ABRIR CARPETA")
        self.btn_carpeta.setObjectName("plano")
        self.btn_carpeta.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_carpeta.clicked.connect(self.abrir_carpeta)
        h.addWidget(self.btn_carpeta)
        return w

    def _registro(self):
        w = QWidget()
        c = QVBoxLayout(w)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(10)

        fila = QHBoxLayout()
        self.btn_log = QPushButton("▸  REGISTRO TÉCNICO")
        self.btn_log.setObjectName("plano")
        self.btn_log.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_log.clicked.connect(self._alternar_log)
        fila.addWidget(self.btn_log)
        fila.addStretch(1)
        self.lbl_estado = self._mono("LISTO", color=tema.TINTA_SUAVE)
        fila.addWidget(self.lbl_estado)
        c.addLayout(fila)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(120)
        self.log.setSizePolicy(QSizePolicy.Policy.Expanding,
                               QSizePolicy.Policy.Expanding)
        self.log.hide()
        c.addWidget(self.log)
        return w

    def _banda_actualizacion(self):
        f = QFrame()
        f.setObjectName("banda")
        h = QHBoxLayout(f)
        h.setContentsMargins(44, 11, 44, 11)
        self.lbl_nueva = QLabel("")
        self.lbl_nueva.setFont(QFont(self.sans, 9))
        self.lbl_nueva.setStyleSheet(f"color:{tema.TINTA};")
        h.addWidget(self.lbl_nueva)
        h.addStretch(1)
        self.btn_nueva = QPushButton("INSTALAR")
        self.btn_nueva.setObjectName("plano")
        self.btn_nueva.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nueva.clicked.connect(self._actualizar_ahora)
        h.addWidget(self.btn_nueva)
        b = QPushButton("AHORA NO")
        b.setObjectName("plano")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(f.hide)
        h.addWidget(b)
        return f

    # ------------------------------------------------------------ acciones
    @staticmethod
    def _corta(ruta, limite=52):
        if len(ruta) <= limite:
            return ruta
        return ruta[:limite // 2 - 2] + "…" + ruta[-(limite // 2 - 1):]

    def _alternar_log(self):
        visible = self.log.isVisible()
        self.log.setVisible(not visible)
        self.btn_log.setText(("▸" if visible else "▾") + "  REGISTRO TÉCNICO")

    def escribir(self, texto):
        self.log.appendPlainText(texto.rstrip("\n"))

    def elegir_ruta(self):
        actual = self.cfg["parquet"][self.conjunto.clave]
        ruta, _ = QFileDialog.getSaveFileName(
            self, "¿Dónde va el .parquet que lee Power BI?", actual,
            "Parquet (*.parquet);;Todos los archivos (*)")
        if ruta:
            self.cfg["parquet"][self.conjunto.clave] = os.path.normpath(ruta)
            flujo.guardar_config(self.cfg)
            r = self.cfg["parquet"][self.conjunto.clave]
            self.lbl_ruta.setText(self._corta(r))
            self.lbl_ruta.setToolTip(r)

    def abrir_carpeta(self):
        carpeta = os.path.dirname(self.cfg["parquet"][self.conjunto.clave]) or RAIZ
        if not os.path.isdir(carpeta):
            QMessageBox.information(self, "Carpeta", f"Todavía no existe:\n{carpeta}")
            return
        if os.name == "nt":
            os.startfile(carpeta)                   # noqa: S606
        elif sys.platform == "darwin":
            os.system(f'open "{carpeta}"')          # noqa: S605
        else:
            os.system(f'xdg-open "{carpeta}"')      # noqa: S605

    def arrancar(self):
        if self.trabajador and self.trabajador.isRunning():
            return
        self.boton.setEnabled(False)
        self.btn_ruta.setEnabled(False)
        self.periodo.setEnabled(False)
        self.btn_cancelar.show()
        self.stepper.reiniciar()
        self._ctx_anio = ""
        self.barra.setValue(0)
        self.barra.hide()
        self.log.clear()
        self.lbl_estado.setText("TRABAJANDO")
        self.lbl_estado.setStyleSheet(f"color:{tema.AZUL};")

        self.trabajador = Trabajador(self.cfg["parquet"][self.conjunto.clave],
                                     self.conjunto, self._anios_elegidos(), self)
        self.trabajador.log.connect(self.escribir)
        self.trabajador.paso.connect(self._marcar_paso)
        self.trabajador.progreso.connect(self._avance)
        self.trabajador.listo.connect(self._bien)
        self.trabajador.fallo.connect(self._mal)
        self.trabajador.cancelado.connect(self._cancelado)
        self.trabajador.start()

    def cancelar(self):
        if self.trabajador and self.trabajador.isRunning():
            self.trabajador.requestInterruption()
            self.btn_cancelar.setEnabled(False)
            self.lbl_estado.setText("CANCELANDO…")
            self.escribir("\nCancelando: se corta al terminar el bloque en curso.")

    def _marcar_paso(self, numero, estado, detalle):
        """Guarda en qué año va, porque el avance de bytes lo pisaría."""
        if numero == 2:
            self._ctx_anio = detalle if estado == "curso" else ""
        self.stepper.marcar(numero, estado, detalle)

    def _avance(self, hecho, total):
        self.barra.show()
        hecho, total = int(hecho), int(total)
        frac = hecho / max(total, 1)
        self.barra.setValue(int(100 * frac))
        bytes_ = f"{tema.miles(hecho/1e6)} de {tema.miles(total/1e6)} MB"
        ctx = getattr(self, "_ctx_anio", "")
        self.stepper.detalles[1] = f"{ctx} · {bytes_}" if ctx else bytes_
        self.stepper.avanzar(2, frac)

    def _soltar(self):
        self.boton.setEnabled(True)
        self.btn_ruta.setEnabled(True)
        self.periodo.setEnabled(True)
        self.btn_cancelar.setEnabled(True)
        self.btn_cancelar.hide()

    def _bien(self, r):
        self._soltar()
        self.barra.hide()
        self.m_pia.poner(tema.miles(r["pia"]))
        self.m_pim.poner(tema.miles(r["pim_vigente"]))
        self.m_pri.poner(tema.miles(r["principal"]))
        self.m_filas.poner(tema.miles(r["filas"]))
        pie = f"CORTE DEL MEF: {r['corte']}   ·   {r['parquet']}"
        color = tema.TINTA_SUAVE
        if r.get("avisos"):
            pie = "EL MEF REVISÓ MESES YA CERRADOS — VER EL REGISTRO TÉCNICO"
            color = tema.AVISO
        self.pie_res.setText(pie)
        self.pie_res.setStyleSheet(f"color:{color};")
        self.lbl_estado.setText("LISTO")
        self.lbl_estado.setStyleSheet(f"color:{tema.OK};")

    def _cancelado(self):
        """Cancelar no es fallar: no se grita, y lo bajado queda para reanudar."""
        self._soltar()
        self.barra.hide()
        self.stepper.reiniciar()
        self.lbl_estado.setText("CANCELADO")
        self.lbl_estado.setStyleSheet(f"color:{tema.TINTA_SUAVE};")
        self.pie_res.setText("CANCELADO — LO DESCARGADO QUEDA PARA REANUDAR")
        self.pie_res.setStyleSheet(f"color:{tema.TINTA_SUAVE};")

    def closeEvent(self, evento):
        """Qt destruye los QThread hijos al cerrar la ventana. Si alguno sigue
        corriendo, eso es comportamiento indefinido y revienta al destruir la
        aplicacion (SIGSEGV en deleteChildren). Hay que pararlos antes."""
        hilos = [h for h in (self.trabajador,
                             getattr(self, "_desc", None),
                             getattr(self, "_buscador", None))
                 if h is not None and h.isRunning()]
        for h in hilos:
            h.requestInterruption()
        for h in hilos:
            if not h.wait(8000):
                # ultimo recurso: la alternativa es el segfault
                h.terminate()
                h.wait(2000)
        evento.accept()

    def _mal(self, msg):
        self._soltar()
        self.stepper.fallar()
        self.lbl_estado.setText("FALLÓ")
        self.lbl_estado.setStyleSheet(f"color:{tema.ERROR};")
        self.pie_res.setText("NO SE TOCÓ EL PARQUET ANTERIOR")
        self.pie_res.setStyleSheet(f"color:{tema.ERROR};")
        self.escribir("\n" + msg)
        if not self.log.isVisible():
            self._alternar_log()
        QMessageBox.critical(self, "No se pudo actualizar", msg)

    # ------------------------------------------------------- actualizacion
    def _buscar_actualizacion(self):
        self._buscador = Buscador(self)
        self._buscador.encontrada.connect(self._mostrar_banda)
        self._buscador.start()

    def _mostrar_banda(self, nueva):
        self.nueva = nueva
        self.lbl_nueva.setText(
            f"Hay una versión nueva: {nueva['version']}   "
            f"(tienes la {version.VERSION})")
        self.banda.show()

    def _actualizar_ahora(self):
        if not self.nueva:
            return
        if QMessageBox.question(
                self, "Actualizar",
                f"Se descargará la versión {self.nueva['version']} "
                f"({self.nueva['bytes']/1e6:,.0f} MB) y el programa se cerrará "
                f"para instalarla.\n\n¿Continuar?") != QMessageBox.StandardButton.Yes:
            return
        self.btn_nueva.setEnabled(False)
        self.boton.setEnabled(False)
        self._desc = Descargador(self.nueva, self)
        self._desc.progreso.connect(self._avance)
        self._desc.listo.connect(self._instalar)
        self._desc.fallo.connect(lambda m: QMessageBox.critical(
            self, "No se pudo actualizar", m))
        self._desc.start()

    def _instalar(self, ruta):
        actualizar.lanzar(ruta)
        QApplication.quit()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(version.NOMBRE)
    v = Ventana()
    v.show()
    codigo = app.exec()
    # Destruir la ventana ANTES que la QApplication. Si se deja que el
    # recolector de Python decida el orden, Qt termina borrando hijos cuyo
    # objeto de C++ ya no existe y revienta en destroyQCoreApplication.
    v.deleteLater()
    app.processEvents()
    del v
    sys.exit(codigo)


if __name__ == "__main__":
    main()
