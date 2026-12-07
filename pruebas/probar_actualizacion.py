#!/usr/bin/env python3
"""Pruebas del buscador de actualizaciones contra una API de GitHub simulada.

Lo que se verifica es cuando la app DEBE y cuando NO DEBE actualizarse. Un
error de mas (actualizar sin necesidad) molesta; uno de menos (no detectar la
version nueva) deja la instalacion congelada para siempre, y nadie se entera.

  python pruebas/probar_actualizacion.py
"""
import json, os, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import actualizar, version  # noqa: E402

ESTADO = {"json": {}, "codigo": 200, "cuerpo": b""}


class Mano(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass

    def do_GET(self):
        if self.path.startswith("/descarga"):
            self.send_response(200)
            self.send_header("Content-Length", str(len(ESTADO["cuerpo"])))
            self.end_headers()
            self.wfile.write(ESTADO["cuerpo"])
            return
        cuerpo = json.dumps(ESTADO["json"]).encode()
        self.send_response(ESTADO["codigo"])
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)


def publicacion(etiqueta, activos):
    return {"tag_name": etiqueta, "body": "notas de la version",
            "assets": [{"name": n, "size": s,
                        "browser_download_url": f"{BASE}/descarga/{n}"}
                       for n, s in activos]}


srv = ThreadingHTTPServer(("127.0.0.1", 0), Mano)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
actualizar.API = BASE + "/repos/{repo}/releases/latest"

fallos = []


def revisar(nombre, condicion, detalle=""):
    print(f"  {'OK  ' if condicion else 'FALLA'}  {nombre}" + (f"   {detalle}" if detalle else ""))
    if not condicion:
        fallos.append(nombre)


print("\nCuando SI hay que actualizar")
ESTADO["json"] = publicacion("v1.2.0", [("MefCusco-Setup-1.2.0.exe", 61_000_000)])
n = actualizar.hay_nueva("x/y", "1.0.0")
revisar("detecta la version mayor", n is not None and n["version"] == "1.2.0")
revisar("se queda con el instalador", n and n["nombre"] == "MefCusco-Setup-1.2.0.exe")

ESTADO["json"] = publicacion("v1.10.0", [("MefCusco-Setup-1.10.0.exe", 1)])
n = actualizar.hay_nueva("x/y", "1.9.0")
revisar("1.10.0 es mayor que 1.9.0 (no compara como texto)", n is not None)

print("\nCuando NO hay que actualizar")
ESTADO["json"] = publicacion("v1.0.0", [("MefCusco-Setup-1.0.0.exe", 1)])
revisar("misma version", actualizar.hay_nueva("x/y", "1.0.0") is None)
ESTADO["json"] = publicacion("v0.9.0", [("MefCusco-Setup-0.9.0.exe", 1)])
revisar("version anterior", actualizar.hay_nueva("x/y", "1.0.0") is None)
ESTADO["json"] = publicacion("v2.0.0", [("notas.pdf", 1), ("codigo.zip", 2)])
revisar("version nueva pero sin instalador adjunto",
        actualizar.hay_nueva("x/y", "1.0.0") is None)
revisar("REPO vacio: ni consulta", actualizar.hay_nueva("", "1.0.0") is None)

print("\nCuando algo falla, la app no se puede romper")
ESTADO["codigo"] = 404
ESTADO["json"] = {"message": "Not Found"}
revisar("404 del repositorio", actualizar.hay_nueva("x/y", "1.0.0") is None)
ESTADO["codigo"] = 200
guardar = actualizar.API
actualizar.API = "http://127.0.0.1:9/{repo}"     # puerto muerto
revisar("sin red / host caido", actualizar.hay_nueva("x/y", "1.0.0") is None)
actualizar.API = guardar

print("\nDescarga del instalador")
ESTADO["cuerpo"] = b"X" * 5000
ESTADO["json"] = publicacion("v1.2.0", [("MefCusco-Setup-1.2.0.exe", 5000)])
n = actualizar.hay_nueva("x/y", "1.0.0")
ruta = actualizar.descargar(n)
revisar("baja el instalador completo", os.path.getsize(ruta) == 5000)
os.remove(ruta)

ESTADO["json"] = publicacion("v1.2.0", [("MefCusco-Setup-1.2.0.exe", 9999)])
n = actualizar.hay_nueva("x/y", "1.0.0")
try:
    ruta = actualizar.descargar(n)
    revisar("rechaza un instalador de tamanio distinto al declarado", False)
except RuntimeError as e:
    revisar("rechaza un instalador de tamanio distinto al declarado",
            "incompleto" in str(e))

print("\nHistorial de versiones")
# la version instalada sale de version.py, no escrita a mano: si no, la
# prueba se rompe cada vez que se publica una version nueva
INSTALADA = version.VERSION
MAYOR = f"{version.como_tupla(INSTALADA)[0] + 1}.0.0"
MENOR = "0.0.1"
ESTADO["json"] = [
    {"tag_name": f"v{MAYOR}", "published_at": "2026-12-01T10:00:00Z", "body": "Histórico"},
    {"tag_name": f"v{INSTALADA}", "published_at": "2026-11-01T10:00:00Z", "body": "Primera"},
    {"tag_name": f"v{MENOR}", "published_at": "2026-10-01T10:00:00Z", "body": "Previa",
     "prerelease": True},
    {"tag_name": "v99.9.9", "draft": True, "body": "no publicada"},
]
actualizar.LISTA = BASE + "/repos/{repo}/releases?per_page={n}"
h = actualizar.historial("x/y")
revisar("devuelve las versiones publicadas", len(h) == 3, f"({len(h)})")
revisar("descarta los borradores", all(x["version"] != "99.9.9" for x in h))
revisar("ordena de la mas nueva a la mas vieja",
        [x["version"] for x in h] == [MAYOR, INSTALADA, MENOR])
revisar("marca cual es la instalada",
        [x["version"] for x in h if x["actual"]] == [INSTALADA])
revisar("marca cual es mas nueva", [x["version"] for x in h if x["mas_nueva"]] == [MAYOR])
revisar("REPO vacio: historial vacio", actualizar.historial("") == [])

srv.shutdown()
print()
if fallos:
    print(f"FALLARON {len(fallos)}: " + ", ".join(fallos))
    sys.exit(1)
print("todas las pruebas pasan.")
