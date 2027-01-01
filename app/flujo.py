#!/usr/bin/env python3
"""Orquesta el flujo completo: consultar -> descargar -> filtrar -> comparar
-> publicar. Sirve igual para ingreso y para gasto.

Lo llama la interfaz al presionar el boton, y tambien se puede correr solo:

  python app/flujo.py                              ingreso, anio en curso
  python app/flujo.py --historico                  ingreso 2009-hoy (7,4 GB)
  python app/flujo.py --desde 2020                 ingreso desde 2020
  python app/flujo.py --conjunto gasto             OJO: un anio son ~10 GB
  python app/flujo.py --parquet D:\\BI\\cusco.parquet
  python app/flujo.py --anio 2025
"""
import datetime, json, os, sys, traceback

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


# ------------------------------------------------------------- configuracion
def leer_config():
    """La configuracion, con la carpeta de salida ya resuelta.

    Hay UNA carpeta y todas las tablas van ahi. Antes habia una ruta por
    archivo, lo que dejaba el parquet de ingreso en un sitio y el de gasto en
    otro, y las derivadas en un tercero. Con una sola carpeta, lo que Power BI
    tiene que leer esta todo junto.
    """
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}

    # --- migracion desde las versiones con una ruta por archivo -----------
    if not cfg.get("carpeta"):
        viejo = cfg.get("parquet")
        if isinstance(viejo, str):
            viejo = {"ingreso": viejo}
        if isinstance(viejo, dict) and viejo:
            # se toma la carpeta del primero que exista; si no, la del gasto
            rutas_previas = [viejo.get(c.clave) for c in conjuntos.TODOS.values()]
            elegida = next((r for r in rutas_previas if r and os.path.exists(r)),
                           next((r for r in rutas_previas if r), None))
            if elegida:
                cfg["carpeta"] = os.path.dirname(os.path.abspath(elegida))
    if not cfg.get("carpeta"):
        cfg["carpeta"] = os.path.dirname(rutas.parquet_por_defecto())
    cfg.pop("parquet", None)        # ya no se usa
    return cfg


def guardar_config(cfg):
    os.makedirs(os.path.dirname(CONFIG) or ".", exist_ok=True)
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def carpeta_salida(cfg=None):
    """La unica carpeta donde van todas las tablas."""
    return (cfg or leer_config())["carpeta"]


def guardar_carpeta(ruta):
    cfg = leer_config()
    cfg["carpeta"] = os.path.normpath(ruta)
    guardar_config(cfg)
    return cfg["carpeta"]


def ruta_parquet(clave, cfg=None):
    """Donde va el parquet de ese conjunto: carpeta + su nombre de siempre."""
    return os.path.join(carpeta_salida(cfg), conjuntos.TODOS[clave].parquet)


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
        f"- Años: {min(a for a, _ in resumen['por_mes'])} a "
        f"{max(a for a, _ in resumen['por_mes'])}",
        f"- Último mes con dato: {resumen['mes_max']}",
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
def _cache_anio(conjunto, anio, destino):
    return os.path.join(rutas.carpeta_anios(destino),
                        f"{conjunto.clave}_{anio}.parquet")


def _etag_guardado(ruta):
    """ETag del MEF con el que se genero ese parquet de anio, si existe."""
    if not os.path.exists(ruta):
        return None
    try:
        import pyarrow.parquet as pq
        md = pq.ParquetFile(ruta).schema_arrow.metadata or {}
        return (md.get(b"etag_mef") or b"").decode() or None
    except Exception:
        return None


def _procesar_anio(conjunto, anio, info, avisar, progreso, cancelado,
                   borrar_crudo, destino):
    """Descarga, filtra y deja el parquet del anio. Devuelve su ruta."""
    # avisar puede llegar en None desde el flujo multi-anio, que silencia
    # los mensajes por anio. Se normaliza aca y no se protege cada llamada.
    avisar = avisar or (lambda *_: None)
    import procesar
    cache = _cache_anio(conjunto, anio, destino)
    crudos = rutas.carpeta_crudos(destino)
    os.makedirs(crudos, exist_ok=True)
    destino_csv = os.path.join(crudos, info["nombre"])

    guardado = _etag_guardado(cache)
    if guardado == info["etag"] and info["etag"]:
        avisar(f"  {anio}: ya procesado con este mismo corte, se reutiliza.")
        return cache, True

    # Decir POR QUE se va a descargar. Sin esto, el usuario ve bajar de nuevo
    # un anio que ya tenia y no hay forma de saber si es un bug o si el MEF
    # republico el archivo.
    if not os.path.exists(cache):
        avisar(f"  {anio}: no esta en el cache ({os.path.basename(cache)}).")
    elif not guardado:
        avisar(f"  {anio}: el cache es de una version anterior, sin ETag.")
    else:
        avisar(f"  {anio}: el MEF republico el archivo "
               f"(cache {guardado[:16]}... contra {info['etag'][:16]}...).")

    if descargar.ya_esta_al_dia(destino_csv, info):
        avisar(f"  {anio}: el CSV ya esta en disco y es este corte.")
    else:
        avisar(f"  {anio}: descargando {info['nombre']} "
               f"({tema.miles(info['bytes']/1e6)} MB)...")
        descargar.bajar(info, destino_csv, avisar=avisar, progreso=progreso,
                        cancelado=cancelado)

    filas, lectura = procesar.leer_cusco(destino_csv, conjunto, avisar=None,
                                         cancelado=cancelado)
    tabla = procesar.armar_tabla(filas, info, conjunto)
    import pyarrow.parquet as pq
    os.makedirs(os.path.dirname(cache) or ".", exist_ok=True)
    pq.write_table(tabla, cache + ".tmp", compression="snappy")
    os.replace(cache + ".tmp", cache)
    avisar(f"  {anio}: {tema.miles(lectura['filas_cusco'])} filas de Cusco "
           f"de {tema.miles(lectura['filas_csv'])}.")

    if borrar_crudo:
        # el historico de gasto son 135 GB: no caben, y tampoco hacen falta
        try:
            os.remove(destino_csv)
            meta = destino_csv + ".meta.json"
            if os.path.exists(meta):
                os.remove(meta)
            avisar(f"  {anio}: CSV borrado, queda el parquet del anio.")
        except OSError:
            pass
    return cache, False


def correr(destino_parquet=None, avisar=print, progreso=None, anio=None,
           paso=None, conjunto=None, cancelado=None, anios=None,
           borrar_crudos=None):
    """El flujo entero, para uno o varios anios.

    anios: lista de anios a incluir. Por omision, solo el anio en curso.
    borrar_crudos: borrar cada CSV tras procesarlo. Por omision se activa
    cuando hay mas de un anio, porque si no el historico no entra en disco.
    """
    # avisar puede llegar en None desde el flujo multi-anio, que silencia
    # los mensajes por anio. Se normaliza aca y no se protege cada llamada.
    avisar = avisar or (lambda *_: None)
    import procesar
    import pyarrow.parquet as pq

    conjunto = conjunto or conjuntos.POR_DEFECTO
    reg = rutas.ruta_registro(conjunto.clave)
    if anios is None:
        anios = [anio] if anio else [datetime.date.today().year]
    anios = sorted(set(anios))
    if borrar_crudos is None:
        borrar_crudos = len(anios) > 1

    def marcar(n, estado, detalle=""):
        if paso:
            paso(n, estado, detalle)

    destino_parquet = destino_parquet or ruta_parquet(conjunto.clave)
    rutas.asegurar(destino_parquet)
    rutas.migrar_cache(destino_parquet, avisar)

    # --- 1. consultar: que publica el MEF para cada anio -----------------
    marcar(1, "curso")
    avisar(f"1/5  Consultando qué publicó el MEF ({conjunto.clave}, "
           f"{anios[0]}-{anios[-1]})...")
    disponibles = []
    for i, a in enumerate(anios, 1):
        revisar(cancelado)
        marcar(1, "curso", f"{a} · {i} de {len(anios)}")
        info = descargar.resolver_anio(a, conjunto.candidatos(a), avisar=None,
                                       cancelado=cancelado)
        if not info:
            avisar(f"  {a}: el MEF no lo publica.")
            continue
        disponibles.append((a, info))
    if not disponibles:
        raise RuntimeError("el MEF no publica ninguno de los años pedidos.")
    total_bytes = sum(i["bytes"] for _, i in disponibles)
    avisar(f"     {len(disponibles)} año(s), "
           f"{tema.miles(total_bytes/1e9, 1)} GB en total.")
    marcar(1, "hecho", f"{len(disponibles)} año(s) · "
                       f"{tema.miles(total_bytes/1e9, 1)} GB")

    # --- 2 y 3. descargar y filtrar, anio por anio ----------------------
    marcar(2, "curso")
    avisar("")
    avisar("2/5  Descargando y filtrando cada año...")
    caches, reutilizados = [], 0
    for i, (a, info) in enumerate(disponibles, 1):
        revisar(cancelado)
        marcar(2, "curso", f"{a} · {i} de {len(disponibles)}")
        cache, venia = _procesar_anio(conjunto, a, info, avisar, progreso,
                                      cancelado, borrar_crudos, destino_parquet)
        caches.append((a, cache, info))
        reutilizados += bool(venia)
    marcar(2, "hecho", f"{len(caches)} año(s)" +
           (f" · {reutilizados} reutilizados" if reutilizados else ""))

    marcar(3, "curso")
    avisar("")
    avisar("3/5  Uniendo los años...")
    ultimo = caches[-1][2]
    resumen = _resumir_varios(caches, conjunto)
    resumen["corte"] = ultimo.get("modificado", "")
    resumen["archivo"] = ultimo.get("nombre", "")
    resumen["anios"] = [a for a, _, _ in caches]
    marcar(3, "hecho", f"{tema.miles(resumen['filas'])} filas · "
                       f"{len(caches)} año(s)")
    avisar(f"     {tema.miles(resumen['filas'])} filas de Cusco en total.")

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
    revisar(cancelado)
    marcar(5, "curso")
    avisar("")
    avisar("5/5  Escribiendo el parquet (reemplazo atómico)...")
    tmp = destino_parquet + ".tmp"
    os.makedirs(os.path.dirname(destino_parquet) or ".", exist_ok=True)
    escritor = None
    try:
        # de a un anio por vez: el historico de gasto no entra entero en memoria
        for a, cache, _ in caches:
            t = pq.read_table(cache)
            if escritor is None:
                escritor = pq.ParquetWriter(tmp, t.schema, compression="snappy")
            escritor.write_table(t)
            del t
    finally:
        if escritor is not None:
            escritor.close()
    procesar.reemplazar(tmp, destino_parquet, avisar=avisar)
    import actualizado
    actualizado.marcar(destino_parquet)

    dicc = _diccionario(destino_parquet, ultimo, resumen, conjunto)
    registro.anexar(reg, ultimo, resumen)
    avisar(f"     diccionario: {dicc}")
    avisar(f"     registro de cortes: {reg}")
    resumen["parquet"] = destino_parquet
    marcar(5, "hecho", os.path.basename(destino_parquet))
    return resumen


def _resumir_varios(caches, conjunto):
    """Resumen agregado de todos los anios, leyendolos de a uno."""
    import collections
    import pyarrow.parquet as pq
    filas = 0
    totales = collections.Counter()
    por_mes = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    mes_max = 0
    for _, cache, _ in caches:
        t = pq.read_table(cache)
        filas += t.num_rows
        import pyarrow.compute as pc
        for m in conjunto.montos:
            totales[m] += pc.sum(t.column(m)).as_py() or 0.0
        # Agrupado por pyarrow y no en Python: con 18 anios de gasto,
        # convertir cada columna a listas se come la memoria.
        import pyarrow.compute as pc
        g = t.group_by([conjunto.col_ano, conjunto.col_mes]).aggregate([
            (conjunto.col_ano, "count"), ("MONTO_PIA", "sum"),
            ("MONTO_PIM", "sum"), (conjunto.principal, "sum")])
        col = {n: g[n].to_pylist() for n in g.column_names}
        claves = list(zip(col[conjunto.col_ano], col[conjunto.col_mes]))
        for k, n_, a_, i_, r_ in zip(
                claves, col[f"{conjunto.col_ano}_count"], col["MONTO_PIA_sum"],
                col["MONTO_PIM_sum"], col[f"{conjunto.principal}_sum"]):
            v = por_mes[k]
            v[0] += n_; v[1] += a_ or 0.0; v[2] += i_ or 0.0; v[3] += r_ or 0.0
        if claves:
            mes_max = max(mes_max, max(m for _, m in claves))
        del t
    return {"conjunto": conjunto.clave, "filas": filas, "mes_max": mes_max,
            "pia": totales.get("MONTO_PIA", 0.0),
            "pim_vigente": totales.get("MONTO_PIM", 0.0),
            "principal": totales.get(conjunto.principal, 0.0),
            "etiqueta_principal": conjunto.etiqueta_principal,
            "totales": dict(totales),
            "por_mes": {m: v for m, v in sorted(por_mes.items())},
            "filas_csv": 0, "filas_cusco": filas,
            "malformadas": 0, "ilegibles": 0, "desde_cache": False}


def _cli():
    destino = anio = None
    clave, anios = "ingreso", None
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == "--parquet" and i + 1 < len(args):
            destino = args[i + 1]
        elif a == "--anio" and i + 1 < len(args):
            anio = int(args[i + 1])
        elif a == "--desde" and i + 1 < len(args):
            anios = list(range(int(args[i + 1]), datetime.date.today().year + 1))
        elif a == "--historico":
            anios = list(range(conjuntos.ANIO_INICIAL,
                               datetime.date.today().year + 1))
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
        print(f"\r     {100*hecho//max(total,1):3d} %  {tema.miles(hecho)} / {tema.miles(total)} bytes",
              end="", flush=True)
    try:
        r = correr(destino, avisar=print, progreso=barra, anio=anio,
                   anios=anios, conjunto=conjunto)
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
