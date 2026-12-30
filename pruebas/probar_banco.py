#!/usr/bin/env python3
"""La descarga del Banco de Inversiones en paralelo.

Cubre lo que no se puede romper al hacer varias consultas a la vez: que se
respete el tope de consultas simultaneas, que frene sola cuando el servidor
falla, que un CUI que falla se reintente, que lo ya consultado no se vuelva a
pedir y que cancelar deje el avance guardado. Nunca sale a la red: la
consulta se reemplaza por una falsa.
"""
import datetime, json, os, sys, tempfile, shutil, threading, time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))

import pyarrow as pa, pyarrow.parquet as pq
import banco, derivadas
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
    return con_falso(falso, lambda: banco.traer(
        cuis, destino, avisar=lambda *_: None, pausa=0, **kw))


def con_falso(falso, hacer):
    viejo_c, viejo_ctx, vieja_espera = banco.consultar, banco._contexto, banco.ESPERA_MIN
    vieja_pausa, banco.PAUSA_MAX = banco.PAUSA_MAX, 0.01
    banco.consultar = falso
    banco._contexto = lambda: None
    banco.ESPERA_MIN = 0.01
    try:
        return hacer()
    finally:
        banco.consultar, banco._contexto, banco.ESPERA_MIN = viejo_c, viejo_ctx, vieja_espera
        banco.PAUSA_MAX = vieja_pausa


def guardar(destino, estados, refrescado=None):
    """Un parquet anterior, con el nombre «viejo» en cada fila."""
    os.makedirs(os.path.dirname(destino))
    filas = [dict(banco._fila(c, {"DES_ESTADO": e, "DES_NOMBRE": "viejo"}))
             for c, e in estados.items()]
    t = pa.table({c: pa.array([f[c] for f in filas],
                              pa.float64() if c in banco.MONTOS else pa.string())
                  for c in banco.COLUMNAS})
    if refrescado:
        t = t.replace_schema_metadata({"refrescado": refrescado})
    pq.write_table(t, destino)


def nombres(destino):
    t = pq.read_table(destino).to_pylist()
    return {f["CUI"]: f["NOMBRE"] for f in t}


def probar_refresco(tmp):
    hoy = datetime.date.today().isoformat()
    estados = {"2001": "ACTIVO", "2002": "CERRADO", "2003": "ELIMINADO",
               "2004": "DESACTIVADO PERMANENTE", "2005": "DESACTIVADO TEMPORAL",
               "2006": "NO REGISTRADO", "2007": "ESTADO NUEVO"}
    cambian = {"2001", "2005", "2006", "2007"}

    # --- que se pide, y desde donde ------------------------------------
    destino = os.path.join(tmp, "r1", "banco_inversiones.parquet")
    guardar(destino, estados, "2026-01-15")
    todos = list(estados) + ["2008"]
    f = Falso()
    correr(f, todos, destino)
    ok(f.pedidos == ["2008"] and banco.ultimo_refresco(destino) == "2026-01-15",
       "sin refrescar solo pide el nuevo, y la fecha no cambia")
    f = Falso()
    r = correr(f, todos + ["2009"], destino, refrescar=True)
    ok(sorted(f.pedidos) == sorted(cambian | {"2008", "2009"}),
       "refrescar pide lo que puede cambiar y lo nuevo, no lo cerrado")
    n = nombres(destino)
    ok({c for c in n if n[c] == "viejo"} == {"2002", "2003", "2004"}
       and set(n) == set(todos) | {"2009"} and r["completa"],
       "lo refrescado trae el dato nuevo y no se pierde ninguna fila")
    ok(banco.ultimo_refresco(destino) == hoy, "y queda la fecha de hoy")

    destino = os.path.join(tmp, "r2", "banco_inversiones.parquet")
    guardar(destino, estados)
    ok(banco.ultimo_refresco(destino) is None, "un archivo anterior no trae fecha")
    correr(Falso(), todos, destino)
    ok(banco.ultimo_refresco(destino) is None,
       "sumar un CUI nuevo no cuenta como actualizacion completa")
    destino = os.path.join(tmp, "r3", "banco_inversiones.parquet")
    correr(Falso(), todos, destino)
    ok(banco.ultimo_refresco(destino) == hoy,
       "la primera descarga completa consulta todo: tiene fecha")

    # --- cortar y seguir -----------------------------------------------
    cuis = [str(2000 + i) for i in range(40)]
    destino = os.path.join(tmp, "r4", "banco_inversiones.parquet")
    guardar(destino, {c: "ACTIVO" for c in cuis}, "2026-01-15")
    with open(destino + ".parcial.jsonl", "w", encoding="utf-8") as fh:
        for c in cuis[:39]:
            fh.write(json.dumps(banco._fila(c, {"DES_ESTADO": "ACTIVO",
                                                "DES_NOMBRE": "mas viejo"}))
                     + "\n")
    antes = open(destino, "rb").read()
    f = Falso(demora=0.01)
    try:
        correr(f, cuis, destino, refrescar=True,
               cancelado=lambda: len(f.pedidos) >= 12)
        cortado = False
    except Cancelado:
        cortado = True
    ok(cortado and open(destino, "rb").read() == antes,
       "cancelar el refresco deja el parquet como estaba")
    f2 = Falso()
    correr(f2, cuis + ["2999"], destino)
    ok(f2.pedidos == ["2999"] and set(nombres(destino).values())
       == {"viejo", "proyecto 2999"}
       and banco.ultimo_refresco(destino) == "2026-01-15",
       "una corrida normal en el medio no pisa filas con un parcial viejo")
    f3 = Falso()
    correr(f3, cuis, destino, refrescar=True)
    repetidos = set(f.pedidos) & set(f3.pedidos)
    ok(0 < len(f3.pedidos) < 40 and len(repetidos) <= banco.PARALELO
       and set(f.pedidos) | set(f3.pedidos) == set(cuis),
       "al volver a ACTUALIZAR sigue con lo que faltaba")
    ok("viejo" not in nombres(destino).values()
       and banco.ultimo_refresco(destino) == hoy,
       "y al terminar no queda ninguna fila vieja")
    f4 = Falso()
    correr(f4, cuis, destino, refrescar=True)
    ok(sorted(f4.pedidos) == cuis,
       "terminado uno, el siguiente refresco empieza de nuevo")

    # --- fallas --------------------------------------------------------
    destino = os.path.join(tmp, "r5", "banco_inversiones.parquet")
    guardar(destino, {c: "ACTIVO" for c in cuis}, "2026-01-15")
    r = correr(Falso(fallar={c: 99 for c in cuis[:5]}), cuis, destino,
               refrescar=True)
    n = nombres(destino)
    ok(r["fallidos"] == 5 and set(n) == set(cuis)
       and {c for c in n if n[c] == "viejo"} == set(cuis[:5]),
       "un CUI que falla conserva la fila que tenia")
    ok(not r["completa"] and banco.ultimo_refresco(destino) == "2026-01-15",
       "con muchas fallas no cuenta como actualizacion completa")
    f = Falso()
    correr(f, cuis, destino, refrescar=True)
    ok(sorted(f.pedidos) == cuis[:5] and banco.ultimo_refresco(destino) == hoy,
       "la siguiente pide solo los que fallaron y entonces si")
    muchos = [str(3000 + i) for i in range(100)]
    destino = os.path.join(tmp, "r6", "banco_inversiones.parquet")
    guardar(destino, {c: "ACTIVO" for c in muchos})
    r = correr(Falso(demora=0, fallar={muchos[0]: 99}), muchos, destino,
               refrescar=True)
    ok(r["fallidos"] == 1 and r["completa"]
       and nombres(destino)[muchos[0]] == "viejo",
       "un CUI suelto que siempre falla no traba la actualizacion")

    # --- por el camino de la app ---------------------------------------
    carpeta = os.path.join(tmp, "r7")
    destino = os.path.join(carpeta, "banco_inversiones.parquet")
    guardar(destino, {"2001": "ACTIVO", "2002": "CERRADO"})
    gasto = os.path.join(carpeta, "g.parquet")
    pq.write_table(pa.table({"PRODUCTO_PROYECTO": ["2001", "2002", "3000"]}),
                   gasto)
    pedir = lambda f, **kw: con_falso(f, lambda: derivadas.correr(
        None, gasto, carpeta, avisar=None, tablas=["banco_inversiones"], **kw))
    f = Falso()
    r = pedir(f)
    ok(f.pedidos == [] and r["avisos"] == [],
       "derivadas, sin pedirlo, no vuelve a consultar lo que ya esta")
    f = Falso(fallar={"2001": 99})
    r = pedir(f, refrescar_banco=True)
    ok(set(f.pedidos) == {"2001"} and len(r["avisos"]) == 1
       and "1 proyecto(s)" in r["avisos"][0],
       "derivadas con refrescar_banco: el cierre dice cuantos no se pudieron")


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

        probar_refresco(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    print("todo bien" if not fallos else f"{len(fallos)} fallas")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
