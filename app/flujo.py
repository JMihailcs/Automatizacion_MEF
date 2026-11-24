#!/usr/bin/env python3
"""Orquesta el flujo completo: bajar -> filtrar Cusco -> parquet -> registro.

Lo llama la interfaz (app/interfaz.py) al apretar el boton, y tambien se puede
correr solo, sin ventana, que es lo que hara una tarea programada:

  python app/flujo.py                          usa la ruta de config.json
  python app/flujo.py --parquet D:\\BI\\cusco.parquet
  python app/flujo.py --anio 2025
"""
import json, os, sys, traceback

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import descargar, registro, rutas, tema  # noqa: E402

# Instalada, la app vive en Archivos de programa y NO puede escribir ahi.
# rutas.py decide donde va cada cosa segun ese caso. Ver su docstring.
# Los cinco pasos, en el orden en que ocurren. La interfaz los dibuja como un
# grafo y los va encendiendo; el nombre corto es lo que se ve bajo cada nodo.
PASOS = [
    ("CONSULTAR",  "qué publicó el MEF"),
    ("DESCARGAR",  "el archivo del año"),
    ("FILTRAR",    "Cusco, código 08"),
    ("COMPARAR",   "contra el corte anterior"),
    ("PUBLICAR",   "el .parquet de Power BI"),
]

CONFIG = rutas.ruta_config()
PARQUET_POR_DEFECTO = rutas.parquet_por_defecto()
CRUDOS = rutas.carpeta_crudos()
REGISTRO = rutas.ruta_registro()


def leer_config():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    cfg.setdefault("parquet", PARQUET_POR_DEFECTO)
    return cfg


def guardar_config(cfg):
    os.makedirs(os.path.dirname(CONFIG) or ".", exist_ok=True)
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def _diccionario(destino, info, resumen):
    """D6: las reglas de agregacion, al lado del parquet y no en la cabeza de nadie."""
    ruta = os.path.join(os.path.dirname(destino) or ".", "LEEME_diccionario.md")
    pm = resumen["por_mes"]
    lineas = [
        "# Qué hay en este .parquet",
        "",
        "Generado automáticamente. **No editar a mano**: se reescribe en cada corrida.",
        "",
        f"- Archivo del MEF: `{info.get('nombre','')}`",
        f"- Corte del MEF: {info.get('modificado','')}",
        f"- Filas: {resumen['filas']:,} (solo Cusco)",
        f"- Meses con dato: 1 a {resumen['mes_max']}",
        "",
        "## Qué mide, con precisión",
        "",
        "**Ingresos de unidades ejecutoras registradas en Cusco.** No es «ingresos",
        "de Cusco» y tampoco «entidades con sede en Cusco»: la SUNAT tiene sede en",
        "Cusco y no aparece acá, porque su presupuesto está registrado en Lima.",
        "Nada de lo que SUNAT recauda *en* Cusco está en este archivo.",
        "",
        "El nivel nacional de Cusco son, casi en su totalidad, las universidades",
        "públicas que reciben canon por ley. Usa `NIVEL_GOBIERNO_NOMBRE` y",
        "`RUBRO_NOMBRE` para separar lo transferido de lo recaudado localmente.",
        "",
        "## Las tres reglas de agregación",
        "",
        "| Columna | Qué es | Cómo se agrega |",
        "|---|---|---|",
        "| `MONTO_PIA` | Presupuesto de apertura. Solo existe en enero | sumar (los demás meses son 0) |",
        "| `MONTO_PIM` | **El ajuste hecho ese mes**, NO el presupuesto vigente | sumar TODOS los meses |",
        "| `MONTO_RECAUDADO` | Flujo del mes | sumar |",
        "",
        "`MONTO_PIM` tiene meses **negativos** (anulaciones presupuestales): es un",
        "ajuste, no un saldo. El PIM vigente es la suma de todos los ajustes.",
        "",
        "**Si filtras por un mes, `MONTO_PIM` te da el ajuste de ese mes, no el",
        "presupuesto.** Para el presupuesto vigente a un mes dado usá la columna",
        "derivada `MONTO_PIM_VIGENTE`.",
        "",
        "## Columnas derivadas (no vienen del MEF)",
        "",
        "| Columna | Qué es |",
        "|---|---|",
        "| `MONTO_PIM_VIGENTE` | Acumulado de `MONTO_PIM` dentro de la partida, hasta ese mes. El del último mes es el PIM vigente. |",
        "| `FECHA` | Primer día del mes. Para la tabla de calendario de Power BI. |",
        "| `FECHA_CORTE` | Cuándo publicó el MEF este corte. |",
        "| `ARCHIVO_ORIGEN` | De qué archivo del MEF salió. |",
        "",
        "Los códigos (`DEPARTAMENTO_EJECUTORA`, `RUBRO`, `SEC_EJEC`, ...) son **texto**",
        "a propósito: `'08'` tiene que seguir siendo `'08'`. Si Power BI los convierte",
        "a número pierden el cero y dejan de cruzar.",
        "",
        "## Números de control de este corte",
        "",
        "El tablero tiene que reproducir estos tres. Si no, algo se agregó mal:",
        "",
        "```",
        f"  PIA                          {resumen['pia']:>18,.0f}",
        f"  PIM VIGENTE (suma de todos)  {resumen['pim_vigente']:>18,.0f}   <-- este es el PIM",
        f"  RECAUDADO acumulado          {resumen['recaudado']:>18,.0f}",
        "```",
        "",
        "Por mes:",
        "",
        "| Mes | Filas | PIA | PIM (ajuste del mes) | Recaudado |",
        "|---:|---:|---:|---:|---:|",
    ]
    for mes, v in pm.items():
        lineas.append(f"| {mes} | {v[0]:,} | {v[1]:,.0f} | {v[2]:,.0f} | {v[3]:,.0f} |")
    lineas += ["",
               "> El recaudado supera al PIM vigente (113 % en 2026). No es un error de",
               "> agregación: se concentra en las universidades y en el canon, y la causa",
               "> probable es desfase presupuestal. Está sin confirmar — ver PLAN.md §4.",
               ""]
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas))
    return ruta


def correr(destino_parquet=None, avisar=print, progreso=None, anio=None,
           paso=None):
    """El flujo entero. Devuelve el resumen; levanta excepcion si algo falla.

    paso(numero, estado, detalle) se llama al entrar y al salir de cada uno de
    los cinco PASOS. estado es "curso", "hecho" o "salteado". Sirve para que la
    interfaz dibuje el avance; si no se pasa, no cambia nada.
    """
    import procesar  # se importa aca para que la interfaz arranque sin pyarrow

    def marcar(n, estado, detalle=""):
        if paso:
            paso(n, estado, detalle)

    rutas.asegurar()
    destino_parquet = destino_parquet or leer_config()["parquet"]

    # --- 1. consultar ---------------------------------------------------
    marcar(1, "curso")
    avisar("1/5  Consultando qué publicó el MEF...")
    info = descargar.archivo_vigente(anio, avisar)
    destino_csv = os.path.join(CRUDOS, info["nombre"])
    avisar(f"MEF publica {info['nombre']}: {info['bytes']:,} bytes, "
           f"modificado {info['modificado']}.")
    marcar(1, "hecho", f"{tema.miles(info['bytes']/1e6)} MB · {info['modificado'][:16]}")

    # --- 2. descargar ---------------------------------------------------
    marcar(2, "curso")
    avisar("")
    avisar("2/5  Descargando el archivo del MEF...")
    al_dia = descargar.ya_esta_al_dia(destino_csv, info)
    info["desde_cache"] = al_dia
    if al_dia:
        avisar("el archivo local ya es ese mismo corte: no hace falta descargar.")
        marcar(2, "salteado", "ya estaba descargado")
    else:
        descargar.bajar(info, destino_csv, avisar=avisar, progreso=progreso)
        marcar(2, "hecho", f"{tema.miles(info['bytes']/1e6)} MB verificados")
    info["ruta"] = destino_csv

    # --- 3. filtrar -----------------------------------------------------
    marcar(3, "curso")
    avisar("")
    avisar("3/5  Filtrando Cusco (código 08) del CSV completo...")
    filas, lectura = procesar.leer_cusco(info["ruta"], avisar=avisar)
    avisar(f"     {lectura['filas_csv']:,} filas en el archivo, "
           f"{lectura['filas_cusco']:,} de Cusco "
           f"({100*lectura['filas_cusco']/max(lectura['filas_csv'],1):.2f} %).")
    tabla = procesar.armar_tabla(filas, info)
    resumen = procesar.resumir(tabla)
    resumen.update(lectura)
    resumen["corte"] = info.get("modificado", "")
    resumen["archivo"] = info.get("nombre", "")
    resumen["desde_cache"] = info.get("desde_cache", False)
    marcar(3, "hecho", f"{tema.miles(resumen['filas'])} filas · "
                       f"meses 1 a {resumen['mes_max']}")

    # --- 4. comparar ----------------------------------------------------
    marcar(4, "curso")
    avisar("")
    avisar("4/5  Comparando contra el corte anterior...")
    avisos = registro.revisiones(REGISTRO, resumen)
    for a in avisos:
        avisar("     " + a)
    if not avisos:
        avisar("     sin revisiones hacia atrás: los meses cerrados no cambiaron.")
    resumen["avisos"] = avisos
    marcar(4, "hecho",
           f"{len(avisos)-1} mes(es) revisados" if avisos else "sin revisiones")

    # --- 5. publicar ----------------------------------------------------
    marcar(5, "curso")
    avisar("")
    avisar("5/5  Escribiendo el parquet (reemplazo atómico)...")
    procesar.escribir(tabla, destino_parquet, avisar=avisar)
    dicc = _diccionario(destino_parquet, info, resumen)
    registro.anexar(REGISTRO, info, resumen)
    avisar(f"     diccionario: {dicc}")
    avisar(f"     registro de cortes: {REGISTRO}")
    resumen["parquet"] = destino_parquet
    marcar(5, "hecho", os.path.basename(destino_parquet))
    return resumen


def _cli():
    destino = anio = None
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == "--parquet" and i + 1 < len(args):
            destino = args[i + 1]
        elif a == "--anio" and i + 1 < len(args):
            anio = int(args[i + 1])
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
    def barra(hecho, total):
        print(f"\r     {100*hecho//max(total,1):3d} %  {hecho:,} / {total:,} bytes",
              end="", flush=True)
    try:
        r = correr(destino, avisar=print, progreso=barra, anio=anio)
    except Exception as e:
        print()
        print("FALLO:", e, file=sys.stderr)
        if os.environ.get("MEF_DEBUG"):
            traceback.print_exc()
        return 1
    print()
    print(f"OK  {r['filas']:,} filas  |  PIM vigente {r['pim_vigente']:,.0f}  "
          f"|  recaudado {r['recaudado']:,.0f}")
    print(f"    {r['parquet']}")
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
