#!/usr/bin/env python3
"""Como funciona cada automatizacion, dentro de la propia app.

Esto existe por una razon concreta: **que alguien pueda arreglar esto sin que
quien lo hizo este presente.** No es documentacion de cortesia. Si el MEF
cambia un nombre de columna dentro de tres anios, la persona que se siente
frente a esta laptop tiene que poder entender que hace el programa, por que
lo hace asi, donde esta el codigo y que significa el error que esta viendo.

Por eso cada ficha trae CUATRO cosas y en este orden:
  - que hace, paso a paso
  - las reglas: las decisiones medidas, con la evidencia de por que son esas
  - que produce
  - que puede fallar, con el mensaje de error y su causa

La seccion de reglas es la que importa. Lo demas se puede deducir leyendo el
codigo; las reglas no: son el resultado de medir contra la fuente oficial, y
si alguien las cambia por intuicion el tablero empieza a mentir en silencio.
"""


class Metodo:
    def __init__(self, clave, titulo, resumen, pasos, reglas, produce,
                 falla, codigo):
        self.clave = clave
        self.titulo = titulo
        self.resumen = resumen
        self.pasos = list(pasos)      # [(nombre, que hace)]
        self.reglas = list(reglas)    # [(regla, por que, evidencia)]
        self.produce = list(produce)  # [(archivo, que es)]
        self.falla = list(falla)      # [(sintoma, causa y que hacer)]
        self.codigo = list(codigo)    # [(archivo, que contiene)]


_PASOS_MEF = [
    ("1 · CONSULTAR",
     "Pregunta al MEF, sin descargar nada, qué archivo publica para cada año "
     "pedido y cuánto pesa. Usa una petición HEAD: trae el tamaño, la fecha "
     "de publicación y el ETag, que es la huella de esa versión del archivo."),
    ("2 · DESCARGAR",
     "Baja el CSV del año. Si ya hay un pedazo en disco de la MISMA versión "
     "(mismo ETag), sigue desde donde quedó en vez de empezar de cero. Si el "
     "MEF republicó el archivo, descarta lo bajado y arranca otra vez: pegar "
     "la cola del archivo nuevo al cuerpo del viejo daría un CSV corrupto "
     "cuyo tamaño cuadra. Si lo republica a mitad de la descarga, se detiene "
     "y lo dice: al volver a presionar el botón baja la versión nueva."),
    ("3 · FILTRAR",
     "Lee el CSV una sola vez, fila por fila, y se queda con las de Cusco. No "
     "carga el archivo entero en memoria: el de gasto de un año pesa 10 GB."),
    ("4 · COMPARAR",
     "Contrasta los totales de cada mes contra la corrida anterior, guardada "
     "en un registro. Si un mes ya cerrado cambió, lo avisa: el MEF corrige "
     "hacia atrás y conviene enterarse."),
    ("5 · PUBLICAR",
     "Escribe el parquet con reemplazo atómico —primero a un archivo "
     "temporal, después renombra— para que un corte de luz no deje un "
     "parquet a medias que Power BI leería como bueno."),
]

_REGLAS_MEF = [
    ("Cusco es `DEPARTAMENTO_EJECUTORA = '08'`",
     "Identifica dónde está REGISTRADA la unidad ejecutora en el SIAF, no "
     "dónde ocurre la actividad. Se eligió el código y no el nombre porque el "
     "nombre cambia de escritura entre años.",
     "La SUNAT tiene intendencia en Cusco y da 0 filas bajo el código 08: su "
     "presupuesto está registrado en Lima."),
    ("`MONTO_PIM` se SUMA sobre todos los meses",
     "No es el presupuesto vigente de ese mes: es el AJUSTE hecho ese mes. El "
     "vigente es la suma de los doce. Tomar el último mes da un número que no "
     "significa nada.",
     "Verificado contra la Consulta Amigable del MEF: 39 cifras de dos años "
     "distintos, todas exactas. Además hay meses con PIM negativo, que son "
     "anulaciones presupuestales."),
    ("Los códigos se guardan como TEXTO",
     "`'08'` tiene que seguir siendo `'08'`. Si se convierten a número "
     "pierden el cero y dejan de cruzar con las tablas de dimensión.",
     "Ya pasó dos veces en este proyecto: un archivo cargado con pandas trae "
     "`'1'` y `'01'` para la misma provincia según el año, y eso rompió dos "
     "comprobaciones distintas."),
    ("La serie arranca en 2009",
     "El MEF publica desde 2004, pero 2004-2008 usan el clasificador "
     "presupuestario anterior a la reforma de 2009.",
     "Aquellos años traen 54 columnas en vez de 63 y no tienen "
     "`PRODUCTO_PROYECTO`, que es donde vive el código de proyecto. El "
     "programa los rechaza con un mensaje que lo explica."),
    ("Si el esquema no es el esperado, ABORTA",
     "Prefiere no generar nada antes que generar algo mal. Un parquet con "
     "columnas corridas se ve normal y envenena todo lo que dependa de él.",
     "Compara el encabezado del CSV contra el esperado y, si difiere, dice "
     "qué columnas faltan y cuáles sobran."),
]

TODOS = [
    Metodo(
        "ingreso", "Ingresos del MEF",
        "Baja el archivo anual de ingresos del MEF, se queda con las "
        "entidades registradas en Cusco y deja un parquet listo para Power BI "
        "o para análisis.",
        pasos=_PASOS_MEF, reglas=_REGLAS_MEF,
        produce=[
            ("cusco_ingresos.parquet", "el dato filtrado, con las columnas "
                                       "del MEF más las derivadas"),
            ("LEEME_ingreso.md", "qué mide, cómo se agrega y los números de "
                                 "control de este corte"),
            ("anios/ingreso_<año>.parquet", "un resumen por año ya procesado. "
                                            "Es lo que evita volver a "
                                            "descargar lo que ya se tiene"),
            ("crudos/", "los CSV del MEF. Con varios años se borran tras "
                        "procesarlos: el histórico no entra en disco"),
        ],
        falla=[
            ("«ABORTA: el MEF cambió el esquema»",
             "El CSV trae columnas distintas a las esperadas. Hay que mirar "
             "qué cambió y actualizar la lista en `app/conjuntos.py`. El "
             "mensaje dice exactamente qué falta y qué sobra."),
            ("«ABORTA: cero filas de Cusco»",
             "O la descarga quedó truncada, o el MEF cambió el código de "
             "departamento. Lo primero se arregla volviendo a correr."),
            ("La descarga se queda parada",
             "El servidor del MEF deja de enviar sin cerrar la conexión. El "
             "programa lo detecta a los 30 segundos y reintenta solo, hasta "
             "12 veces seguidas sin avanzar."),
            ("«no se pudo conectar»",
             "El MEF regenera sus archivos de madrugada (01:00–03:00 hora de "
             "Perú) y durante ese rato responden mal. Conviene correrlo "
             "después."),
        ],
        codigo=[
            ("app/flujo.py", "orquesta los cinco pasos"),
            ("app/descargar.py", "la descarga reanudable y los reintentos"),
            ("app/procesar.py", "la lectura del CSV y el filtro de Cusco"),
            ("app/conjuntos.py", "las columnas esperadas y las constantes"),
        ]),

    Metodo(
        "gasto", "Gastos del MEF",
        "Lo mismo que ingresos, pero sobre el archivo de gasto: mucho más "
        "grande (un año son unos 10 GB) y con el detalle hasta proyecto y "
        "partida.",
        pasos=_PASOS_MEF,
        reglas=_REGLAS_MEF + [
            ("El gasto además dice a dónde APUNTA",
             "A diferencia de ingreso, trae `DEPARTAMENTO_META`. Hay gasto "
             "dirigido a Cusco ejecutado desde Lima.",
             "La columna derivada `CUSCO_POR` dice por qué entró cada fila: "
             "`ejecutora`, `meta` o `ambos`."),
        ],
        produce=[
            ("cusco_gastos.parquet", "el dato filtrado"),
            ("LEEME_gasto.md", "qué mide y cómo se agrega"),
            ("anios/gasto_<año>.parquet", "el resumen por año"),
        ],
        falla=[
            ("Se queda sin espacio",
             "El histórico completo son unos 135 GB de CSV. Por eso con "
             "varios años los CSV se borran apenas se procesan y queda solo "
             "el parquet del año. El programa comprueba el disco antes de "
             "empezar."),
            ("Tarda mucho",
             "Es normal: un año son 10 GB. La primera corrida del histórico "
             "puede llevar horas. Se puede cortar y retomar."),
        ],
        codigo=[("app/flujo.py", "el mismo flujo que ingresos"),
                ("app/conjuntos.py", "las 63 columnas del gasto")]),

    Metodo(
        "derivadas", "Tablas derivadas",
        "No descarga nada del MEF: recalcula las tablas de apoyo a partir de "
        "los dos parquet ya generados. Lo único que sale a la red son las "
        "consultas al Banco de Inversiones y, la primera vez, los dos "
        "archivos de población.",
        pasos=[
            ("1 · BANCO DE INVERSIONES",
             "Consulta la ficha de cada proyecto en la consulta pública del "
             "MEF, hasta 4 a la vez. La primera vez son unas 20 000 consultas, "
             "unos 40 minutos; si el servidor empieza a fallar, la app baja "
             "sola el ritmo. Se puede cortar y seguir: cada respuesta "
             "se guarda apenas llega. Las veces siguientes solo pide los "
             "proyectos nuevos. Para volver a consultar los que pueden haber "
             "cambiado (unos 25 minutos) está ACTUALIZAR en la ficha «Banco "
             "de Inversiones» de DATOS."),
            ("2-4 · DIMENSIONES",
             "Años, provincias y distritos distintos que aparecen en ingreso "
             "o gasto. Son tablas de apoyo para que el tablero pueda filtrar."),
            ("5 · PROYECTOS",
             "Un renglón por proyecto y año, con lo que gastó de canon "
             "gasífero y su ficha registral."),
            ("6 · PROYECTOS POR DISTRITO",
             "Los proyectos de canon gasífero de las municipalidades, por "
             "distrito y año, con el tipo de recurso que los pagó."),
            ("7 · PRESUPUESTO MUNICIPAL",
             "El presupuesto completo de cada municipalidad, todos los rubros."),
            ("8 · POBLACIÓN",
             "Descarga, una vez, el tramo 2007-2017 del repositorio del "
             "proyecto y el cuadro 2018-2026 del INEI de gob.pe; comprueba la "
             "huella de cada uno y se queda con los distritos de Cusco. Si "
             "falta un tramo, no la escribe: si corrías todas las tablas, omite "
             "esta y el canon per cápita, dice por qué y termina las demás."),
            ("9 · CANON PER CÁPITA",
             "El canon gasífero que recibió cada municipalidad, entre su "
             "población."),
        ],
        reglas=[
            ("Canon gasífero = rubro 18 + tipos 7, 8, M y N, proyectos que "
             "empiezan en 2",
             "Esta regla no estaba escrita en ningún lado. Se recuperó "
             "probando filtros contra la tabla que ya usaba el tablero, hasta "
             "que cuadrara.",
             "Reproduce el monto de los proyectos en 56 550 de 56 550 casos, "
             "sin una sola diferencia. Los filtros parecidos no pasan del "
             "53 %."),
            ("`TIPO_RECURSO` solo significa algo junto a su `RUBRO`",
             "El mismo código quiere decir cosas distintas según el rubro.",
             "El tipo `'7'` es CANON GASIFERO bajo el rubro 18, pero SEGURO "
             "INTEGRAL DE SALUD bajo el 13. Filtrar por el código suelto "
             "mezcla cosas que no tienen nada que ver."),
            ("«Sin ejecución» es un criterio financiero",
             "Significa que el proyecto no devengó nada ese año, no que esté "
             "declarado paralizado.",
             "Verificado: coincide con la columna de la tabla anterior en "
             "69 029 de 69 029 filas, sin excepciones."),
            ("Solo gobiernos locales en los paneles distritales",
             "Mezclar niveles rompe la comparación entre municipalidades.",
             "El distrito de Wanchaq encabezaría con 746 millones, pero eso "
             "es el Gobierno Regional, que está registrado ahí."),
            ("No se calcula una tasa de ejecución del canon gasífero",
             "El presupuesto del canon se registra sin desagregar y la "
             "ejecución sí se desagrega por subcuenta.",
             "El PIM del gasífero es literalmente cero en los datos: "
             "dividir el devengado entre él daría infinito. Las tasas solo "
             "valen para el rubro 18 completo."),
            ("Canon per cápita: solo dinero municipal, sin saldos de balance",
             "Los saldos de balance son canon de años anteriores que se "
             "vuelve a registrar; y en Wanchaq, Cusco y Santa Ana hay otras "
             "entidades (Gobierno Regional, COPESCO, universidades) que no "
             "son la municipalidad.",
             "Con NIVEL_GOBIERNO M, rubro 18, tipo «CANON GASIFERO» y sin "
             "SALDOS DE BALANCE, 2025 da Cusco 286, Wanchaq 130, Santa Ana "
             "1 687 y Calca 670 soles por persona: los valores esperados."),
            ("Proyectos por distrito: gobiernos locales, por CUI, año y "
             "distrito",
             "Reemplaza a una tabla armada a mano, «Proyectos_Todos (CON "
             "CONTEO EJECUTADO».",
             "Reproduce sus 54 915 filas y su TIPOS_RECURSO; el monto "
             "coincide al céntimo en 54 625 (99,47 %); las 290 restantes "
             "difieren poco, en años que el MEF revisó después."),
            ("La población se cruza por UBIGEO, con la huella verificada",
             "El INEI y el MEF escriben distinto seis nombres, y un archivo "
             "que nadie revisó no debería entrar en silencio.",
             "El cuadro 2018-2026 de gob.pe coincide con la copia anterior "
             "del Observatorio en 1 149 de 1 161 celdas de Cusco; las otras "
             "12 son los cuatro distritos creados en 2021, que la copia ponía "
             "en 0. 2007-2017 no "
             "tiene archivo oficial descargable: 2007-2015 coincide con el "
             "Boletín Especial N° 18 del INEI, 2016 es un promedio "
             "(estimación, solo donde 2015 y 2017 tienen dato) y 2017 viene "
             "de la copia. Si un archivo cambia, "
             "la huella no coincide y la app no lo usa."),
            ("Los ubigeos se rellenan con ceros",
             "`8` + provincia (2 dígitos) + distrito (2 dígitos).",
             "Concatenar sin rellenar da `'811'` en vez de `'80101'`, no "
             "cruza con nada, y lleva a concluir que una tabla no es "
             "reproducible cuando sí lo es. Ya pasó."),
        ],
        produce=[
            ("banco_inversiones.parquet", "la ficha registral de cada proyecto"),
            ("Dim_anio · Dim_provincia · Dim_distrito", "tablas de apoyo"),
            ("ultimos proyectos.parquet", "canon gasífero por proyecto y año"),
            ("proyectos_canon.parquet", "canon gasífero municipal por "
                                        "proyecto, distrito y año"),
            ("panel_municipal.parquet", "el presupuesto municipal completo"),
            ("poblacion_distrital.parquet", "población por distrito, "
                                            "2007-2026"),
            ("canon_per_capita.parquet", "canon municipal por habitante"),
            ("DICCIONARIO.md", "qué es cada tabla y cada campo, para quien "
                               "use estos datos sin abrir el tablero"),
        ],
        falla=[
            ("«Falta generar ingreso y/o gasto»",
             "Las derivadas se calculan a partir de esos dos parquet. Hay que "
             "correr esas pestañas primero."),
            ("«el archivo descargado no es el que se revisó»",
             "El INEI (o el repositorio) publicó otro archivo con la misma "
             "dirección. La app no lo usa a propósito. Hay que revisarlo y, "
             "si está bien, poner su nueva huella en `app/poblacion.py` o en "
             "`app/fuentes.py`."),
            ("El Banco de Inversiones tarda muchísimo",
             "Son 20 000 consultas la primera vez, unos 40 minutos. Si tarda "
             "mucho más, el servidor del MEF está respondiendo mal y la app "
             "bajó el ritmo a propósito. Se corta y se retoma sin perder lo "
             "avanzado."),
            ("Las columnas del Banco salen vacías",
             "No se consultó todavía, o el proyecto no está registrado ahí. "
             "Las otras 13 columnas salen igual del MEF."),
        ],
        codigo=[
            ("app/derivadas.py", "las tablas y sus reglas"),
            ("app/banco.py", "la consulta al Banco de Inversiones"),
            ("app/poblacion.py", "la población del INEI y sus fuentes"),
            ("app/fuentes.py", "las descargas con huella verificada"),
            ("app/documentar.py", "el diccionario de datos"),
            ("app/catalogo.py", "qué es cada fuente, para la pantalla DATOS"),
        ]),
]

POR_CLAVE = {m.clave: m for m in TODOS}
