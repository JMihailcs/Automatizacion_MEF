#!/usr/bin/env python3
"""El grafo de pasos: nodos unidos por lineas que se encienden al avanzar.

Es la pieza central de la ventana. La idea es la del seguimiento de un envio:
en todo momento se ve en que punto esta el proceso, que quedo atras y que
falta. Se dibuja entero con QPainter porque ningun widget de Qt hace esto.

Estados de un nodo:
  pendiente  circulo vacio con el numero          gris
  curso      circulo lleno con halo que late      azul
             si ademas hay avance conocido, un ANILLO alrededor marca el
             porcentaje y el numero de adentro lo repite. Importa de verdad
             con gasto: son 9,4 GB, entre 50 min y 2 h de descarga, y sin eso
             el usuario no tiene forma de saber si avanza o se colgo.
  hecho      circulo lleno con un tilde           azul
  salteado   circulo suave con un tilde           azul claro  (no hizo falta)
  falla      circulo lleno con una equis          rojo
"""
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

import tema

RADIO = 17
ANILLO = 6        # cuanto sobresale el anillo de progreso del circulo
GROSOR = 3.5      # ancho del trazo del anillo
# El centro baja lo suficiente para que entre entero lo mas alto que se dibuja
# alrededor del circulo: el anillo de progreso (ANILLO + medio GROSOR, mas el
# remate redondo del arco) y el halo que late, que crece hasta 11 px. Con menos
# margen el arco se corta plano contra el borde de arriba.
HALO_MAX = 11
MARGEN_SUP = RADIO + max(ANILLO + GROSOR * 2, HALO_MAX + 2)
ALTO = 122


class Stepper(QWidget):
    def __init__(self, pasos, fuente_mono, fuente_sans, padre=None):
        super().__init__(padre)
        self.pasos = pasos
        self.estados = ["pendiente"] * len(pasos)
        self.detalles = [""] * len(pasos)
        self.avances = [None] * len(pasos)   # fraccion 0..1, o None
        self.setMinimumHeight(ALTO)
        self.setMaximumHeight(ALTO)

        self.f_etiqueta = QFont(fuente_mono, 8)
        self.f_etiqueta.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.8)
        self.f_detalle = QFont(fuente_sans, 8)
        self.f_numero = QFont(fuente_sans, 9)
        self.f_numero.setWeight(QFont.Weight.DemiBold)
        self.f_pct = QFont(fuente_sans, 7)
        self.f_pct.setWeight(QFont.Weight.Bold)

        # el halo del nodo en curso late despacio; es la unica animacion
        self._fase = 0.0
        self._reloj = QTimer(self)
        self._reloj.timeout.connect(self._latir)

    # ---------------------------------------------------------------- api
    def poner_pasos(self, pasos):
        """Cambia los nodos del grafo. Lo usan las pestanas que no descargan:
        sus pasos no son consultar/descargar/... sino otros."""
        if list(pasos) == list(self.pasos):
            return
        self.pasos = list(pasos)
        self.reiniciar()

    def reiniciar(self):
        self.estados = ["pendiente"] * len(self.pasos)
        self.detalles = [""] * len(self.pasos)
        self.avances = [None] * len(self.pasos)
        self._reloj.stop()
        self._fase = 0.0
        self.update()

    def marcar(self, numero, estado, detalle=""):
        i = numero - 1
        if not 0 <= i < len(self.pasos):
            return
        self.estados[i] = estado
        if detalle:
            self.detalles[i] = detalle
        if estado != "curso":
            self.avances[i] = None
        if estado == "curso":
            if not self._reloj.isActive():
                self._reloj.start(40)
        elif "curso" not in self.estados:
            self._reloj.stop()
            self._fase = 0.0
        self.update()

    def avanzar(self, numero, fraccion):
        """Porcentaje del nodo que esta en curso. None para volver al halo."""
        i = numero - 1
        if 0 <= i < len(self.pasos):
            self.avances[i] = None if fraccion is None else max(0.0, min(1.0, fraccion))
            self.update()

    def fallar(self):
        """El paso que estaba en curso queda marcado como el que rompio."""
        for i, e in enumerate(self.estados):
            if e == "curso":
                self.estados[i] = "falla"
        self._reloj.stop()
        self.update()

    def _latir(self):
        self._fase = (self._fase + 0.045) % 1.0
        self.update()

    # ------------------------------------------------------------ pintado
    def _centros(self):
        n = len(self.pasos)
        ancho = self.width()
        margen = ancho / (n * 2)
        return [margen + i * (ancho - 2 * margen) / (n - 1) for i in range(n)]

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        xs = self._centros()
        y = int(MARGEN_SUP)

        # --- las lineas van primero, por debajo de los circulos ---
        for i in range(len(xs) - 1):
            cerrado = self.estados[i] in ("hecho", "salteado")
            color = QColor(tema.AZUL if cerrado else tema.LINEA)
            p.setPen(QPen(color, 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            # +11 y no +7: el anillo de progreso sobresale 6 px del circulo
            p.drawLine(int(xs[i] + RADIO + 11), y, int(xs[i + 1] - RADIO - 11), y)

        for i, (nombre, _desc) in enumerate(self.pasos):
            self._nodo(p, xs[i], y, i)
            self._texto(p, xs[i], i, nombre)
        p.end()

    def _nodo(self, p, x, y, i):
        estado = self.estados[i]
        caja = QRectF(x - RADIO, y - RADIO, RADIO * 2, RADIO * 2)

        avance = self.avances[i]
        if estado == "curso" and avance is None:
            # sin porcentaje conocido: halo que late, para que se vea que algo pasa
            crece = 6 + 5 * abs(0.5 - self._fase) * 2
            halo = QColor(tema.AZUL)
            halo.setAlphaF(0.18)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(halo)
            p.drawEllipse(caja.adjusted(-crece, -crece, crece, crece))
        elif estado == "curso":
            # anillo de progreso: canaleta completa y encima el arco recorrido
            anillo = caja.adjusted(-ANILLO, -ANILLO, ANILLO, ANILLO)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(tema.LINEA), GROSOR, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.FlatCap))
            p.drawEllipse(anillo)
            if avance > 0:
                p.setPen(QPen(QColor(tema.AZUL), GROSOR, Qt.PenStyle.SolidLine,
                              Qt.PenCapStyle.RoundCap))
                # Qt mide en 1/16 de grado; 90° es arriba y el span negativo
                # hace que gire en sentido horario, como un reloj
                p.drawArc(anillo, 90 * 16, int(-360 * 16 * avance))

        relleno, borde, tinta = {
            "pendiente": (tema.FONDO, tema.LINEA_FUERTE, tema.TINTA_TENUE),
            "curso":     (tema.AZUL, tema.AZUL, "#FFFFFF"),
            "hecho":     (tema.AZUL, tema.AZUL, "#FFFFFF"),
            "salteado":  (tema.AZUL_SUAVE, tema.AZUL_SUAVE, tema.AZUL),
            "falla":     (tema.ERROR, tema.ERROR, "#FFFFFF"),
        }[estado]

        p.setBrush(QColor(relleno))
        p.setPen(QPen(QColor(borde), 2))
        p.drawEllipse(caja)

        p.setPen(QPen(QColor(tinta), 2.2, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if estado in ("hecho", "salteado"):
            ruta = QPainterPath()
            ruta.moveTo(x - 6.5, y + 0.5)
            ruta.lineTo(x - 2.0, y + 5.0)
            ruta.lineTo(x + 7.0, y - 5.0)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(ruta)
        elif estado == "falla":
            p.drawLine(int(x - 5), int(y - 5), int(x + 5), int(y + 5))
            p.drawLine(int(x + 5), int(y - 5), int(x - 5), int(y + 5))
        elif estado == "curso" and avance is not None:
            p.setFont(self.f_pct)
            p.drawText(caja, Qt.AlignmentFlag.AlignCenter, f"{avance*100:.0f}%")
        else:
            p.setFont(self.f_numero)
            p.drawText(caja, Qt.AlignmentFlag.AlignCenter, str(i + 1))

    def _texto(self, p, x, i, nombre):
        estado = self.estados[i]
        ancho = self.width() / len(self.pasos)
        caja = QRectF(x - ancho / 2, MARGEN_SUP + RADIO + 12, ancho, 16)

        fuerte = estado in ("curso", "falla")
        f = QFont(self.f_etiqueta)
        f.setWeight(QFont.Weight.Bold if fuerte else QFont.Weight.Medium)
        p.setFont(f)
        if estado == "pendiente":
            color = tema.TINTA_TENUE
        elif estado == "falla":
            color = tema.ERROR
        elif estado == "curso":
            color = tema.AZUL
        else:
            color = tema.TINTA
        p.setPen(QColor(color))
        p.drawText(caja, Qt.AlignmentFlag.AlignCenter, nombre)

        if self.detalles[i]:
            p.setFont(self.f_detalle)
            p.setPen(QColor(tema.TINTA_TENUE))
            p.drawText(QRectF(x - ancho / 2, MARGEN_SUP + RADIO + 30, ancho, 16),
                       Qt.AlignmentFlag.AlignCenter, self.detalles[i])
