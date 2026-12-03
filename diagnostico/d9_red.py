#!/usr/bin/env python3
"""D9 - Por que no se llega al MEF desde esta red.

Correr EN LA MAQUINA Y LA RED donde falla (el CEE), y pegar la salida entera.

Hay cuatro motivos distintos por los que una red corporativa bloquea esto, y
cada uno se arregla de forma diferente. Este script los separa:

  1. DNS       el nombre no resuelve, o resuelve a una IP de bloqueo
  2. TCP       resuelve pero no deja abrir el puerto 443 (cortafuegos)
  3. TLS       abre, pero el certificado lo firma la empresa y no una autoridad
               publica: es un proxy que abre el trafico (muy comun)
  4. PROXY     hay que pasar por un proxy, con o sin usuario y contrasena
  5. SIN IPv4  la red solo tiene salida IPv6 y el MEF solo tiene IPv4. Medido
               en el CEE el 2026-12-03: pypi y Google si andan (tienen IPv6),
               el MEF no. Es el caso mas confuso, porque "hay internet".

  python diagnostico/d9_red.py
"""
import os, socket, ssl, sys, urllib.error, urllib.request

HOSTS = ["fs.datosabiertos.mef.gob.pe",   # el de los archivos: el que importa
         "datosabiertos.mef.gob.pe",      # el portal
         "pypi.org"]                      # control: internet en general
ARCHIVO = "https://fs.datosabiertos.mef.gob.pe/datastorefiles/2026-Ingreso-Diario.csv"
ESPERA = 12


def titulo(t):
    print(f"\n=== {t} ===")


def paso1_dns():
    titulo("1. DNS: resuelve el nombre?")
    ips = {}
    for h in HOSTS:
        try:
            ip = socket.gethostbyname(h)
            ips[h] = ip
            print(f"  OK    {h:<32} -> {ip}")
        except OSError as e:
            ips[h] = None
            print(f"  FALLA {h:<32} -> no resuelve ({e})")
    return ips


def paso2_tcp(ips):
    titulo("2. TCP: deja abrir el puerto 443?")
    abiertos = {}
    for h, ip in ips.items():
        if not ip:
            abiertos[h] = None
            continue
        s = socket.socket()
        s.settimeout(ESPERA)
        try:
            s.connect((ip, 443))
            abiertos[h] = True
            print(f"  OK    {h:<32} puerto 443 abierto")
        except OSError as e:
            abiertos[h] = False
            print(f"  FALLA {h:<32} {type(e).__name__}: {e}")
        finally:
            s.close()
    return abiertos


def paso3_tls(abiertos):
    titulo("3. TLS: quien firma el certificado?")
    print("  Si el emisor NO es una autoridad publica conocida, la red esta")
    print("  abriendo el trafico con un proxy propio. Ese es el caso mas comun")
    print("  en una red de oficina, y tiene arreglo.\n")
    for h, ok in abiertos.items():
        if not ok:
            continue
        ctx = ssl.create_default_context()
        try:
            with socket.create_connection((h, 443), ESPERA) as cru:
                with ctx.wrap_socket(cru, server_hostname=h) as tls:
                    cert = tls.getpeercert()
            emisor = dict(x[0] for x in cert.get("issuer", ()))
            print(f"  OK    {h:<32} emisor: {emisor.get('organizationName', '?')}")
        except ssl.SSLCertVerificationError as e:
            print(f"  FALLA {h:<32} el certificado no valida: {e.verify_message}")
            print(f"        -> casi seguro un proxy de la red que abre el HTTPS")
        except OSError as e:
            print(f"  FALLA {h:<32} {type(e).__name__}: {e}")


def paso4_proxy():
    titulo("4. PROXY: hay uno configurado?")
    detectados = urllib.request.getproxies()
    if detectados:
        for k, v in detectados.items():
            # no se imprime la contrasena si viniera dentro de la URL
            limpio = v
            if "@" in v:
                limpio = v.split("://")[0] + "://(usuario oculto)@" + v.split("@")[-1]
            print(f"  {k:<8} {limpio}")
    else:
        print("  ninguno. Si la oficina exige proxy y no esta configurado,")
        print("  todo HTTPS hacia afuera va a fallar.")
    for v in ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY"):
        print(f"  {v:<12} {os.environ.get(v) or os.environ.get(v.lower()) or '(sin definir)'}")


def paso_protocolos():
    """IPv4 e IPv6 por separado. Una red solo-IPv6 parece funcionar: los sitios
    grandes tienen IPv6 y responden, pero cualquier servidor que solo tenga
    IPv4 -como el del MEF- queda inalcanzable."""
    titulo("5. IPv4 e IPv6 por separado")
    r = {}
    for etiqueta, fam, destino in (
            ("IPv4", socket.AF_INET,  ("1.1.1.1", 443)),
            ("IPv6", socket.AF_INET6, ("2606:4700:4700::1111", 443))):
        s = socket.socket(fam, socket.SOCK_STREAM)
        s.settimeout(ESPERA)
        try:
            s.connect(destino)
            r[etiqueta] = True
            print(f"  OK    salida {etiqueta}")
        except OSError as e:
            r[etiqueta] = False
            print(f"  FALLA salida {etiqueta}: {type(e).__name__} ({e.errno})")
        finally:
            s.close()

    # NAT64: si la red lo tuviera, un host sin IPv6 se resolveria a 64:ff9b::
    hay_nat64 = False
    try:
        for x in socket.getaddrinfo("fs.datosabiertos.mef.gob.pe", 443, socket.AF_INET6):
            if x[4][0].lower().startswith("64:ff9b"):
                hay_nat64 = True
    except OSError:
        pass
    print(f"  {'OK   ' if hay_nat64 else 'FALLA'} NAT64 "
          f"{'disponible' if hay_nat64 else 'no disponible'}"
          f"{'' if hay_nat64 else ' (sin el, una red solo-IPv6 no alcanza al MEF)'}")
    return r, hay_nat64


def paso6_app():
    titulo("6. La peticion que hace la aplicacion")
    req = urllib.request.Request(
        ARCHIVO, method="HEAD",
        headers={"User-Agent": "automatizacion-mef/1.0 (diagnostico)"})
    try:
        with urllib.request.urlopen(req, timeout=ESPERA) as r:
            print(f"  OK    HTTP {r.status}")
            for c in ("Content-Length", "Last-Modified", "ETag"):
                print(f"        {c}: {r.headers.get(c)}")
            print("\n  >>> La red SI permite llegar al MEF. El problema es otro.")
    except urllib.error.HTTPError as e:
        print(f"  El servidor contesto HTTP {e.code}: {e.reason}")
        if e.code in (401, 407):
            print("  >>> Es el proxy pidiendo usuario y contrasena.")
    except urllib.error.URLError as e:
        print(f"  FALLA {type(e.reason).__name__}: {e.reason}")
    except OSError as e:
        print(f"  FALLA {type(e).__name__}: {e}")


def main():
    print("D9 - diagnostico de red hacia el MEF")
    print(f"python {sys.version.split()[0]} en {sys.platform}")
    ips = paso1_dns()
    abiertos = paso2_tcp(ips)
    paso3_tls(abiertos)
    paso4_proxy()
    proto, nat64 = paso_protocolos()
    paso6_app()

    titulo("Lectura rapida")
    mef = any(abiertos.get(h) for h in HOSTS[:2])
    control = abiertos.get("pypi.org")
    if mef:
        print("  Se llega al MEF por TCP. Si aun asi la app falla, mirar el")
        print("  paso 3 (certificado) y el paso 6 (la peticion real).")
    elif proto.get("IPv6") and not proto.get("IPv4") and not nat64:
        print("  LA RED SOLO TIENE SALIDA IPv6, Y EL MEF SOLO TIENE IPv4.")
        print("  No hay ningun bloqueo al MEF: lo que falta es IPv4. Por eso")
        print("  Google y pypi si andan (tienen IPv6) y el MEF no.")
        print("  Lo que hay que pedir a sistemas es UNA de estas dos:")
        print("    - habilitar salida IPv4 en esta red, o")
        print("    - habilitar NAT64 + DNS64.")
        print("  Afecta a cualquier servicio sin IPv6, no solo al MEF.")
    elif control:
        print("  Hay internet (pypi responde) pero NO se llega al MEF.")
        print("  Es la red la que bloquea especificamente ese destino:")
        print("  hay que pedir a sistemas que habiliten")
        print("    fs.datosabiertos.mef.gob.pe  y  datosabiertos.mef.gob.pe")
        print("  por el puerto 443.")
    elif not proto.get("IPv4") and not proto.get("IPv6"):
        print("  No sale nada, por ningun protocolo. O no hay internet, o todo")
        print("  sale por un proxy que no esta configurado (ver el paso 4).")
    else:
        print("  Revisar los pasos de arriba: el patron no encaja con ningun")
        print("  caso conocido.")


if __name__ == "__main__":
    main()
