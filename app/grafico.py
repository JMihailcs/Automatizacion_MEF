#!/usr/bin/env python3
"""Serie anual del monto principal, dibujada con QPainter.

Por que un grafico y no solo los totales: con 18 anios, cuatro cifras sueltas
no dejan ver si la serie tiene sentido. El salto de 2012 -donde el MEF cambio
el nivel de detalle que publica y las filas de Cusco caen a la mitad- se ve de
un vistazo aca y es invisible en una tabla de totales.

No reemplaza al tablero: es una verificacion rapida de que lo que se acaba de
generar no tiene un agujero.

Decisiones de forma (ver la guia de visualizacion):
  - area con linea y puntos, como un grafico de cotizacion: la serie es
    continua en el tiempo y lo que importa es la FORMA, no comparar un anio
    contra otro de a pares. Con barras cada anio se lee aislado; con area se
    lee la trayectoria, que es lo que deja ver un agujero de un vistazo.
  - el degradado bajo la linea da peso visual al area sin competir con ella:
    arranca en el color de marca con poca opacidad y se apaga contra el fondo
  - una sola serie, asi que no hace falta leyenda: el titulo la nombra
  - etiquetas solo en el primero, el ultimo y el maximo; nunca en cada punto
  - al pasar el cursor, una guia vertical y el punto resaltado, que es la
    convencion de los graficos de cotizacion
"""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QLinearGradient, QPainter,
                           QPainterPath, QPen)
from PySide6.QtWidgets import QWidget

import tema

ALTO = 168
MARGEN_IZQ = 4
MARGEN_DER = 4
ALTO_EJE = 20        # espacio para los anios
ALTO_TITULO = 26
MARGEN_PTO = 7       # aire a los lados para que el punto no se corte
GROSOR_LINEA = 2.0
RADIO_PTO = 2.8      # punto normal
RADIO_PTO_ACT = 4.6  # punto bajo el cursor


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
        n = len(self.datos)
        if n == 1:
            return 0
        izq = MARGEN_IZQ + MARGEN_PTO
        ancho = self.width() - izq - MARGEN_DER - MARGEN_PTO
        paso = ancho / (n - 1)
        # el punto MAS CERCANO, no la franja: en un grafico de linea el
        # usuario apunta al punto, no al tramo entre dos
        i = int(round((x - izq) / paso))
        return max(0, min(n - 1, i))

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

        # 22 y no menos: la etiqueta del maximo se dibuja 21 px por encima
        # de su punto, y con menos reserva se mete en la banda del titulo
        arriba = ALTO_TITULO + 22
        base = self.height() - ALTO_EJE
        alto_util = base - arriba
        izq = MARGEN_IZQ + MARGEN_PTO
        ancho = self.width() - izq - MARGEN_DER - MARGEN_PTO
        n = len(self.datos)
        paso = ancho / max(n - 1, 1)

        # Con un solo anio no hay linea que trazar: se centra el punto.
        puntos = [QPointF(izq + (i * paso if n > 1 else ancho / 2),
                          base - max(1.0, alto_util * (v / tope)))
                  for i, (_, v) in enumerate(self.datos)]

        # --- area bajo la linea, con degradado ---
        area = QPainterPath()
        area.moveTo(puntos[0].x(), base)
        for pt in puntos:
            area.lineTo(pt)
        area.lineTo(puntos[-1].x(), base)
        area.closeSubpath()

        grad = QLinearGradient(0, arriba, 0, base)
        c = QColor(tema.GRAFICO)
        arr, med, aba = QColor(c), QColor(c), QColor(c)
        arr.setAlpha(86); med.setAlpha(34); aba.setAlpha(0)
        grad.setColorAt(0.0, arr)
        grad.setColorAt(0.55, med)
        grad.setColorAt(1.0, aba)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawPath(area)

        # --- linea de base, recesiva ---
        p.setPen(QPen(QColor(tema.GRAFICO_EJE), 1))
        p.drawLine(int(MARGEN_IZQ), int(base),
                   int(self.width() - MARGEN_DER), int(base))

        i_max = valores.index(tope)
        activo = self._encima

        # --- guia vertical bajo el cursor, por detras de la linea ---
        if 0 <= activo < n:
            lapiz = QPen(QColor(tema.GRAFICO_EJE), 1, Qt.PenStyle.DashLine)
            p.setPen(lapiz)
            p.drawLine(int(puntos[activo].x()), int(arriba - 6),
                       int(puntos[activo].x()), int(base))

        # --- la linea ---
        linea = QPainterPath()
        linea.moveTo(puntos[0])
        for pt in puntos[1:]:
            linea.lineTo(pt)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(tema.GRAFICO_FUERTE), GROSOR_LINEA,
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPath(linea)

        # --- los puntos ---
        # El punto activo lleva un aro del color del fondo para despegarse de
        # la linea; sin el se confunde con un engrosamiento del trazo.
        for i, pt in enumerate(puntos):
            es = i == activo
            r = RADIO_PTO_ACT if es else RADIO_PTO
            if es:
                p.setPen(QPen(QColor(tema.FONDO_ALT), 2.5))
            else:
                p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(tema.GRAFICO_FUERTE if es else tema.GRAFICO))
            p.drawEllipse(pt, r, r)

        p.setBrush(Qt.BrushStyle.NoBrush)
        for i, (anio, valor) in enumerate(self.datos):
            es = i == activo
            # anios: solo los extremos y el de debajo del cursor
            if i in (0, n - 1) or es:
                p.setFont(self.f_eje)
                p.setPen(QColor(tema.TINTA if es else tema.TINTA_TENUE))
                p.drawText(QRectF(puntos[i].x() - 26, base + 4, 52, 14),
                           Qt.AlignmentFlag.AlignCenter, str(anio))
            # valor: el maximo cuando no hay cursor, y el que este bajo el cursor
            if es or (activo == -1 and i == i_max):
                p.setFont(self.f_valor)
                p.setPen(QColor(tema.TINTA))
                caja = QRectF(puntos[i].x() - 44, puntos[i].y() - 21, 88, 16)
                # que no se salga por los costados
                if caja.left() < MARGEN_IZQ:
                    caja.moveLeft(MARGEN_IZQ)
                if caja.right() > self.width() - MARGEN_DER:
                    caja.moveRight(self.width() - MARGEN_DER)
                p.drawText(caja, Qt.AlignmentFlag.AlignCenter,
                           tema.miles(valor / escala, 0))
        p.end()
