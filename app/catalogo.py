#!/usr/bin/env python3
"""Que datos hay, para quien llega sin saber nada.

El lector es un practicante o voluntario que entra al CEE, se sienta frente a
la laptop y necesita contestar UNA pregunta: *¿esto me sirve para lo que
quiero investigar?* No sabe que es el canon gasifero ni como se llama una
columna del SIAF, y en unos meses se va. Por eso lo que sepa tiene que estar
aca y no en la cabeza de nadie.

De ahi el orden de cada ficha: primero que preguntas puede contestar, despues
cual es la unidad de observacion y el periodo, y solo al final los campos.
Las advertencias van antes que el detalle tecnico porque son lo que arruina
una investigacion en silencio.

Solo estan las tablas que usa el informe de Power BI del Observatorio. Todas
las trae la app: se descargan de su fuente o se calculan. Nadie tiene que
dejar un archivo a mano en la carpeta.

Este modulo es la UNICA definicion. La pantalla de DATOS y el DICCIONARIO.md
lo leen los dos de aca; si se tocan por separado terminan diciendo cosas
distintas.
"""
import os

import fuentes, mtpe, poblacion

AUTOMATICA = "automatica"          # la app la trae y la vuelve a traer si cambia
FIJA = "fija"                      # se trae una vez: es un dato cerrado

ESTADOS = {
    AUTOMATICA:     ("Automatizada",
                     "La app la descarga o la calcula, y la actualiza cuando "
                     "la fuente cambia."),
    FIJA:           ("Fija",
                     "Dato cerrado: la app la descarga una vez. Ya en la "
                     "carpeta, no hay nada que actualizar."),
}

# Lo que puede traer un dato mas nuevo que ayer.
ACTUALIZABLES = (AUTOMATICA,)


def actualizable(d):
    return d.actualiza in ACTUALIZABLES


# ---------------------------------------------------------------------------
# El boton de cada ficha. La regla es una sola, para todas:
#   no esta en la carpeta              -> DESCARGAR
#   esta y la fuente puede cambiar     -> ACTUALIZAR
#   esta y es un dato cerrado          -> sin boton
# Un dato cerrado solo cuenta como presente si es el archivo revisado: uno con
# el mismo nombre pero alterado, ilegible o de una version anterior no esta.
# Una tabla calculada sigue la misma regla: DESCARGAR trae lo que le falte y
# la calcula.
DESCARGAR = "DESCARGAR"
ACTUALIZAR = "ACTUALIZAR"

# Como la trae la app.
POR_INGRESO = "ingreso"        # la automatizacion de ingresos del MEF
POR_GASTO = "gasto"            # la de gastos del MEF
POR_CALCULO = "derivadas"      # se calcula (y baja lo que le falte)
POR_REPOSITORIO = "publicada"  # sin fuente publica: del repositorio, con huella
POR_MTPE = "mtpe"              # la planilla del MTPE, mes por mes (mtpe.py)


def ruta(d, carpeta):
    if not d.archivo:
        return None
    return os.path.join(carpeta or "", d.archivo)


def presente(d, carpeta):
    r = ruta(d, carpeta)
    if not r or not os.path.exists(r):
        return False
    if d.actualiza != FIJA:
        return True
    if d.obtener == POR_REPOSITORIO:
        return fuentes.es_la_publicada(d.clave, r)
    return poblacion.vigente(r)


def contar_filas(d, carpeta):
    """Las filas del parquet que hay en la carpeta; None si no se puede leer."""
    r = ruta(d, carpeta)
    if not r or not os.path.exists(r):
        return None
    try:
        import pyarrow.parquet as pq
        return pq.read_metadata(r).num_rows
    except Exception:
        return None


def accion(d, carpeta):
    """DESCARGAR, ACTUALIZAR o None (sin boton), segun la carpeta elegida."""
    if not d.obtener:
        return None
    if not presente(d, carpeta):
        return DESCARGAR
    return ACTUALIZAR if actualizable(d) else None


# ---------------------------------------------------------------------------
# Temas: como se agrupan las fichas en la pantalla y en el diccionario. Son
# categorias de lectura, no de origen: juntan lo que un investigador busca
# junto, aunque las fuentes de abajo sean de instituciones distintas.
PRESUPUESTO_CANON = "presupuesto_canon"
PROYECTOS_INVERSION = "proyectos_inversion"
POBLACION = "poblacion"
EMPLEO = "empleo"
GESTION_MUNICIPAL = "gestion_municipal"
REFERENCIA = "referencia"

TEMAS = {
    PRESUPUESTO_CANON:   "Presupuesto y canon",
    PROYECTOS_INVERSION: "Proyectos de inversión",
    POBLACION:           "Población",
    EMPLEO:              "Empleo",
    GESTION_MUNICIPAL:   "Gestión municipal",
    REFERENCIA:          "Referencia",
}

ORDEN_TEMAS = [PRESUPUESTO_CANON, PROYECTOS_INVERSION, POBLACION,
               EMPLEO, GESTION_MUNICIPAL, REFERENCIA]

NO_DOCUMENTADO = "no documentado"


class Dato:
    def __init__(self, clave, titulo, que_es, fuente, unidad, periodo,
                 actualiza, tema, campos, metodo, obtener=None, sirve_para=(),
                 cuidado=(), no_responde=(), archivo=None, url=None):
        self.clave = clave
        self.titulo = titulo
        self.que_es = que_es          # una linea, en castellano llano
        self.fuente = fuente          # el origen
        self.url = url                # la fuente oficial, si se conoce
        self.metodo = metodo          # como se obtiene o se calcula
        self.unidad = unidad          # que es UNA fila
        self.periodo = periodo
        self.actualiza = actualiza
        self.obtener = obtener        # POR_*: que hace el boton; None = nada
        self.tema = tema              # una clave de TEMAS
        self.archivo = archivo        # nombre del archivo en la carpeta de salida
        self.campos = list(campos)    # [(nombre, tipo, significado)]
        self.sirve_para = list(sirve_para)
        self.cuidado = list(cuidado)  # limitaciones, antes que el detalle
        self.no_responde = list(no_responde)

    @property
    def estado(self):
        return ESTADOS[self.actualiza][0]


# ---------------------------------------------------------------------------
# Lo que vale para TODO lo que sale del MEF. Son las que no dan error y
# cambian los resultados: por eso se repiten en cada ficha que las sufre.
TRAMPA_CUSCO = (
    "«Cusco» es dónde está REGISTRADA la unidad ejecutora, no dónde ocurre el "
    "gasto. La SUNAT tiene oficina en Cusco y no aparece acá, porque su "
    "presupuesto está registrado en Lima.")
TRAMPA_PIM = (
    "`MONTO_PIM` es el AJUSTE de ese mes, no el presupuesto vigente. El "
    "vigente es la suma de todos los meses. Hay meses negativos (anulaciones) "
    "y no son errores. Si filtras por un mes obtienes el ajuste, no el "
    "presupuesto.")
TRAMPA_CORTE = (
    "El MEF corrige meses ya cerrados. Dos descargas en fechas distintas no "
    "dan exactamente lo mismo: para que tu resultado sea reproducible, cita "
    "la fecha de corte (está en `FECHA_CORTE`).")
TRAMPA_CODIGOS = (
    "Los códigos son TEXTO a propósito: `'08'` tiene que seguir siendo "
    "`'08'`. Si tu programa los lee como número pierden el cero y dejan de "
    "cruzar. Pasa con pandas si no se le dice lo contrario.")

TRAMPA_UBIGEO = (
    "El ubigeo está guardado como NÚMERO y perdió el cero inicial: Cusco es "
    "80101, no `'080101'`. Antes de cruzar con una tabla que lo tenga como "
    "texto, conviértelo y complétalo a 6 dígitos.")

DEL_REPOSITORIO = (
    "No tiene fuente pública: la app la descarga del repositorio del proyecto "
    "en GitHub y comprueba su huella (SHA-256). Si el archivo no es el "
    "revisado, no lo usa.")

ADVERTENCIA_RENAMU = (
    "Advertencia: este índice fue elaborado por el equipo y no es una "
    "estadística oficial del INEI. Su método de cálculo no está documentado y "
    "presenta valores atípicos: en 2017 todos los distritos tienen el mismo "
    "valor. Úselo solo como referencia.")

POBLACION_2007_2017 = (
    "2007-2017 no tiene un archivo oficial descargable: la app lo baja del "
    "repositorio del proyecto en GitHub, con su huella (SHA-256), y sale de "
    "la copia anterior del Observatorio. 2007-2015 coincide con el Boletín "
    "Especial N° 18 del INEI (PDF: proyectos.inei.gob.pe/web/biblioineipub/"
    "bancopub/est/lib0842/libro.pdf): se compararon con el PDF, fila por "
    "fila, los 1 089 valores de sus 13 provincias y 108 distritos.")

POBLACION_2016 = (
    "2016 es el promedio de 2015 y 2017: una ESTIMACIÓN, no una cifra del "
    "INEI. Solo se calcula donde los dos años tienen dato; si falta uno, 2016 "
    "queda vacío. En la copia, donde el promedio terminaba en ,5 se había "
    "perdido el punto decimal (54 distritos y 6 provincias valían 10 veces "
    "más); esas celdas se corrigieron una por una.")

POBLACION_2017 = (
    "2017 viene de la copia del Observatorio; no se localizó su fuente "
    "oficial.")


TODOS = [
    # ------------------------------------------------- presupuesto y canon
    Dato("ingreso", "MEF · Ingresos de Cusco",
         "Todo lo que recibieron las entidades públicas registradas en Cusco: "
         "canon, impuestos, transferencias y recursos propios.",
         fuente="MEF · Datos Abiertos (Presupuesto y Ejecución de Ingreso)",
         url="https://www.datosabiertos.gob.pe/",
         metodo="Se descargan los archivos anuales del MEF y se quedan las "
                "filas cuya unidad ejecutora está registrada en Cusco "
                "(DEPARTAMENTO_EJECUTORA = 08). Los años cerrados se guardan "
                "y no se vuelven a bajar.",
         obtener=POR_INGRESO,
         unidad="una partida presupuestal, en un mes",
         periodo="2009 – año en curso",
         actualiza=AUTOMATICA, tema=PRESUPUESTO_CANON,
         archivo="cusco_ingresos.parquet",
         sirve_para=[
             "¿Cuánto canon gasífero recibió cada municipalidad y cuándo?",
             "¿De qué depende el presupuesto de un distrito: canon, FONCOMUN, "
             "recursos propios?",
             "¿Cómo cambió la composición del ingreso tras un alza del gas?"],
         campos=[
             ("ANO_DOC / MES_DOC", "entero", "año y mes del registro"),
             ("NIVEL_GOBIERNO_NOMBRE", "texto", "nacional, regional o local"),
             ("EJECUTORA_NOMBRE", "texto", "qué entidad es"),
             ("PROVINCIA_EJECUTORA_NOMBRE / DISTRITO_…", "texto",
              "dónde está registrada"),
             ("RUBRO_NOMBRE", "texto", "de dónde viene el dinero (rubro 18 = "
                                       "canon y regalías)"),
             ("TIPO_RECURSO_NOMBRE", "texto", "el detalle dentro del rubro; "
                                              "acá se distingue el gasífero"),
             ("MONTO_PIA", "soles", "presupuesto de apertura"),
             ("MONTO_PIM", "soles", "AJUSTE del mes — ver la advertencia"),
             ("MONTO_PIM_VIGENTE", "soles", "acumulado del PIM hasta ese mes; "
                                            "esto SÍ es el presupuesto vigente"),
             ("MONTO_RECAUDADO", "soles", "lo efectivamente recibido"),
             ("FECHA_CORTE", "fecha", "cuándo publicó el MEF este corte"),
         ],
         cuidado=[TRAMPA_CUSCO, TRAMPA_PIM, TRAMPA_CORTE, TRAMPA_CODIGOS],
         no_responde=["Dónde se generó la actividad económica que produjo ese "
                      "ingreso."]),

    Dato("gasto", "MEF · Gastos de Cusco",
         "En qué gastaron las entidades públicas de Cusco, hasta el nivel de "
         "proyecto y partida.",
         fuente="MEF · Datos Abiertos (Presupuesto y Ejecución de Gasto)",
         url="https://www.datosabiertos.gob.pe/",
         metodo="Igual que los ingresos: archivos anuales del MEF, filtrados "
                "a unidades ejecutoras registradas en Cusco. Los años "
                "cerrados se guardan y no se vuelven a bajar.",
         obtener=POR_GASTO,
         unidad="una partida presupuestal, en un mes",
         periodo="2009 – año en curso",
         actualiza=AUTOMATICA, tema=PRESUPUESTO_CANON,
         archivo="cusco_gastos.parquet",
         sirve_para=[
             "¿En qué se gastó el canon: carreteras, colegios, saneamiento?",
             "¿Qué proyectos quedaron sin ejecutar y en qué distritos?",
             "¿Se gasta parejo durante el año o todo en diciembre?"],
         campos=[
             ("ANO_EJE / MES_EJE", "entero", "año y mes de ejecución"),
             ("PRODUCTO_PROYECTO", "texto", "código del proyecto (CUI). Los "
                                            "que empiezan en 2 son proyectos "
                                            "de inversión"),
             ("FUNCION_NOMBRE", "texto", "a qué función va: educación, "
                                         "transporte, salud…"),
             ("RUBRO / TIPO_RECURSO", "texto", "fuente del dinero"),
             ("MONTO_PIM", "soles", "AJUSTE del mes — ver la advertencia"),
             ("MONTO_DEVENGADO", "soles", "lo efectivamente gastado"),
             ("MONTO_GIRADO", "soles", "lo pagado"),
         ],
         cuidado=[TRAMPA_CUSCO, TRAMPA_PIM, TRAMPA_CORTE,
                  "No existe una tasa de ejecución del canon gasífero: el "
                  "presupuesto del canon se registra sin desagregar y la "
                  "ejecución sí se desagrega. Dividir uno entre otro da una "
                  "división por cero. Las tasas solo valen para el rubro 18 "
                  "completo.",
                  "La serie empieza en 2009. El MEF publica desde 2004, pero "
                  "2004-2008 usan el clasificador anterior a la reforma: 54 "
                  "columnas en vez de 63, sin código de proyecto."],
         no_responde=["Si la obra se construyó bien, o si llegó a terminarse. "
                      "El devengado dice que se pagó, no qué se recibió."]),

    Dato("canon_per_capita", "Canon per cápita por distrito",
         "El canon gasífero que recibió cada municipalidad distrital, "
         "dividido entre la población del distrito.",
         fuente="Calculado a partir de «MEF · Ingresos de Cusco» y de «INEI · "
                "Población por distrito»",
         metodo="Del ingreso: NIVEL_GOBIERNO = M (municipalidades), RUBRO 18, "
                "TIPO_RECURSO_NOMBRE que contiene CANON GASIFERO, sin la "
                "genérica SALDOS DE BALANCE. Se suma MONTO_RECAUDADO por "
                "distrito y año y se divide entre la población de ese año, "
                "cruzando por UBIGEO.",
         obtener=POR_CALCULO,
         unidad="un distrito y un año",
         periodo="2009 – año en curso",
         actualiza=AUTOMATICA, tema=PRESUPUESTO_CANON,
         archivo="canon_per_capita.parquet",
         sirve_para=[
             "¿Qué distrito recibe más canon gasífero por habitante, no solo "
             "en total?",
             "¿Cómo cambió el canon por habitante de un distrito de un año a "
             "otro?"],
         campos=[
             ("ANIO", "entero", "año del ingreso"),
             ("UBIGEO", "texto", "`8` + provincia (2) + distrito (2)"),
             ("PROVINCIA · DISTRITO", "texto", "nombre que usa el MEF"),
             ("MONTO_CANON", "soles", "canon gasífero recaudado por la "
                                      "municipalidad ese año"),
             ("POBLACION", "personas", "la de «Población por distrito»; "
                                       "vacía si no hay dato de ese año"),
             ("CANON_PER_CAPITA", "soles", "MONTO_CANON entre POBLACION"),
         ],
         cuidado=[
             "Solo dinero MUNICIPAL. No entra lo que reciben en el mismo "
             "distrito el Gobierno Regional, Plan COPESCO o las "
             "universidades: con ellos, Wanchaq, Cusco y Santa Ana salían "
             "con montos muchas veces mayores a los de su municipalidad.",
             "No entran los SALDOS DE BALANCE: son plata de años anteriores "
             "que se vuelve a registrar como ingreso, y contarlos sumaría dos "
             "veces el mismo canon.",
             "Usa la población de su ficha: 2016 es una estimación (promedio "
             "de 2015 y 2017) y 2017 sale de la copia del Observatorio. Donde "
             "la población está vacía el per cápita también: el monto sí "
             "está. Pasa con Inkawasi, Villa Virgen, Villa Kintiarina y "
             "Megantoni, que no tienen población hasta 2016 inclusive.",
             "Un distrito sin ninguna fila de canon gasífero ese año no "
             "aparece: no está en cero, falta.",
             "Valores de control para 2025, en soles por persona: Cusco 286, "
             "Wanchaq 130, Santa Ana 1 687, Calca 670.",
         ]),

    Dato("panel_municipal", "Presupuesto municipal por distrito",
         "El presupuesto y el gasto completo de cada municipalidad, no solo "
         "el canon.",
         fuente="Calculado a partir de «MEF · Gastos de Cusco»",
         metodo="Del gasto, solo gobiernos locales (NIVEL_GOBIERNO = M), "
                "todos los rubros; se suman PIA, PIM y devengado por "
                "municipalidad y año.",
         obtener=POR_CALCULO,
         unidad="un distrito y un año",
         periodo="2009 – año en curso",
         actualiza=AUTOMATICA, tema=PRESUPUESTO_CANON,
         archivo="panel_municipal.parquet",
         sirve_para=[
             "¿Qué peso tiene el canon dentro del presupuesto de un distrito?",
             "¿Cómo evolucionó el presupuesto municipal en veinte años?"],
         campos=[
             ("UBIGEO", "texto", "`8` + provincia (2) + distrito (2)"),
             ("ANIO · PROVINCIA · DISTRITO", "texto", "identificación"),
             ("PIA", "soles", "presupuesto de apertura"),
             ("PIM", "soles", "presupuesto modificado"),
             ("DEVENGADO", "soles", "gasto del año"),
             ("PCT_EJECUCION", "%", "devengado sobre PIM"),
         ],
         cuidado=[
             "Es todo el presupuesto municipal, no solo el canon.",
             "Cruza por `UBIGEO`, no por nombre: hay variantes "
             "(`CUSCO` / `CUZCO`, con tilde y sin ella).",
         ]),

    # ----------------------------------------------- proyectos de inversion
    Dato("banco_inversiones", "Banco de Inversiones",
         "La ficha registral de cada proyecto de inversión: si está activo, "
         "si es viable, cuánto costaba y cuánto cuesta ahora.",
         fuente="MEF · Consulta pública del Banco de Inversiones",
         url="https://ofi5.mef.gob.pe/invierte/consultapublica/consultainversiones",
         metodo="Se consulta la ficha de cada CUI que aparece en el gasto de "
                "Cusco, uno por uno. ACTUALIZAR, en esta ficha, vuelve a "
                "consultar los que todavía pueden cambiar y suma los nuevos; "
                "no repite los CERRADO, ELIMINADO ni DESACTIVADO PERMANENTE. "
                "Las demás corridas solo piden los CUI nuevos.",
         obtener=POR_CALCULO,
         unidad="un proyecto (código único de inversión)",
         periodo="todos los proyectos que aparecen en el gasto de Cusco",
         actualiza=AUTOMATICA, tema=PROYECTOS_INVERSION,
         archivo="banco_inversiones.parquet",
         sirve_para=[
             "¿Cuánto se encareció un proyecto entre su aprobación y hoy?",
             "¿Cuántos proyectos con presupuesto están desactivados o cerrados?"],
         campos=[
             ("CUI", "texto", "código único de inversión"),
             ("ESTADO", "texto", "ACTIVO, CERRADO, ELIMINADO, DESACTIVADO TEMPORAL "
                                 "o PERMANENTE, NO REGISTRADO"),
             ("SITUACION", "texto", "VIABLE, APROBADO, EN FORMULACIÓN…"),
             ("TIPO_FORMATO", "texto", "PROYECTO, IOARR o PROGRAMA"),
             ("COSTO_VIABLE", "soles", "monto con el que se declaró viable"),
             ("COSTO_ACTUALIZADO", "soles", "monto actual"),
         ],
         cuidado=[
             "`NO REGISTRADO` significa que ese código no está en el Banco, no "
             "que el proyecto no exista. Pasa con códigos de la época del SNIP.",
             "La primera descarga tarda unos 40 minutos: son unas 20 000 "
             "consultas, una por proyecto, hasta 4 a la vez. Se puede cortar y "
             "seguir después.",
             "ACTUALIZAR tarda unos 25 minutos (es una estimación) y también "
             "se puede cortar y seguir. Entre una actualización completa y la "
             "siguiente, el estado y los costos son los de la última vez que "
             "se consultó cada proyecto.",
         ]),

    Dato("ultimos proyectos", "Proyectos de canon gasífero",
         "Cada proyecto financiado con canon gasífero, año por año, con lo "
         "que gastó y su ficha registral.",
         fuente="Calculado a partir de «MEF · Gastos de Cusco» y del «Banco "
                "de Inversiones»",
         metodo="Del gasto: RUBRO 18 con TIPO_RECURSO 7, 8, M o N, proyectos "
                "que empiezan en 2. Se suma el devengado por año, proyecto, "
                "ejecutora y función, y se le pegan las columnas del Banco "
                "de Inversiones por CUI.",
         obtener=POR_CALCULO,
         unidad="un proyecto, en un año, por ejecutora y función",
         periodo="2009 – año en curso",
         actualiza=AUTOMATICA, tema=PROYECTOS_INVERSION,
         archivo="ultimos proyectos.parquet",
         sirve_para=[
             "¿Qué proyectos concentran el canon gasífero?",
             "¿Cuántos años seguidos arrastra un proyecto sin terminarse?"],
         campos=[
             ("ANIO · CUI · NOMBRE_PROYECTO", "texto", "identificación"),
             ("PROVINCIA · DISTRITO · EJECUTORA", "texto", "quién lo ejecuta"),
             ("FUNCION", "texto", "educación, transporte, saneamiento…"),
             ("MONTO_TOTAL", "soles", "devengado de canon gasífero ese año"),
             ("ESTADO_EJECUCION", "texto", "`CON EJECUCIÓN` si gastó algo"),
             ("ESTADO · SITUACION · COSTO_VIABLE…", "varios",
              "del Banco de Inversiones; vacías si no se consultó"),
         ],
         cuidado=[
             "`ESTADO_EJECUCION` es un criterio financiero, no registral: "
             "«sin ejecución» significa que no gastó nada ese año, no que "
             "esté paralizado oficialmente.",
             "ESTADO, SITUACION y los costos son los que tenía «Banco de "
             "Inversiones» al calcular esta tabla. Para tenerlos al día, "
             "actualiza primero esa ficha y después esta.",
             "Un proyecto aparece una vez por año con movimiento. Para el "
             "acumulado hay que sumar sus años.",
             "Trae todos los niveles de gobierno. Para solo municipalidades, "
             "por distrito, usa «Proyectos con canon por distrito».",
         ]),

    Dato("proyectos_canon", "Proyectos con canon por distrito",
         "Cada proyecto de las municipalidades financiado con canon "
         "gasífero, por distrito y año, con qué tipo de recurso del canon "
         "lo pagó.",
         fuente="Calculado a partir de «MEF · Gastos de Cusco»",
         metodo="Del gasto: RUBRO 18 con TIPO_RECURSO 7, 8, M o N, "
                "NIVEL_GOBIERNO = M, proyectos que empiezan en 2. Una fila "
                "por CUI, año, provincia y distrito de la ejecutora; "
                "MONTO_TOTAL es la suma del devengado y TIPOS_RECURSO los "
                "tipos de recurso que aportaron.",
         obtener=POR_CALCULO,
         unidad="un proyecto, en un año, por distrito",
         periodo="2009 – año en curso",
         actualiza=AUTOMATICA, tema=PROYECTOS_INVERSION,
         archivo="proyectos_canon.parquet",
         sirve_para=[
             "¿En qué proyectos gastó su canon gasífero cada municipalidad?",
             "¿De qué tipo de recurso del canon (regalías o renta) salió el "
             "dinero de un proyecto?"],
         campos=[
             ("CUI", "texto", "código único de inversión"),
             ("NOMBRE_PROYECTO", "texto", "nombre en el gasto del MEF, el "
                                          "del mes más reciente"),
             ("PROVINCIA · DISTRITO", "texto", "dónde está registrada la "
                                               "municipalidad que lo ejecuta"),
             ("MONTO_TOTAL", "soles", "devengado de canon gasífero ese año"),
             ("TIPOS_RECURSO", "texto",
              "los tipos de recurso del canon que aportaron, separados por coma"),
             ("AÑO", "entero", "año del devengado"),
             ("ESTADO_EJECUCION", "texto", "`CON EJECUCIÓN` si MONTO_TOTAL > 0"),
         ],
         cuidado=[
             "Reemplaza a «Proyectos_Todos (CON CONTEO EJECUTADO», que se "
             "armaba a mano. Comparada con esa copia (2012-2025): las mismas "
             "54 915 filas y el mismo TIPOS_RECURSO en todas. MONTO_TOTAL "
             "coincide al céntimo en 54 625 (99,47 %); en las 290 restantes "
             "la diferencia es chica y se concentra en 2024 (105) y 2013 "
             "(63), lo que es consistente con meses que el MEF revisó "
             "después de armada esa copia.",
             "NOMBRE_PROYECTO difiere de esa copia en 4 285 filas, todas en "
             "nombres con caracteres especiales (Ñ, guiones, comillas) que "
             "esa copia tenía mal codificados.",
             "Solo municipalidades. Para todos los niveles de gobierno, por "
             "ejecutora y función, usa «Proyectos de canon gasífero».",
             "`ESTADO_EJECUCION` es un criterio financiero: «sin ejecución» "
             "significa que no gastó nada ese año.",
         ]),

    # -------------------------------------------------------------- poblacion
    Dato("poblacion_distrital", "INEI · Población por distrito",
         "Población proyectada de cada distrito de Cusco, año por año.",
         fuente="2018-2026: INEI · Perú: Población total proyectada al 30 de "
                "junio de cada año, según departamento, provincia y distrito, "
                "2018-2026. 2007-2017: tabla publicada en el repositorio del "
                "proyecto (ver «Cuidado»)",
         url="https://www.gob.pe/institucion/inei/informes-publicaciones/6894980",
         metodo="Se descargan dos archivos y se comprueba la huella (SHA-256) "
                "de cada uno: 2007-2017 del repositorio del proyecto y "
                "2018-2026 del cuadro del INEI en gob.pe. Se quedan las filas "
                "de distrito de Cusco; la provincia sale de las filas de "
                "provincia del mismo archivo, y los nombres se escriben como "
                "los escribe el MEF. Si falta uno de los dos, o un año, no se "
                "escribe la tabla.",
         obtener=POR_CALCULO,
         unidad="un distrito y un año",
         periodo="2007 – 2026",
         actualiza=FIJA, tema=POBLACION,
         archivo="poblacion_distrital.parquet",
         sirve_para=[
             "Cualquier cálculo por habitante: canon per cápita, gasto por "
             "persona.",
             "Normalizar comparaciones entre distritos de tamaño muy distinto."],
         campos=[
             ("ANIO", "entero", "año de la proyección (30 de junio)"),
             ("UBIGEO", "texto", "`8` + provincia (2) + distrito (2)"),
             ("PROVINCIA · DISTRITO", "texto", "nombre que usa el MEF"),
             ("POBLACION", "personas", "población al 30 de junio; vacía si el "
                                       "distrito todavía no figuraba"),
             ("FUENTE", "texto", "de dónde sale la fila: `inei_boletin_18` "
                                 "(2007-2015), `estimacion_promedio_2015_2017` "
                                 "(2016), `copia_observatorio` (2017) o "
                                 "`inei_2018_2026`"),
         ],
         cuidado=[
             POBLACION_2007_2017,
             POBLACION_2016,
             POBLACION_2017,
             "Son estimaciones y PROYECCIONES del INEI, no conteos de censo.",
             "Inkawasi, Villa Virgen, Villa Kintiarina y Megantoni no figuran "
             "en el Boletín N° 18: de 2007 a 2015 su población está vacía, y "
             "también en 2016, porque sin 2015 no hay promedio.",
             "Kumpirushiato, Cielo Punco, Manitea y Unión Asháninka se "
             "crearon en 2021: de 2007 a 2020 su población está vacía, no en "
             "cero.",
             "El INEI escribe distinto seis nombres (QUISPICANCHI, LA "
             "CONVENCIÓN, KOSÑIPATA, QUIÑOTA, KIMBIRI, UNIÓN ASHÁNINKA). Acá "
             "ya van como en el MEF; para cruzar, igual conviene usar UBIGEO.",
         ]),

    # ---------------------------------------------------------------- empleo
    Dato("mtpe_empleo", "MTPE · Empleo formal",
         "Planilla electrónica: trabajadores formales de Cusco mes a mes, con "
         "sexo, edad, régimen, ocupación y remuneración.",
         fuente="MTPE · planilla electrónica, en la Plataforma Nacional de "
                "Datos Abiertos: «Puestos de trabajo registrados en el sector "
                "formal asalariado privado»",
         url=mtpe.PAGINA,
         metodo="La app baja de datosabiertos.gob.pe el CSV de cada mes "
                "(todo el país), se queda con DEPARTAMENTO = CUSCO y borra el "
                "CSV. Guarda las 16 columnas del MTPE como texto y agrega "
                "periodo_mes, año y mesnumero, que salen de MES. ACTUALIZAR "
                "solo baja los meses nuevos o los que el MTPE volvió a "
                "publicar. Si en la carpeta ya está la tabla del equipo, sus "
                "meses se reutilizan cuando su FECHA_PROCESAMIENTO es la "
                "misma que publica hoy el MTPE para ese mes (se lee de los "
                "primeros KB del CSV); solo se bajan los demás. Un mes que ya "
                "estaba y el portal deja de listar se conserva, y al terminar "
                "se dice cuál. Comprobado "
                "contra esa tabla en 12 meses repartidos de 2020 a 2025: "
                "mismas filas, trabajadores, empresas y columnas.",
         obtener=POR_MTPE,
         unidad="un trabajador, en un mes",
         periodo="enero de 2020 en adelante: los meses que publique el MTPE",
         actualiza=AUTOMATICA, tema=EMPLEO,
         archivo=mtpe.ARCHIVO,
         sirve_para=[
             "¿Cuántos empleos formales hay en Cusco y cómo evolucionan?",
             "¿Qué sectores y tamaños de empresa emplean formalmente?",
             "¿Cómo se comportan las remuneraciones?"],
         campos=[
             ("UUID_TRABAJADOR", "texto", "identificador anónimo de la persona"),
             ("UUID_EMPRESA", "texto", "identificador anónimo del empleador"),
             ("SEXO · RANGO_EDAD · NIVEL_EDUCATIVO", "texto", "del trabajador"),
             ("TIPO_CONTRATO · REGIMEN_LABORAL", "texto", "la relación"),
             ("SECTOR_ECONOMICO · TAMAÑO_EMPRESA", "texto", "del empleador"),
             ("REMUNERACION", "texto", "soles del mes, guardados como texto"),
         ],
         cuidado=[
             "Para contar empleos hay que usar trabajadores DISTINTOS "
             "(`UUID_TRABAJADOR`), no filas: hay gente con dos empleadores el "
             "mismo mes. Contar filas infla el empleo un 0,6 %.",
             "`REMUNERACION` es texto: hay que convertirla a número antes de "
             "sumar, promediar u ordenar. Va vacía cuando el MTPE no la "
             "informa.",
             "El último año puede estar incompleto: mira hasta qué mes llega "
             "(`MES`) antes de compararlo con un año entero.",
             "Solo llega hasta DEPARTAMENTO. No sirve para mapas por distrito.",
             "El CSV de 2024-06 trae un registro mal formado: 14 campos en vez "
             "de 16, sin tamaño de empresa ni departamento. No se puede saber "
             "si es de Cusco y queda fuera, como en la tabla del equipo. Si un "
             "mes trae uno que dice CUSCO, más de 100, comillas sin cerrar o "
             "ninguna fila de Cusco, la descarga se detiene sin escribir "
             "nada.",
             "La descarga desde cero es pesada: cada mes son 1,1 a 1,9 GB de "
             "todo el país, 116 GB en total, y a la velocidad medida del "
             "servidor (1,4 a 2,3 MB/s) toma de 14 a 23 horas. El MTPE no "
             "publica nada más chico con los mismos datos. Si la carpeta ya "
             "tiene la tabla del equipo (2020-01 a 2025-02), ACTUALIZAR "
             "reutiliza sus meses y baja solo los que faltan: hoy 10 meses, "
             "18 GB, de 2 a 4 horas. Se puede detener: lo ya procesado queda "
             "y la descarga sigue desde ahí. Mientras baja, las demás fichas "
             "se pueden usar; la carpeta de salida no se puede cambiar.",
             "Son datos por persona, aunque anónimos: el archivo queda solo "
             "en tu carpeta. No lo subas a un repositorio ni lo compartas "
             "fila por fila; publica conteos.",
         ]),

    Dato("empleo_formal_informal", "Empleo formal e informal por distrito",
         "Un panel anual con el número de ocupados, formales e informales, "
         "por distrito.",
         fuente="Elaboración del equipo del Observatorio; origen "
                f"{NO_DOCUMENTADO}",
         metodo=f"Método {NO_DOCUMENTADO}. Los distritos y años que trae "
                "coinciden con la muestra de la ENAHO, lo que sugiere que se "
                "expandió esa encuesta al distrito. " + DEL_REPOSITORIO,
         obtener=POR_REPOSITORIO,
         unidad="un distrito y un año",
         periodo="2007 – 2025, sin 2016",
         actualiza=FIJA, tema=EMPLEO,
         archivo="empleo_formal_informal_distrito.parquet",
         sirve_para=[
             "Lo que intenta contestar: ¿cómo evolucionó el empleo formal e "
             "informal de un distrito, año a año? Ver cuidado antes de "
             "usarla."],
         campos=[
             ("ubigeo", "entero", "código de distrito, sin el cero inicial"),
             ("distrito_nombre · provincia_code", "texto",
              "identificación; `provincia_code` trae el nombre, no un "
              "código"),
             ("AÑO", "entero", "2007 a 2025, sin 2016"),
             ("total_ocupados", "personas", "ocupados estimados del "
                                             "distrito ese año"),
             ("total_formal", "personas", "de esos, estimados como "
                                          "formales"),
             ("total_informal", "personas", "de esos, estimados como "
                                            "informales"),
         ],
         cuidado=[
             "No es una estadística oficial. La ENAHO es representativa a "
             "nivel de región, no de distrito: expandirla hasta el distrito "
             "da conteos poco confiables.",
             TRAMPA_UBIGEO,
             "Formales más informales no suman los ocupados en 624 de las "
             "1 235 filas. Casi siempre la diferencia es chica.",
             "Falta 2016 entero y solo 35 de los 97 distritos aparecen "
             "todos los años. Sumar distritos para un total de Cusco mezcla "
             "el cambio real con el cambio de cobertura.",
         ]),

    # ----------------------------------------------------- gestion municipal
    Dato("renamu_transparencia", "RENAMU · Índice de transparencia municipal",
         "Un índice por distrito que armó el equipo del Observatorio. No es "
         "una estadística del INEI.",
         fuente="Elaboración del equipo del Observatorio; origen del cálculo "
                f"{NO_DOCUMENTADO}. No es un dato oficial del INEI",
         metodo=f"Método {NO_DOCUMENTADO}. " + DEL_REPOSITORIO,
         obtener=POR_REPOSITORIO,
         unidad="un distrito y un año",
         periodo="2009 – 2026",
         actualiza=FIJA, tema=GESTION_MUNICIPAL,
         archivo="renamu_indice_transparencia.parquet",
         sirve_para=[
             "Solo para saber qué número muestra la página de transparencia "
             "del informe de Power BI. Ver cuidado antes de usarla."],
         campos=[
             ("AÑO", "entero", "2009 a 2026"),
             ("DEPARTAMENTO · PROVINCIA · DISTRITO", "texto",
              "identificación"),
             ("indice de transparencia", "número",
              "índice armado por el equipo, con un cálculo no documentado"),
         ],
         cuidado=[
             ADVERTENCIA_RENAMU,
             "El RENAMU del INEI no tiene ninguna variable de transparencia: "
             "el índice lo construyó el equipo y no se sabe con qué criterio.",
             "En 2017 los 110 distritos tienen exactamente 94, y en 2016 104 "
             "de 110 comparten el 109.",
             "Va de 73 a 117, así que tampoco es un porcentaje.",
             "Trae datos de 2026, de una encuesta anual que todavía no "
             "estaba publicada cuando se revisó la tabla.",
         ],
         no_responde=[
             "Qué municipalidades publican más información o son más "
             "transparentes.",
         ]),

    # ------------------------------------------------------------ referencia
    Dato("Dim_anio", "Dimensión Año",
         "La lista de años con algún dato, en el ingreso o el gasto del MEF.",
         fuente="Calculado a partir del gasto y el ingreso del MEF",
         metodo="Los años distintos de ANO_DOC (ingreso) y ANO_EJE (gasto).",
         obtener=POR_CALCULO,
         unidad="un año",
         periodo="2009 – año en curso",
         actualiza=AUTOMATICA, tema=REFERENCIA,
         archivo="Dim_anio.parquet",
         sirve_para=[
             "Tener un único segmentador de año para cruzar con cualquier "
             "otra tabla por ANIO."],
         campos=[
             ("ANIO", "entero",
              "cada año con al menos una fila de ingreso o gasto"),
         ],
         cuidado=[
             "Empieza en 2009 porque ingreso y gasto empiezan ahí. Las tablas "
             "que traen años anteriores (como «Empleo formal e informal por "
             "distrito») no los filtran con esta dimensión.",
         ]),

    Dato("Dim_provincia", "Dimensión Provincia",
         "La lista de provincias con alguna unidad ejecutora del MEF "
         "registrada en Cusco.",
         fuente="Calculado a partir del gasto y el ingreso del MEF",
         metodo="Los valores distintos de PROVINCIA_EJECUTORA_NOMBRE en "
                "ingreso y gasto.",
         obtener=POR_CALCULO,
         unidad="una provincia",
         periodo="constante",
         actualiza=AUTOMATICA, tema=REFERENCIA,
         archivo="Dim_provincia.parquet",
         sirve_para=[
             "Tener un único segmentador de provincia para cruzar con "
             "cualquier otra tabla por PROVINCIA."],
         campos=[
             ("PROVINCIA", "texto", "nombre tal como lo registra el MEF"),
         ],
         cuidado=[
             "Son las 13 provincias de Cusco, con el nombre que usa el MEF "
             "(QUISPICANCHIS, LA CONVENCION sin tilde). «INEI · Población por "
             "distrito» ya usa estos nombres; las tablas que vienen del "
             "equipo (empleo, RENAMU) no siempre.",
         ]),

    Dato("Dim_distrito", "Dimensión Distrito",
         "La lista de distritos con alguna unidad ejecutora del MEF "
         "registrada en Cusco.",
         fuente="Calculado a partir del gasto y el ingreso del MEF",
         metodo="Los valores distintos de DISTRITO_EJECUTORA_NOMBRE en "
                "ingreso y gasto.",
         obtener=POR_CALCULO,
         unidad="un distrito",
         periodo="constante",
         actualiza=AUTOMATICA, tema=REFERENCIA,
         archivo="Dim_distrito.parquet",
         sirve_para=[
             "Tener un único segmentador de distrito para cruzar con "
             "cualquier otra tabla por DISTRITO."],
         campos=[
             ("DISTRITO", "texto", "nombre tal como lo registra el MEF"),
         ],
         cuidado=[
             "Usa el nombre del MEF: QUINOTA, KOSNIPATA, QUIMBIRI, UNION "
             "ASHANINKA. «INEI · Población por distrito» y «Canon per cápita "
             "por distrito» ya usan estos nombres.",
         ]),
]

POR_CLAVE = {d.clave: d for d in TODOS}


def agrupado_por_tema():
    """TODOS, agrupado por tema en el orden de ORDEN_TEMAS."""
    grupos = {t: [] for t in ORDEN_TEMAS}
    for d in TODOS:
        grupos[d.tema].append(d)
    return grupos
