#!/usr/bin/env python3
"""Serie anual del monto principal, dibujada con QPainter.

Por que un grafico y no solo los totales: con 18 anios, cuatro cifras sueltas
no dejan ver si la serie tiene sentido. El salto de 2012 -donde el MEF cambio
el nivel de detalle que publica y las filas de Cusco caen a la mitad- se ve de
un vistazo aca y es invisible en una tabla de totales.

No reemplaza al tablero: es una verificacion rapida de que lo que se acaba de
generar no tiene un agujero.

Decisiones de forma (ver la guia de visualizacion):
  - barras y no linea: cada anio es una magnitud discreta y comparable
  - una sola serie, asi que no hace falta leyenda: el titulo la nombra
  - etiquetas solo en el primero, el ultimo y el maximo; nunca en cada barra
  - el color de relleno es un paso mas claro que el acento de marca, que es
    demasiado oscuro para areas grandes
"""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

import tema

ALTO = 168
MARGEN_IZQ = 4
MARGEN_DER = 4
ALTO_EJE = 20        # espacio para los anios
ALTO_TITULO = 26
HUECO = 3            # separacion entre barras
RADIO = 4            # remate redondeado arriba


class Grafico(QWidget):
    def __init__(self, fuente_mono, fuente_sans, padre=None):
        super().__init__(padre)
        self.datos = []          # [(anio, valor)]
        self.titulo = ""
        self.setMinimumHeight(ALTO)
        self.setMaximumHeight(ALTO)
        self.setMouseTracking(True)
        self._encima = -1

        self.f_eje = QFont(fuente_mono, 7)
        self.f_eje.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.5)
        self.f_titulo = QFont(fuente_mono, 8)
        self.f_titulo.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        self.f_valor = QFont(fuente_sans, 8)
        self.f_valor.setWeight(QFont.Weight.DemiBold)

    # ---------------------------------------------------------------- api
    def poner(self, datos, titulo):
        self.datos = list(datos)
        self.titulo = titulo
        self._encima = -1
        self.update()

    def limpiar(self):
        self.datos = []
        self.titulo = ""
        self.update()

    # ------------------------------------------------------------- cursor
    def _indice_en(self, x):
        if not self.datos:
            return -1
        ancho = self.width() - MARGEN_IZQ - MARGEN_DER
        paso = ancho / len(self.datos)
        i = int((x - MARGEN_IZQ) // paso)
        return i if 0 <= i < len(self.datos) else -1

    def mouseMoveEvent(self, e):
        i = self._indice_en(e.position().x())
        if i != self._encima:
            self._encima = i
            self.update()

    def leaveEvent(self, _):
        if self._encima != -1:
            self._encima = -1
            self.update()

    # ------------------------------------------------------------ pintado
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        if not self.datos:
            p.setFont(self.f_titulo)
            p.setPen(QColor(tema.TINTA_TENUE))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                       "SIN DATOS TODAVÍA")
            p.end()
            return

        valores = [v for _, v in self.datos]
        tope = max(valores) or 1.0
        escala = 1e6 if tope >= 1e7 else 1.0
        unidad = "MILLONES DE SOLES" if escala > 1 else "SOLES"

        # --- titulo ---
        p.setFont(self.f_titulo)
        p.setPen(QColor(tema.TINTA_SUAVE))
        p.drawText(QRectF(MARGEN_IZQ, 0, self.width(), ALTO_TITULO),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   self.titulo)
        p.drawText(QRectF(0, 0, self.width() - MARGEN_DER, ALTO_TITULO),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   unidad)

        arriba = ALTO_TITULO + 16        # sitio para la etiqueta del maximo
        base = self.height() - ALTO_EJE
        alto_util = base - arriba
        ancho = self.width() - MARGEN_IZQ - MARGEN_DER
        paso = ancho / len(self.datos)
        grosor = max(3.0, paso - HUECO)

        # --- linea de base, recesiva ---
        p.setPen(QPen(QColor(tema.GRAFICO_EJE), 1))
        p.drawLine(int(MARGEN_IZQ), int(base), int(self.width() - MARGEN_DER), int(base))

        i_max = valores.index(tope)
        destacados = {0, len(self.datos) - 1, i_max}

        for i, (anio, valor) in enumerate(self.datos):
            x = MARGEN_IZQ + i * paso + (paso - grosor) / 2
            alto = max(2.0, alto_util * (valor / tope))
            caja = QRectF(x, base - alto, grosor, alto)

            activo = i == self._encima
            p.setBrush(QColor(tema.GRAFICO_FUERTE if activo else tema.GRAFICO))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPath(self._barra(caja))

            # anios: solo los extremos y el de debajo del cursor, si no se pisan
            if i in (0, len(self.datos) - 1) or activo:
                p.setFont(self.f_eje)
                p.setPen(QColor(tema.TINTA if activo else tema.TINTA_TENUE))
                p.drawText(QRectF(MARGEN_IZQ + i * paso - 12, base + 4, paso + 24, 14),
                           Qt.AlignmentFlag.AlignCenter, str(anio))

            # valor: el maximo siempre, y el que este bajo el cursor
            if activo or (i in destacados and self._encima == -1 and i == i_max):
                p.setFont(self.f_valor)
                p.setPen(QColor(tema.TINTA))
                p.drawText(QRectF(MARGEN_IZQ + i * paso - 34, base - alto - 18,
                                  paso + 68, 16),
                           Qt.AlignmentFlag.AlignCenter,
                           tema.miles(valor / escala, 0 if escala > 1 else 0))
        p.end()

    @staticmethod
    def _barra(caja):
        """Barra con las esquinas de arriba redondeadas y la base recta."""
        r = min(RADIO, caja.width() / 2, caja.height())
        ruta = QPainterPath()
        ruta.moveTo(caja.left(), caja.bottom())
        ruta.lineTo(caja.left(), caja.top() + r)
        ruta.quadTo(QPointF(caja.left(), caja.top()),
                    QPointF(caja.left() + r, caja.top()))
        ruta.lineTo(caja.right() - r, caja.top())
        ruta.quadTo(QPointF(caja.right(), caja.top()),
                    QPointF(caja.right(), caja.top() + r))
        ruta.lineTo(caja.right(), caja.bottom())
        ruta.closeSubpath()
        return ruta
