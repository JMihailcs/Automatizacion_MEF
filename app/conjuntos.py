#!/usr/bin/env python3
"""Los dos conjuntos del MEF: ingreso y gasto. Miden cosas distintas.

Todo lo que cambia entre uno y otro vive aca; el resto del codigo recibe un
Conjunto y no sabe cual es. Las diferencias NO son cosmeticas, y cada una
esta medida contra el archivo real (2026-11-24):

  columnas      ingreso 36, gasto 63
  ano y mes     ingreso ANO_DOC/MES_DOC, gasto ANO_EJE/MES_EJE
  mes apertura  ingreso 1 (enero), gasto 0   <-- aplicar la regla de ingreso
                a gasto da CERO: el PIA del gasto esta en un mes cero que en
                ingreso no existe
  montos        ingreso 3, gasto 7 (certificado, comprometido, devengado...)
  donde ocurre  ingreso solo tiene DEPARTAMENTO_EJECUTORA (donde esta
                registrada la unidad). Gasto ademas tiene DEPARTAMENTO_META,
                que dice a que departamento APUNTA el gasto, y difieren en el
                9,5 % de las filas. Hay gasto en Cusco ejecutado desde Lima
                (Autoridad Nacional del Agua, SERNANP, MIDIS): filtrar gasto
                solo por ejecutora lo dejaria afuera.
  tamanio       ingreso 390 MB, gasto 9,4 GB

ADVERTENCIA: las reglas de agregacion de gasto estan medidas sobre 13.556
filas de muestra, no sobre el archivo entero. Para ingreso estan verificadas
sobre las 796.409 filas (ver diagnostico/d2_resultado.txt). Hasta correr el
equivalente para gasto, tratar sus cifras como preliminares.
"""

DEPTO_CUSCO = "08"

# --- Canon gasifero -------------------------------------------------------
# Recuperado de los parquet del tablero el 2026-12-17, no documentado en
# ninguna parte. Reproduce la tabla 'ultimos proyectos' en 56.550 de 56.550
# claves (anio, proyecto) sin una sola diferencia. Ver PLAN.md seccion 14.1.
#
# OJO: TIPO_RECURSO solo significa algo JUNTO A su RUBRO. El '7' es CANON
# GASIFERO bajo el rubro 18, pero SEGURO INTEGRAL DE SALUD bajo otro. Hay que
# filtrar por los dos a la vez, nunca por el codigo suelto.
RUBRO_CANON = 18                              # CANON Y SOBRECANON, REGALIAS...
TIPO_RECURSO_GASIFERO = ("7", "8", "M", "N")  # los cuatro que nombran GASIFERO

# En PRODUCTO_PROYECTO, los codigos que empiezan en 2 son proyectos de
# inversion; los que empiezan en 1 o 3 son productos y acciones comunes.
PREFIJO_PROYECTO = "2"


def es_canon_gasifero(rubro, tipo_recurso):
    """True si la fila corresponde a canon gasifero.

    `rubro` puede venir como texto o entero segun quien haya leido el CSV.
    """
    return int(rubro) == RUBRO_CANON and tipo_recurso in TIPO_RECURSO_GASIFERO

# El MEF publica desde 2009. Verificado el 2026-12-07: el esquema es IDENTICO
# en los 18 anios, tanto en ingreso (36 columnas) como en gasto (63).
ANIO_INICIAL = 2009


class Conjunto:
    def __init__(self, clave, titulo, subtitulo, patrones, columnas, col_ano,
                 col_mes, montos, principal, etiqueta_principal, mes_apertura,
                 cols_depto, parquet, mb_por_anio):
        self.clave = clave
        self.titulo = titulo                    # el titular de la ventana
        self.subtitulo = subtitulo
        self.patrones = patrones                # como se llama el archivo segun el anio
        self.columnas = columnas
        self.col_ano = col_ano
        self.col_mes = col_mes
        self.montos = montos
        self.principal = principal              # el monto que encabeza
        self.etiqueta_principal = etiqueta_principal
        self.mes_apertura = mes_apertura        # donde vive MONTO_PIA
        self.cols_depto = cols_depto            # basta que UNA sea Cusco
        self.parquet = parquet
        self.mb_por_anio = mb_por_anio          # medido, para estimar la descarga

    def candidatos(self, anio):
        """Nombres posibles del archivo de ese anio, en orden de preferencia.

        Medido el 2026-12-07: 2009-2023 usan "<anio>-<Tipo>.csv", 2024 usa
        "-Mensual" y 2025-2026 usan "-Diario". No hay una regla fija, asi que
        se prueban los tres y gana el primero que exista.
        """
        return [p.format(anio=anio) for p in self.patrones]

    def indice(self, nombre):
        return self.columnas.index(nombre)

    @property
    def idx_depto(self):
        return [self.indice(c) for c in self.cols_depto]

    @property
    def idx_montos(self):
        return [self.indice(m) for m in self.montos]

    @property
    def clave_natural(self):
        """Columnas que identifican una partida: todo menos ano, mes y montos."""
        fuera = {self.col_ano, self.col_mes, *self.montos}
        return [c for c in self.columnas if c not in fuera]


COLUMNAS_INGRESO = [
    "ANO_DOC", "MES_DOC", "NIVEL_GOBIERNO", "NIVEL_GOBIERNO_NOMBRE",
    "SECTOR", "SECTOR_NOMBRE", "PLIEGO", "PLIEGO_NOMBRE", "SEC_EJEC",
    "EJECUTORA", "EJECUTORA_NOMBRE", "DEPARTAMENTO_EJECUTORA",
    "DEPARTAMENTO_EJECUTORA_NOMBRE", "PROVINCIA_EJECUTORA",
    "PROVINCIA_EJECUTORA_NOMBRE", "DISTRITO_EJECUTORA",
    "DISTRITO_EJECUTORA_NOMBRE", "FUENTE_FINANCIAMIENTO",
    "FUENTE_FINANCIAMIENTO_NOMBRE", "RUBRO", "RUBRO_NOMBRE", "TIPO_RECURSO",
    "TIPO_RECURSO_NOMBRE", "GENERICA", "GENERICA_NOMBRE", "SUBGENERICA",
    "SUBGENERICA_NOMBRE", "SUBGENERICA_DET", "SUBGENERICA_DET_NOMBRE",
    "ESPECIFICA", "ESPECIFICA_NOMBRE", "ESPECIFICA_DET",
    "ESPECIFICA_DET_NOMBRE", "MONTO_PIA", "MONTO_PIM", "MONTO_RECAUDADO",
]

COLUMNAS_GASTO = [
    "ANO_EJE", "MES_EJE", "NIVEL_GOBIERNO", "NIVEL_GOBIERNO_NOMBRE",
    "SECTOR", "SECTOR_NOMBRE", "PLIEGO", "PLIEGO_NOMBRE", "SEC_EJEC",
    "EJECUTORA", "EJECUTORA_NOMBRE", "DEPARTAMENTO_EJECUTORA",
    "DEPARTAMENTO_EJECUTORA_NOMBRE", "PROVINCIA_EJECUTORA",
    "PROVINCIA_EJECUTORA_NOMBRE", "DISTRITO_EJECUTORA",
    "DISTRITO_EJECUTORA_NOMBRE", "SEC_FUNC", "PROGRAMA_PPTO",
    "PROGRAMA_PPTO_NOMBRE", "TIPO_ACT_PROY", "TIPO_ACT_PROY_NOMBRE",
    "PRODUCTO_PROYECTO", "PRODUCTO_PROYECTO_NOMBRE",
    "ACTIVIDAD_ACCION_OBRA", "ACTIVIDAD_ACCION_OBRA_NOMBRE", "FUNCION",
    "FUNCION_NOMBRE", "DIVISION_FUNCIONAL", "DIVISION_FUNCIONAL_NOMBRE",
    "GRUPO_FUNCIONAL", "GRUPO_FUNCIONAL_NOMBRE", "META", "FINALIDAD",
    "META_NOMBRE", "DEPARTAMENTO_META", "DEPARTAMENTO_META_NOMBRE",
    "FUENTE_FINANCIAMIENTO", "FUENTE_FINANCIAMIENTO_NOMBRE", "RUBRO",
    "RUBRO_NOMBRE", "TIPO_RECURSO", "TIPO_RECURSO_NOMBRE",
    "CATEGORIA_GASTO", "CATEGORIA_GASTO_NOMBRE", "TIPO_TRANSACCION",
    "GENERICA", "GENERICA_NOMBRE", "SUBGENERICA", "SUBGENERICA_NOMBRE",
    "SUBGENERICA_DET", "SUBGENERICA_DET_NOMBRE", "ESPECIFICA",
    "ESPECIFICA_NOMBRE", "ESPECIFICA_DET", "ESPECIFICA_DET_NOMBRE",
    "MONTO_PIA", "MONTO_PIM", "MONTO_CERTIFICADO",
    "MONTO_COMPROMETIDO_ANUAL", "MONTO_COMPROMETIDO", "MONTO_DEVENGADO",
    "MONTO_GIRADO"
]

INGRESO = Conjunto(
    clave="ingreso",
    titulo="INGRESOS PÚBLICOS\nDE CUSCO",
    subtitulo="Unidades ejecutoras registradas en Cusco. No incluye lo que "
              "SUNAT recauda en Cusco.",
    patrones=["{anio}-Ingreso-Diario.csv", "{anio}-Ingreso-Mensual.csv",
              "{anio}-Ingreso.csv"],
    columnas=COLUMNAS_INGRESO,
    col_ano="ANO_DOC", col_mes="MES_DOC",
    montos=["MONTO_PIA", "MONTO_PIM", "MONTO_RECAUDADO"],
    principal="MONTO_RECAUDADO", etiqueta_principal="Recaudado",
    mes_apertura=1,
    cols_depto=["DEPARTAMENTO_EJECUTORA"],
    parquet="cusco_ingresos.parquet",
    mb_por_anio=410,      # medido 2026-12-07: 7,4 GB entre 18 anios
)

GASTO = Conjunto(
    clave="gasto",
    titulo="GASTO PÚBLICO\nEN CUSCO",
    subtitulo="Gasto de las unidades ejecutoras registradas en Cusco, igual "
              "que ingresos.",
    patrones=["{anio}-Gasto-Diario.csv", "{anio}-Gasto-Mensual.csv",
              "{anio}-Gasto.csv"],
    columnas=COLUMNAS_GASTO,
    col_ano="ANO_EJE", col_mes="MES_EJE",
    montos=["MONTO_PIA", "MONTO_PIM", "MONTO_CERTIFICADO",
            "MONTO_COMPROMETIDO_ANUAL", "MONTO_COMPROMETIDO",
            "MONTO_DEVENGADO", "MONTO_GIRADO"],
    principal="MONTO_DEVENGADO", etiqueta_principal="Devengado",
    mes_apertura=0,
    # Decidido: igual que ingreso, solo por la ejecutora. DEPARTAMENTO_META
    # igual viaja al parquet como una columna mas, asi que el tablero puede
    # ver a que departamento apunta cada gasto; lo que queda fuera del corte
    # es el gasto dirigido a Cusco ejecutado por entidades de otro
    # departamento (ANA, SERNANP, MIDIS). Ver PLAN.md §12.
    cols_depto=["DEPARTAMENTO_EJECUTORA"],
    parquet="cusco_gastos.parquet",
    mb_por_anio=7500,     # medido 2026-12-07: 135 GB entre 18 anios
)

TODOS = {c.clave: c for c in (INGRESO, GASTO)}
POR_DEFECTO = INGRESO
