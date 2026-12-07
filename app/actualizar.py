#!/usr/bin/env python3
"""Busca versiones nuevas en GitHub Releases y corre el instalador.

Por que asi y no reemplazando archivos sueltos: una vez instalada, la app es un
.exe que Windows mantiene BLOQUEADO mientras corre, asi que no puede
sobreescribirse a si misma. El camino que si funciona es bajar el instalador
nuevo, lanzarlo en silencio y salir en el acto: Inno Setup cierra lo que quede,
reemplaza todo y vuelve a abrir la app.

El repositorio tiene que ser publico (ver version.py): un repo privado obligaria
a repartir un token dentro de cada instalacion.
"""
import json, os, ssl, subprocess, sys, tempfile, urllib.error, urllib.request

import version
import tema

API = "https://api.github.com/repos/{repo}/releases/latest"
LISTA = "https://api.github.com/repos/{repo}/releases?per_page={n}"
AGENTE = f"MefCusco/{version.VERSION}"
ESPERA = 15


def _pedir_json(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": AGENTE, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=ESPERA) as r:
        return json.loads(r.read().decode("utf-8"))


def hay_nueva(repo=None, actual=None):
    """Devuelve datos de la version nueva, o None si no hay / no se pudo.

    Nunca levanta excepcion: que falle la consulta no puede romper la app ni
    impedir que se actualicen los datos, que es para lo que la abrieron.
    """
    repo = repo if repo is not None else version.REPO
    actual = actual or version.VERSION
    if not repo:
        return None
    try:
        datos = _pedir_json(API.format(repo=repo))
    except (urllib.error.URLError, ssl.SSLError, ValueError, OSError, TimeoutError):
        return None

    etiqueta = datos.get("tag_name") or ""
    if version.como_tupla(etiqueta) <= version.como_tupla(actual):
        return None

    instalador = None
    for a in datos.get("assets") or []:
        nombre = (a.get("name") or "").lower()
        if nombre.endswith(".exe") and "setup" in nombre:
            instalador = a
            break
    if not instalador:
        return None
    return {"version": etiqueta.lstrip("vV"),
            "url": instalador.get("browser_download_url"),
            "nombre": instalador.get("name"),
            "bytes": instalador.get("size") or 0,
            "notas": (datos.get("body") or "").strip()}


def historial(repo=None, n=6):
    """Las ultimas versiones publicadas, con sus notas.

    Para que se pueda ver que cambio sin salir del programa. Como hay_nueva,
    nunca levanta excepcion: si no se puede consultar, devuelve lista vacia.
    """
    repo = repo if repo is not None else version.REPO
    if not repo:
        return []
    try:
        datos = _pedir_json(LISTA.format(repo=repo, n=n))
    except (urllib.error.URLError, ssl.SSLError, ValueError, OSError, TimeoutError):
        return []
    if not isinstance(datos, list):
        return []
    sueltas = []
    for d in datos:
        if d.get("draft"):
            continue
        etiqueta = (d.get("tag_name") or "").lstrip("vV")
        if not etiqueta:
            continue
        sueltas.append({
            "version": etiqueta,
            "fecha": (d.get("published_at") or "")[:10],
            "notas": (d.get("body") or "").strip(),
            "borrador": False,
            "previa": bool(d.get("prerelease")),
            "actual": version.como_tupla(etiqueta) == version.como_tupla(version.VERSION),
            "mas_nueva": version.como_tupla(etiqueta) > version.como_tupla(version.VERSION),
        })
    sueltas.sort(key=lambda x: version.como_tupla(x["version"]), reverse=True)
    return sueltas


def descargar(nueva, progreso=None):
    """Baja el instalador a una carpeta temporal y verifica el tamanio."""
    destino = os.path.join(tempfile.gettempdir(), nueva["nombre"])
    req = urllib.request.Request(nueva["url"], headers={"User-Agent": AGENTE})
    with urllib.request.urlopen(req, timeout=ESPERA) as r, open(destino, "wb") as f:
        total = int(r.headers.get("Content-Length") or nueva["bytes"] or 0)
        ya = 0
        while True:
            trozo = r.read1(1 << 18)
            if not trozo:
                break
            f.write(trozo)
            ya += len(trozo)
            if progreso:
                progreso(ya, total)
    real = os.path.getsize(destino)
    if nueva["bytes"] and real != nueva["bytes"]:
        os.remove(destino)
        raise RuntimeError(
            f"el instalador se bajo incompleto ({tema.miles(real)} de {tema.miles(nueva['bytes'])} bytes). "
            "No se ejecuta.")
    return destino


def lanzar(instalador):
    """Corre el instalador y pide a la app que se cierre YA.

    /SILENT              sin asistente, con barra de progreso
    /CLOSEAPPLICATIONS   cierra la app si quedara abierta
    /RESTARTAPPLICATIONS la vuelve a abrir al terminar
    """
    if os.name != "nt":
        raise RuntimeError("el instalador solo corre en Windows")
    subprocess.Popen([instalador, "/SILENT", "/CLOSEAPPLICATIONS",
                      "/RESTARTAPPLICATIONS", "/NORESTART"],
                     close_fds=True)


if __name__ == "__main__":
    n = hay_nueva()
    if not n:
        print(f"version {version.VERSION}: no hay nada nuevo "
              f"(o REPO esta vacio en version.py)")
        sys.exit(0)
    print(f"hay version {n['version']}: {n['nombre']} ({tema.miles(n['bytes'])} bytes)")
    print(n["notas"][:400])
