#!/usr/bin/env python3
"""La pantalla DATOS: que hay, y si te sirve.

A la izquierda las fuentes con su estado, agrupadas por tema y con un filtro
para ver solo las que se actualizan; a la derecha la ficha de la elegida. El
orden de la ficha no es decorativo: primero QUE PREGUNTAS PUEDE CONTESTAR,
despues la unidad de observacion y el periodo, luego las advertencias, y al
final los campos.

Esta al reves de un diccionario tecnico a proposito. Quien se sienta acá es
un practicante que llega al CEE y quiere saber si estos datos le sirven para
su investigacion; la lista de columnas no le contesta eso, y si la pone
primero se pierde antes de llegar a lo importante.
"""
import html
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices, QFont, QPainter
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)
from PySide6.QtCore import QUrl

import actualizado
import banco
import catalogo
import tema

PUNTO = {catalogo.AUTOMATICA: tema.OK,
         catalogo.FIJA: tema.TINTA_SUAVE}

# La unica ficha que baja por mtpe.py (ver catalogo.POR_MTPE).
MTPE_CLAVE = next(d.clave for d in catalogo.TODOS if d.obtener == catalogo.POR_MTPE)


class EtiquetaCorta(QLabel):
    """Una linea que se corta con «…» y muestra el texto entero al pasar."""

    def __init__(self, texto, padre=None):
        super().__init__(padre)
        self.setText(texto)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,
                           QSizePolicy.Policy.Preferred)

    def setText(self, texto):
        super().setText(texto)
        self.setToolTip(f"<qt>{html.escape(texto)}</qt>")

    def paintEvent(self, _evento):
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        zona = self.contentsRect()
        p.drawText(zona, Qt.AlignmentFlag.AlignLeft
                   | Qt.AlignmentFlag.AlignVCenter,
                   self.fontMetrics().elidedText(
                       self.text(), Qt.TextElideMode.ElideRight,
                       zona.width()))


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
        t = EtiquetaCorta(dato.titulo)
        t.setFont(QFont(sans, 9, QFont.Weight.DemiBold))
        t.setStyleSheet(f"color:{tema.TINTA};")
        col.addWidget(t)
        s = EtiquetaCorta(dato.fuente)
        f = QFont(mono, 7)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.4)
        s.setFont(f)
        s.setStyleSheet(f"color:{tema.TINTA_TENUE};")
        col.addWidget(s)
        c.addLayout(col, 1)


class GrupoTema(QWidget):
    """Un tema plegable: cabecera con conteo + las filas de sus fichas.

    Plegado o desplegado es solo para no perderse entre las fichas; el
    filtro de arriba (todas / solo las que se actualizan) decide ADEMAS
    que fila se ve dentro del grupo, y si no queda ninguna el grupo entero
    se esconde.
    """

    def __init__(self, etiqueta, filas, mono, sans, padre=None):
        super().__init__(padre)
        self.filas = filas             # [FilaFuente, ...]
        self.abierto = True
        self.visibles = len(filas)

        c = QVBoxLayout(self)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(2)

        self.cabecera = QPushButton()
        self.cabecera.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cabecera.setFlat(True)
        self.cabecera.setStyleSheet(
            f"text-align:left; border:none; background:transparent; "
            f"color:{tema.TINTA_SUAVE}; padding:8px 4px;")
        self._etiqueta = etiqueta
        f = QFont(mono, 8)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.0)
        f.setWeight(QFont.Weight.DemiBold)
        self.cabecera.setFont(f)
        self.cabecera.clicked.connect(self._alternar)
        c.addWidget(self.cabecera)

        self.cuerpo = QWidget()
        cc = QVBoxLayout(self.cuerpo)
        cc.setContentsMargins(0, 0, 0, 0)
        cc.setSpacing(2)
        for fila in filas:
            cc.addWidget(fila)
        c.addWidget(self.cuerpo)

        self._refrescar_cabecera()

    def _alternar(self):
        self.abierto = not self.abierto
        self.cuerpo.setVisible(self.abierto)
        self._refrescar_cabecera()

    def _refrescar_cabecera(self):
        flecha = "▾" if self.abierto else "▸"
        self.cabecera.setText(f"{flecha}  {self._etiqueta.upper()}  "
                               f"({self.visibles})")

    def aplicar_filtro(self, solo_actualizables):
        self.visibles = 0
        for fila in self.filas:
            visible = (not solo_actualizables
                       or catalogo.actualizable(fila.dato))
            fila.setVisible(visible)
            self.visibles += visible
        self._refrescar_cabecera()
        self.setVisible(self.visibles > 0)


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
    def poner(self, dato, filas=None, ruta=None, actualizado=None):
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
                 ("Fuente", dato.fuente),
                 ("Estado", catalogo.ESTADOS[dato.actualiza][0])]
        if filas is not None:
            datos.insert(2, ("Filas", f"{filas:,}".replace(",", " ")))
        if actualizado:
            datos.append(("Última actualización", actualizado))
        if ruta:
            nombre = os.path.basename(ruta)
            if not os.path.exists(ruta):
                nombre += " (no está en la carpeta de salida)"
            datos.append(("Archivo", nombre))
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

        # --- de donde sale: el metodo, en una linea de castellano ---
        if dato.metodo:
            c.addWidget(self._titulo("Cómo se obtiene"))
            c.addSpacing(5)
            c.addWidget(self._parrafo(dato.metodo))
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
        self.grupos = []
        self.solo_actualizables = False
        self.ocupado = False

        raiz = QHBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(18)

        # --- izquierda: filtro + lista agrupada por tema ---
        izq = QVBoxLayout()
        izq.setSpacing(2)
        izq.addWidget(self._rotulo("Fuentes"))
        izq.addSpacing(4)
        izq.addLayout(self._filtro())
        izq.addSpacing(6)
        lista = QWidget()
        lista.setFixedWidth(300)
        cl = QVBoxLayout(lista)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(10)
        agrupado = catalogo.agrupado_por_tema()
        for clave_tema in catalogo.ORDEN_TEMAS:
            datos_tema = agrupado[clave_tema]
            if not datos_tema:
                continue
            filas_tema = []
            for d in datos_tema:
                b = FilaFuente(d, mono, sans)
                b.clicked.connect(lambda _=False, k=d.clave: self.elegir(k))
                self.filas[d.clave] = b
                filas_tema.append(b)
            grupo = GrupoTema(catalogo.TEMAS[clave_tema], filas_tema,
                              mono, sans)
            self.grupos.append(grupo)
            cl.addWidget(grupo)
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

    def _filtro(self):
        h = QHBoxLayout()
        h.setSpacing(6)
        self.btn_todas = QPushButton("TODAS")
        self.btn_solo_act = QPushButton("SOLO LAS QUE SE ACTUALIZAN")
        for b in (self.btn_todas, self.btn_solo_act):
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            f = QFont(self.mono, 7)
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.6)
            b.setFont(f)
            h.addWidget(b)
        self.btn_todas.setChecked(True)
        self.btn_todas.clicked.connect(lambda: self._elegir_filtro(False))
        self.btn_solo_act.clicked.connect(lambda: self._elegir_filtro(True))
        self._pintar_filtro()
        h.addStretch(1)
        return h

    def _elegir_filtro(self, solo_actualizables):
        self.solo_actualizables = solo_actualizables
        self.btn_todas.setChecked(not solo_actualizables)
        self.btn_solo_act.setChecked(solo_actualizables)
        self._pintar_filtro()
        for grupo in self.grupos:
            grupo.aplicar_filtro(solo_actualizables)

    def _pintar_filtro(self):
        for b in (self.btn_todas, self.btn_solo_act):
            if b.isChecked():
                b.setStyleSheet(
                    f"background:{tema.AZUL_SUAVE}; color:{tema.AZUL}; "
                    f"border:1px solid {tema.AZUL}; border-radius:5px; "
                    f"padding:5px 10px;")
            else:
                b.setStyleSheet(
                    f"background:transparent; color:{tema.TINTA_SUAVE}; "
                    f"border:1px solid {tema.LINEA}; border-radius:5px; "
                    f"padding:5px 10px;")

    def _acciones(self):
        caja = QVBoxLayout()
        caja.setSpacing(6)

        h = QHBoxLayout()
        h.setSpacing(8)
        self.accion = None
        self.btn_act = QPushButton("DESCARGAR")
        self.btn_act.setObjectName("principal")
        self.btn_act.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_act.setFixedHeight(40)
        h.addWidget(self.btn_act)
        # Solo para una descarga de horas (el MTPE): lo ya procesado queda y
        # DESCARGAR sigue desde ahi. Quien lo conecta es la ventana.
        self.btn_detener = QPushButton("DETENER")
        self.btn_detener.setObjectName("plano")
        self.btn_detener.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_detener.setFixedHeight(40)
        self.btn_detener.hide()
        h.addWidget(self.btn_detener)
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
        caja.addLayout(h)

        # Hace cuanto se actualizo, debajo del boton: solo con ACTUALIZAR (ver
        # _poner_boton). En su propia linea de ancho completo, como lbl_detalle
        # mas abajo: a 1100 px es la unica forma de que ni ella ni el resto de
        # la fila se corten (ver el comentario de lbl_detalle).
        self.lbl_actualizado = EtiquetaCorta("")
        self.lbl_actualizado.setFont(QFont(self.sans, 8))
        self.lbl_actualizado.setStyleSheet(f"color:{tema.TINTA_SUAVE};")
        self.lbl_actualizado.hide()
        caja.addWidget(self.lbl_actualizado)

        # La barra de progreso de una descarga que corre EN la tarjeta (el
        # MTPE y las tablas del repositorio: no cambian de pantalla). Mismo
        # aspecto que la de AUTOMATIZACIONES (ver Ventana._barra_avance).
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        self.barra.setFixedHeight(4)
        self.barra.hide()
        caja.addWidget(self.barra)

        # El detalle de esa descarga, en su propia linea de ancho completo:
        # a los 1100 px de la ventana, el texto de mas (fase, mes, MB, %) no
        # entra en la nota de la derecha y queda cortado. EtiquetaCorta elide
        # en vez de agrandar la ventana, y el tono mas oscuro se lee mejor
        # que el gris claro de la nota.
        self.lbl_detalle = EtiquetaCorta("")
        self.lbl_detalle.setFont(QFont(self.sans, 9))
        self.lbl_detalle.setStyleSheet(f"color:{tema.TINTA_MED};")
        self.lbl_detalle.hide()
        caja.addWidget(self.lbl_detalle)

        # clave -> fraccion (0..1) o None (indeterminado): que esta bajando
        # EN la tarjeta ahora mismo, aunque se este viendo otra ficha.
        self._avance_tarjeta = {}
        self._texto_tarjeta = {}       # clave -> el detalle de esa descarga
        return caja

    @property
    def bajando_mtpe(self):
        return MTPE_CLAVE in self._avance_tarjeta

    # --------------------------------------------------------------- api
    def elegir(self, clave):
        d = catalogo.POR_CLAVE[clave]
        for k, b in self.filas.items():
            b.setChecked(k == clave)
        ruta = self._ruta(d)
        actualizado = None
        if (d.clave == "banco_inversiones"
                and catalogo.presente(d, self.carpeta_fn())):
            actualizado = (banco.ultimo_refresco(ruta) or
                           "sin fecha: no consta una actualización completa")
        self.ficha.poner(d, catalogo.contar_filas(d, self.carpeta_fn()), ruta,
                         actualizado)
        self.desp.verticalScrollBar().setValue(0)

        self.btn_fuente.setVisible(bool(d.url))
        self._poner_boton(d)

    def _poner_boton(self, d):
        """La regla de catalogo.accion, a la vista: DESCARGAR, ACTUALIZAR o nada.

        Mira el disco (catalogo.accion): se llama al elegir una ficha, y al
        arrancar o terminar una descarga en la tarjeta, nunca en cada avance
        (eso lo hace _actualizar_progreso, mas liviano: ver avanzar_en_tarjeta).
        """
        self.accion = catalogo.accion(d, self.carpeta_fn())
        if self.accion == catalogo.ACTUALIZAR:
            fecha_valor = actualizado.para_ficha(d, self.carpeta_fn())
            self.lbl_actualizado.setText(actualizado.texto(fecha_valor))
            self.lbl_actualizado.setToolTip(actualizado.fecha_larga(fecha_valor))
            self.lbl_actualizado.show()
        else:
            self.lbl_actualizado.hide()
        self.btn_act.setVisible(self.accion is not None)
        bajando = self.bajando_mtpe and d.obtener == catalogo.POR_MTPE
        self.btn_detener.setVisible(bajando)
        en_tarjeta = d.clave in self._avance_tarjeta
        if self.accion:
            self.btn_act.setText(self.accion)
            self.btn_act.setEnabled(not (self.ocupado or bajando or en_tarjeta))
        if en_tarjeta:
            self._actualizar_progreso(d)
            return
        self.barra.hide()
        self.lbl_detalle.hide()
        if self.ocupado:
            nota = "TRABAJANDO…"
        elif self.accion == catalogo.DESCARGAR:
            if d.obtener == catalogo.POR_CALCULO:
                nota = "SE DESCARGA LO QUE FALTE Y SE CALCULA"
            elif d.obtener == catalogo.POR_MTPE:
                nota = "NO ESTÁ EN LA CARPETA · 116 GB, MUCHAS HORAS"
            elif os.path.exists(self._ruta(d)):
                nota = "EL ARCHIVO DE LA CARPETA NO ES EL REVISADO"
            else:
                nota = "NO ESTÁ EN LA CARPETA ELEGIDA"
        elif self.accion == catalogo.ACTUALIZAR:
            if d.clave == "banco_inversiones":
                nota = "VUELVE A CONSULTAR LOS PROYECTOS · UNOS 25 MINUTOS"
            elif d.obtener == catalogo.POR_MTPE:
                nota = "BAJA SOLO LOS MESES NUEVOS O REPUBLICADOS"
            else:
                nota = "COMPRUEBA SI LA FUENTE CAMBIÓ"
        else:
            nota = "YA ESTÁ EN LA CARPETA · DATO CERRADO"
        self.lbl_nota.setText(nota)

    def ocupar(self, si):
        """Mientras corre una descarga el boton no se puede volver a apretar.

        Vale para todas las fichas. La del MTPE dura horas y ocupa solo la
        suya: ver ocupar_mtpe.
        """
        self.ocupado = si
        if self.ficha.dato:
            self._poner_boton(self.ficha.dato)

    def poner_avance(self, texto):
        """Por donde va la descarga del MTPE (fase y detalle), en su ficha."""
        if MTPE_CLAVE not in self._avance_tarjeta:
            return
        self._texto_tarjeta[MTPE_CLAVE] = texto
        if self.ficha.dato and self.ficha.dato.clave == MTPE_CLAVE:
            self._actualizar_progreso(self.ficha.dato)

    def poner_avance_frac(self, frac):
        """La fraccion 0..1 (o None) del avance general del MTPE."""
        self.avanzar_en_tarjeta(MTPE_CLAVE, frac)

    def ocupar_mtpe(self, si):
        """La ficha del MTPE, ocupada y con DETENER, mientras baja."""
        self.btn_detener.setEnabled(si)
        self.ocupar_en_tarjeta(MTPE_CLAVE, si)

    # --- descargas que corren DENTRO de la tarjeta (MTPE, repositorio) -----
    def ocupar_en_tarjeta(self, clave, si):
        """Arranca o suelta el progreso en la tarjeta de `clave`.

        Se guarda por clave, no por la ficha a la vista: si el usuario
        cambia de ficha y vuelve, la barra y la nota de la descarga que
        sigue corriendo se ven igual que si nunca se hubiera ido. Mira el
        disco (via _poner_boton): se llama una vez por arranque o fin, nunca
        por cada avance.
        """
        if si:
            self._avance_tarjeta[clave] = None
        else:
            self._avance_tarjeta.pop(clave, None)
        self._texto_tarjeta.pop(clave, None)
        if self.ficha.dato:
            self._poner_boton(self.ficha.dato)

    def avanzar_en_tarjeta(self, clave, frac, texto=None):
        """fraccion 0..1 (o None, indeterminada) y, si se conoce, el detalle.

        Solo toca la barra y el texto (_actualizar_progreso): a diferencia
        de ocupar_en_tarjeta, esto se llama por cada avance y no puede
        volver a mirar el disco en cada uno (catalogo.accion lee el parquet).
        """
        if clave not in self._avance_tarjeta:
            return
        self._avance_tarjeta[clave] = frac
        if texto is not None:
            self._texto_tarjeta[clave] = texto
        if self.ficha.dato and self.ficha.dato.clave == clave:
            self._actualizar_progreso(self.ficha.dato)

    def _actualizar_progreso(self, d):
        """Pinta la barra y el detalle de la tarjeta de `d`, sin tocar disco."""
        frac = self._avance_tarjeta[d.clave]
        texto = self._texto_tarjeta.get(d.clave)
        self._pintar_barra(frac)
        if texto:
            self.lbl_detalle.setText(texto)
            self.lbl_detalle.show()
        else:
            self.lbl_detalle.hide()
        # El MTPE tiene DOS porcentajes a la vista: este (el avance general)
        # y el del mes en curso, en el detalle de abajo. Sin distinguirlos se
        # confunden; las demas descargas solo muestran uno.
        if frac is None:
            nota = "TRABAJANDO…"
        elif d.clave == MTPE_CLAVE:
            nota = f"AVANCE TOTAL · {int(frac * 100)} %"
        else:
            nota = f"TRABAJANDO… · {int(frac * 100)} %"
        self.lbl_nota.setText(nota)

    def _pintar_barra(self, frac):
        self.barra.show()
        if frac is None:
            self.barra.setRange(0, 0)          # indeterminada
        else:
            self.barra.setRange(0, 1000)
            self.barra.setValue(int(max(0.0, min(1.0, frac)) * 1000))

    def _ruta(self, d):
        return catalogo.ruta(d, self.carpeta_fn())

    def _abrir_fuente(self):
        d = self.ficha.dato
        if d and d.url:
            QDesktopServices.openUrl(QUrl(d.url))

    def refrescar(self):
        """Vuelve a mirar la carpeta: filas y boton.

        Se llama al volver a la seccion, al terminar una descarga y al
        cambiar de carpeta: un archivo borrado vuelve a DESCARGAR.
        """
        if self.ficha.dato:
            self.elegir(self.ficha.dato.clave)
