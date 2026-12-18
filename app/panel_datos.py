#!/usr/bin/env python3
"""La pantalla DATOS: que hay, y si te sirve.

A la izquierda la lista de fuentes con su estado; a la derecha la ficha de la
elegida. El orden de la ficha no es decorativo: primero QUE PREGUNTAS PUEDE
CONTESTAR, despues la unidad de observacion y el periodo, luego las
advertencias, y al final los campos.

Esta al reves de un diccionario tecnico a proposito. Quien se sienta acá es
un practicante que llega al CEE y quiere saber si estos datos le sirven para
su investigacion; la lista de columnas no le contesta eso, y si la pone
primero se pierde antes de llegar a lo importante.
"""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)
from PySide6.QtCore import QUrl

import catalogo
import tema

PUNTO = {catalogo.AUTOMATICA: tema.OK,
         catalogo.ARCHIVO: tema.AVISO,
         catalogo.NO_CONECTADA: tema.TINTA_TENUE}


class FilaFuente(QPushButton):
    """Un renglon de la lista: punto de estado, titulo y fuente."""

    def __init__(self, dato, mono, sans, padre=None):
        super().__init__(padre)
        self.dato = dato
        self.setObjectName("fila_dato")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(52)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)

        c = QHBoxLayout(self)
        c.setContentsMargins(12, 6, 12, 6)
        c.setSpacing(10)

        punto = QLabel("●")
        punto.setStyleSheet(f"color:{PUNTO[dato.actualiza]};")
        punto.setFont(QFont(sans, 9))
        c.addWidget(punto, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(1)
        t = QLabel(dato.titulo)
        t.setFont(QFont(sans, 9, QFont.Weight.DemiBold))
        t.setStyleSheet(f"color:{tema.TINTA};")
        col.addWidget(t)
        s = QLabel(dato.fuente)
        f = QFont(mono, 7)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.4)
        s.setFont(f)
        s.setStyleSheet(f"color:{tema.TINTA_TENUE};")
        col.addWidget(s)
        c.addLayout(col, 1)


class Ficha(QWidget):
    """La ficha de una fuente."""

    def __init__(self, mono, sans, padre=None):
        super().__init__(padre)
        self.mono, self.sans = mono, sans
        self.dato = None
        self.caja = QVBoxLayout(self)
        self.caja.setContentsMargins(0, 0, 0, 0)
        self.caja.setSpacing(0)
        self._vacia()

    # ------------------------------------------------------------- piezas
    def _titulo(self, texto, tam=8):
        e = QLabel(texto.upper())
        f = QFont(self.mono, tam)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.1)
        e.setFont(f)
        e.setStyleSheet(f"color:{tema.TINTA_TENUE};")
        return e

    def _parrafo(self, texto, color=None, tam=9):
        e = QLabel(texto)
        e.setWordWrap(True)
        e.setFont(QFont(self.sans, tam))
        e.setStyleSheet(f"color:{color or tema.TINTA_MED};")
        e.setTextFormat(Qt.TextFormat.PlainText)
        return e

    def _linea(self):
        l = QFrame()
        l.setFixedHeight(1)
        l.setStyleSheet(f"background:{tema.LINEA};border:none;")
        return l

    def _limpiar(self):
        self._tirar(self.caja)

    @staticmethod
    def _tirar(lay):
        """Vacia un layout, incluidos los anidados.

        setParent(None) ANTES de deleteLater(): deleteLater es diferido y el
        widget sigue dibujandose hasta que el bucle de eventos lo procese, asi
        que la ficha anterior quedaba encima de la nueva. Y hay que bajar por
        los layouts hijos o se acumulan en cada cambio de fuente.
        """
        while lay.count():
            x = lay.takeAt(0)
            w = x.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
            elif x.layout() is not None:
                Ficha._tirar(x.layout())

    def _vacia(self):
        self._limpiar()
        e = QLabel("ELIGE UNA FUENTE DE LA LISTA")
        f = QFont(self.mono, 8)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        e.setFont(f)
        e.setStyleSheet(f"color:{tema.TINTA_TENUE};")
        e.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caja.addWidget(e, 1)

    # --------------------------------------------------------------- api
    def poner(self, dato, filas=None, ruta=None):
        self.dato = dato
        self._limpiar()
        c = self.caja

        t = QLabel(dato.titulo)
        t.setFont(QFont(self.sans, 17, QFont.Weight.DemiBold))
        t.setStyleSheet(f"color:{tema.TINTA};")
        t.setWordWrap(True)
        c.addWidget(t)
        c.addSpacing(4)
        c.addWidget(self._parrafo(dato.que_es, tema.TINTA_MED, 10))
        c.addSpacing(14)

        # --- lo primero que necesita saber: para que sirve ---
        if dato.sirve_para:
            c.addWidget(self._titulo("Sirve para responder"))
            c.addSpacing(5)
            for p in dato.sirve_para:
                c.addWidget(self._parrafo("·  " + p))
                c.addSpacing(2)
            c.addSpacing(12)

        # --- la ficha de identidad ---
        datos = [("Unidad de observación", dato.unidad),
                 ("Período", dato.periodo),
                 ("Estado", catalogo.ESTADOS[dato.actualiza][0])]
        if filas is not None:
            datos.insert(2, ("Filas", f"{filas:,}".replace(",", " ")))
        if ruta:
            datos.append(("Archivo", os.path.basename(ruta)))
        rej = QVBoxLayout()
        rej.setSpacing(3)
        for k, v in datos:
            fila = QHBoxLayout()
            fila.setSpacing(10)
            e = self._titulo(k, 7)
            e.setFixedWidth(170)
            fila.addWidget(e, 0, Qt.AlignmentFlag.AlignTop)
            val = self._parrafo(v, tema.TINTA, 9)
            fila.addWidget(val, 1)
            rej.addLayout(fila)
        c.addLayout(rej)
        c.addSpacing(6)
        c.addWidget(self._parrafo(catalogo.ESTADOS[dato.actualiza][1],
                                  tema.TINTA_TENUE, 8))
        c.addSpacing(14)

        # --- las advertencias, ANTES del detalle tecnico ---
        if dato.cuidado:
            c.addWidget(self._linea())
            c.addSpacing(12)
            e = self._titulo("Antes de usarlo")
            e.setStyleSheet(f"color:{tema.AVISO};")
            c.addWidget(e)
            c.addSpacing(5)
            for a in dato.cuidado:
                c.addWidget(self._parrafo("·  " + a))
                c.addSpacing(3)
            c.addSpacing(14)

        if dato.no_responde:
            c.addWidget(self._titulo("No contesta"))
            c.addSpacing(5)
            for a in dato.no_responde:
                c.addWidget(self._parrafo("·  " + a, tema.TINTA_TENUE))
            c.addSpacing(14)

        # --- y al final, los campos ---
        c.addWidget(self._linea())
        c.addSpacing(12)
        c.addWidget(self._titulo(f"Campos ({len(dato.campos)})"))
        c.addSpacing(6)
        for nombre, tipo, sig in dato.campos:
            fila = QHBoxLayout()
            fila.setSpacing(10)
            n = QLabel(nombre)
            n.setFont(QFont(self.mono, 8))
            n.setStyleSheet(f"color:{tema.AZUL};")
            n.setFixedWidth(230)
            n.setWordWrap(True)
            fila.addWidget(n, 0, Qt.AlignmentFlag.AlignTop)
            tp = QLabel(tipo)
            tp.setFont(QFont(self.mono, 7))
            tp.setStyleSheet(f"color:{tema.TINTA_TENUE};")
            tp.setFixedWidth(62)
            fila.addWidget(tp, 0, Qt.AlignmentFlag.AlignTop)
            fila.addWidget(self._parrafo(sig, tema.TINTA_MED, 8), 1)
            c.addLayout(fila)
            c.addSpacing(5)
        c.addStretch(1)


class PanelDatos(QWidget):
    """La seccion DATOS completa: lista + ficha + acciones."""

    def __init__(self, mono, sans, carpeta_fn, padre=None):
        super().__init__(padre)
        self.mono, self.sans = mono, sans
        self.carpeta_fn = carpeta_fn       # devuelve la carpeta de salida
        self.filas = {}

        raiz = QHBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(18)

        # --- izquierda: la lista ---
        izq = QVBoxLayout()
        izq.setSpacing(2)
        izq.addWidget(self._rotulo("Fuentes"))
        izq.addSpacing(4)
        lista = QWidget()
        lista.setFixedWidth(300)
        cl = QVBoxLayout(lista)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(2)
        for d in catalogo.TODOS:
            b = FilaFuente(d, mono, sans)
            b.clicked.connect(lambda _=False, k=d.clave: self.elegir(k))
            self.filas[d.clave] = b
            cl.addWidget(b)
        cl.addStretch(1)
        desp_izq = QScrollArea()
        desp_izq.setWidget(lista)
        desp_izq.setWidgetResizable(True)
        desp_izq.setFrameShape(QFrame.Shape.NoFrame)
        desp_izq.setFixedWidth(312)
        desp_izq.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        izq.addWidget(desp_izq, 1)
        raiz.addLayout(izq)

        # --- derecha: la ficha ---
        der = QVBoxLayout()
        der.setSpacing(0)
        self.ficha = Ficha(mono, sans)
        env = QWidget()
        ce = QVBoxLayout(env)
        ce.setContentsMargins(2, 2, 16, 2)
        ce.addWidget(self.ficha)
        self.desp = QScrollArea()
        self.desp.setWidget(env)
        self.desp.setWidgetResizable(True)
        self.desp.setFrameShape(QFrame.Shape.NoFrame)
        self.desp.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        der.addWidget(self.desp, 1)
        der.addSpacing(10)
        der.addLayout(self._acciones())
        raiz.addLayout(der, 1)

        self.elegir(catalogo.TODOS[0].clave)

    def _rotulo(self, texto):
        e = QLabel(texto.upper())
        f = QFont(self.mono, 8)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        e.setFont(f)
        e.setStyleSheet(f"color:{tema.TINTA_TENUE};")
        return e

    def _acciones(self):
        h = QHBoxLayout()
        h.setSpacing(8)
        self.btn_act = QPushButton("ACTUALIZAR")
        self.btn_act.setObjectName("principal")
        self.btn_act.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_act.setFixedHeight(40)
        h.addWidget(self.btn_act)
        self.btn_fuente = QPushButton("VER LA FUENTE")
        self.btn_fuente.setObjectName("plano")
        self.btn_fuente.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fuente.clicked.connect(self._abrir_fuente)
        h.addWidget(self.btn_fuente)
        h.addStretch(1)
        self.lbl_nota = QLabel("")
        self.lbl_nota.setFont(QFont(self.mono, 8))
        self.lbl_nota.setStyleSheet(f"color:{tema.TINTA_TENUE};")
        h.addWidget(self.lbl_nota)
        return h

    # --------------------------------------------------------------- api
    def elegir(self, clave):
        d = catalogo.POR_CLAVE[clave]
        for k, b in self.filas.items():
            b.setChecked(k == clave)
        ruta = self._ruta(d)
        self.ficha.poner(d, self._contar(ruta), ruta)
        self.desp.verticalScrollBar().setValue(0)

        self.btn_fuente.setVisible(bool(d.url))
        if d.actualiza == catalogo.AUTOMATICA:
            self.btn_act.setEnabled(True)
            self.btn_act.setText("ACTUALIZAR")
            self.lbl_nota.setText("COMPRUEBA SI LA FUENTE CAMBIÓ")
        elif d.actualiza == catalogo.ARCHIVO:
            self.btn_act.setEnabled(False)
            self.btn_act.setText("ACTUALIZAR")
            self.lbl_nota.setText("DEJA EL ARCHIVO EN LA CARPETA DE SALIDA")
        else:
            self.btn_act.setEnabled(False)
            self.btn_act.setText("NO CONECTADA")
            self.lbl_nota.setText("TODAVÍA NO SE TRAE")

    def _ruta(self, d):
        if not d.archivo:
            return None
        return os.path.join(self.carpeta_fn() or "", d.archivo)

    @staticmethod
    def _contar(ruta):
        if not ruta or not os.path.exists(ruta):
            return None
        try:
            import pyarrow.parquet as pq
            return pq.ParquetFile(ruta).metadata.num_rows
        except Exception:
            return None

    def _abrir_fuente(self):
        d = self.ficha.dato
        if d and d.url:
            QDesktopServices.openUrl(QUrl(d.url))

    def refrescar(self):
        """Vuelve a contar las filas; se llama al volver a la seccion."""
        if self.ficha.dato:
            self.elegir(self.ficha.dato.clave)
