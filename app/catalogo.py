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

Este modulo es la UNICA definicion. La pantalla de DATOS y el DICCIONARIO.md
lo leen los dos de aca; si se tocan por separado terminan diciendo cosas
distintas.
"""

AUTOMATICA = "automatica"      # la app la baja y la refresca sola
ARCHIVO = "archivo"            # llega como archivo que alguien deja en la carpeta
NO_CONECTADA = "no_conectada"  # se sabe que existe, todavia no se trae

ESTADOS = {
    AUTOMATICA:   ("Automatizada", "La app la descarga y comprueba si cambió."),
    ARCHIVO:      ("Llega como archivo",
                   "No se puede descargar sola. Hay que dejar el archivo en "
                   "la carpeta; la app lo reconoce por su contenido."),
    NO_CONECTADA: ("No conectada",
                   "La fuente existe y está identificada, pero todavía no se "
                   "trae. Figura acá para que se sepa que falta."),
}


class Dato:
    def __init__(self, clave, titulo, que_es, fuente, unidad, periodo,
                 actualiza, campos, sirve_para=(), cuidado=(), no_responde=(),
                 archivo=None, url=None):
        self.clave = clave
        self.titulo = titulo
        self.que_es = que_es          # una linea, en castellano llano
        self.fuente = fuente
        self.url = url
        self.unidad = unidad          # que es UNA fila
        self.periodo = periodo
        self.actualiza = actualiza
        self.archivo = archivo        # nombre del parquet, si la app lo genera
        self.campos = list(campos)    # [(nombre, tipo, significado)]
        self.sirve_para = list(sirve_para)
        self.cuidado = list(cuidado)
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


TODOS = [
    Dato("ingreso", "MEF · Ingresos de Cusco",
         "Todo lo que recibieron las entidades públicas registradas en Cusco: "
         "canon, impuestos, transferencias y recursos propios.",
         fuente="MEF · Datos Abiertos",
         url="https://www.datosabiertos.gob.pe/",
         unidad="una partida presupuestal, en un mes",
         periodo="2009 – año en curso",
         actualiza=AUTOMATICA, archivo="cusco_ingresos.parquet",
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
         fuente="MEF · Datos Abiertos",
         url="https://www.datosabiertos.gob.pe/",
         unidad="una partida presupuestal, en un mes",
         periodo="2009 – año en curso",
         actualiza=AUTOMATICA, archivo="cusco_gastos.parquet",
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
             ("CUSCO_POR", "texto", "`ejecutora` si lo ejecuta una entidad de "
                                    "Cusco, `meta` si apunta a Cusco desde "
                                    "fuera, `ambos`"),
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

    Dato("banco_inversiones", "Banco de Inversiones",
         "La ficha registral de cada proyecto de inversión: si está activo, "
         "si es viable, cuánto costaba y cuánto cuesta ahora.",
         fuente="MEF · Consulta pública del Banco de Inversiones",
         url="https://ofi5.mef.gob.pe/invierte/consultapublica/consultainversiones",
         unidad="un proyecto (código único de inversión)",
         periodo="todos los proyectos que aparecen en el gasto de Cusco",
         actualiza=AUTOMATICA, archivo="banco_inversiones.parquet",
         sirve_para=[
             "¿Cuánto se encareció un proyecto entre su aprobación y hoy?",
             "¿Cuántos proyectos con presupuesto están desactivados o cerrados?"],
         campos=[
             ("CUI", "texto", "código único de inversión"),
             ("ESTADO", "texto", "ACTIVO, CERRADO, DESACTIVADO, NO REGISTRADO"),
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
         ]),

    Dato("panel_distrital", "Canon por distrito",
         "Cuánto canon recibió cada municipalidad distrital y qué hizo con él.",
         fuente="Calculado a partir del gasto del MEF",
         unidad="un distrito y un año",
         periodo="2009 – año en curso",
         actualiza=AUTOMATICA, archivo="panel_distrital.parquet",
         sirve_para=[
             "¿Qué distritos ejecutan mejor su canon?",
             "¿Cuáles concentran el gasto en diciembre?",
             "¿Dónde hay más proyectos presupuestados que no mueven un sol?"],
         campos=[
             ("ANIO · PROVINCIA · DISTRITO", "texto", "identificación"),
             ("PIM", "soles", "presupuesto del rubro 18 completo"),
             ("DEVENGADO", "soles", "gasto del rubro 18 completo"),
             ("PCT_EJECUTADO", "%", "devengado sobre PIM"),
             ("DEVENGADO_GASIFERO", "soles", "solo el canon gasífero"),
             ("PCT_DICIEMBRE", "%", "qué parte del año se gastó en diciembre. "
                                    "Un año parejo daría 8,3 %; la mediana "
                                    "observada es 14 %"),
             ("PROYECTOS", "conteo", "proyectos con presupuesto ese año"),
             ("PROYECTOS_SIN_EJECUCION", "conteo", "de esos, los que "
                                                   "devengaron cero"),
             ("PCT_SIN_EJECUCION", "%", "proporción de los anteriores"),
         ],
         cuidado=[
             "`PIM` y `PCT_EJECUTADO` son del rubro 18 COMPLETO, no del "
             "gasífero. `DEVENGADO_GASIFERO` no es comparable contra ese PIM.",
             "Solo gobiernos locales. Si mezclas niveles, el distrito de "
             "Wanchaq encabeza — pero eso es el Gobierno Regional, que está "
             "registrado ahí.",
             "Las tres medidas (ejecución, diciembre, sin ejecución) tienen "
             "correlaciones entre -0,16 y +0,10: miden cosas distintas, no "
             "son sustitutas.",
         ]),

    Dato("panel_municipal", "Presupuesto municipal por distrito",
         "El presupuesto y el gasto completo de cada municipalidad, no solo "
         "el canon.",
         fuente="Calculado a partir del gasto del MEF",
         unidad="un distrito y un año",
         periodo="2009 – año en curso",
         actualiza=AUTOMATICA, archivo="panel_municipal.parquet",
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
             "No confundir con «Canon por distrito»: aquella mira solo el "
             "canon; ésta, todo el presupuesto.",
             "Cruza por `UBIGEO`, no por nombre: hay variantes "
             "(`CUSCO` / `CUZCO`, con tilde y sin ella).",
         ]),

    Dato("ultimos proyectos", "Proyectos de canon gasífero",
         "Cada proyecto financiado con canon gasífero, año por año, con lo "
         "que gastó y su ficha registral.",
         fuente="Gasto del MEF cruzado con el Banco de Inversiones",
         unidad="un proyecto, en un año, por ejecutora y función",
         periodo="2009 – año en curso",
         actualiza=AUTOMATICA, archivo="ultimos proyectos.parquet",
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
             "Un proyecto aparece una vez por año con movimiento. Para el "
             "acumulado hay que sumar sus años.",
         ]),

    Dato("poblacion_distrital", "INEI · Población por distrito",
         "Población proyectada de cada distrito, año por año.",
         fuente="INEI · proyecciones de población",
         url="https://www.inei.gob.pe/estadisticas/censos/",
         unidad="un distrito y un año",
         periodo="2007 – 2026",
         actualiza=ARCHIVO, archivo="poblacion_distrital.parquet",
         sirve_para=[
             "Cualquier cálculo por habitante: canon per cápita, gasto por "
             "persona.",
             "Normalizar comparaciones entre distritos de tamaño muy distinto."],
         campos=[
             ("ANIO · PROVINCIA · DISTRITO", "texto", "identificación"),
             ("POBLACION", "personas", "población proyectada"),
             ("UBIGEO", "texto", "código, si el origen lo trae"),
         ],
         cuidado=[
             "Son PROYECCIONES, no censo. Para 2007 dan 1 247 503 habitantes "
             "en Cusco y el censo de ese año contó 1 171 403.",
             "Ocho distritos figuran con población CERO antes de su creación "
             "(Megantoni, Inkawasi, Villa Kintiarina, Villa Virgen, "
             "Kumpirushiato, Cielo Punco, Manitea, Asháninka). Es correcto: no "
             "existían. Si sacas un promedio sin excluirlos, te lo ensucian.",
             "La tabla se queda solo con las filas de DISTRITO. Las de "
             "PROVINCIA se descartan: al cruzarlas por nombre inflaban a los "
             "8 distritos que se llaman igual que su provincia.",
         ]),

    Dato("censo_empleo", "Censo · Empleo por distrito",
         "Población ocupada por distrito, según categoría de ocupación y "
         "tamaño del centro de trabajo, en los años de censo.",
         fuente="INEI · Censos 2007 y 2017 (REDATAM)",
         url="https://censos2017.inei.gob.pe/redatam/",
         unidad="un distrito, un año censal y una categoría",
         periodo="2007 y 2017",
         actualiza=AUTOMATICA, archivo="censo_empleo.parquet",
         sirve_para=[
             "¿Cómo cambió la estructura del empleo de un distrito entre "
             "2007 y 2017?",
             "¿Dónde pesa más el trabajo independiente frente al asalariado?",
             "¿Cambió eso donde más canon llegó?"],
         campos=[
             ("ANIO", "entero", "2007 o 2017"),
             ("UBIGEO", "texto", "código de 6 dígitos, con el cero del "
                                 "departamento"),
             ("DISTRITO", "texto", "nombre del distrito"),
             ("DIMENSION", "texto", "`categoria` si la fila desglosa por "
                                    "categoría de ocupación, `tamano` si lo "
                                    "hace por tamaño del centro de trabajo"),
             ("CATEGORIA", "texto", "la categoría tal como la escribe el censo"),
             ("GRUPO", "texto", "agrupación descriptiva: `asalariado`, "
                                "`independiente`, `no remunerado` o "
                                "`trabajador del hogar`. Solo aplica"
                                " a la dimensión `categoria`"),
             ("PERSONAS", "personas", "cuántas hay en esa celda"),
             ("OCUPADOS_DISTRITO", "personas", "los que declararon haber "
                                               "trabajado por algún pago"),
         ],
         cuidado=[
             "Son DOS momentos, no una serie anual. El censo 2025 existe pero "
             "su base NO trae el módulo de empleo: solo población en edad de "
             "trabajar.",
             "`OCUPADOS_DISTRITO` no es la suma de `PERSONAS`. Son preguntas "
             "distintas: una pregunta si trabajó por un PAGO, la otra la "
             "categoría de quien trabajó, remunerado o no. En 2017: 401 778 "
             "contra 498 368.",
             "`GRUPO` es una agrupación DESCRIPTIVA, no un corte "
             "formal/informal. El censo no pregunta por beneficios laborales "
             "ni por registro de la empresa, que es lo que define la "
             "informalidad. Si necesitas ese corte, constrúyelo tú a partir "
             "de `CATEGORIA` y de la dimensión `tamano`, y escribe tu regla.",
             "La alternativa que se venía usando —expandir la ENAHO hasta el "
             "distrito— daba 2,2 veces estos conteos y, en 2025, más ocupados "
             "que habitantes en 33 distritos. No usar esa vía.",
         ]),

    Dato("mtpe_empleo", "MTPE · Empleo formal",
         "Planilla electrónica: trabajadores formales de Cusco mes a mes, con "
         "sexo, edad, régimen, ocupación y remuneración.",
         fuente="MTPE · planilla electrónica",
         unidad="un trabajador, en un mes",
         periodo="2020 – 2025 (en el archivo disponible)",
         actualiza=NO_CONECTADA,
         sirve_para=[
             "¿Cuántos empleos formales hay en Cusco y cómo evolucionan?",
             "¿Qué sectores y tamaños de empresa emplean formalmente?",
             "¿Cómo se comportan las remuneraciones?"],
         campos=[
             ("UUID_TRABAJADOR", "texto", "identificador anónimo de la persona"),
             ("UUID_EMPRESA", "texto", "identificador anónimo del empleador"),
             ("SEXO · RANGO_EDAD · NIVEL_EDUCATIVO", "texto", "del trabajador"),
             ("TIPO_CONTRATO · REGIMEN_LABORAL", "texto", "la relación"),
             ("SECTOR_ECONOMICO · TAMANIO_EMPRESA", "texto", "del empleador"),
             ("REMUNERACION", "soles", "del mes"),
         ],
         cuidado=[
             "Para contar empleos hay que usar trabajadores DISTINTOS "
             "(`UUID_TRABAJADOR`), no filas: hay gente con dos empleadores el "
             "mismo mes. Contar filas infla el empleo un 0,6 %.",
             "Solo llega hasta DEPARTAMENTO. No sirve para mapas por distrito.",
         ]),
]

POR_CLAVE = {d.clave: d for d in TODOS}


def por_estado(estado):
    return [d for d in TODOS if d.actualiza == estado]
