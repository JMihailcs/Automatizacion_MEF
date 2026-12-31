#!/usr/bin/env python3
"""Pruebas del modulo de descarga contra un servidor que imita al del MEF.

El servidor real falla de maneras que no se pueden provocar a pedido, asi que
se imitan aca. Cada prueba cubre un modo de fallo que YA SE MIDIO o que
produciria un parquet incompleto sin dar error:

  A  el servidor se cuelga a mitad de la transferencia sin cerrar la conexion
     (medido el 2026-11-23: se detuvo a los 300 MB de 371 y quedo 18 min mudo)
  B  el pedazo local es de un corte ANTERIOR: reanudar pegaria la cola del
     archivo nuevo al cuerpo del viejo y el tamanio final CUADRARIA
  C  el servidor ignora Range y manda el archivo completo: anexar corromperia
  D  el servidor manda menos bytes de los que declara: hay que abortar
  E  la conexion se corta una y otra vez pero la descarga AVANZA: no hay que
     rendirse. Es el caso de una red intermitente bajando 9,5 GB de gasto.
  F  el archivo se republica entre la consulta y la descarga: hay que
     detenerse, no bajarlo una y otra vez

  python pruebas/probar_descarga.py
"""
import hashlib, json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import descargar  # noqa: E402

TMP = os.environ.get("TMPDIR", "/tmp")
DEST = os.path.join(TMP, "prueba_mef.bin")
VIEJO = bytes(range(256)) * 4000      # 1,024,000 B  "corte de ayer"
NUEVO = bytes(range(255, -1, -1)) * 8000   # 2,048,000 B  "corte de hoy"


class Servidor:
    """Un servidor configurable: que cuerpo sirve y como falla."""

    def __init__(self):
        self.cuerpo = NUEVO
        self.etag = "nuevo"
        self.colgar_una_vez = False
        self.ignorar_range = False
        self.recortar = 0           # bytes a mandar de menos
        self.cortar_cada = 0        # bytes antes de cortar la conexion de golpe
        self.pedidos = []
        padre = self

        class Mano(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def log_message(self, *a): pass

            def _cab(self, code, largo, rango=None):
                self.send_response(code)
                self.send_header("Content-Length", str(largo))
                self.send_header("ETag", f'"{padre.etag}"')
                self.send_header("Accept-Ranges", "bytes")
                if rango:
                    self.send_header("Content-Range", rango)
                self.end_headers()

            def do_HEAD(self):
                self._cab(200, len(padre.cuerpo))

            def do_GET(self):
                r = self.headers.get("Range")
                si_r = self.headers.get("If-Range")
                padre.pedidos.append({"range": r, "if_range": si_r})
                desde = int(r.split("=")[1].split("-")[0]) if r else 0
                # If-Range: si el etag no coincide, 200 con todo (asi manda HTTP)
                cambio = si_r is not None and si_r.strip('"') != padre.etag
                if padre.ignorar_range or cambio or not r:
                    self._cab(200, len(padre.cuerpo))
                    trozo = padre.cuerpo
                else:
                    trozo = padre.cuerpo[desde:]
                    self._cab(206, len(trozo),
                              f"bytes {desde}-{len(padre.cuerpo)-1}/{len(padre.cuerpo)}")
                if padre.colgar_una_vez:
                    padre.colgar_una_vez = False
                    self.wfile.write(trozo[:len(trozo) // 2])
                    self.wfile.flush()
                    time.sleep(descargar.ESPERA * 3)   # mudo, sin cerrar
                    return
                if padre.cortar_cada:
                    # manda un pedazo y corta la conexion sin avisar, como una
                    # red que se cae: la proxima vez se reanuda desde ahi
                    self.wfile.write(trozo[:padre.cortar_cada])
                    self.wfile.flush()
                    self.close_connection = True
                    return
                if padre.recortar:
                    self.wfile.write(trozo[:-padre.recortar])
                    self.wfile.flush()
                    time.sleep(descargar.ESPERA * 3)
                    return
                self.wfile.write(trozo)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Mano)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        descargar.BASE = f"http://127.0.0.1:{self.http.server_address[1]}/"

    def cerrar(self):
        self.http.shutdown()


def limpiar(contenido=None, etag=None):
    for x in (DEST, DEST + ".meta.json"):
        if os.path.exists(x):
            os.remove(x)
    if contenido is not None:
        with open(DEST, "wb") as f:
            f.write(contenido)
    if etag is not None:
        with open(DEST + ".meta.json", "w") as f:
            json.dump({"etag": etag, "completo": True}, f)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def correr():
    descargar.ESPERA = 2
    srv = Servidor()
    fallos = []

    def revisar(nombre, condicion, detalle=""):
        print(f"  {'OK  ' if condicion else 'FALLA'}  {nombre}" + (f"  {detalle}" if detalle else ""))
        if not condicion:
            fallos.append(nombre)

    try:
        # ---------- A: cuelgue a mitad, debe reanudar sin perder bytes ----------
        print("\nA  el servidor se cuelga a mitad y no cierra la conexion")
        limpiar()
        srv.colgar_una_vez = True
        srv.pedidos.clear()
        info = descargar.cabecera_remota("x.bin")
        descargar.bajar(info, DEST, avisar=lambda t: None)
        datos = open(DEST, "rb").read()
        revisar("termina con el archivo completo y correcto", sha(datos) == sha(NUEVO))
        revisar("reanudo con Range en vez de empezar de cero",
                any(p["range"] for p in srv.pedidos[1:]),
                f"(pedidos: {[p['range'] for p in srv.pedidos]})")

        # ---------- B: pedazo local de otro corte ----------
        print("\nB  el pedazo local es del corte de AYER (etag distinto)")
        limpiar(contenido=VIEJO, etag="viejo")
        srv.etag = "nuevo"
        srv.pedidos.clear()
        info = descargar.cabecera_remota("x.bin")
        descargar.bajar(info, DEST, avisar=lambda t: None)
        datos = open(DEST, "rb").read()
        revisar("descarta el pedazo viejo y baja de cero", sha(datos) == sha(NUEVO))
        revisar("no mando ningun Range", not any(p["range"] for p in srv.pedidos))
        revisar("el archivo NO quedo pegoteado (viejo + cola del nuevo)",
                not datos.startswith(VIEJO[:1000]))

        # ---------- C: el servidor ignora Range ----------
        print("\nC  el servidor ignora Range y manda el archivo completo")
        limpiar(contenido=NUEVO[:900_000], etag="nuevo")   # pedazo de la MISMA generacion
        srv.ignorar_range = True
        srv.pedidos.clear()
        info = descargar.cabecera_remota("x.bin")
        descargar.bajar(info, DEST, avisar=lambda t: None)
        datos = open(DEST, "rb").read()
        revisar("detecta el 200 y reescribe en vez de anexar", sha(datos) == sha(NUEVO),
                f"({len(datos):,} B, esperado {len(NUEVO):,})")
        srv.ignorar_range = False

        # ---------- D: el servidor manda menos de lo que declara ----------
        print("\nD  el servidor manda menos bytes de los que declara")
        limpiar()
        srv.recortar = 500_000
        descargar.SIN_AVANCE = 2
        descargar.ESPERA_MIN = 0
        info = descargar.cabecera_remota("x.bin")
        try:
            descargar.bajar(info, DEST, avisar=lambda t: None)
            revisar("aborta en vez de dar por buena una descarga corta", False)
        except RuntimeError as e:
            revisar("aborta en vez de dar por buena una descarga corta",
                    "incompleta" in str(e))
            print(f"         mensaje: {str(e).splitlines()[0][:76]}...")
        descargar.SIN_AVANCE = 12
        descargar.ESPERA_MIN = 5
        srv.recortar = 0

        # ---------- E: red intermitente, pero con avance ----------
        print("\nE  la conexion se corta todo el tiempo pero la descarga avanza")
        limpiar()
        srv.cortar_cada = 120_000          # se cae cada 120 KB
        descargar.ESPERA_MIN = 0           # sin esperas, para que la prueba corra
        srv.pedidos.clear()
        info = descargar.cabecera_remota("x.bin")
        descargar.bajar(info, DEST, avisar=lambda t: None)
        datos = open(DEST, "rb").read()
        revisar("termina igual, pese a cortarse muchas veces",
                sha(datos) == sha(NUEVO),
                f"({len(srv.pedidos)} conexiones para {len(NUEVO):,} bytes)")
        revisar("no se rindio por cantidad de cortes",
                len(srv.pedidos) > descargar.SIN_AVANCE,
                f"(hubo {len(srv.pedidos)} cortes, el tope de SEGUIDOS sin avanzar "
                f"es {descargar.SIN_AVANCE})")
        srv.cortar_cada = 0
        descargar.ESPERA_MIN = 5

        # ---------- F: republicado despues del HEAD ----------
        print("\nF  el archivo se republica entre la consulta y la descarga")
        for que, cuerpo, etag, pedazo in (
                ("mas grande", NUEVO + VIEJO, "nuevo", None),
                ("mas chico", VIEJO, "nuevo", None),
                ("del mismo tamanio", NUEVO[::-1], "otro", None),
                ("a mitad de la descarga", NUEVO[::-1], "otro",
                 NUEVO[:900_000])):
            srv.cuerpo, srv.etag = NUEVO, "nuevo"
            limpiar(contenido=pedazo, etag="nuevo" if pedazo else None)
            info = descargar.cabecera_remota("x.bin")
            srv.cuerpo, srv.etag = cuerpo, etag
            srv.pedidos.clear()
            corte = lambda: len(srv.pedidos) > 3
            try:
                descargar.bajar(info, DEST, avisar=lambda t: None,
                                cancelado=corte)
                revisar(f"{que}: se detiene", False)
            except (RuntimeError, descargar.Cancelado) as e:
                revisar(f"{que}: se detiene tras un solo pedido y lo dice",
                        len(srv.pedidos) == 1 and "republicó" in str(e),
                        f"({len(srv.pedidos)} pedido(s))")

    finally:
        srv.cerrar()
        for x in (DEST, DEST + ".meta.json"):
            if os.path.exists(x):
                os.remove(x)

    print()
    if fallos:
        print(f"FALLARON {len(fallos)}: " + ", ".join(fallos))
        return 1
    print("las 6 pruebas pasan.")
    return 0


if __name__ == "__main__":
    sys.exit(correr())
