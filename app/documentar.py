#!/usr/bin/env python3
"""El diccionario de datos: para quien use estas tablas SIN abrir el tablero.

Las mismas tablas alimentan al Power BI y a estudios econométricos. Un
tablero perdona la ambiguedad porque siempre hay alguien al lado para
explicar; una regresion no. Si el investigador cree que MONTO_PIM es el
presupuesto vigente y filtra por un mes, su coeficiente sale mal y nadie se
entera.

Por eso este modulo escribe un DICCIONARIO.md al lado de los parquet, con lo
que hace falta para usarlos sin preguntarle a nadie: unidad de observacion,
universo, definicion de cada columna, y -sobre todo- las trampas.
"""
import datetime, os, sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import conjuntos, version  # noqa: E402

# Lo que vale para TODAS las tablas que salen del MEF. Son las que hacen que
# un modelo salga mal sin dar ningun error.
TRAMPAS = [
    ("«Cusco» es donde esta registrada la unidad ejecutora, no donde ocurre "
     "el gasto",
     "El filtro es `DEPARTAMENTO_EJECUTORA = '08'`, que identifica a la unidad "
     "en el SIAF. La SUNAT tiene una intendencia en Cusco y **no aparece en "
     "estos datos**, porque su presupuesto esta registrado en Lima. Nada de lo "
     "que la SUNAT recauda en Cusco esta aqui. A la inversa, el gasto sí trae "
     "`DEPARTAMENTO_META`, que dice a donde apunta: hay gasto dirigido a Cusco "
     "ejecutado desde Lima."),
    ("`MONTO_PIM` es el AJUSTE del mes, no el presupuesto vigente",
     "Es la trampa mas cara. El PIM vigente es la **suma de todos los meses**, "
     "no el valor del ultimo. Hay meses con PIM **negativo** (anulaciones "
     "presupuestales): no son errores. Si se filtra por un mes, `MONTO_PIM` "
     "devuelve el ajuste de ese mes, no el presupuesto. Para el presupuesto "
     "vigente a un mes dado esta la columna derivada `MONTO_PIM_VIGENTE`."),
    ("El MEF revisa meses ya cerrados",
     "Una serie bajada en marzo no es identica a la misma serie bajada en "
     "junio: el MEF corrige hacia atras. Las diferencias observadas son de "
     "centesimas de punto, pero existen. **Para que un resultado sea "
     "reproducible hay que citar la fecha de corte**, que esta en la columna "
     "`FECHA_CORTE` y en los metadatos del parquet."),
    ("No existe una tasa de ejecucion del canon gasifero",
     "El presupuesto del canon se registra SIN desagregar (`TIPO_RECURSO='0'`, "
     "«CANON») y la ejecucion SI se desagrega por subcuenta. Dividir el "
     "devengado gasifero entre su PIM da una division por cero. Las tasas de "
     "ejecucion solo son validas para el rubro 18 completo."),
    ("La serie empieza en 2009",
     "El MEF publica desde 2004, pero 2004-2008 usan el clasificador "
     "presupuestario anterior a la reforma de 2009: 54 columnas en vez de 63, "
     "sin `PRODUCTO_PROYECTO`, que es donde vive el codigo de proyecto. Esos "
     "anios **no estan** en estas tablas."),
    ("Los codigos son texto a proposito",
     "`'08'` tiene que seguir siendo `'08'`. Si al cargar se convierten a "
     "numero pierden el cero y dejan de cruzar. Es un error que ya aparecio "
     "dos veces en este proyecto: el mismo archivo puede traer `'01'` y `'1'` "
     "para la misma provincia segun el anio."),
]

# Unidad de observacion, universo, columnas y cuidados de cada tabla derivada.
TABLAS = {
    "panel_distrital": {
        "titulo": "Canon por distrito y anio",
        "unidad": "un distrito y un anio",
        "universo": "Solo **gobiernos locales** (`NIVEL_GOBIERNO='M'`) de los "
                    "116 distritos de Cusco, rubro 18 (canon, sobrecanon, "
                    "regalias y participaciones), 2009-2026.",
        "columnas": [
            ("ANIO", "entero", "anio de ejecucion (`ANO_EJE`)"),
            ("PROVINCIA", "texto", "provincia de la unidad ejecutora"),
            ("DISTRITO", "texto", "distrito de la unidad ejecutora"),
            ("PIM", "soles", "presupuesto del rubro 18 completo, suma de los "
                             "ajustes de los 12 meses"),
            ("DEVENGADO", "soles", "devengado del rubro 18 completo"),
            ("PCT_EJECUTADO", "porcentaje", "`DEVENGADO / PIM × 100`; nulo si "
                                            "el PIM es cero"),
            ("DEVENGADO_GASIFERO", "soles", "devengado solo de canon gasifero "
                                            "(`TIPO_RECURSO` en 7, 8, M, N)"),
            ("DEVENGADO_DICIEMBRE", "soles", "devengado del mes 12"),
            ("PCT_DICIEMBRE", "porcentaje", "parte del gasto anual hecha en "
                                            "diciembre. Un anio parejo daria "
                                            "**8,3 %** (1/12); la mediana "
                                            "observada es 14 %"),
            ("PROYECTOS", "conteo", "codigos de proyecto distintos con "
                                    "presupuesto ese anio"),
            ("PROYECTOS_SIN_EJECUCION", "conteo", "de esos, los que devengaron "
                                                  "cero o menos"),
            ("PCT_SIN_EJECUCION", "porcentaje", "proporcion de los anteriores"),
        ],
        "cuidado": [
            "`PIM` y `PCT_EJECUTADO` son del **rubro 18 completo**, no del "
            "gasifero, por la razon de la trampa 4. `DEVENGADO_GASIFERO` esta "
            "aparte justamente por eso: no es comparable contra `PIM`.",
            "No mezclar con niveles de gobierno regional o nacional. El "
            "distrito de Wanchaq aparece primero en el gasto total de Cusco "
            "porque ahi esta registrado el Gobierno Regional, no por ser una "
            "municipalidad grande.",
            "Las tres medidas -ejecucion, concentracion en diciembre y "
            "proyectos sin ejecucion- tienen correlaciones entre -0,16 y "
            "+0,10: **miden cosas distintas**, no son sustitutas.",
        ],
    },
    "panel_municipal": {
        "titulo": "Presupuesto municipal por distrito y anio",
        "unidad": "un distrito y un anio",
        "universo": "Solo gobiernos locales, **todos los rubros** (no solo el "
                    "canon), 2009-2026.",
        "columnas": [
            ("UBIGEO", "texto", "`8` + provincia (2 digitos) + distrito "
                                "(2 digitos). Cinco caracteres, sin el cero "
                                "inicial del departamento"),
            ("ANIO", "entero", "anio de ejecucion"),
            ("PROVINCIA", "texto", "nombre de la provincia"),
            ("DISTRITO", "texto", "nombre del distrito"),
            ("PIA", "soles", "presupuesto institucional de apertura"),
            ("PIM", "soles", "presupuesto modificado, suma de los ajustes"),
            ("DEVENGADO", "soles", "devengado del anio"),
            ("PCT_EJECUCION", "porcentaje", "`DEVENGADO / PIM × 100`"),
        ],
        "cuidado": [
            "No confundir con `panel_distrital`: aquella mira **solo el "
            "canon**; esta, el presupuesto municipal **completo**.",
            "El `UBIGEO` es el identificador fiable para cruzar; los nombres "
            "de distrito tienen variantes (`CUSCO` / `CUZCO`, con tilde y sin "
            "ella).",
        ],
    },
    "poblacion_distrital": {
        "titulo": "Poblacion por distrito y anio",
        "unidad": "un distrito y un anio",
        "universo": "116 distritos de Cusco, 2007-2026. Proyecciones del INEI, "
                    "no conteos censales.",
        "columnas": [
            ("ANIO", "entero", "anio de la proyeccion"),
            ("PROVINCIA", "texto", "provincia"),
            ("DISTRITO", "texto", "distrito"),
            ("POBLACION", "personas", "poblacion proyectada"),
            ("UBIGEO", "texto", "codigo de ubigeo, si el origen lo trae"),
        ],
        "cuidado": [
            "Son **proyecciones**, no censo. Para 2007 dan 1 247 503 "
            "habitantes en Cusco y el censo de ese anio conto 1 171 403. "
            "Para analisis que exijan conteo real hay que ir al censo.",
            "Ocho distritos figuran con poblacion **cero** en los anios "
            "previos a su creacion (Megantoni, Inkawasi, Villa Kintiarina, "
            "Villa Virgen, Kumpirushiato, Cielo Punco, Manitea, Ashaninka). "
            "Es correcto: no existian. **Tratarlos como cero en una media "
            "los contamina**; conviene excluirlos de esos anios.",
            "Esta tabla se queda solo con las filas `TIPO='DISTRITO'` del "
            "origen. Las de `PROVINCIA` se descartan porque, al cruzarse por "
            "nombre, inflaban a los 8 distritos que se llaman igual que su "
            "provincia.",
        ],
    },
    "ultimos proyectos": {
        "titulo": "Proyectos de canon gasifero",
        "unidad": "un proyecto, anio, ejecutora y funcion",
        "universo": "Canon gasifero (rubro 18 con `TIPO_RECURSO` en 7, 8, M, "
                    "N), solo codigos de proyecto (los que empiezan en 2).",
        "columnas": [
            ("ANIO", "entero", "anio de ejecucion"),
            ("CUI", "texto", "codigo unico de inversion"),
            ("NOMBRE_PROYECTO", "texto", "nombre segun el MEF"),
            ("PROVINCIA / DISTRITO", "texto", "de la unidad ejecutora"),
            ("NIVEL_GOBIERNO", "texto", "nacional, regional o local"),
            ("EJECUTORA", "texto", "nombre de la unidad ejecutora"),
            ("FUNCION", "texto", "funcion presupuestal"),
            ("MONTO_TOTAL", "soles", "devengado de canon gasifero del proyecto "
                                     "ese anio"),
            ("ESTADO_EJECUCION", "texto", "`CON EJECUCIÓN` si "
                                          "`MONTO_TOTAL > 0`, si no "
                                          "`SIN EJECUCIÓN`"),
            ("ESTADO, SITUACION, TIPO_FORMATO, COSTO_VIABLE, "
             "COSTO_ACTUALIZADO, NOMBRE_PROYECTO_BI, REGISTRO_CIERRE",
             "varios", "del Banco de Inversiones; **vacias** si no se consulto"),
        ],
        "cuidado": [
            "`ESTADO_EJECUCION` es un criterio **financiero**, no registral: "
            "«sin ejecucion» significa que no devengo nada ese anio, no que "
            "el portal lo declare paralizado.",
            "Un proyecto aparece **una vez por anio** en que tuvo movimiento. "
            "Para el acumulado hay que sumar sus anios.",
            "Las filas con `MONTO_TOTAL` negativo son anulaciones y caen del "
            "lado «sin ejecucion» por el `> 0`.",
        ],
    },
    "banco_inversiones": {
        "titulo": "Banco de Inversiones del MEF",
        "unidad": "un codigo unico de inversion (CUI)",
        "universo": "Los CUI de proyecto que aparecen en el gasto de Cusco.",
        "columnas": [
            ("CUI", "texto", "codigo unico de inversion"),
            ("ESTADO", "texto", "ACTIVO, CERRADO, NO REGISTRADO, ..."),
            ("NOMBRE", "texto", "nombre en el Banco de Inversiones"),
            ("TIPO_FORMATO", "texto", "PROYECTO, IOARR, PROGRAMA DE INVERSION"),
            ("SITUACION", "texto", "VIABLE, APROBADO, EN FORMULACION, ..."),
            ("COSTO_VIABLE", "soles", "monto declarado viable"),
            ("COSTO_ACTUALIZADO", "soles", "monto actualizado"),
        ],
        "cuidado": [
            "`ESTADO = 'NO REGISTRADO'` significa que ese CUI **no esta en el "
            "Banco de Inversiones**, no que el proyecto no exista. Suele pasar "
            "con codigos de la epoca del SNIP.",
            "`FASE_EJECUCION` y `REGISTRO_CIERRE` llegan vacias: no vienen en "
            "la consulta publica por codigo.",
        ],
    },
    "Dim_anio / Dim_provincia / Dim_distrito": {
        "titulo": "Tablas de dimension",
        "unidad": "un valor distinto",
        "universo": "Los valores presentes en ingreso o gasto de Cusco.",
        "columnas": [("ANIO / PROVINCIA / DISTRITO", "entero o texto",
                      "valor unico, ordenado")],
        "cuidado": [
            "Son de **apoyo para el tablero**, no universos oficiales. "
            "`Dim_distrito` lista los distritos **con unidad ejecutora**, que "
            "pueden ser menos que los distritos existentes.",
        ],
    },
    "CUI_Coincidentes": {
        "titulo": "Proyectos presentes en el MEF y en el Banco",
        "unidad": "un CUI",
        "universo": "Interseccion de los CUI del gasto con los del Banco.",
        "columnas": [("PRODUCTO_PROYECTO", "texto", "codigo unico")],
        "cuidado": ["Depende de que el archivo del Banco este al dia: si se "
                    "consulto hace meses, la interseccion queda corta."],
    },
}


def _cabecera(carpeta, info=None):
    hoy = datetime.date.today().isoformat()
    L = [
        "# Diccionario de datos",
        "",
        f"Carpeta: `{carpeta}`",
        f"Generado: {hoy} · {version.NOMBRE} {version.VERSION}",
        "",
        "Estas tablas alimentan un tablero de Power BI **y** estan pensadas "
        "para usarse en investigacion: estudios econometricos, informes, "
        "trabajos academicos. Este documento es lo que hace falta para usarlas "
        "sin preguntarle a nadie.",
        "",
        "> **Se reescribe en cada corrida. No editar a mano.**",
        "",
        "## Como citar",
        "",
        "> Ministerio de Economia y Finanzas del Peru, Consulta Amigable / "
        "Datos Abiertos. Procesado por la Camara de Comercio del Cusco con "
        f"{version.NOMBRE} {version.VERSION}. Fecha de corte del MEF: ver "
        "`FECHA_CORTE` en cada tabla.",
        "",
        "La fecha de corte importa: el MEF corrige meses ya cerrados, asi que "
        "**dos descargas en fechas distintas no dan exactamente lo mismo**. "
        "Sin esa fecha un resultado no es reproducible.",
        "",
        "## Antes de modelar: seis trampas",
        "",
        "Ninguna de estas da error. Todas cambian los resultados.",
        "",
    ]
    for i, (titulo, cuerpo) in enumerate(TRAMPAS, 1):
        L += [f"### {i}. {titulo}", "", cuerpo, ""]
    return L


def _tabla(nombre, d, filas=None):
    L = [f"## `{nombre}`", "", f"**{d['titulo']}**", ""]
    if filas is not None:
        L.append(f"- Filas: {filas:,}".replace(",", " "))
    L += [
        f"- Unidad de observacion: {d['unidad']}",
        f"- Universo: {d['universo']}",
        "",
        "| Columna | Unidad | Definicion |",
        "|---|---|---|",
    ]
    for col, uni, desc in d["columnas"]:
        L.append(f"| `{col}` | {uni} | {desc} |")
    if d.get("cuidado"):
        L += ["", "**Cuidado:**", ""]
        L += [f"- {c}" for c in d["cuidado"]]
    L.append("")
    return L


def escribir(carpeta, generadas=None, avisar=print):
    """Escribe DICCIONARIO.md en la carpeta de salida.

    `generadas`: dict {nombre: filas} de lo que se acaba de producir, para
    anotar el tamano. Lo que no se haya generado igual se documenta: sirve
    saber que existe y por que falta.
    """
    avisar = avisar or (lambda *_: None)
    generadas = generadas or {}
    L = _cabecera(carpeta)
    L += ["---", "", "# Las tablas", ""]
    for nombre, d in TABLAS.items():
        L += _tabla(nombre, d, generadas.get(nombre))
    L += [
        "---",
        "",
        "## Las tablas de origen",
        "",
        "`cusco_ingresos.parquet` y `cusco_gastos.parquet` son el dato del MEF "
        "filtrado a Cusco, sin agregar. Cada uno lleva su propio `LEEME_*.md` "
        "al lado, con el detalle de sus columnas y los numeros de control del "
        "corte.",
        "",
        "Conservan los nombres de columna del MEF, mas estas derivadas:",
        "",
        "| Columna | Que es |",
        "|---|---|",
        "| `MONTO_PIM_VIGENTE` | Acumulado de `MONTO_PIM` dentro de la "
        "partida hasta ese mes. El del ultimo mes es el PIM vigente. |",
        "| `FECHA` | Primer dia del mes, para tablas de calendario. |",
        "| `FECHA_CORTE` | Cuando publico el MEF este corte. |",
        "| `ARCHIVO_ORIGEN` | De que archivo del MEF salio la fila. |",
        "| `CUSCO_POR` | Solo en gasto: `ejecutora`, `meta` o `ambos`. |",
        "",
        "## Lo que estas tablas NO pueden responder",
        "",
        "- **Empleo por distrito.** Ninguna fuente peruana lo publica entre "
        "censos. La ENAHO es representativa a nivel de region; expandirla a "
        "distritos produce conteos que superan a la poblacion. Para empleo "
        "distrital hay que ir al censo (2007, 2017, 2025).",
        "- **Transparencia municipal.** El MEF registra lo que se gasto, no "
        "si la municipalidad lo divulgo. El registro en el SIAF es "
        "obligatorio: una entidad aparece aqui aunque no publique nada.",
        "- **Donde ocurrio la actividad economica.** Ver la trampa 1.",
        "",
    ]
    ruta = os.path.join(carpeta, "DICCIONARIO.md")
    os.makedirs(carpeta, exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    avisar(f"     diccionario de datos: {ruta}")
    return ruta


if __name__ == "__main__":
    print(escribir(sys.argv[1] if len(sys.argv) > 1 else "."))
