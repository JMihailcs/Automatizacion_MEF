#!/usr/bin/env python3
"""Orquesta el flujo completo: consultar -> descargar -> filtrar -> comparar
-> publicar. Sirve igual para ingreso y para gasto.

Lo llama la interfaz al presionar el boton, y tambien se puede correr solo:

  python app/flujo.py                              ingreso (por defecto)
  python app/flujo.py --conjunto gasto             OJO: son 9,4 GB
  python app/flujo.py --parquet D:\\BI\\cusco.parquet
  python app/flujo.py --anio 2025
"""
import json, os, sys, traceback

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import conjuntos, descargar, registro, rutas, tema  # noqa: E402
from cancelar import Cancelado, revisar  # noqa: E402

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
CRUDOS = rutas.carpeta_crudos()


# ------------------------------------------------------------- configuracion
def leer_config():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    # antes habia una sola ruta; ahora hay una por conjunto
    if isinstance(cfg.get("parquet"), str):
        cfg["parquet"] = {"ingreso": cfg["parquet"]}
    destinos = cfg.setdefault("parquet", {})
    for c in conjuntos.TODOS.values():
        destinos.setdefault(c.clave, rutas.parquet_por_defecto(c.parquet))
    return cfg


def guardar_config(cfg):
    os.makedirs(os.path.dirname(CONFIG) or ".", exist_ok=True)
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def ruta_parquet(clave):
    return leer_config()["parquet"][clave]


def guardar_parquet(clave, ruta):
    cfg = leer_config()
    cfg["parquet"][clave] = ruta
    guardar_config(cfg)


# ------------------------------------------------------------- diccionario
def _diccionario(destino, info, resumen, conjunto):
    """D6: las reglas de agregacion, al lado del parquet y no en la cabeza de nadie."""
    ruta = os.path.join(os.path.dirname(destino) or ".",
                        f"LEEME_{conjunto.clave}.md")
    L = [
        f"# Qué hay en `{os.path.basename(destino)}`",
        "",
        "Generado automáticamente. **No editar a mano**: se reescribe en cada corrida.",
        "",
        f"- Conjunto: **{conjunto.clave}**",
        f"- Archivo del MEF: `{info.get('nombre','')}`",
        f"- Corte del MEF: {info.get('modificado','')}",
        f"- Filas: {tema.miles(resumen['filas'])} (solo Cusco)",
        f"- Meses con dato: {min(resumen['por_mes'])} a {resumen['mes_max']}",
        "",
        "## Qué mide, con precisión",
        "",
    ]
    if conjunto.clave == "ingreso":
        L += [
            "**Ingresos de unidades ejecutoras registradas en Cusco.** No es «ingresos",
            "de Cusco» y tampoco «entidades con sede en Cusco»: la SUNAT tiene sede en",
            "Cusco y no aparece acá, porque su presupuesto está registrado en Lima.",
            "Nada de lo que SUNAT recauda *en* Cusco está en este archivo.",
            "",
            "El nivel nacional de Cusco son, casi en su totalidad, las universidades",
            "públicas que reciben canon por ley. Usa `NIVEL_GOBIERNO_NOMBRE` y",
            "`RUBRO_NOMBRE` para separar lo transferido de lo recaudado localmente.",
        ]
    else:
        L += [
            "**Gasto público de Cusco**, con dos criterios a la vez:",
            "",
            "| `CUSCO_POR` | Qué significa |",
            "|---|---|",
            "| `ejecutora` | lo ejecuta una entidad registrada en Cusco |",
            "| `meta` | el gasto apunta a Cusco, pero lo ejecuta una entidad de otro departamento |",
            "| `ambos` | las dos cosas |",
            "",
            "A diferencia de ingreso, el gasto **sí** dice a dónde apunta",
            "(`DEPARTAMENTO_META`). Hay gasto dirigido a Cusco ejecutado desde Lima",
            "(Autoridad Nacional del Agua, SERNANP, MIDIS). Si quieres solo lo que",
            "ejecutan entidades cusqueñas, filtra `CUSCO_POR <> 'meta'`.",
            "",
            "> Las reglas de agregación del gasto están medidas sobre una muestra,",
            "> no sobre el archivo completo. Tratar las cifras como preliminares",
            "> hasta correr el diagnóstico equivalente al de ingreso.",
        ]
    L += [
        "",
        "## Las reglas de agregación",
        "",
        "| Columna | Qué es | Cómo se agrega |",
        "|---|---|---|",
        f"| `MONTO_PIA` | Presupuesto de apertura. Solo existe en el mes {conjunto.mes_apertura} | sumar (los demás meses son 0) |",
        "| `MONTO_PIM` | **El ajuste hecho ese mes**, NO el presupuesto vigente | sumar TODOS los meses |",
    ]
    for m in conjunto.montos:
        if m not in ("MONTO_PIA", "MONTO_PIM"):
            L.append(f"| `{m}` | Flujo del mes | sumar |")
    L += [
        "",
        "`MONTO_PIM` tiene meses **negativos** (anulaciones presupuestales): es un",
        "ajuste, no un saldo. El PIM vigente es la suma de todos los ajustes.",
        "",
        "**Si filtras por un mes, `MONTO_PIM` te da el ajuste de ese mes, no el",
        "presupuesto.** Para el presupuesto vigente a un mes dado usa la columna",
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
    ]
    if len(conjunto.cols_depto) > 1:
        L.append("| `CUSCO_POR` | Por qué entró esta fila: `ejecutora`, `meta` o `ambos`. |")
    L += [
        "",
        "Los códigos (`DEPARTAMENTO_EJECUTORA`, `RUBRO`, `SEC_EJEC`, ...) son **texto**",
        "a propósito: `'08'` tiene que seguir siendo `'08'`. Si Power BI los convierte",
        "a número pierden el cero y dejan de cruzar.",
        "",
        "## Números de control de este corte",
        "",
        "El tablero tiene que reproducir estos. Si no, algo se agregó mal:",
        "",
        "```",
    ]
    for m, v in resumen["totales"].items():
        marca = "   <-- este es el PIM" if m == "MONTO_PIM" else ""
        L.append(f"  {m:<26} {tema.miles(v):>22}{marca}")
    L += ["```", ""]
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    return ruta


# ------------------------------------------------------------------- flujo
def correr(destino_parquet=None, avisar=print, progreso=None, anio=None,
           paso=None, conjunto=None, cancelado=None):
    """El flujo entero. Devuelve el resumen; levanta excepcion si algo falla.

    paso(numero, estado, detalle) se llama al entrar y al salir de cada uno de
    los cinco PASOS. estado es "curso", "hecho" o "salteado".
    """
    import procesar  # aca adentro, para que la ventana abra aunque falte pyarrow

    conjunto = conjunto or conjuntos.POR_DEFECTO
    reg = rutas.ruta_registro(conjunto.clave)

    def marcar(n, estado, detalle=""):
        if paso:
            paso(n, estado, detalle)

    rutas.asegurar()
    destino_parquet = destino_parquet or ruta_parquet(conjunto.clave)

    # --- 1. consultar ---------------------------------------------------
    marcar(1, "curso")
    avisar(f"1/5  Consultando qué publicó el MEF ({conjunto.clave})...")
    info = descargar.archivo_vigente(anio, avisar, conjunto.patron)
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
        descargar.bajar(info, destino_csv, avisar=avisar, progreso=progreso,
                        cancelado=cancelado)
        marcar(2, "hecho", f"{tema.miles(info['bytes']/1e6)} MB verificados")
    info["ruta"] = destino_csv

    # --- 3. filtrar -----------------------------------------------------
    marcar(3, "curso")
    avisar("")
    avisar("3/5  Filtrando Cusco (código 08) del CSV completo...")
    filas, lectura = procesar.leer_cusco(info["ruta"], conjunto, avisar=avisar,
                                        cancelado=cancelado)
    avisar(f"     {lectura['filas_csv']:,} filas en el archivo, "
           f"{lectura['filas_cusco']:,} de Cusco "
           f"({100*lectura['filas_cusco']/max(lectura['filas_csv'],1):.2f} %).")
    tabla = procesar.armar_tabla(filas, info, conjunto)
    resumen = procesar.resumir(tabla, conjunto)
    resumen.update(lectura)
    resumen["corte"] = info.get("modificado", "")
    resumen["archivo"] = info.get("nombre", "")
    resumen["desde_cache"] = info.get("desde_cache", False)
    marcar(3, "hecho", f"{tema.miles(resumen['filas'])} filas · "
                       f"meses {min(resumen['por_mes'])} a {resumen['mes_max']}")

    # --- 4. comparar ----------------------------------------------------
    marcar(4, "curso")
    avisar("")
    avisar("4/5  Comparando contra el corte anterior...")
    avisos = registro.revisiones(reg, resumen)
    for a in avisos:
        avisar("     " + a)
    if not avisos:
        avisar("     sin revisiones hacia atrás: los meses cerrados no cambiaron.")
    resumen["avisos"] = avisos
    marcar(4, "hecho",
           f"{len(avisos)-1} mes(es) revisados" if avisos else "sin revisiones")

    # --- 5. publicar ----------------------------------------------------
    revisar(cancelado)   # ultimo punto de salida: despues ya se escribe
    marcar(5, "curso")
    avisar("")
    avisar("5/5  Escribiendo el parquet (reemplazo atómico)...")
    procesar.escribir(tabla, destino_parquet, avisar=avisar)
    dicc = _diccionario(destino_parquet, info, resumen, conjunto)
    registro.anexar(reg, info, resumen)
    avisar(f"     diccionario: {dicc}")
    avisar(f"     registro de cortes: {reg}")
    resumen["parquet"] = destino_parquet
    marcar(5, "hecho", os.path.basename(destino_parquet))
    return resumen


def _cli():
    destino = anio = None
    clave = "ingreso"
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == "--parquet" and i + 1 < len(args):
            destino = args[i + 1]
        elif a == "--anio" and i + 1 < len(args):
            anio = int(args[i + 1])
        elif a == "--conjunto" and i + 1 < len(args):
            clave = args[i + 1]
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
    if clave not in conjuntos.TODOS:
        print(f"conjunto desconocido: {clave}. Hay: {', '.join(conjuntos.TODOS)}",
              file=sys.stderr)
        return 2
    conjunto = conjuntos.TODOS[clave]

    def barra(hecho, total):
        print(f"\r     {100*hecho//max(total,1):3d} %  {hecho:,} / {total:,} bytes",
              end="", flush=True)
    try:
        r = correr(destino, avisar=print, progreso=barra, anio=anio, conjunto=conjunto)
    except Exception as e:
        print()
        print("FALLO:", e, file=sys.stderr)
        if os.environ.get("MEF_DEBUG"):
            traceback.print_exc()
        return 1
    print()
    print(f"OK  {tema.miles(r['filas'])} filas  |  PIM vigente "
          f"{tema.miles(r['pim_vigente'])}  |  {r['etiqueta_principal']} "
          f"{tema.miles(r['principal'])}")
    print(f"    {r['parquet']}")
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
