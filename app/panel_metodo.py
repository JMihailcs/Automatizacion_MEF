#!/usr/bin/env python3
"""La metodologia de una automatizacion, dentro de la app.

Se despliega bajo el boton CÓMO FUNCIONA. El orden es deliberado: primero
QUE HACE paso a paso, despues LAS REGLAS con su evidencia, luego QUE PRODUCE,
y al final QUE PUEDE FALLAR con el mensaje de error y su causa.

Las reglas van con su evidencia al lado y no sueltas. Una regla sin el por que
invita a que alguien la cambie por intuicion, y estas reglas salieron de medir
contra la fuente oficial: cambiarlas a ojo hace que el tablero empiece a
mentir sin dar ningun error.
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QVBoxLayout,
                               QWidget)

import tema


class PanelMetodo(QWidget):
    def __init__(self, mono, sans, padre=None):
        super().__init__(padre)
        self.mono, self.sans = mono, sans
        self.caja = QVBoxLayout(self)
        self.caja.setContentsMargins(0, 6, 0, 6)
        self.caja.setSpacing(0)

    # ------------------------------------------------------------- piezas
    def _rotulo(self, texto, color=None, tam=8):
        e = QLabel(texto.upper())
        f = QFont(self.mono, tam)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.1)
        e.setFont(f)
        e.setStyleSheet(f"color:{color or tema.TINTA_TENUE};")
        return e

    def _texto(self, t, color=None, tam=9, mono=False):
        e = QLabel(t)
        e.setWordWrap(True)
        e.setFont(QFont(self.mono if mono else self.sans, tam))
        e.setStyleSheet(f"color:{color or tema.TINTA_MED};")
        e.setTextFormat(Qt.TextFormat.PlainText)
        return e

    def _regla(self):
        l = QFrame()
        l.setFixedHeight(1)
        l.setStyleSheet(f"background:{tema.LINEA};border:none;")
        return l

    def _par(self, izq, der, ancho=168, color_izq=None, mono_izq=True):
        """Dos columnas: etiqueta angosta a la izquierda, texto a la derecha."""
        h = QHBoxLayout()
        h.setSpacing(12)
        e = QLabel(izq)
        e.setWordWrap(True)
        e.setFixedWidth(ancho)
        f = QFont(self.mono if mono_izq else self.sans, 8)
        if mono_izq:
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.6)
        e.setFont(f)
        e.setStyleSheet(f"color:{color_izq or tema.TINTA};")
        h.addWidget(e, 0, Qt.AlignmentFlag.AlignTop)
        h.addWidget(self._texto(der, tam=8), 1)
        return h

    def _limpiar(self):
        while self.caja.count():
            x = self.caja.takeAt(0)
            if x.widget():
                x.widget().deleteLater()
            elif x.layout():
                self._tirar(x.layout())

    def _tirar(self, lay):
        while lay.count():
            x = lay.takeAt(0)
            if x.widget():
                x.widget().deleteLater()
            elif x.layout():
                self._tirar(x.layout())

    # --------------------------------------------------------------- api
    def poner(self, metodo):
        self._limpiar()
        c = self.caja
        c.addWidget(self._texto(metodo.resumen, tema.TINTA, 9))
        c.addSpacing(16)

        c.addWidget(self._rotulo("Qué hace, paso a paso"))
        c.addSpacing(7)
        for nombre, que in metodo.pasos:
            c.addLayout(self._par(nombre, que))
            c.addSpacing(7)
        c.addSpacing(10)

        c.addWidget(self._regla())
        c.addSpacing(12)
        e = self._rotulo("Las reglas, y por qué son esas")
        e.setStyleSheet(f"color:{tema.AZUL};")
        c.addWidget(e)
        c.addSpacing(4)
        c.addWidget(self._texto(
            "Estas decisiones salieron de medir contra la fuente oficial. "
            "Si alguien las cambia por intuición, el tablero empieza a mentir "
            "sin dar ningún error.", tema.TINTA_TENUE, 8))
        c.addSpacing(9)
        for regla, porque, evidencia in metodo.reglas:
            r = QLabel("▸  " + regla)
            r.setWordWrap(True)
            r.setFont(QFont(self.sans, 9, QFont.Weight.DemiBold))
            r.setStyleSheet(f"color:{tema.TINTA};")
            c.addWidget(r)
            c.addSpacing(3)
            sub = QVBoxLayout()
            sub.setContentsMargins(20, 0, 0, 0)
            sub.setSpacing(3)
            sub.addWidget(self._texto(porque, tema.TINTA_MED, 8))
            ev = self._texto("Evidencia: " + evidencia, tema.TINTA_TENUE, 8)
            sub.addWidget(ev)
            c.addLayout(sub)
            c.addSpacing(10)

        c.addSpacing(4)
        c.addWidget(self._regla())
        c.addSpacing(12)
        c.addWidget(self._rotulo("Qué produce"))
        c.addSpacing(7)
        for archivo, que in metodo.produce:
            c.addLayout(self._par(archivo, que, 230, tema.AZUL))
            c.addSpacing(5)
        c.addSpacing(10)

        c.addWidget(self._regla())
        c.addSpacing(12)
        e = self._rotulo("Qué puede fallar")
        e.setStyleSheet(f"color:{tema.AVISO};")
        c.addWidget(e)
        c.addSpacing(7)
        for sintoma, causa in metodo.falla:
            c.addLayout(self._par(sintoma, causa, 230, tema.TINTA, False))
            c.addSpacing(7)
        c.addSpacing(10)

        c.addWidget(self._regla())
        c.addSpacing(12)
        c.addWidget(self._rotulo("Dónde está el código"))
        c.addSpacing(4)
        c.addWidget(self._texto(
            "El repositorio está en GitHub, con todo el historial y el "
            "porqué de cada decisión en PLAN.md.", tema.TINTA_TENUE, 8))
        c.addSpacing(7)
        for archivo, que in metodo.codigo:
            c.addLayout(self._par(archivo, que, 230, tema.AZUL))
            c.addSpacing(5)
