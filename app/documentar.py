#!/usr/bin/env python3
"""Escribe DICCIONARIO.md al lado de los parquet, desde el catalogo.

Es la MISMA informacion que muestra la pantalla DATOS, en otro formato. Se
genera desde `catalogo.py` y no de una copia propia: si cada uno tuviera su
texto, en tres meses dirian cosas distintas y nadie sabria cual creer.

El documento existe aparte de la pantalla porque el investigador se lleva los
parquet a otra maquina -a Stata, a R- y ahi no tiene la app. Lo que necesita
saber tiene que viajar con los datos.
"""
import datetime, os, sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import catalogo, version  # noqa: E402


def _ficha(d, filas=None):
    L = [f"## {d.titulo}", "", d.que_es, ""]
    if d.sirve_para:
        L += ["**Sirve para responder:**", ""]
        L += [f"- {p}" for p in d.sirve_para]
        L.append("")
    L += [
        "| | |",
        "|---|---|",
        f"| Unidad de observación | {d.unidad} |",
        f"| Período | {d.periodo} |",
        f"| Fuente | {d.fuente} |",
        f"| Estado | {catalogo.ESTADOS[d.actualiza][0]} |",
    ]
    if d.url:
        L.append(f"| Fuente oficial | {d.url} |")
    if d.archivo:
        L.append(f"| Archivo | `{d.archivo}` |")
    if filas is not None:
        L.append(f"| Filas | {filas:,} |".replace(",", " "))
    L.append("")
    if d.metodo:
        L += ["**Cómo se obtiene:** " + d.metodo, ""]
    if d.cuidado:
        L += ["**Antes de usarlo:**", ""]
        L += [f"- {c}" for c in d.cuidado]
        L.append("")
    if d.no_responde:
        L += ["**No contesta:**", ""]
        L += [f"- {c}" for c in d.no_responde]
        L.append("")
    L += ["| Campo | Unidad | Significado |", "|---|---|---|"]
    for nombre, tipo, sig in d.campos:
        L.append(f"| `{nombre}` | {tipo} | {sig} |")
    L.append("")
    return L


def escribir(carpeta, generadas=None, avisar=print):
    """DICCIONARIO.md en la carpeta de salida.

    `generadas`: {nombre de archivo o clave: filas} de lo que se acaba de
    producir. Lo que no se genero igual se documenta: tambien sirve saber que
    existe y por que falta.
    """
    avisar = avisar or (lambda *_: None)
    generadas = generadas or {}
    hoy = datetime.date.today().isoformat()

    L = [
        "# Diccionario de datos",
        "",
        f"Carpeta: `{carpeta}`",
        f"Generado: {hoy} · {version.NOMBRE} {version.VERSION}",
        "",
        "Estas tablas alimentan un tablero de Power BI **y** están pensadas "
        "para investigación. Este documento es lo que hace falta para usarlas "
        "sin preguntarle a nadie.",
        "",
        "> Se reescribe en cada corrida. **No editar a mano.** Si falta algo, "
        "el texto sale de `app/catalogo.py`.",
        "",
        "## Cómo citar",
        "",
        "Las tablas que salen del MEF o del INEI, que son las que procesa "
        "CEE Datos:",
        "",
        "> Fuentes públicas del Estado peruano (MEF, INEI). Procesado "
        f"por el Centro de Estudios Empresariales de la Cámara de Comercio "
        f"del Cusco con {version.NOMBRE} {version.VERSION}. Fecha de corte: "
        "la de `FECHA_CORTE`, en las tablas que la traen.",
        "",
        "Las tablas elaboradas por el equipo del Observatorio (empleo formal "
        "e informal, índice RENAMU) y la del MTPE **no se citan así**: se "
        "citan con la Fuente de su propia ficha y con lo que dice «Antes de "
        "usarlo».",
        "",
        "La fecha de corte importa: el MEF corrige meses ya cerrados, así que "
        "**dos descargas en fechas distintas no dan exactamente lo mismo**. "
        "Sin esa fecha un resultado no es reproducible.",
        "",
        "---",
        "",
    ]
    L += ["## Estados", "",
          "Cada ficha dice cuál de estos es el suyo:", ""]
    for estado in catalogo.ESTADOS:
        etiqueta, explica = catalogo.ESTADOS[estado]
        L.append(f"- **{etiqueta}.** {explica}")
    L.append("")
    L.append("---")
    L.append("")

    grupos = catalogo.agrupado_por_tema()
    for tema in catalogo.ORDEN_TEMAS:
        datos = grupos[tema]
        if not datos:
            continue
        L += [f"# {catalogo.TEMAS[tema]}", ""]
        for d in datos:
            L += _ficha(d, generadas.get(d.archivo) or generadas.get(d.clave))
        L.append("---")
        L.append("")

    L += [
        "## Lo que estos datos NO pueden responder",
        "",
        "- **Empleo por distrito entre censos.** Ninguna fuente peruana lo "
        "publica. La ENAHO es representativa a nivel de región; expandirla a "
        "distritos produce conteos que superan a la población.",
        "- **Transparencia municipal.** El MEF registra lo que se gastó, no "
        "si la municipalidad lo divulgó. El registro en el SIAF es "
        "obligatorio: una entidad aparece aquí aunque no publique nada.",
        "- **Dónde ocurrió la actividad económica.** El filtro identifica "
        "dónde está registrada la unidad ejecutora, no dónde ocurre el gasto.",
        "",
        "## Cómo se generan",
        "",
        "La metodología completa de cada automatización —los pasos, las "
        "reglas con su evidencia, qué produce y qué puede fallar— está en la "
        "propia aplicación, bajo **CÓMO FUNCIONA** en cada pestaña de "
        "AUTOMATIZACIONES. El código y el historial de decisiones están en el "
        "repositorio, en `PLAN.md`.",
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
