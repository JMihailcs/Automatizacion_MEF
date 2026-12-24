#!/usr/bin/env python3
"""La descarga del Banco de Inversiones en paralelo.

Cubre lo que no se puede romper al hacer varias consultas a la vez: que se
respete el tope de consultas simultaneas, que frene sola cuando el servidor
falla, que un CUI que falla se reintente, que lo ya consultado no se vuelva a
pedir y que cancelar deje el avance guardado. Nunca sale a la red: la
consulta se reemplaza por una falsa.
"""
import json, os, sys, tempfile, shutil, threading, time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import pyarrow.parquet as pq
import banco
from cancelar import Cancelado

fallos = []


def ok(cond, que):
    print(f"  {'OK  ' if cond else 'FALLA'}  {que}")
    if not cond:
        fallos.append(que)


class Falso:
    """Consulta falsa: cuenta cuantas hay a la vez y puede fallar a pedido."""

    def __init__(self, demora=0.02, fallar=None):
        self.demora = demora
        self.fallar = fallar or {}      # cui -> veces que falla antes de andar
        self.lock = threading.Lock()
        self.activas = 0
        self.pico = 0
        self.pedidos = []

    def __call__(self, cui, ctx=None, intentos=None, cancelado=None):
        with self.lock:
            self.activas += 1
            self.pico = max(self.pico, self.activas)
            self.pedidos.append(cui)
            falla = self.fallar.get(cui, 0) > 0
            if falla:
                self.fallar[cui] -= 1
        try:
            time.sleep(self.demora)
            if falla:
                raise RuntimeError(f"no se pudo consultar el CUI {cui}: 503")
            return banco._fila(cui, {"DES_ESTADO": "ACTIVO",
                                     "DES_NOMBRE": f"proyecto {cui}"})
        finally:
            with self.lock:
                self.activas -= 1


def correr(falso, cuis, destino, **kw):
    viejo_c, viejo_ctx, vieja_espera = banco.consultar, banco._contexto, banco.ESPERA_MIN
    banco.consultar = falso
    banco._contexto = lambda: None
    banco.ESPERA_MIN = 0.01
    try:
        return banco.traer(cuis, destino, avisar=lambda *_: None, pausa=0, **kw)
    finally:
        banco.consultar, banco._contexto, banco.ESPERA_MIN = viejo_c, viejo_ctx, vieja_espera


def main():
    tmp = tempfile.mkdtemp(prefix="mefbanco")
    try:
        cuis = [str(2000000 + i) for i in range(40)]

        # --- 1. paralelo, sin pasar el tope, mismo resultado ---------------
        destino = os.path.join(tmp, "a", "banco_inversiones.parquet")
        f = Falso()
        r = correr(f, cuis, destino, paralelo=4)
        t = pq.read_table(destino)
        ok(f.pico > 1, f"hace consultas a la vez (pico {f.pico})")
        ok(f.pico <= 4, "nunca pasa de 4 consultas a la vez")
        ok(t.column("CUI").to_pylist() == cuis, "el parquet sale en el orden de los CUI")
        ok(t.schema.names == banco.COLUMNAS, "el parquet conserva sus columnas")
        ok(r["filas"] == 40 and r["fallidos"] == 0, "trae los 40 sin errores")
        ok(not os.path.exists(destino + ".parcial.jsonl"),
           "completo, el parcial se borra")

        # --- 2. lo ya consultado no se vuelve a pedir ----------------------
        f2 = Falso()
        correr(f2, cuis + ["2999999"], destino, paralelo=4)
        ok(f2.pedidos == ["2999999"], "la segunda corrida solo pide el CUI nuevo")

        # --- 3. un CUI que falla se reintenta y el ritmo baja ---------------
        destino = os.path.join(tmp, "b", "banco_inversiones.parquet")
        f3 = Falso(fallar={cuis[3]: 2})
        r = correr(f3, cuis, destino, paralelo=4)
        ok(r["fallidos"] == 0 and r["filas"] == 40,
           "dos fallas seguidas de un CUI se recuperan con reintento")
        ok(f3.pedidos.count(cuis[3]) == 3, "ese CUI se pidio 3 veces")

        destino = os.path.join(tmp, "c", "banco_inversiones.parquet")
        f4 = Falso(fallar={cuis[5]: 99})
        r = correr(f4, cuis, destino, paralelo=4)
        ok(r["fallidos"] == 1 and r["filas"] == 39,
           f"tras {banco.INTENTOS} intentos se da por fallido y sigue con el resto")
        ok(f4.pedidos.count(cuis[5]) == banco.INTENTOS,
           "no reintenta mas alla de INTENTOS")

        ritmo = banco._Ritmo(4, 0.25)
        ritmo.mal()
        ok(ritmo.limite == 2 and ritmo.pausa == 0.5, "un error: la mitad de consultas y el doble de pausa")
        ritmo.mal(); ritmo.mal()
        ok(ritmo.limite == 1, "nunca baja de 1 consulta")
        for _ in range(10):
            ritmo.mal()
        ok(ritmo.pausa <= banco.PAUSA_MAX, "la pausa tiene techo")
        for _ in range(banco.SANAS_PARA_SUBIR * 10):
            ritmo.bien()
        ok(ritmo.limite == 4 and ritmo.pausa == 0.25,
           "con respuestas buenas vuelve al ritmo normal y no lo pasa")

        # --- 4. cancelar deja el avance para reanudar ----------------------
        destino = os.path.join(tmp, "d", "banco_inversiones.parquet")
        f5 = Falso(demora=0.01)
        parar = lambda: len(f5.pedidos) >= 12
        try:
            correr(f5, cuis, destino, paralelo=4, cancelado=parar)
            ok(False, "cancelar levanta Cancelado")
        except Cancelado:
            ok(True, "cancelar levanta Cancelado")
        parcial = destino + ".parcial.jsonl"
        with open(parcial, encoding="utf-8") as fh:
            lineas = [json.loads(x) for x in fh if x.strip()]
        ok(len(lineas) > 0, f"el avance quedo guardado ({len(lineas)} CUI)")
        f6 = Falso()
        r = correr(f6, cuis, destino, paralelo=4)
        hechos = {l["CUI"] for l in lineas}
        ok(not (set(f6.pedidos) & hechos), "al reanudar no repite lo guardado")
        ok(r["filas"] == 40, "al reanudar completa los 40")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    print("todo bien" if not fallos else f"{len(fallos)} fallas")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
