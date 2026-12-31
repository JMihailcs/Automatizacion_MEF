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
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog,
                               QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QMessageBox, QProgressBar, QPlainTextEdit,
                               QPushButton, QScrollArea, QSizePolicy,
                               QStackedWidget,
                               QVBoxLayout, QWidget)

import actualizar, conjuntos, descargar, flujo, rutas, tema, version
from cancelar import Cancelado
from grafico import Grafico
from panel_datos import PanelDatos
from panel_metodo import PanelMetodo
from stepper import Stepper

# Los nodos de la pestana de derivadas son las tablas que escribe, en orden.
# Ver derivadas.TABLAS.
CLAVE_DERIVADAS = "derivadas"
PASOS_DERIVADAS = [
    ("BANCO INV.",  "consulta pública"),
    ("Dim_anio",    "años con dato"),
    ("Dim_prov.",   "13 provincias"),
    ("Dim_distr.",  "116 distritos"),
    ("Proyectos",   "canon por CUI"),
    ("Por distrito", "canon municipal"),
    ("Municipal",   "presupuesto distrital"),
    ("Población",   "repositorio e INEI"),
    ("Per cápita",  "canon / población"),
]
NODO_POBLACION = next(
    i for i, (n, _) in enumerate(PASOS_DERIVADAS, 1) if n == "Población")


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


class TrabajadorDerivadas(QThread):
    """Regenera las tablas derivadas. Que sale a la red: ver derivadas.correr."""
    log = Signal(str)
    paso = Signal(int, str, str)
    progreso = Signal(object, object)
    # canal aparte: bytes de la poblacion, no CUI del Banco (ver derivadas.correr)
    avance_poblacion = Signal(object, object)
    listo = Signal(dict)
    fallo = Signal(str)
    cancelado = Signal()

    def __init__(self, ingreso, gasto, carpeta, banco, padre=None, tablas=None,
                 refrescar_banco=False):
        super().__init__(padre)
        self.ingreso, self.gasto = ingreso, gasto
        self.carpeta, self.banco = carpeta, banco
        self.tablas = tablas
        self.refrescar_banco = refrescar_banco

    def run(self):
        try:
            import derivadas
            r = derivadas.correr(self.ingreso, self.gasto, self.carpeta,
                                 banco=self.banco, tablas=self.tablas,
                                 refrescar_banco=self.refrescar_banco,
                                 avisar=self.log.emit,
                                 paso=lambda n, e, d: self.paso.emit(n, e, d),
                                 progreso=lambda h, t: self.progreso.emit(h, t),
                                 progreso_poblacion=lambda h, t:
                                     self.avance_poblacion.emit(h, t),
                                 cancelado=self.isInterruptionRequested)
            self.listo.emit(r)
        except Cancelado:
            self.cancelado.emit()
        except ImportError as e:
            self.fallo.emit(f"Falta una dependencia: {e}")
        except Exception as e:
            self.fallo.emit(str(e))
            if os.environ.get("MEF_DEBUG"):
                self.log.emit(traceback.format_exc())


class Buscador(QThread):
    """Consulta si hay version nueva y trae el historial, en segundo plano.

    Definida a nivel de modulo y no dentro del metodo: Shiboken maneja mal el
    ciclo de vida de los tipos QObject creados dentro de una funcion, y el
    cierre de la aplicacion los recorre uno por uno.
    """
    encontrada = Signal(dict)          # solo si hay una version mas nueva
    consultado = Signal(object, list)  # siempre: (nueva o None, historial)

    def run(self):
        nueva = actualizar.hay_nueva()
        lista = actualizar.historial()
        if nueva:
            self.encontrada.emit(nueva)
        self.consultado.emit(nueva, lista)


class DialogoActualizaciones(QDialog):
    """Estado de la version e historial de lo publicado."""

    def __init__(self, padre, sans, mono):
        super().__init__(padre)
        self.sans, self.mono = sans, mono
        self.nueva = None
        self.setWindowTitle("Actualizaciones")
        self.setMinimumSize(560, 460)
        self.setStyleSheet(padre.styleSheet())
        self.setObjectName("raiz")

        c = QVBoxLayout(self)
        c.setContentsMargins(28, 24, 28, 22)
        c.setSpacing(0)

        f = QFont(sans, 19)
        f.setWeight(QFont.Weight.Bold)
        f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 95)
        t = QLabel("ACTUALIZACIONES")
        t.setFont(f)
        t.setStyleSheet(f"color:{tema.TINTA};")
        c.addWidget(t)
        c.addSpacing(6)

        self.estado = QLabel("Consultando…")
        self.estado.setFont(QFont(sans, 10))
        self.estado.setStyleSheet(f"color:{tema.TINTA_SUAVE};")
        self.estado.setWordWrap(True)
        c.addWidget(self.estado)
        c.addSpacing(18)

        self.lista = QVBoxLayout()
        self.lista.setSpacing(0)
        contenedor = QWidget()
        contenedor.setLayout(self.lista)
        contenedor.setStyleSheet(f"background:{tema.FONDO};")
        rollo = QScrollArea()
        rollo.setStyleSheet(f"background:{tema.FONDO};border:none;")
        rollo.viewport().setStyleSheet(f"background:{tema.FONDO};")
        rollo.setWidget(contenedor)
        rollo.setWidgetResizable(True)
        rollo.setFrameShape(QFrame.Shape.NoFrame)
        c.addWidget(rollo, 1)
        c.addSpacing(16)

        fila = QHBoxLayout()
        self.btn_buscar = QPushButton("BUSCAR DE NUEVO")
        self.btn_buscar.setObjectName("plano")
        self.btn_buscar.setCursor(Qt.CursorShape.PointingHandCursor)
        fila.addWidget(self.btn_buscar)
        fila.addStretch(1)
        self.btn_instalar = QPushButton("INSTALAR")
        self.btn_instalar.setObjectName("principal")
        self.btn_instalar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_instalar.hide()
        fila.addWidget(self.btn_instalar)
        cerrar = QPushButton("CERRAR")
        cerrar.setObjectName("plano")
        cerrar.setCursor(Qt.CursorShape.PointingHandCursor)
        cerrar.clicked.connect(self.accept)
        fila.addWidget(cerrar)
        c.addLayout(fila)

    def _mono(self, texto, color, tam=8, espaciado=1.0):
        l = QLabel(texto)
        f = QFont(self.mono, tam)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, espaciado)
        l.setFont(f)
        l.setStyleSheet(f"color:{color};")
        return l

    def poner(self, nueva, lista):
        """Pinta el resultado de la consulta."""
        self.nueva = nueva
        while self.lista.count():
            it = self.lista.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

        if not version.REPO:
            self.estado.setText(
                "El canal de actualizaciones no está configurado. Hay que poner "
                "el repositorio en app/version.py para que el programa pueda "
                "consultarlo.")
            self.estado.setStyleSheet(f"color:{tema.AVISO};")
        elif nueva:
            self.estado.setText(
                f"Hay una versión nueva: {nueva['version']}. "
                f"Tienes la {version.VERSION}.")
            self.estado.setStyleSheet(f"color:{tema.AZUL};")
            self.btn_instalar.setText(f"INSTALAR {nueva['version']}")
            self.btn_instalar.show()
        elif lista:
            self.estado.setText(f"Estás al día. Versión instalada: {version.VERSION}.")
            self.estado.setStyleSheet(f"color:{tema.OK};")
        else:
            motivo = actualizar.ULTIMO_FALLO or "No se pudo consultar."
            self.estado.setText(motivo)
            self.estado.setStyleSheet(f"color:{tema.AVISO};")

        for i, r in enumerate(lista):
            self.lista.addWidget(self._entrada(r, i == 0))
        self.lista.addStretch(1)

    def _entrada(self, r, primera):
        caja = QWidget()
        v = QVBoxLayout(caja)
        v.setContentsMargins(0, 16 if not primera else 0, 0, 16)
        v.setSpacing(6)
        if not primera:
            linea = QFrame()
            linea.setFixedHeight(1)
            linea.setStyleSheet(f"background:{tema.LINEA};border:none;")
            v.addWidget(linea)
            v.addSpacing(14)

        cab = QHBoxLayout()
        etiqueta = f"v{r['version']}"
        color = tema.AZUL if r["mas_nueva"] else tema.TINTA
        cab.addWidget(self._mono(etiqueta, color, 10, 0.6))
        if r["actual"]:
            cab.addWidget(self._mono("· INSTALADA", tema.OK))
        if r["previa"]:
            cab.addWidget(self._mono("· PREVIA", tema.AVISO))
        cab.addStretch(1)
        cab.addWidget(self._mono(r["fecha"], tema.TINTA_TENUE))
        v.addLayout(cab)

        if r["notas"]:
            n = QLabel(r["notas"])
            n.setFont(QFont(self.sans, 9))
            n.setStyleSheet(f"color:{tema.TINTA_MED};")
            n.setWordWrap(True)
            v.addWidget(n)
        return caja


class TrabajadorPublicada(QThread):
    """Baja una de las tablas del repositorio, con su huella verificada."""
    # object y no int: ver la nota de Trabajador.progreso. total llega None
    # si GitHub no manda Content-Length (no deberia, pero por si acaso).
    progreso = Signal(object, object)
    listo = Signal(str)
    fallo = Signal(str)

    def __init__(self, clave, carpeta, padre=None):
        super().__init__(padre)
        self.clave, self.carpeta = clave, carpeta

    def run(self):
        try:
            import fuentes
            self.listo.emit(fuentes.bajar_publicada(
                self.clave, self.carpeta, avisar=None,
                cancelado=self.isInterruptionRequested,
                progreso=lambda h, t: self.progreso.emit(h, t)))
        except Cancelado:
            self.fallo.emit("Cancelado.")
        except Exception as e:
            self.fallo.emit(str(e))


class TrabajadorMTPE(QThread):
    """Baja o actualiza el empleo formal del MTPE, mes por mes.

    Son horas la primera vez: por eso dice por que mes va y se puede detener.
    Lo ya procesado queda en mtpe_meses/ y la proxima vez sigue desde ahi.
    """
    avance = Signal(str)
    # fraccion 0..1 del avance GENERAL de la corrida, o None (indeterminado).
    # object y no int: ver la nota de Trabajador.progreso.
    avance_frac = Signal(object)
    listo = Signal(dict)
    fallo = Signal(str)
    cancelado = Signal()

    def __init__(self, carpeta, padre=None):
        super().__init__(padre)
        self.carpeta = carpeta

    def _general(self, frac, texto):
        self.avance_frac.emit(frac)
        self.avance.emit(f"MTPE · {texto.upper()}")

    def run(self):
        try:
            import mtpe
            self.avance.emit("MTPE · CONSULTANDO QUÉ PUBLICÓ…")
            self.listo.emit(mtpe.obtener(
                self.carpeta, avisar=None, general=self._general,
                cancelado=self.isInterruptionRequested))
        except Cancelado:
            self.cancelado.emit()
        except ImportError as e:
            self.fallo.emit(f"Falta una dependencia: {e}")
        except Exception as e:
            import mtpe
            self.fallo.emit(mtpe.explicar(e))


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


def _texto_avance_bytes(hecho, total):
    """«descargando X de Y MB» o, sin Content-Length, lo que si se sabe.

    Para una tabla del repositorio o la poblacion: nunca inventa un total,
    pero tampoco deja el detalle en blanco mientras no se conoce.
    """
    if total:
        return (f"descargando {tema.miles(hecho/1e6, 1)} de "
                f"{tema.miles(total/1e6, 1)} MB")
    if hecho >= 1e6:
        return f"descargando {tema.miles(hecho/1e6, 1)} MB"
    return f"descargando {tema.miles(hecho/1e3, 1)} KB"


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

        f_val = QFont(sans, 15)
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
        self._remedir()

    def poner_etiqueta(self, texto):
        self.et.setText(texto.upper())
        self._remedir()

    def _remedir(self):
        """Avisa al layout que el contenido cambio de ancho.

        updateGeometry y no adjustSize: adjustSize encoge el widget al
        sizeHint de golpe, asi que al poner una etiqueta corta recortaba la
        cifra, que es mas ancha. updateGeometry deja que el layout decida.
        """
        for w in (self.et, self.val, self):
            w.updateGeometry()


# --------------------------------------------------------------- ventana
class Ventana(QWidget):
    def __init__(self):
        super().__init__()
        self.cfg = flujo.leer_config()
        self.conjunto = conjuntos.POR_DEFECTO
        self.trabajador = None
        self._cola = []          # lo que pidio el boton de DATOS, en orden
        self._cola_avanzo = False  # ya termino algun paso de esta cola
        self._pedido = {}        # que derivadas; vacio = todas
        self._ocupantes = set()  # que tiene ocupado el boton de DATOS
        self._mtpe = None
        self.nueva = None

        familias = set(QFontDatabase.families())
        self.sans = tema.primera(familias, tema.SANS)
        self.mono = tema.primera(familias, tema.MONO)

        self.setWindowTitle(f"{version.NOMBRE} · {version.VERSION}")
        # el alto minimo lo manda el contenido: con menos, Qt comprime la
        # tarjeta y el grafico termina pisando las cifras de control
        self.setMinimumSize(940, 940)
        self.resize(1060, 980)
        ico = rutas.recurso(os.path.join("empaquetar", "icono.ico"))
        if os.path.exists(ico):
            icono = QIcon(ico)
            self.setWindowIcon(icono)
            # tambien en la aplicacion: asi lo heredan los dialogos
            app = QApplication.instance()
            if app is not None:
                app.setWindowIcon(icono)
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

        # Dos secciones: lo que CORRE y lo que HAY. Un practicante que llega
        # entra por DATOS para ver si le sirve algo; quien mantiene el tablero
        # entra por AUTOMATIZACIONES. Mezclarlas obligaba a los dos a pasar
        # por la pantalla del otro.
        raiz.addWidget(self._secciones())
        raiz.addWidget(regla())

        self.pila = QStackedWidget()
        raiz.addWidget(self.pila, 1)

        pag_auto = QWidget()
        cuerpo = QVBoxLayout(pag_auto)
        cuerpo.setContentsMargins(44, 24, 44, 26)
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
        cuerpo.addWidget(self._metodo())
        cuerpo.addWidget(self._registro(), 1)   # con estirado: al abrir el
        # La pagina entera se desplaza. Al abrir CÓMO FUNCIONA el contenido
        # crece bastante, y sin esto el panel se superpone con la barra de
        # abajo en pantallas de portatil.
        desp_auto = QScrollArea()
        desp_auto.setWidget(pag_auto)
        desp_auto.setWidgetResizable(True)
        desp_auto.setFrameShape(QFrame.Shape.NoFrame)
        desp_auto.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pila.addWidget(desp_auto)         # registro no desborda

        pag_datos = QWidget()
        cd = QVBoxLayout(pag_datos)
        cd.setContentsMargins(44, 24, 44, 26)
        self.datos = PanelDatos(self.mono, self.sans,
                                lambda: flujo.carpeta_salida(self.cfg))
        self.datos.btn_act.clicked.connect(self._actualizar_desde_datos)
        self.datos.btn_detener.clicked.connect(self._detener_mtpe)
        cd.addWidget(self.datos)
        self.pila.addWidget(pag_datos)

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
        QPushButton#seccion {{
            background:transparent; border:none;
            border-bottom:2px solid transparent;
            color:{tema.TINTA_TENUE}; font-family:"{self.mono}";
            font-size:10pt; letter-spacing:1.4px;
            padding:8px 20px 10px 0px; margin-right:26px;
        }}
        QPushButton#seccion:hover {{ color:{tema.TINTA}; }}
        QPushButton#seccion:checked {{ color:{tema.TINTA};
            border-bottom:2px solid {tema.AZUL}; }}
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
        QScrollArea {{ background:transparent; border:none; }}
        QScrollArea > QWidget > QWidget {{ background:transparent; }}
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
        h.addWidget(self._mono("CENTRO DE ESTUDIOS EMPRESARIALES"))
        h.addStretch(1)
        h.addWidget(self._mono(f"v{version.VERSION}"))
        return w

    def _metodo(self):
        """El panel de metodologia, oculto hasta que se pide."""
        self.panel_metodo = PanelMetodo(self.mono, self.sans)
        env = QWidget()
        ce = QVBoxLayout(env)
        ce.setContentsMargins(2, 2, 16, 2)
        ce.addWidget(self.panel_metodo)
        self.desp_metodo = env
        self.desp_metodo.hide()
        return self.desp_metodo

    def _alternar_metodo(self):
        ver = not self.desp_metodo.isVisible()
        if ver:
            import metodologia
            clave = self.conjunto.clave if self.conjunto else "derivadas"
            m = metodologia.POR_CLAVE.get(clave)
            if m:
                self.panel_metodo.poner(m)
            self.log.setVisible(False)
            self.btn_log.setText("▸  REGISTRO TÉCNICO")
        self.desp_metodo.setVisible(ver)
        self.btn_metodo.setText(("▾" if ver else "▸") + "  CÓMO FUNCIONA")
        if ver:
            QTimer.singleShot(60, lambda: self.pila.currentWidget()
                              .ensureWidgetVisible(self.desp_metodo, 0, 0))

    def _secciones(self):
        """AUTOMATIZACIONES | DATOS. El conmutador de primer nivel."""
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(44, 10, 44, 0)
        h.setSpacing(0)
        self.secciones = {}
        for clave, etiqueta in (("auto", "AUTOMATIZACIONES"), ("datos", "DATOS")):
            b = QPushButton(etiqueta)
            b.setObjectName("seccion")
            b.setCheckable(True)
            b.setChecked(clave == "auto")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=clave: self.ir_a(k))
            self.secciones[clave] = b
            h.addWidget(b)
        h.addStretch(1)
        return w

    def ir_a(self, clave):
        for k, b in self.secciones.items():
            b.setChecked(k == clave)
        self.pila.setCurrentIndex(0 if clave == "auto" else 1)
        if clave == "datos":
            self.datos.refrescar()

    def _actualizar_desde_datos(self):
        """El boton de DATOS: DESCARGAR o ACTUALIZAR esa ficha.

        - ingreso y gasto: su automatizacion.
        - una tabla calculada: primero los parquet del MEF que necesite
          (los que falten; con ACTUALIZAR, todos, porque la fuente puede
          haber cambiado), despues solo esa tabla y sus dependencias.
          ACTUALIZAR en el Banco de Inversiones es lo unico que vuelve a
          consultar los proyectos ya descargados.
        - una tabla del repositorio: se baja ahi mismo, sin cambiar de
          pantalla.
        - el empleo formal del MTPE: tambien ahi mismo, con su avance en la
          nota del boton y la opcion de detenerlo.
        """
        import catalogo, derivadas
        d = self.datos.ficha.dato
        accion = self.datos.accion
        if not d or not accion:
            return
        if self.trabajador and self.trabajador.isRunning():
            return
        if d.obtener == catalogo.POR_REPOSITORIO:
            self._bajar_publicada(d)
            return
        if d.obtener == catalogo.POR_MTPE:
            self._bajar_mtpe()
            return
        if d.obtener in (catalogo.POR_INGRESO, catalogo.POR_GASTO):
            cola = [(d.obtener, {})]
        else:
            cola = []
            for c in ("ingreso", "gasto"):
                if c in derivadas.insumos([d.clave]) and (
                        accion == catalogo.ACTUALIZAR
                        or not os.path.exists(flujo.ruta_parquet(c, self.cfg))):
                    cola.append((c, {}))
            pedido = {"tablas": [d.clave]}
            if d.clave == "banco_inversiones" and accion == catalogo.ACTUALIZAR:
                pedido["refrescar_banco"] = True
            cola.append((CLAVE_DERIVADAS, pedido))
        self._cola = cola
        self._cola_avanzo = False
        self.ir_a("auto")
        self._siguiente()

    def _siguiente(self):
        """Corre el proximo paso de la cola del boton de DATOS."""
        if not self._cola:
            return False
        # `listo` se emite desde dentro de run(): el hilo anterior puede
        # seguir cerrandose, y arrancar() no arranca si lo ve vivo
        if self.trabajador is not None:
            self.trabajador.wait(10000)
        clave, pedido = self._cola.pop(0)
        self._cambiar_conjunto(clave)
        self._pedido = pedido
        self.arrancar()
        return True

    def _ocupar_datos(self, quien, si):
        """El boton de DATOS se libera cuando no queda nadie trabajando.

        El MTPE baja durante horas y ocupa solo su ficha. La carpeta de
        salida no se cambia mientras corre el o una automatizacion.
        """
        if si:
            self._ocupantes.add(quien)
        else:
            self._ocupantes.discard(quien)
        self.datos.ocupar(bool(self._ocupantes - {"mtpe"}))
        self.btn_ruta.setEnabled(
            not self._ocupantes & {"mtpe", "automatizacion"})

    def _bajar_publicada(self, d):
        self._ocupar_datos("publicada", True)
        self.datos.ocupar_en_tarjeta(d.clave, True)
        self._pub = TrabajadorPublicada(d.clave, flujo.carpeta_salida(self.cfg),
                                        self)

        def avance(hecho, total):
            hecho, total = int(hecho), int(total or 0)
            frac = hecho / total if total else None
            self.datos.avanzar_en_tarjeta(
                d.clave, frac, _texto_avance_bytes(hecho, total))

        def bien(_ruta):
            self.datos.ocupar_en_tarjeta(d.clave, False)
            self._ocupar_datos("publicada", False)
            self.datos.refrescar()

        def mal(msg):
            self.datos.ocupar_en_tarjeta(d.clave, False)
            self._ocupar_datos("publicada", False)
            self.datos.refrescar()
            QMessageBox.critical(self, "No se pudo descargar", msg)

        self._pub.progreso.connect(avance)
        self._pub.listo.connect(bien)
        self._pub.fallo.connect(mal)
        self._pub.start()

    def _bajar_mtpe(self):
        if self._mtpe is not None and self._mtpe.isRunning():
            return
        self._ocupar_datos("mtpe", True)
        self.datos.ocupar_mtpe(True)
        self._mtpe = TrabajadorMTPE(flujo.carpeta_salida(self.cfg), self)

        def soltar():
            self.datos.ocupar_mtpe(False)
            self._ocupar_datos("mtpe", False)
            self.datos.refrescar()

        def bien(r):
            soltar()
            if r.get("al_dia"):
                texto = (f"Ya estaba al día: {r['meses']} meses, de "
                         f"{r['primero']} a {r['ultimo']}. No se bajó nada.")
            else:
                texto = (f"{tema.miles(r['filas'])} filas de Cusco, "
                         f"{r['meses']} meses ({r['primero']} a "
                         f"{r['ultimo']}). Se bajaron {r['descargados']} "
                         f"mes(es) del MTPE.")
                if r.get("previos"):
                    texto += (f" {r['previos']} mes(es) se reutilizaron de "
                              f"la tabla que ya estaba en la carpeta.")
            if r.get("sin_listar"):
                texto += ("\n\nEl portal ya no lista estos meses y se "
                          "conservaron los que ya tenías: "
                          + ", ".join(r["sin_listar"]) + ".")
            if r.get("no_reconocidos"):
                texto += ("\n\nEl portal lista recursos que el programa no "
                          "reconoce y no usó: "
                          + "; ".join(r["no_reconocidos"]) + ".")
            QMessageBox.information(self, "Empleo formal del MTPE", texto)

        def mal(msg):
            soltar()
            QMessageBox.critical(
                self, "No se pudo descargar",
                msg + "\n\nEl archivo anterior quedó intacto.")

        self._mtpe.avance.connect(self.datos.poner_avance)
        self._mtpe.avance_frac.connect(self.datos.poner_avance_frac)
        self._mtpe.listo.connect(bien)
        self._mtpe.fallo.connect(mal)
        self._mtpe.cancelado.connect(soltar)
        self._mtpe.start()

    def _detener_mtpe(self):
        """Corta al terminar el bloque en curso; lo procesado queda."""
        if self._mtpe is not None and self._mtpe.isRunning():
            self._mtpe.requestInterruption()
            self.datos.btn_detener.setEnabled(False)
            self.datos.poner_avance("MTPE · DETENIENDO…")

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
        b = QPushButton("DERIVADAS")
        b.setObjectName("tab")
        b.setCheckable(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setToolTip("Tablas que el tablero calcula a partir de ingreso y "
                     "gasto, más el Banco de Inversiones y la población.")
        b.clicked.connect(lambda _=False: self._cambiar_conjunto(CLAVE_DERIVADAS))
        self.tabs[CLAVE_DERIVADAS] = b
        h.addWidget(b)
        h.addStretch(1)
        self.lbl_periodo = self._mono("PERIODO")
        h.addWidget(self.lbl_periodo)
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
        # "Todo" por defecto: el tablero quiere la serie larga, y a partir de
        # la primera corrida los anios cerrados salen del cache sin descargar.
        self.periodo.setCurrentIndex(self.periodo.count() - 1)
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
            actual = self.conjunto.clave if self.conjunto else CLAVE_DERIVADAS
            for k, b in self.tabs.items():
                b.setChecked(k == actual)
            return
        for k, b in self.tabs.items():
            b.setChecked(k == clave)
        if clave == CLAVE_DERIVADAS:
            self.conjunto = None
            self._aplicar_derivadas()
            return
        self.conjunto = conjuntos.TODOS[clave]
        self._aplicar_conjunto()

    def _aplicar_derivadas(self):
        """La pestana de derivadas. Sin periodo y sin metricas de montos:
        lo que produce son tablas de apoyo, no cifras de control."""
        self.periodo.setVisible(False)
        self.lbl_periodo.setVisible(False)
        self.lbl_peso.setVisible(False)
        # PIA y PIM son cifras de presupuesto: aca no hay ninguna que mostrar
        self.m_pia.setVisible(False)
        self.m_pim.setVisible(False)
        self.t1.setText("TABLAS")
        self.t2.setText("DERIVADAS")
        self.sub.setText("Desde ingreso y gasto, más el Banco de Inversiones "
                         "y la población por distrito.")
        for m in (self.m_pia, self.m_pim, self.m_pri, self.m_filas):
            m.poner("—")
        self.m_pri.poner_etiqueta("Filas")
        self.m_filas.poner_etiqueta("Tablas")
        self.grafico.limpiar()
        self.pie_res.setText("ESPERANDO")
        self.pie_res.setStyleSheet(f"color:{tema.TINTA_TENUE};")
        self.stepper.poner_pasos(PASOS_DERIVADAS)
        if getattr(self, "desp_metodo", None) and self.desp_metodo.isVisible():
            import metodologia
            m = metodologia.POR_CLAVE.get(
                self.conjunto.clave if self.conjunto else "derivadas")
            if m:
                self.panel_metodo.poner(m)
        self.stepper.reiniciar()
        self.barra.hide()
        self.log.clear()
        self._mostrar_destino()
        self.btn_ruta.setText("CARPETA")
        self.lbl_destino.setText("CARPETA DE TODAS LAS TABLAS")
        self.escribir("Regenera las tablas de apoyo que el tablero calcula a "
                      "partir de ingreso y gasto.")
        self.escribir("")
        for nombre, refs, fuente in __import__("derivadas").TABLAS:
            self.escribir(f"  {nombre:<20} {refs:>3} referencias en los "
                          f"visuales   ({fuente})")
        self.escribir("")
        self.escribir("La población 2007-2017 se descarga del repositorio del "
                      "proyecto y la 2018-2026 del INEI (gob.pe); se comprueba "
                      "la huella de cada archivo antes de usarlo.")
        self.escribir("")
        self.escribir("Necesita que ingreso y gasto ya esten generados.")

    def _aplicar_conjunto(self):
        c = self.conjunto
        self.btn_ruta.setText("CARPETA")
        self.lbl_destino.setText("ARCHIVO QUE LEE POWER BI")
        self.periodo.setVisible(True)
        self.lbl_periodo.setVisible(True)
        self.lbl_peso.setVisible(True)
        self.m_pia.setVisible(True)
        self.m_pim.setVisible(True)
        self.m_filas.poner_etiqueta("Filas de Cusco")
        self.stepper.poner_pasos(flujo.PASOS)
        if getattr(self, "desp_metodo", None) and self.desp_metodo.isVisible():
            import metodologia
            m = metodologia.POR_CLAVE.get(
                self.conjunto.clave if self.conjunto else "derivadas")
            if m:
                self.panel_metodo.poner(m)
        self._llenar_periodos()
        self._cambiar_periodo()
        l1, l2 = c.titulo.split("\n")
        self.t1.setText(l1)
        self.t2.setText(l2)
        self.sub.setText(c.subtitulo)
        self.m_pri.poner_etiqueta(c.etiqueta_principal)
        for m in (self.m_pia, self.m_pim, self.m_pri, self.m_filas):
            m.poner("—")
        self.grafico.limpiar()
        self.pie_res.setText("ESPERANDO LA PRIMERA ACTUALIZACIÓN")
        self.pie_res.setStyleSheet(f"color:{tema.TINTA_TENUE};")
        self.stepper.reiniciar()
        self.barra.hide()
        self.log.clear()
        self._mostrar_destino()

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
        c = QVBoxLayout(caja)
        c.setContentsMargins(22, 16, 22, 18)
        c.setSpacing(0)

        # El grafico es la verificacion rapida de que la serie tiene sentido;
        # las cifras de abajo son los numeros de control que el tablero tiene
        # que reproducir. Las dos cosas, no una.
        self.grafico = Grafico(self.mono, self.sans)
        c.addWidget(self.grafico)
        c.addSpacing(10)

        linea = QFrame()
        linea.setFixedHeight(1)
        linea.setStyleSheet(f"background:{tema.LINEA};border:none;")
        c.addWidget(linea)
        c.addSpacing(12)

        cifras = QHBoxLayout()
        cifras.setSpacing(30)
        self.m_pia = Metrica("PIA", self.mono, self.sans)
        self.m_pim = Metrica("PIM vigente", self.mono, self.sans, destacado=True)
        self.m_pri = Metrica(self.conjunto.etiqueta_principal, self.mono, self.sans)
        self.m_filas = Metrica("Filas de Cusco", self.mono, self.sans)
        for m in (self.m_pia, self.m_pim, self.m_pri, self.m_filas):
            cifras.addWidget(m)
        cifras.addStretch(1)
        c.addLayout(cifras)
        c.addSpacing(12)

        self.pie_res = self._mono("ESPERANDO LA PRIMERA ACTUALIZACIÓN", tam=8)
        c.addWidget(self.pie_res)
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
        self.lbl_destino = self._mono("ARCHIVO QUE LEE POWER BI")
        col.addWidget(self.lbl_destino)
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
        self.btn_metodo = QPushButton("▸  CÓMO FUNCIONA")
        self.btn_metodo.setObjectName("plano")
        self.btn_metodo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_metodo.clicked.connect(self._alternar_metodo)
        self.btn_log = QPushButton("▸  REGISTRO TÉCNICO")
        self.btn_log.setObjectName("plano")
        self.btn_log.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_log.clicked.connect(self._alternar_log)
        fila.addWidget(self.btn_log)
        self.btn_actualizaciones = QPushButton(f"ACTUALIZACIONES · v{version.VERSION}")
        self.btn_actualizaciones.setObjectName("plano")
        self.btn_actualizaciones.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_actualizaciones.clicked.connect(self.ver_actualizaciones)
        fila.addSpacing(8)
        fila.addWidget(self.btn_actualizaciones)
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
        if not visible and self.desp_metodo.isVisible():
            self.desp_metodo.hide()
            self.btn_metodo.setText("▸  CÓMO FUNCIONA")

    def escribir(self, texto):
        self.log.appendPlainText(texto.rstrip("\n"))

    def elegir_ruta(self):
        """Una sola carpeta para todo lo que Power BI lee."""
        ruta = QFileDialog.getExistingDirectory(
            self, "Carpeta donde van todas las tablas",
            flujo.carpeta_salida(self.cfg))
        if not ruta:
            return
        self.cfg["carpeta"] = flujo.guardar_carpeta(ruta)
        self._mostrar_destino()
        self.escribir(f"Carpeta de salida: {self.cfg['carpeta']}")
        # otra carpeta, otros archivos: los botones de DATOS cambian
        self.datos.refrescar()

    def _mostrar_destino(self):
        """El pie que dice adonde van las cosas, segun la pestana."""
        if self.conjunto is None:
            r = flujo.carpeta_salida(self.cfg)
        else:
            r = flujo.ruta_parquet(self.conjunto.clave, self.cfg)
        self.lbl_ruta.setText(self._corta(r))
        self.lbl_ruta.setToolTip(r)

    def abrir_carpeta(self):
        clave = self.conjunto.clave if self.conjunto else "gasto"
        carpeta = flujo.carpeta_salida(self.cfg) or RAIZ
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

        if self.conjunto is None:
            import derivadas
            ing = flujo.ruta_parquet("ingreso", self.cfg)
            gas = flujo.ruta_parquet("gasto", self.cfg)
            faltan = [n for n, r in (("ingreso", ing), ("gasto", gas))
                      if n in derivadas.insumos(self._pedido.get("tablas"))
                      and not os.path.exists(r)]
            if faltan:
                self._mal("Falta generar " + " y ".join(faltan) +
                          ". Corre esas pestañas primero: las tablas "
                          "derivadas se calculan a partir de sus parquet.")
                return
            self.trabajador = TrabajadorDerivadas(
                ing, gas, flujo.carpeta_salida(self.cfg), None, self,
                **self._pedido)
            self.trabajador.progreso.connect(self._avance_banco)
            self.trabajador.avance_poblacion.connect(self._avance_poblacion)
        else:
            self.trabajador = Trabajador(flujo.ruta_parquet(self.conjunto.clave, self.cfg),
                                         self.conjunto, self._anios_elegidos(), self)
            self.trabajador.progreso.connect(self._avance)
        self.trabajador.log.connect(self.escribir)
        self.trabajador.paso.connect(self._marcar_paso)
        self.trabajador.listo.connect(self._bien)
        self.trabajador.fallo.connect(self._mal)
        self.trabajador.cancelado.connect(self._cancelado)
        self.trabajador.start()
        self._ocupar_datos("automatizacion", True)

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
        self.barra.setRange(0, 100)
        self.stepper.marcar(numero, estado, detalle)

    def _poner_barra(self, frac):
        """La barra en `frac` (0..1), o indeterminada si es None."""
        self.barra.show()
        if frac is None:
            self.barra.setRange(0, 0)
        else:
            self.barra.setRange(0, 100)
            self.barra.setValue(int(100 * frac))

    def _avance(self, hecho, total):
        hecho, total = int(hecho), int(total)
        frac = hecho / max(total, 1)
        self._poner_barra(frac)
        bytes_ = f"{tema.miles(hecho/1e6)} de {tema.miles(total/1e6)} MB"
        ctx = getattr(self, "_ctx_anio", "")
        self.stepper.detalles[1] = f"{ctx} · {bytes_}" if ctx else bytes_
        self.stepper.avanzar(2, frac)

    def _avance_banco(self, hecho, total):
        """El anillo del nodo 1, en CUI consultados y no en bytes."""
        hecho, total = int(hecho), int(total)
        frac = hecho / max(total, 1)
        self._poner_barra(frac)
        self.stepper.detalles[0] = f"{tema.miles(hecho)} de {tema.miles(total)} CUI"
        self.stepper.avanzar(1, frac)

    def _avance_poblacion(self, hecho, total):
        """La barra y el nodo Población, en bytes del archivo que se baja.

        `total` llega None cuando el servidor no manda Content-Length (el
        repositorio de GitHub si lo manda; el gob.pe tambien): entonces el
        nodo se queda con el halo que late y la barra indeterminada, nunca
        con un porcentaje inventado, y el detalle dice lo que ya se bajó.
        """
        hecho = int(hecho)
        total = int(total) if total else None
        frac = hecho / total if total else None
        self._poner_barra(frac)
        self.stepper.detalles[NODO_POBLACION - 1] = _texto_avance_bytes(
            hecho, total).removeprefix("descargando ")
        self.stepper.avanzar(NODO_POBLACION, frac)

    def _soltar(self):
        self.barra.setRange(0, 100)
        self.boton.setEnabled(True)
        self.periodo.setEnabled(True)
        self.btn_cancelar.setEnabled(True)
        self.btn_cancelar.hide()

    def _bien(self, r):
        self._soltar()
        self.barra.hide()
        self._pedido = {}
        # lo que cambio en la carpeta cambia los botones de DATOS
        self._cola_avanzo = bool(self._cola)
        self._ocupar_datos("automatizacion", bool(self._cola))
        self.datos.refrescar()
        if self._cola:
            QTimer.singleShot(0, self._siguiente)
        if "hechas" in r:                     # vino de las tablas derivadas
            self.m_pri.poner(tema.miles(r["filas"]))
            self.m_filas.poner(str(len(r["hechas"])))
            pie = f"{len(r['hechas'])} TABLA(S) · {tema.miles(r['filas'])} FILAS"
            omitidas = r["omitidas"]
            avisos = [f"{n}: {motivo}" for n, motivo in omitidas] + r["avisos"]
            if omitidas:
                pie += " · OMITIDAS: " + ", ".join(n for n, _ in omitidas)
            elif avisos:
                pie += " · CON PROYECTOS SIN ACTUALIZAR"
            self.lbl_estado.setText("INCOMPLETO" if avisos else "LISTO")
            self.lbl_estado.setStyleSheet(
                f"color:{tema.AVISO if avisos else tema.OK};")
            self.pie_res.setText(pie)
            self.pie_res.setStyleSheet(
                f"color:{tema.AVISO if avisos else tema.TINTA};")
            if avisos:
                QMessageBox.warning(self, "No todo se actualizó",
                                    "\n\n".join(avisos))
            return
        self.m_pia.poner(tema.miles(r["pia"]))
        self.m_pim.poner(tema.miles(r["pim_vigente"]))
        self.m_pri.poner(tema.miles(r["principal"]))
        self.m_filas.poner(tema.miles(r["filas"]))
        # serie anual del monto principal, agregando los meses de cada año
        por_anio = {}
        for (anio, _mes), v in r.get("por_mes", {}).items():
            por_anio[anio] = por_anio.get(anio, 0.0) + v[3]
        self.grafico.poner(sorted(por_anio.items()),
                           f"{r['etiqueta_principal'].upper()} POR AÑO")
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
        self._cola, self._pedido = [], {}
        self._cola_avanzo = False
        self._ocupar_datos("automatizacion", False)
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
                             getattr(self, "_pub", None),
                             getattr(self, "_mtpe", None),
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
        self._cola, self._pedido = [], {}
        self._ocupar_datos("automatizacion", False)
        self.datos.refrescar()
        self._soltar()
        self.stepper.fallar()
        self.lbl_estado.setText("FALLÓ")
        self.lbl_estado.setStyleSheet(f"color:{tema.ERROR};")
        if self._cola_avanzo or (self.conjunto is None
                                 and "hecho" in self.stepper.estados):
            pie = ("NO SE COMPLETÓ — LO TERMINADO ANTES DEL FALLO SÍ QUEDÓ "
                   "ACTUALIZADO")
        else:
            pie = "NO SE TOCÓ EL PARQUET ANTERIOR"
        self._cola_avanzo = False
        self.pie_res.setText(pie)
        self.pie_res.setStyleSheet(f"color:{tema.ERROR};")
        self.escribir("\n" + msg)
        if not self.log.isVisible():
            self._alternar_log()
        QMessageBox.critical(self, "No se pudo actualizar", msg)

    # ------------------------------------------------------- actualizacion
    def _buscar_actualizacion(self, dialogo=None):
        self._buscador = Buscador(self)
        self._buscador.encontrada.connect(self._mostrar_banda)
        if dialogo is not None:
            self._buscador.consultado.connect(dialogo.poner)
        self._buscador.start()

    def ver_actualizaciones(self):
        """Abre el diálogo y vuelve a consultar, para no mostrar algo viejo."""
        d = DialogoActualizaciones(self, self.sans, self.mono)
        d.btn_buscar.clicked.connect(
            lambda: (d.estado.setText("Consultando…"),
                     d.estado.setStyleSheet(f"color:{tema.TINTA_SUAVE};"),
                     self._buscar_actualizacion(d)))
        d.btn_instalar.clicked.connect(
            lambda: (self._instalar_desde(d)))
        self._buscar_actualizacion(d)
        d.exec()

    def _instalar_desde(self, dialogo):
        self.nueva = dialogo.nueva or self.nueva
        dialogo.accept()
        self._actualizar_ahora()

    def _mostrar_banda(self, nueva):
        self.nueva = nueva
        self._texto_banda(nueva)
        self.banda.show()

    def _actualizar_ahora(self):
        if not self.nueva:
            return
        if QMessageBox.question(
                self, "Actualizar",
                f"Se descargará la versión {self.nueva['version']} "
                f"({tema.miles(self.nueva['bytes']/1e6)} MB) y el programa se cerrará "
                f"para instalarla.\n\n¿Continuar?") != QMessageBox.StandardButton.Yes:
            return
        self.btn_nueva.setEnabled(False)
        self.boton.setEnabled(False)
        self._desc = Descargador(self.nueva, self)
        self._desc.progreso.connect(self._avance)
        self._desc.progreso.connect(self._avance_version)
        self._desc.listo.connect(self._instalar)
        self._desc.fallo.connect(self._fallo_version)
        self._desc.start()

    def _avance_version(self, hecho, total):
        """La descarga de la versión nueva, en la banda: se ve desde
        cualquier sección. Sin total conocido, solo lo que ya se bajó."""
        hecho, total = int(hecho), int(total or 0)
        texto = f"Descargando la versión {self._desc.nueva['version']} · "
        if total:
            texto += (f"{tema.miles(hecho/1e6)} de {tema.miles(total/1e6)} MB"
                      f" · {int(100 * hecho / total)} %")
        else:
            texto += f"{tema.miles(hecho/1e6)} MB"
        self.lbl_nueva.setText(texto)

    def _texto_banda(self, nueva):
        self.lbl_nueva.setText(
            f"Hay una versión nueva: {nueva['version']}   "
            f"(tienes la {version.VERSION})")

    def _fallo_version(self, msg):
        self._texto_banda(self._desc.nueva)
        self.btn_nueva.setEnabled(True)
        if not (self.trabajador and self.trabajador.isRunning()):
            self.boton.setEnabled(True)
            self.barra.hide()
        QMessageBox.critical(self, "No se pudo actualizar", msg)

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
