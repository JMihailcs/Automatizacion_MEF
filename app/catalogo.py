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
FIJA = "fija"                  # cerrada: se guardo una vez y no se vuelve a tocar

ESTADOS = {
    AUTOMATICA:   ("Automatizada", "La app la descarga y comprueba si cambió."),
    ARCHIVO:      ("Llega como archivo",
                   "No se puede descargar sola. Hay que dejar el archivo en "
                   "la carpeta; la app lo reconoce por su contenido."),
    NO_CONECTADA: ("No conectada",
                   "La fuente existe y está identificada, pero todavía no se "
                   "trae. Figura acá para que se sepa que falta."),
    FIJA:         ("Fija",
                   "Dato histórico cerrado: se guardó una vez, quedó "
                   "documentado y no se vuelve a actualizar."),
}

# Los estados que SÍ pueden traer un dato más nuevo que ayer. Fija y No
# conectada no: una es historia cerrada, la otra todavía no se conecta.
ACTUALIZABLES = (AUTOMATICA, ARCHIVO)


def actualizable(d):
    return d.actualiza in ACTUALIZABLES


# ---------------------------------------------------------------------------
# Temas: como se agrupan las fichas en la pantalla y en el diccionario. Son
# categorias de lectura, no de origen: juntan lo que un investigador busca
# junto, aunque las fuentes de abajo sean de instituciones distintas.
PRESUPUESTO_CANON = "presupuesto_canon"
PROYECTOS_INVERSION = "proyectos_inversion"
POBLACION_BIENESTAR = "poblacion_bienestar"
EMPLEO = "empleo"
GESTION_MUNICIPAL = "gestion_municipal"
REFERENCIA = "referencia"

TEMAS = {
    PRESUPUESTO_CANON:   "Presupuesto y canon",
    PROYECTOS_INVERSION: "Proyectos de inversión",
    POBLACION_BIENESTAR: "Población y bienestar",
    EMPLEO:              "Empleo",
    GESTION_MUNICIPAL:   "Gestión municipal",
    REFERENCIA:          "Referencia",
}

ORDEN_TEMAS = [PRESUPUESTO_CANON, PROYECTOS_INVERSION, POBLACION_BIENESTAR,
               EMPLEO, GESTION_MUNICIPAL, REFERENCIA]


class Dato:
    def __init__(self, clave, titulo, que_es, fuente, unidad, periodo,
                 actualiza, tema, campos, sirve_para=(), cuidado=(),
                 no_responde=(), archivo=None, url=None):
        self.clave = clave
        self.titulo = titulo
        self.que_es = que_es          # una linea, en castellano llano
        self.fuente = fuente
        self.url = url
        self.unidad = unidad          # que es UNA fila
        self.periodo = periodo
        self.actualiza = actualiza
        self.tema = tema              # una clave de TEMAS
        self.archivo = archivo        # nombre del parquet en la carpeta de salida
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

COPIA_CERRADA = (
    "El archivo se guarda en la carpeta de salida como copia cerrada: CEE "
    "Datos no lo produce ni lo actualiza. Si no está en tu carpeta, esa PC "
    "no tiene la copia.")

TRAMPA_UBIGEO = (
    "El ubigeo está guardado como NÚMERO y perdió el cero inicial: Cusco es "
    "80101, no `'080101'`. Antes de cruzar con una tabla que lo tenga como "
    "texto, conviértelo y complétalo a 6 dígitos.")

CANON_SIN_POBLACION = (
    "Inkawasi y Villa Virgen (La Convención) figuran con canon per cápita 0 "
    "en 2015, pero ese año sí recibieron canon: S/ 13 903 516 y "
    "S/ 4 738 403. El cero sale de que su población está en 0. Exclúyelos de "
    "rankings y promedios de 2015.")

POBLACION_2016 = (
    "NO USAR la población de 2016 ni nada calculado con ella. En la copia "
    "revisada en diciembre de 2026, 55 distritos tienen ese año unas 10 "
    "veces su población real, por un punto decimal perdido: Cusco suma más "
    "de 5 millones, contra 1,3 millones en 2015 y en 2017. Un canon per "
    "cápita de 2016 sale unas 10 veces más bajo en esos distritos.")
CANON_CEROS_FALSOS = (
    "Santa Ana, Yanaoca, Tinta, Santo Tomás, Ccorca, Paccaritambo, Yaurisque "
    "y Urcos figuran con canon 0 en 2009, 2010 y 2011, pero «Canon y "
    "población por distrito» sí les registra canon esos años (Santa Ana, "
    "S/ 25 543 546 en 2009). No leas esos ceros como que no recibieron nada. "
    "Tampoco los de 2007 y 2008 sin confirmarlos: en 2007 hay 58 distritos "
    "ya creados con canon 0.")

CANON_OTRAS_ENTIDADES = (
    "En Wanchaq, Cusco y Santa Ana el monto NO es solo de la municipalidad: "
    "supera por mucho lo que el MEF registra para los gobiernos locales de "
    "ahí. En Wanchaq, 2012, son S/ 415,8 millones contra S/ 11,1 millones. "
    "El exceso coincide con otras entidades registradas en esos distritos: "
    "el Gobierno Regional en Wanchaq, Plan COPESCO y universidades en Cusco, "
    "y la Universidad Intercultural de Quillabamba en Santa Ana desde 2014. "
    "Quita los tres de rankings, promedios y medidas de concentración.")


TODOS = [
    Dato("ingreso", "MEF · Ingresos de Cusco",
         "Todo lo que recibieron las entidades públicas registradas en Cusco: "
         "canon, impuestos, transferencias y recursos propios.",
         fuente="MEF · Datos Abiertos",
         url="https://www.datosabiertos.gob.pe/",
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
         fuente="MEF · Datos Abiertos",
         url="https://www.datosabiertos.gob.pe/",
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
         actualiza=AUTOMATICA, tema=PROYECTOS_INVERSION,
         archivo="banco_inversiones.parquet",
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
         actualiza=AUTOMATICA, tema=PRESUPUESTO_CANON,
         archivo="panel_distrital.parquet",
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
             "Un proyecto aparece una vez por año con movimiento. Para el "
             "acumulado hay que sumar sus años.",
         ]),

    Dato("poblacion_distrital", "INEI · Población por distrito",
         "Población proyectada de cada distrito, año por año.",
         fuente="INEI · proyecciones de población",
         url="https://www.inei.gob.pe/estadisticas/censos/",
         unidad="un distrito y un año",
         periodo="2007 – 2026",
         actualiza=ARCHIVO, tema=POBLACION_BIENESTAR,
         archivo="poblacion_distrital.parquet",
         sirve_para=[
             "Cualquier cálculo por habitante, salvo en 2016: canon per "
             "cápita, gasto por persona.",
             "Normalizar comparaciones entre distritos de tamaño muy distinto."],
         campos=[
             ("ANIO · PROVINCIA · DISTRITO", "texto", "identificación"),
             ("POBLACION", "personas", "población proyectada"),
             ("UBIGEO", "texto", "código, si el origen lo trae"),
         ],
         cuidado=[
             POBLACION_2016,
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
         actualiza=AUTOMATICA, tema=EMPLEO,
         archivo="censo_empleo.parquet",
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
         periodo="enero de 2020 – febrero de 2025 (en el archivo disponible)",
         actualiza=NO_CONECTADA, tema=EMPLEO,
         archivo="ultimo empleo formal.parquet",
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
             COPIA_CERRADA,
             "Para contar empleos hay que usar trabajadores DISTINTOS "
             "(`UUID_TRABAJADOR`), no filas: hay gente con dos empleadores el "
             "mismo mes. Contar filas infla el empleo un 0,6 %.",
             "`REMUNERACION` es texto: hay que convertirla a número antes de "
             "sumar, promediar u ordenar.",
             "2025 trae solo enero y febrero: no lo compares como año "
             "completo.",
             "Solo llega hasta DEPARTAMENTO. No sirve para mapas por distrito.",
         ]),

    # -----------------------------------------------------------------
    # Lo que sigue son fichas de bases que usa el informe de Power BI del
    # Observatorio. Salvo las que la app calcula, son copias cerradas que
    # viven en la carpeta de salida: `archivo` es su nombre exacto y
    # COPIA_CERRADA lo advierte. El detalle de cada una —por qué no es
    # reproducible hoy y cómo podría llegar a serlo— sale de la comparación
    # hecha para conectar ese informe a CEE Datos.

    Dato("CUI_Coincidentes", "CUI coincidentes (gasto × Banco de Inversiones)",
         "Los códigos únicos de inversión (CUI) que aparecen a la vez en el "
         "gasto del MEF y en la tabla del Banco de Inversiones, incluidos "
         "los que el Banco no tiene registrados.",
         fuente="Calculado a partir del gasto del MEF y el Banco de Inversiones",
         unidad="un CUI",
         periodo="todos los proyectos con gasto en Cusco",
         actualiza=AUTOMATICA, tema=PROYECTOS_INVERSION,
         archivo="CUI_Coincidentes.parquet",
         sirve_para=[
             "Relacionar el gasto del MEF con la tabla del Banco de "
             "Inversiones por CUI.",
             "¿Qué proyectos del gasto tienen ficha registral? Solo después "
             "de excluir los `NO REGISTRADO` (ver cuidado)."],
         campos=[
             ("PRODUCTO_PROYECTO", "texto",
              "el CUI; mismo nombre de columna que en el gasto del MEF"),
         ],
         cuidado=[
             "Es solo la lista de CUI que cruzan, sin montos ni estado: para "
             "esos datos hay que volver al gasto o al Banco de Inversiones y "
             "filtrar por este CUI.",
             "Estar en esta lista NO prueba que el proyecto tenga ficha en "
             "el Banco: también entran los CUI consultados que el Banco no "
             "tiene. Para quedarte con los registrados, cruza con «Banco de "
             "Inversiones» y excluye `ESTADO` = `NO REGISTRADO`.",
             "En la copia revisada en diciembre de 2026 eran 25 389 CUI, y "
             "3 215 de ellos figuraban como `NO REGISTRADO`.",
         ]),

    Dato("Dim_anio", "Dimensión Año",
         "La lista de años con algún dato, en el ingreso o el gasto del MEF.",
         fuente="Calculado a partir del gasto y el ingreso del MEF",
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
             "Empieza en 2009 porque ingreso y gasto empiezan ahí. Si hace "
             "falta 2007–2008 (como en «INEI · Población por distrito»), "
             "esta dimensión no los trae: hay que usar los años de esa "
             "tabla.",
         ]),

    Dato("Dim_provincia", "Dimensión Provincia",
         "La lista de provincias con alguna unidad ejecutora del MEF "
         "registrada en Cusco.",
         fuente="Calculado a partir del gasto y el ingreso del MEF",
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
             "Son las 13 provincias de Cusco, con el nombre que usa el MEF. "
             "«INEI · Población por distrito» escribe distinto dos: "
             "«QUISPICANCHI» (acá QUISPICANCHIS) y «LA CONVENCIÓN» (acá sin "
             "tilde). No cruzan sin normalizar antes.",
         ]),

    Dato("Dim_distrito", "Dimensión Distrito",
         "La lista de distritos con alguna unidad ejecutora del MEF "
         "registrada en Cusco.",
         fuente="Calculado a partir del gasto y el ingreso del MEF",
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
             "Son los 116 distritos que cruzan con «Canon por distrito». "
             "«INEI · Población por distrito» escribe distinto cuatro: "
             "«QUIÑOTA» (acá QUINOTA), «KOSÑIPATA» (acá KOSNIPATA), "
             "«KIMBIRI» (acá QUIMBIRI) y «ASHÁNINKA» (acá UNION ASHANINKA). "
             "No cruzan sin normalizar antes.",
         ]),

    Dato("ficha_tecnica_indicadores", "Ficha técnica de indicadores",
         "La lista de los 14 indicadores del informe del Observatorio: a "
         "qué tipo pertenece cada uno y su código.",
         fuente="Observatorio CEE · informe de Power BI (texto fijo; no se "
                "documenta quién la redactó)",
         unidad="un indicador",
         periodo="fijo, sin fecha",
         actualiza=FIJA, tema=REFERENCIA,
         archivo="FICHA TECNICA DE INDICADORES - Hoja 1.parquet",
         sirve_para=[
             "Saber a qué categoría pertenece un indicador del tablero "
             "antes de citarlo."],
         campos=[
             ("TIPO DE INDICADOR", "texto", "la categoría del indicador"),
             ("CODIGO", "texto", "código corto del indicador"),
             ("INDICADOR", "texto", "nombre completo del indicador"),
         ],
         cuidado=[
             COPIA_CERRADA,
             "Solo trae nombres: no explica cómo se define ni cómo se "
             "calcula cada indicador.",
             "`CODIGO` no identifica a un indicador: F2 aparece dos veces, "
             "con dos indicadores distintos.",
         ]),

    Dato("canon_gasifero_distrito",
         "Proyectos de canon gasífero por distrito (solo gobiernos locales)",
         "Otra versión de «Proyectos de canon gasífero»: agrupa por CUI y "
         "distrito en vez de por ejecutora y función, distingue el tipo de "
         "recurso del canon, y solo trae gobiernos locales.",
         fuente="MEF, agrupado para el Observatorio (copia histórica, no "
                "reproducida por CEE Datos)",
         unidad="un proyecto, en un año, por distrito",
         periodo="2012 – 2025 (en la copia disponible)",
         actualiza=NO_CONECTADA, tema=PROYECTOS_INVERSION,
         archivo="Proyectos_Todos (CON CONTEO EJECUTADO.parquet",
         sirve_para=[
             "¿A qué distrito corresponde el canon gasífero de un proyecto, "
             "cuando un mismo proyecto cruza varios distritos?",
             "¿De qué tipo de recurso del canon viene el monto de un "
             "proyecto?"],
         campos=[
             ("CUI", "texto", "código único de inversión"),
             ("NOMBRE_PROYECTO", "texto", "nombre del proyecto"),
             ("AÑO", "entero", "año del devengado"),
             ("PROVINCIA · DISTRITO", "texto", "dónde se registra"),
             ("MONTO_TOTAL", "soles", "devengado de canon gasífero ese año"),
             ("TIPOS_RECURSO", "texto",
              "qué tipo de recurso del rubro 18 aportó el monto"),
             ("ESTADO_EJECUCION", "texto",
              "`CON EJECUCIÓN` si gastó algo"),
         ],
         cuidado=[
             COPIA_CERRADA,
             "No es la misma tabla que «Proyectos de canon gasífero»: esa "
             "agrupa por ejecutora y función; esta por distrito, y solo "
             "trae gobiernos locales.",
             "CEE Datos podría calcularla agrupando «Proyectos de canon "
             "gasífero» (filtrada a gobiernos locales) por CUI y año, pero "
             "todavía no arma la columna TIPOS_RECURSO: para eso hay que "
             "cruzar con el tipo de recurso del gasto del MEF.",
             "Al agrupar «Proyectos de canon gasífero» por CUI y año, "
             "47 141 de los pares cruzan con esta tabla y 46 880 dan el "
             "mismo monto; la diferencia es chica.",
         ]),

    Dato("canon_poblacion", "Canon y población por distrito",
         "Canon recibido y población de cada distrito, lado a lado, por "
         "año.",
         fuente="Población: INEI. Canon: atribuido al MEF, con una regla de "
                "cálculo no documentada. Armado para el Observatorio (copia "
                "histórica, no reproducida por CEE Datos)",
         unidad="un distrito y un año",
         periodo="2009 – 2026 (en la copia disponible)",
         actualiza=NO_CONECTADA, tema=PRESUPUESTO_CANON,
         archivo="canon percapita ultimo.parquet",
         sirve_para=[
             "Base para calcular canon per cápita por distrito, salvo en "
             "2016 y sin Wanchaq, Cusco ni Santa Ana (ver cuidado)."],
         campos=[
             ("provincia · distrito", "texto", "identificación"),
             ("año", "entero", "2009 a 2026"),
             ("monto recaudado", "soles",
              "canon recibido, según la regla de esta tabla"),
             ("poblacion", "personas", "población del distrito ese año"),
             ("ingreso monto percapita", "soles", "canon entre población"),
         ],
         cuidado=[
             COPIA_CERRADA,
             "CEE Datos podría calcularla desde «MEF · Ingresos de Cusco» y "
             "«INEI · Población por distrito», pero antes hay que fijar la "
             "regla exacta de `monto recaudado`: no se pudo reproducir con "
             "ningún filtro de rubro o tipo de recurso probado.",
             "La población es la misma que la de «INEI · Población por "
             "distrito» en las celdas comparables, incluido su error de 2016.",
             CANON_OTRAS_ENTIDADES,
             POBLACION_2016,
             CANON_SIN_POBLACION,
         ]),

    Dato("canon_ingreso_percapita", "Canon per cápita por distrito (base unificada)",
         "Los mismos montos y población que «Canon y población por "
         "distrito», con 88 filas más y el canon per cápita repetido en dos "
         "columnas. No trae ingreso de los hogares.",
         fuente="Población: INEI. Canon: atribuido al MEF, con una regla de "
                "cálculo no documentada. Armado para el Observatorio (copia "
                "histórica, no reproducida por CEE Datos)",
         unidad="un distrito y un año",
         periodo="2009 – 2026 (en la copia disponible)",
         actualiza=NO_CONECTADA, tema=PRESUPUESTO_CANON,
         archivo="base_unificada_completa PERCAPITA.parquet",
         sirve_para=[
             "¿Cuánto canon por habitante recibió cada distrito, según la "
             "regla de esta tabla? Salvo en 2016 y sin Wanchaq, Cusco ni "
             "Santa Ana (ver cuidado)."],
         campos=[
             ("provincia · distrito", "texto", "identificación"),
             ("año", "entero", "2009 a 2026"),
             ("monto recaudado", "soles",
              "canon recibido, misma regla que «Canon y población»"),
             ("poblacion", "personas", "población del distrito ese año"),
             ("ingresopercapita", "soles",
              "el canon per cápita redondeado a soles enteros; NO es "
              "ingreso de los hogares"),
             ("ingreso monto CANON-percapita", "soles", "canon entre población"),
         ],
         cuidado=[
             COPIA_CERRADA,
             "Depende de «Canon y población por distrito»: mismo pendiente "
             "de fijar la regla de `monto recaudado`.",
             CANON_OTRAS_ENTIDADES,
             "`ingresopercapita` engaña por el nombre: en las 2 088 filas es "
             "`ingreso monto CANON-percapita` redondeado. Comparar una "
             "columna con la otra es comparar el canon consigo mismo.",
             "76 filas tienen población cero; ahí el canon per cápita no "
             "significa nada.",
             POBLACION_2016,
             CANON_SIN_POBLACION,
         ],
         no_responde=[
             "Cuánto ganan los hogares de un distrito.",
         ]),

    Dato("canon_percapita", "Canon per cápita por distrito",
         "El canon gasífero transferido a cada distrito, dividido entre su "
         "población, para toda la serie 2007–2026.",
         fuente="Calculado para el Observatorio; el origen del canon y de la "
                "población no está documentado (copia histórica, no "
                "reproducida por CEE Datos)",
         unidad="un distrito y un año",
         periodo="2007 – 2026 (en la copia disponible)",
         actualiza=NO_CONECTADA, tema=PRESUPUESTO_CANON,
         archivo="canon per capita tabla.parquet",
         sirve_para=[
             "¿Qué distrito recibe más canon gasífero por habitante, no "
             "solo en total? Solo después de descartar los distritos y años "
             "que se nombran en cuidado."],
         campos=[
             ("PROVINCIA · DISTRITO", "texto", "identificación"),
             ("AÑO", "texto", "2007 a 2026, guardado como texto"),
             ("canon per capita", "soles", "canon transferido entre población"),
         ],
         cuidado=[
             COPIA_CERRADA,
             "Está MAL en 8 distritos: Acomayo, Anta, Calca, Cusco, Espinar, "
             "Paruro, Paucartambo y Urubamba. Se llaman igual que su "
             "provincia y el cálculo los dividió entre la población de toda "
             "la provincia. Su canon per cápita sale entre 1,5 y 9 veces más "
             "bajo de lo que corresponde (revisado en 2010, 2020 y 2025).",
             CANON_OTRAS_ENTIDADES,
             "Acá ese exceso aparece desde 2012 en Wanchaq y Cusco, y desde "
             "2014 en Santa Ana: el salto de esos años no es un aumento real "
             "del canon municipal.",
             CANON_CEROS_FALSOS,
             CANON_SIN_POBLACION,
             "`AÑO` es texto: conviértelo a número antes de cruzar con una "
             "tabla que lo tenga como entero.",
             "Empieza en 2007, antes que «MEF · Ingresos de Cusco» (2009): "
             "para esos dos años hace falta descargar aparte las "
             "transferencias de canon gasífero por municipalidad, que el "
             "MEF publica distinto del SIAF.",
             "CEE Datos no tiene esa descarga ni la matriz base con la que "
             "se armó la copia disponible.",
         ]),

    Dato("lorenz_canon", "Curva de Lorenz del canon",
         "Qué tan concentrado está el canon gasífero entre los distritos: "
         "porcentaje acumulado de distritos contra porcentaje acumulado de "
         "canon.",
         fuente="Calculado para el Observatorio a partir de un canon por "
                "distrito de origen no documentado (copia histórica, no reproducida por CEE Datos)",
         unidad="un distrito y un año, ordenados de menor a mayor canon",
         periodo="2007 – 2026 (en la copia disponible)",
         actualiza=NO_CONECTADA, tema=PRESUPUESTO_CANON,
         archivo="SOLO PORCENTAJES PARA GRAFICO GINI.parquet",
         sirve_para=[
             "¿Se concentra el canon gasífero en pocos distritos o se "
             "reparte parejo? Solo de 2012 en adelante, y después de quitar "
             "Wanchaq, Cusco y Santa Ana y recalcular los porcentajes.",
             "Dibujar la curva de Lorenz y leer qué tan lejos está de la "
             "diagonal de reparto igualitario, con esa misma corrección."],
         campos=[
             ("DISTRITO · PROVINCIA", "texto", "identificación"),
             ("año", "entero", "2007 a 2026"),
             ("ACUMULADO POR DISTRITO", "0 a 1",
              "porcentaje acumulado de distritos, de menor a mayor canon"),
             ("PORCENTAJE POR DISTRITOS", "0 a 1",
              "lo que pesa un distrito: 1 entre 116"),
             ("porcentaje de canon", "0 a 1",
              "porcentaje de canon de ese distrito, sobre el total del año"),
             ("PORCENTAJE DE CANON ACUMULADO", "0 a 1",
              "porcentaje acumulado de canon hasta ese distrito"),
         ],
         cuidado=[
             COPIA_CERRADA,
             "En 2007 y 2008 `PORCENTAJE DE CANON ACUMULADO` no coincide con "
             "la suma de `porcentaje de canon`. Para esos dos años hay que "
             "volver a acumularlo. De 2009 en adelante la suma cuadra, pero "
             "eso no prueba que los datos de entrada estén bien.",
             CANON_OTRAS_ENTIDADES,
             "Acá ese exceso aparece desde 2012 en Wanchaq y Cusco, y desde "
             "2014 en Santa Ana. En 2025 los tres suman el 48 % del canon de "
             "la tabla: tal como está, la curva no mide la concentración "
             "entre municipalidades, y 2011 no es comparable con 2012.",
             CANON_CEROS_FALSOS,
             "Por esos ceros la curva exagera la concentración entre 2009 y "
             "2011.",
             "Depende de tener primero una cifra de canon por distrito y "
             "año ya resuelta (como «Canon y población por distrito»); a "
             "partir de ahí el cálculo es solo ordenar y acumular "
             "porcentajes.",
             "No es el índice de Gini en un solo número, sino los puntos de "
             "la curva; el Gini se calcularía aparte, a partir de estos "
             "mismos puntos.",
         ]),

    Dato("nbi_distrital", "NBI por distrito",
         "Porcentaje de hogares con necesidades básicas insatisfechas "
         "(NBI), por distrito y por cada uno de los 5 componentes del "
         "indicador.",
         fuente="Origen no documentado. La cobertura en Cusco apunta a la "
                "ENAHO, no a un censo (ver cuidado)",
         unidad="un distrito y un año",
         periodo="2007 – 2025 (en la copia disponible; ver cuidado)",
         actualiza=FIJA, tema=POBLACION_BIENESTAR,
         archivo="TABLA NBIS.parquet",
         sirve_para=[
             "¿Qué distritos tienen más carencias básicas (vivienda, agua y "
             "desagüe, educación, capacidad económica)?",
             "Cruzar pobreza estructural (NBI) contra el canon o el gasto "
             "que recibe cada distrito."],
         campos=[
             ("ubigeo", "entero", "código de distrito, sin el cero inicial"),
             ("departamento · provincia · distrito", "texto",
              "identificación"),
             ("año", "entero", "2007 a 2025 en la copia disponible"),
             ("nbi1 … nbi5", "%",
              "porcentaje de hogares con cada una de las 5 carencias"),
             ("nbi_total", "%",
              "porcentaje de hogares con al menos una de las 5 carencias"),
             ("nbi1 porcentaje … nbi_total porcentaje", "0 a 1",
              "los mismos valores, divididos entre 100"),
         ],
         cuidado=[
             COPIA_CERRADA,
             TRAMPA_UBIGEO,
             "La copia disponible es NACIONAL (25 departamentos, con Huánuco "
             "escrito con tilde y sin ella), no solo Cusco; hay que filtrar por "
             "departamento antes de usarla.",
             "En Cusco trae 97 distritos, y entre 59 y 77 según el año. "
             "Salvo 2016, que solo está acá, son exactamente los mismos "
             "distritos y años que «Empleo formal e informal por distrito», "
             "que sale de expandir la ENAHO. Todo indica que es la misma "
             "muestra, y la ENAHO no es representativa por distrito.",
             "El valor de un mismo distrito sube y baja de un año a otro más "
             "de lo que un indicador estructural debería: en el distrito de "
             "Cusco va de 2,4 en 2020 a 15,6 en 2021 y 3,8 en 2022. Conviene "
             "no usarla para comparar distritos ni años sin confirmar la "
             "fuente, tampoco 2007 y 2017.",
         ]),

    Dato("pobreza_monetaria", "Pobreza monetaria por distrito",
         "Porcentaje de población en situación de pobreza monetaria, por "
         "distrito de Cusco, en tres años.",
         fuente="Origen no documentado en la copia; los tres años coinciden "
                "con los mapas de pobreza distrital del INEI",
         unidad="un distrito y un año",
         periodo="2009, 2013 y 2018",
         actualiza=FIJA, tema=POBLACION_BIENESTAR,
         archivo="pobreza monetaria 3 años.parquet",
         sirve_para=[
             "¿Cómo cambió la pobreza monetaria de un distrito entre 2009, "
             "2013 y 2018?",
             "Cruzar pobreza monetaria contra el canon o el gasto que "
             "recibe cada distrito."],
         campos=[
             ("UBIGEO", "entero", "código de distrito, sin el cero inicial"),
             ("DEPARTAMENTO · PROVINCIA · DISTRITO", "texto",
              "identificación"),
             ("ANIO", "entero", "2009, 2013 o 2018"),
             ("POBREZA MONETARIA", "%",
              "porcentaje de población en pobreza monetaria"),
         ],
         cuidado=[
             COPIA_CERRADA,
             TRAMPA_UBIGEO,
             "Trae 108 distritos en 2009, 110 en 2013 y 112 en 2018: no es "
             "el mismo grupo en los tres años.",
             "Son SOLO esos tres años: el INEI publica el mapa de pobreza "
             "distrital cada varios años, no anualmente, así que no hay un "
             "2026 que traer todavía.",
         ]),

    Dato("luminosidad_nocturna", "Luminosidad nocturna por distrito",
         "Valores de luz nocturna por distrito: un conteo, una suma y un "
         "promedio. No está documentado de dónde salieron ni de qué fecha "
         "son.",
         fuente="Origen de los valores de luz no documentado (copia "
                "histórica, no reproducida por CEE Datos)",
         unidad="un distrito",
         periodo="no documentado (un solo corte, sin columna de año)",
         actualiza=FIJA, tema=POBLACION_BIENESTAR,
         archivo="LEON CON LUCES XDDD.parquet",
         sirve_para=[
             "Solo para saber qué contiene la tabla del informe. Ver cuidado "
             "antes de usarla."],
         campos=[
             ("ubigeo", "entero", "código de distrito, sin el cero inicial"),
             ("nombdist · nombprov", "texto", "identificación"),
             ("fuente", "texto",
              "dice «INEI - CPV2017 RESULTADOS» en todas las filas"),
             ("luz_count", "entero", "conteo; no se documenta de qué"),
             ("luz_sum", "número", "suma de luz; unidad no documentada"),
             ("luz_mean", "número", "`luz_sum` entre `luz_count`"),
             ("zcxbzcxbxzcbz", "número",
              "sin significado conocido; casi el mismo número en todas"),
         ],
         cuidado=[
             COPIA_CERRADA,
             TRAMPA_UBIGEO,
             "El origen de los valores de luz NO está documentado. La columna "
             "`fuente` nombra al censo 2017 del INEI, pero puede referirse "
             "solo a los límites de los distritos.",
             "Puede tener datos de prueba mezclados con reales: la columna "
             "`zcxbzcxbxzcbz` es una de las señales que llevaron a "
             "sospecharlo. No usar en una investigación sin confirmar antes "
             "el origen.",
             "Es UN solo corte en el tiempo, sin columna de año: no sirve "
             "para ver evolución.",
             "Trae 112 distritos, no los 116 de «Canon por distrito»; "
             "faltan Cielo Punco, Kumpirushiato, Manitea y Unión Asháninka.",
         ]),

    Dato("empleo_formal_informal", "Empleo formal e informal por distrito",
         "Un panel anual con el número de ocupados, formales e informales, "
         "por distrito.",
         fuente="Estimado para el Observatorio expandiendo la ENAHO al "
                "distrito (copia histórica, no reproducida por CEE Datos)",
         unidad="un distrito y un año",
         periodo="2007 – 2025, sin 2016 (en la copia disponible)",
         actualiza=FIJA, tema=EMPLEO,
         archivo="empleo_panel_cusco_2007_2025 xlsx - Sheet1.parquet",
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
             "NO ES REPRODUCIBLE de forma válida con lo que hay hoy: sale "
             "de expandir la ENAHO —representativa a nivel de región— hasta "
             "el distrito. «Censo · Empleo por distrito» (en este mismo "
             "catálogo) muestra que esa vía da conteos que en 2025 superan "
             "a la población en 33 distritos.",
             COPIA_CERRADA,
             TRAMPA_UBIGEO,
             "Formales más informales no suman los ocupados en 624 de las "
             "1 235 filas. Casi siempre la diferencia es chica.",
             "Falta 2016 entero y solo 35 de los 97 distritos aparecen "
             "todos los años. Sumar distritos para un total de Cusco mezcla "
             "el cambio real con el cambio de cobertura.",
             "La alternativa que SÍ tiene base sólida es «Censo · Empleo "
             "por distrito»: dos momentos (2007 y 2017), no una serie "
             "anual, y sin el corte formal/informal que pide esta tabla.",
         ]),

    Dato("renamu_transparencia", "RENAMU · Transparencia municipal",
         "Un índice por distrito que armó el equipo del Observatorio. No es "
         "una estadística del INEI, y no está documentado cómo se calculó.",
         fuente="Elaboración del equipo del Observatorio; origen del cálculo "
                "sin documentar. No es un dato oficial del INEI",
         unidad="un distrito y un año",
         periodo="2009 – 2026 (en la copia disponible)",
         actualiza=FIJA, tema=GESTION_MUNICIPAL,
         archivo="RENAMU municipios karol xlsx - 2009 (1).parquet",
         sirve_para=[
             "Solo para saber qué número muestra la página de transparencia "
             "del informe de Power BI. Ver cuidado antes de usarla."],
         campos=[
             ("AÑO", "entero", "2009 a 2026"),
             ("DEPARTAMENTO · PROVINCIA · DISTRITO", "texto",
              "identificación"),
             ("indice de transparencia", "número",
              "índice armado por el equipo, con un cálculo sin documentar"),
         ],
         cuidado=[
             "NO USAR COMO ESTADÍSTICA OFICIAL. El RENAMU del INEI no tiene "
             "ninguna variable de transparencia: el índice lo construyó el "
             "equipo y no se sabe con qué criterio.",
             "Los valores no se comportan como algo propio de cada "
             "municipalidad: en 2017 los 110 distritos tienen exactamente "
             "94, y en 2016 104 de 110 comparten el 109.",
             "Va de 73 a 117, así que tampoco es un porcentaje.",
             "Trae datos de 2026, de una encuesta anual que todavía no "
             "estaba publicada cuando se revisó la tabla.",
             COPIA_CERRADA,
         ],
         no_responde=[
             "Qué municipalidades publican más información o son más "
             "transparentes.",
         ]),

    Dato("renamu_centros_poblados", "RENAMU · Municipalidades de centro "
                                    "poblado",
         "Las municipalidades de centro poblado del RENAMU: cuánto "
         "personal declaran y qué preguntas de la encuesta respondieron.",
         fuente="INEI · RENAMU",
         unidad="una municipalidad de centro poblado y un año",
         periodo="2009 – 2025 (en la copia disponible)",
         actualiza=NO_CONECTADA, tema=GESTION_MUNICIPAL,
         archivo="DATA PERSONAL MUNICIP  - Hoja1.parquet",
         sirve_para=[
             "¿Qué municipalidades de centro poblado figuran en cada "
             "distrito y año?",
             "¿Cuánto personal declaran, y cuántos son nombrados o "
             "contratados?"],
         campos=[
             ("Departamento · Provincia · Distrito · Centro Poblado", "texto",
              "identificación"),
             ("Año", "entero", "año de la corrida del RENAMU"),
             ("Personal_Total · Nombrados · Contratados", "entero",
              "personal de la municipalidad de centro poblado; hay filas "
              "sin dato"),
             ("Hombres · Mujeres", "texto",
              "personal por sexo, guardado como texto; vacío en 1 013 filas"),
             ("CAS", "texto", "vacía en todas las filas"),
             ("15 columnas de preguntas del RENAMU", "0 o 1",
              "directorio, ordenanza, basura, rentas, vía de acceso, "
              "tiempo…: si se respondió la pregunta, no la respuesta"),
             ("INDICE DE TRANSPARECIA", "0 a 15",
              "la suma de esas 15 columnas; el nombre está escrito así"),
         ],
         cuidado=[
             COPIA_CERRADA,
             "`INDICE DE TRANSPARECIA` NO mide transparencia: cuenta cuántas "
             "de las 15 preguntas respondió la municipalidad.",
             "Las columnas de vía de acceso, tiempo y transporte solo dicen "
             "si se respondió: no traen distancias ni minutos.",
             "`CAS` está vacía en las 2 227 filas: no hay dato de personal "
             "CAS.",
             "El INEI publica el RENAMU todos los años; CEE Datos no se "
             "conecta todavía a esa descarga.",
             "La copia disponible trae algunas filas con el campo "
             "Departamento mal cargado (nombres de provincia como "
             "«ACOMAYO» o «ANTA» en vez de «CUSCO»); hay que corregirlo "
             "antes de agrupar por departamento.",
         ]),
]

POR_CLAVE = {d.clave: d for d in TODOS}


def agrupado_por_tema():
    """TODOS, agrupado por tema en el orden de ORDEN_TEMAS."""
    grupos = {t: [] for t in ORDEN_TEMAS}
    for d in TODOS:
        grupos[d.tema].append(d)
    return grupos

