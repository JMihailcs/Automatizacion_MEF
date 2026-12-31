#!/usr/bin/env python3
"""Descargas de archivo unico con huella verificada (SHA-256).

Sirve para dos cosas:

  - archivos de una fuente PUBLICA que no cambian solos: el cuadro de
    poblacion del INEI. Se baja de la pagina oficial y se compara su huella
    con la que se reviso a mano. Si el INEI lo reemplaza, la huella cambia y
    la app se NIEGA a usarlo en vez de tragarse un archivo que nadie miro.
  - las tres tablas que no tienen fuente publica descargable y que se
    aprobaron para el repositorio (datos/publicados/). Se bajan de GitHub con
    la misma regla.

Un archivo que no coincide nunca llega a la carpeta: se escribe en un
temporal, se mide, y solo si coincide se renombra al nombre final.
"""
import hashlib, http.client, os, urllib.parse, urllib.request

import version
from cancelar import revisar

AGENTE = "automatizacion-mef/1.0 (Camara de Comercio del Cusco)"
ESPERA = 60
TROZO = 1 << 16
AVISO_CADA = 1 << 18   # cada cuanto se informa el avance: no inundar la UI


class HuellaDistinta(RuntimeError):
    """El archivo bajado no es el que se reviso."""


def _abrir(url):
    """Abre la URL. Las pruebas lo reemplazan: nunca salen a la red."""
    req = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    return urllib.request.urlopen(req, timeout=ESPERA)


def _trozos(url, nombre, progreso=None):
    """Los bytes de `url`. Si falla la red, dice que archivo y que servidor.

    `progreso(hecho, total)`: `total` es el Content-Length de la respuesta, o
    None si el servidor no lo manda (entonces toca una barra indeterminada,
    nunca un porcentaje inventado). Las pruebas reemplazan `_abrir` por algo
    que devuelve `io.BytesIO`, sin `.headers`: por eso `total` se cae a None
    en vez de reventar.
    """
    try:
        with _abrir(url) as r:
            cab = getattr(r, "headers", None)
            total = None
            if cab is not None:
                try:
                    total = int(cab.get("Content-Length") or 0) or None
                except (TypeError, ValueError):
                    total = None
            hecho, ultimo_aviso = 0, 0
            for trozo in iter(lambda: r.read(TROZO), b""):
                hecho += len(trozo)
                if progreso and hecho - ultimo_aviso >= AVISO_CADA:
                    ultimo_aviso = hecho
                    progreso(hecho, total)
                yield trozo
            if progreso:
                progreso(hecho, total)
    except (OSError, http.client.HTTPException) as e:
        servidor = urllib.parse.urlsplit(url).hostname
        raise RuntimeError(
            f"{nombre}: no se pudo descargar de {servidor} ({e}). Revisa la "
            f"conexión a internet. Si desde otra red sí funciona, hay que "
            f"pedir que habiliten {servidor} por el puerto 443.") from e


def huella(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for trozo in iter(lambda: f.read(TROZO), b""):
            h.update(trozo)
    return h.hexdigest()


def bajar(url, destino, sha256, avisar=print, cancelado=None, progreso=None):
    """Deja `destino` con el contenido de `url`, solo si su SHA-256 es el esperado.

    Si `destino` ya existe y coincide, no sale a la red. Devuelve la ruta.
    `progreso(hecho, total)`: bytes bajados; `total` es None si el servidor
    no manda Content-Length (barra indeterminada en vez de un porcentaje).
    """
    avisar = avisar or (lambda *_: None)
    if os.path.exists(destino) and huella(destino) == sha256:
        avisar(f"     {os.path.basename(destino)}: ya estaba, huella correcta")
        return destino
    os.makedirs(os.path.dirname(os.path.abspath(destino)) or ".", exist_ok=True)
    tmp = destino + ".parcial"
    h = hashlib.sha256()
    try:
        with open(tmp, "wb") as f:
            for trozo in _trozos(url, os.path.basename(destino), progreso):
                revisar(cancelado)
                h.update(trozo)
                f.write(trozo)
        if h.hexdigest() != sha256:
            raise HuellaDistinta(
                f"{os.path.basename(destino)}: el archivo descargado no es el "
                f"que se revisó (SHA-256 {h.hexdigest()[:12]}…, se esperaba "
                f"{sha256[:12]}…). No se usa. Si la fuente publicó una "
                f"versión nueva, hay que revisarla y actualizar la huella en "
                f"el código.")
        os.replace(tmp, destino)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    avisar(f"     {os.path.basename(destino)}: descargado, huella correcta")
    return destino


# ---------------------------------------------------------------------------
# Las tablas aprobadas para el repositorio. Ninguna otra tabla de datos se
# publica ahi: todo lo demas se baja de su fuente o se calcula.
class Publicada:
    def __init__(self, clave, ruta_repo, sha256):
        self.clave = clave
        self.ruta_repo = ruta_repo          # dentro del repositorio
        self.sha256 = sha256

    @property
    def archivo(self):
        return os.path.basename(self.ruta_repo)

    @property
    def url(self):
        return (f"https://raw.githubusercontent.com/{version.REPO}/main/"
                f"{self.ruta_repo}")


PUBLICADAS = {p.clave: p for p in (
    Publicada("empleo_formal_informal",
              "datos/publicados/empleo_formal_informal_distrito.parquet",
              "2cfd72b9cd0ec467f8835752c1baba88079726c70581b45b578bb29dae44ca67"),
    Publicada("renamu_transparencia",
              "datos/publicados/renamu_indice_transparencia.parquet",
              "d951d45165f5362cb16eb12022783586f11523c63786b2087dd7c18562793d10"),
    # La usa poblacion.py como tramo 2007-2017; no tiene ficha propia.
    Publicada("poblacion_2007_2017",
              "datos/publicados/poblacion_inei_2007_2017.parquet",
              "2399e5e3db1d5766b8d3050ebad5b55962361ef599dc8b6aa740ffefd2f8373b"),
)}


def es_la_publicada(clave, ruta):
    """True si `ruta` es, byte por byte, la tabla revisada."""
    try:
        return huella(ruta) == PUBLICADAS[clave].sha256
    except OSError:
        return False


def bajar_publicada(clave, carpeta, avisar=print, cancelado=None, progreso=None):
    p = PUBLICADAS[clave]
    return bajar(p.url, os.path.join(carpeta, p.archivo), p.sha256,
                 avisar=avisar, cancelado=cancelado, progreso=progreso)
