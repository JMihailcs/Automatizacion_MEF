#!/usr/bin/env python3
"""Descarga reanudable y verificada de un CSV (MEF, MTPE). Porta bajar.sh a Python.

bajar.sh no corre en Windows (bash + curl). La logica es la misma y las razones
tambien, documentadas en PLAN.md §2:

  - El servidor SE CUELGA a media transferencia sin cerrar la conexion. Medido:
    se detuvo a los 300 MB de 371 y quedo 18 min sin enviar un byte. Por eso
    cada lectura del socket tiene timeout: una conexion estancada se aborta en
    vez de esperar para siempre.
  - Se reanuda con Range (el servidor responde Accept-Ranges: bytes).
  - Al final se comparan los bytes contra Content-Length y se ABORTA si no
    coinciden. Una descarga truncada no da error: da menos filas, y el parquet
    queda silenciosamente incompleto. Es el peor modo de fallo del proyecto.

Ademas evita la descarga entera cuando la fuente no publico nada nuevo: guarda
ETag y Content-Length del ultimo corte en <archivo>.meta.json y los compara
con un HEAD de un segundo.
"""
import email.utils
import datetime, errno, json, os, socket, time
import urllib.error, urllib.request

from cancelar import Cancelado, revisar
import tema

BASE = "https://fs.datosabiertos.mef.gob.pe/datastorefiles/"
AGENTE = "automatizacion-mef/1.0 (Camara de Comercio del Cusco)"
ESPERA = 30          # segundos sin recibir un byte antes de cortar la conexion
SIN_AVANCE = 12      # intentos SEGUIDOS sin bajar un solo byte antes de rendirse
ESPERA_MIN = 5       # primera espera entre reintentos
ESPERA_MAX = 120     # tope de la espera, que crece al doble cada fallo
TROZO = 1 << 20      # cuanto se pide por lectura
AVISO_CADA = 1 << 20 # cada cuanto se informa el avance


def explicar(e):
    """Traduce una falla de red a algo que se pueda accionar.

    Quien usa esto no es quien lo programo: "URLError: <urlopen error [Errno
    -3]>" no le dice que hacer. En una red de oficina los motivos tipicos son
    el cortafuegos, el proxy y el certificado, y cada uno se resuelve distinto.
    """
    import ssl as _ssl
    motivo = getattr(e, "reason", e)

    if isinstance(motivo, _ssl.SSLCertVerificationError):
        return ("No se pudo verificar el certificado del MEF.\n\n"
                "Suele pasar en redes de oficina que abren el trafico HTTPS con "
                "un proxy propio. Pedir a sistemas el certificado de la empresa, "
                "o ejecutar esto desde otra red.\n\n"
                "Para confirmarlo: python diagnostico/d9_red.py")
    if isinstance(motivo, socket.gaierror):
        return ("No se pudo resolver la direccion del MEF.\n\n"
                "O no hay conexion a internet, o la red bloquea ese destino.\n\n"
                "Para confirmarlo: python diagnostico/d9_red.py")
    if isinstance(motivo, (TimeoutError, socket.timeout)):
        return ("El MEF no respondio a tiempo.\n\n"
                "Puede estar caido, o la red puede estar bloqueando el destino. "
                "Lo ya descargado queda en disco: al volver la conexion, el boton "
                "reanuda desde ahi.")
    if isinstance(motivo, ConnectionRefusedError) or isinstance(motivo, OSError):
        return ("No se pudo conectar con el MEF.\n\n"
                "Si desde otra red si funciona, es el cortafuegos de esta: hay que "
                "pedir que habiliten fs.datosabiertos.mef.gob.pe por el puerto 443."
                "\n\nPara confirmarlo: python diagnostico/d9_red.py")
    if isinstance(e, urllib.error.HTTPError) and e.code in (401, 407):
        return ("El proxy de la red pide usuario y contrasena.\n\n"
                "Configurar la variable HTTPS_PROXY con las credenciales, o "
                "ejecutar esto desde otra red.")
    return f"{type(e).__name__}: {e}"


def _dormir(segundos, cancelado=None):
    """Espera, pero atendiendo la cancelacion: con la red caida la espera
    llega a dos minutos y el usuario no puede quedarse sin poder cortar."""
    fin = time.monotonic() + segundos
    while True:
        revisar(cancelado)
        resta = fin - time.monotonic()
        if resta <= 0:
            return
        time.sleep(min(0.5, resta))


def _abrir(url, cabeceras=None, metodo="GET"):
    cab = {"User-Agent": AGENTE}
    cab.update(cabeceras or {})
    req = urllib.request.Request(url, headers=cab, method=metodo)
    return urllib.request.urlopen(req, timeout=ESPERA)


def cabecera_remota(nombre, intentos=4, avisar=None, cancelado=None,
                    url=None, fuente="el MEF"):
    """HEAD: cuanto pesa y de cuando es. Un segundo, contra cientos de MB.

    Reintenta: con una conexion intermitente, que la red este caida justo en
    este instante no es razon para abortar toda la corrida.

    `url` sirve para un archivo que no esta en el servidor del MEF (el MTPE);
    sin `url` se arma con BASE + nombre. `bajar` usa la misma direccion, y
    `fuente` es como se nombra a quien publica en los avisos.
    """
    # avisar puede llegar en None desde el flujo multi-anio, que silencia
    # los mensajes por anio. Se normaliza aca y no se protege cada llamada.
    avisar = avisar or (lambda *_: None)
    for intento in range(1, intentos + 1):
        try:
            return _cabecera(nombre, url, fuente)
        except urllib.error.HTTPError:
            raise                      # 404 y demas son respuestas, no fallas de red
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            if intento == intentos:
                raise
            if avisar:
                avisar(f"sin conexion al consultar {fuente} ({type(e).__name__}); "
                       f"reintento {intento}/{intentos - 1}...")
            _dormir(ESPERA_MIN * intento, cancelado)


def _cabecera(nombre, url=None, fuente="el MEF"):
    with _abrir(url or BASE + nombre, metodo="HEAD") as r:
        h = r.headers
        crudo = h.get("Last-Modified") or ""
        try:
            fecha = email.utils.parsedate_to_datetime(crudo) if crudo else None
        except (TypeError, ValueError):
            fecha = None
        info = {"nombre": nombre,
                "bytes": int(h.get("Content-Length") or 0),
                "modificado": crudo,
                "fecha_corte": fecha,
                "etag": (h.get("ETag") or "").strip('"')}
        if url:
            info["url"], info["fuente"] = url, fuente
        return info


def resolver_anio(anio, candidatos, avisar=print, cancelado=None):
    """Datos del archivo de ese anio, probando los nombres posibles.

    Devuelve None si el MEF no publica ese anio (todos dan 404).
    """
    for nombre in candidatos:
        try:
            info = cabecera_remota(nombre, avisar=avisar, cancelado=cancelado)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue
            raise
        if info["bytes"]:
            return info
    return None


def archivo_vigente(anio=None, avisar=print, patron="{anio}-Ingreso-Diario.csv"):
    """Nombre del diario a usar, sin hardcodear el anio (PLAN.md §8.7).

    En enero el archivo del anio nuevo puede no existir todavia; se cae al
    anterior en vez de fallar.
    """
    # avisar puede llegar en None desde el flujo multi-anio, que silencia
    # los mensajes por anio. Se normaliza aca y no se protege cada llamada.
    avisar = avisar or (lambda *_: None)
    anio = anio or datetime.date.today().year
    ultimo_error = None
    for candidato in (anio, anio - 1):
        nombre = patron.format(anio=candidato)
        try:
            info = cabecera_remota(nombre, avisar=avisar)
            if info["bytes"]:
                if candidato != anio:
                    avisar(f"AVISO: {anio} aun no esta publicado; se usa {candidato}.")
                return info
        except urllib.error.HTTPError as e:
            ultimo_error = e
            if e.code == 404:
                avisar(f"{nombre} todavia no existe en el MEF.")
                continue
            raise
    raise RuntimeError(f"no se encontro el diario de {anio} ni de {anio-1} "
                       f"({ultimo_error})")


def _ruta_meta(destino):
    return destino + ".meta.json"


def meta_local(destino):
    try:
        with open(_ruta_meta(destino), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _guardar_meta(destino, info, completo):
    datos = {k: v for k, v in info.items() if k != "fecha_corte"}
    datos["completo"] = completo
    datos["bajado"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    with open(_ruta_meta(destino), "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)


def _se_puede_reanudar(destino, info):
    """Solo se reanuda si el pedazo local es de LA MISMA generacion del archivo.

    El MEF regenera el archivo entero cada dia y el tamanio cambia. Si se
    reanuda con Range sobre un pedazo de ayer, se pega la cola del archivo
    nuevo al cuerpo del viejo y el total CUADRA con Content-Length: el CSV
    queda corrupto y la verificacion de bytes no lo detecta. El ETag dice si
    es la misma generacion; ademas se manda If-Range, que hace que el servidor
    responda 200 (y no 206) si el archivo cambio.
    """
    previo = meta_local(destino)
    return bool(info["etag"]) and previo.get("etag") == info["etag"]


def ya_esta_al_dia(destino, info):
    """True si el archivo local es exactamente el corte que publica el MEF."""
    if not os.path.exists(destino):
        return False
    if os.path.getsize(destino) != info["bytes"]:
        return False
    return _se_puede_reanudar(destino, info)


def hay_espacio(destino, bytes_necesarios, margen=1.15):
    """Espacio libre suficiente, con margen. Devuelve (ok, libres, hacen_falta).

    Hace falta antes de empezar: un ano de gasto son ~10 GB y quedarse sin
    disco a mitad deja un archivo truncado y un error poco claro.
    """
    import shutil
    carpeta = os.path.dirname(destino) or "."
    os.makedirs(carpeta, exist_ok=True)
    ya = os.path.getsize(destino) if os.path.exists(destino) else 0
    falta = max(0, int((bytes_necesarios - ya) * margen))
    libres = shutil.disk_usage(carpeta).free
    return libres >= falta, libres, falta


def bajar(info, destino, avisar=print, progreso=None, cancelado=None):
    """Baja (o completa) el archivo y verifica el tamanio final. Aborta si no cuadra."""
    # avisar puede llegar en None desde el flujo multi-anio, que silencia
    # los mensajes por anio. Se normaliza aca y no se protege cada llamada.
    avisar = avisar or (lambda *_: None)
    url = info.get("url") or BASE + info["nombre"]
    fuente = info.get("fuente", "el MEF")
    total = info["bytes"]
    os.makedirs(os.path.dirname(destino) or ".", exist_ok=True)

    ok, libres, falta = hay_espacio(destino, total)
    if not ok:
        raise RuntimeError(
            f"no hay espacio en disco para {info['nombre']}.\n"
            f"  hacen falta {tema.miles(falta/1e9, 1)} GB y hay "
            f"{tema.miles(libres/1e9, 1)} GB libres.\n"
            f"Liberar espacio y volver a intentar: lo ya descargado se conserva.")

    if os.path.exists(destino) and not _se_puede_reanudar(destino, info):
        avisar(f"el archivo local es de un corte anterior de {fuente}: no se "
               "puede reanudar sobre el, se baja de cero.")
        os.remove(destino)
    _guardar_meta(destino, info, completo=False)

    # Se cuentan los intentos SEGUIDOS que no bajaron un solo byte, no los
    # intentos totales. Con una conexion intermitente eso es lo que importa:
    # una descarga de 9,5 GB puede cortarse cincuenta veces y estar avanzando
    # perfectamente. Rendirse por numero total de cortes la condenaria.
    fallidos = 0
    previo = -1
    while True:
        ya = os.path.getsize(destino) if os.path.exists(destino) else 0
        if ya == total:
            break
        if ya > total:
            avisar(f"el archivo local ({tema.miles(ya)} B) es mas grande que el de "
                   f"{fuente} ({tema.miles(total)} B): se baja de cero.")
            os.remove(destino)
            ya = 0
        if ya > previo:
            fallidos = 0               # hubo avance: el contador vuelve a cero
        previo = ya
        if fallidos >= SIN_AVANCE:
            break
        if fallidos or ya:
            avisar(f"{tema.miles(ya)} de {tema.miles(total)} bytes ({100*ya//max(total,1)} %)"
                   + (f" · {fallidos} intento(s) seguidos sin avanzar" if fallidos else ""))
        try:
            cab = {"Range": f"bytes={ya}-",
                   "If-Range": f'"{info["etag"]}"'} if ya else None
            with _abrir(url, cab) as r:
                modo = "ab" if ya else "wb"
                etag = (r.headers.get("ETag") or "").strip('"')
                largo = int(r.headers.get("Content-Length") or total)
                if (etag and info["etag"] and etag != info["etag"]) or (
                        r.status != 206 and largo != total):
                    raise RuntimeError(
                        f"{fuente} republicó {info['nombre']} mientras se "
                        f"descargaba, así que lo bajado ya no sirve. NO se "
                        f"procesa. Volver a presionar el botón: baja la "
                        f"versión nueva desde cero."
                        + (" El MEF regenera cerca de las 13:40 UTC; "
                           "conviene no cruzar esa hora."
                           if fuente == "el MEF" else ""))
                if ya and r.status != 206:
                    # 200 a un pedido con Range y con el mismo archivo es "no
                    # soporto Range": anexar corromperia.
                    avisar("el servidor no permite reanudar: se empieza de "
                           "cero.")
                    ya, modo = 0, "wb"
                with open(destino, modo) as f:
                    # read1 y NO read: read(TROZO) espera el trozo COMPLETO, asi
                    # que si el servidor se cuelga a mitad de un trozo vence el
                    # timeout y se pierde todo lo que ya habia llegado. read1
                    # devuelve lo que haya disponible, se escribe en el acto y el
                    # cuelgue no cuesta un solo byte.
                    ultimo_aviso = ya
                    while True:
                        revisar(cancelado)
                        trozo = r.read1(TROZO)
                        if not trozo:
                            break
                        f.write(trozo)
                        ya += len(trozo)
                        if progreso and ya - ultimo_aviso >= AVISO_CADA:
                            ultimo_aviso = ya
                            progreso(ya, total)
                    if progreso:
                        progreso(ya, total)
        except Cancelado:
            # el pedazo bajado queda en disco y la proxima corrida lo reanuda
            avisar(f"cancelado: quedan {tema.miles(os.path.getsize(destino))} bytes "
                   "en disco para reanudar despues.")
            raise
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            # incluye el socket estancado: la lectura vence a los ESPERA segundos
            if getattr(e, "errno", None) == errno.ENOSPC:
                raise RuntimeError(
                    f"se llenó el disco mientras se descargaba "
                    f"{info['nombre']}. Liberar espacio y volver a intentar: "
                    f"lo ya descargado se conserva.") from None
            fallidos += 1
            espera = min(ESPERA_MIN * 2 ** (fallidos - 1), ESPERA_MAX)
            avisar(f"conexion cortada o estancada ({type(e).__name__}). "
                   f"Reintento en {espera} s.")
            _dormir(espera, cancelado)

    final = os.path.getsize(destino) if os.path.exists(destino) else 0
    if final != total:
        raise RuntimeError(
            f"descarga incompleta: {tema.miles(final)} de {tema.miles(total)} bytes "
            f"({100*final//max(total,1)} %) tras {SIN_AVANCE} intentos seguidos sin "
            f"avanzar. NO se procesa: un CSV truncado da menos filas sin dar error.\n"
            f"Lo descargado queda en disco: al volver la conexion, el botón "
            f"reanuda desde ahí.")
    _guardar_meta(destino, info, completo=True)
    avisar(f"descarga completa y verificada: {tema.miles(final)} bytes.")
    return info


def obtener(carpeta, avisar=print, progreso=None, anio=None):
    """Deja el diario del anio vigente en carpeta/ y devuelve su info de corte."""
    # avisar puede llegar en None desde el flujo multi-anio, que silencia
    # los mensajes por anio. Se normaliza aca y no se protege cada llamada.
    avisar = avisar or (lambda *_: None)
    info = archivo_vigente(anio, avisar)
    destino = os.path.join(carpeta, info["nombre"])
    avisar(f"MEF publica {info['nombre']}: {tema.miles(info['bytes'])} bytes, "
           f"modificado {info['modificado']}.")
    if ya_esta_al_dia(destino, info):
        avisar("el archivo local ya es ese mismo corte: no hace falta bajar 371 MB.")
        info["desde_cache"] = True
    else:
        info["desde_cache"] = False
        bajar(info, destino, avisar, progreso)
    info["ruta"] = destino
    return info


if __name__ == "__main__":
    import sys
    carpeta = sys.argv[1] if len(sys.argv) > 1 else "datos/crudos"
    def barra(hecho, total):
        print(f"\r  {100*hecho//max(total,1):3d} %  {tema.miles(hecho)} / {tema.miles(total)}", end="")
    i = obtener(carpeta, progreso=barra)
    print()
    print(i["ruta"])
