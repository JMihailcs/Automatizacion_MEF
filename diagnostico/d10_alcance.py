#!/usr/bin/env python3
"""D10 - Que sitios se alcanzan desde esta red y cuales no.

Pensado para mostrarselo a alguien. En una red solo-IPv6 el sintoma confunde:
"hay internet" es cierto, Google y Facebook abren, pero todo servicio que solo
publique IPv4 queda inalcanzable. Esta lista lo hace visible de un vistazo.

  python diagnostico/d10_alcance.py
"""
import concurrent.futures as hilos
import socket, sys

ESPERA = 6

SITIOS = [
    ("Estado peruano y datos", [
        ("MEF - archivos de datos abiertos", "fs.datosabiertos.mef.gob.pe"),
        ("MEF - portal de datos abiertos",   "datosabiertos.mef.gob.pe"),
        ("MEF - portal institucional",       "www.mef.gob.pe"),
        ("MEF - Consulta Amigable",          "apps5.mineco.gob.pe"),
        ("Plataforma del Estado (gob.pe)",   "www.gob.pe"),
        ("Datos Abiertos del Estado",        "www.datosabiertos.gob.pe"),
        ("INEI",                             "www.inei.gob.pe"),
        ("SUNAT",                            "www.sunat.gob.pe"),
        ("BCRP",                             "www.bcrp.gob.pe"),
        ("SBS",                              "www.sbs.gob.pe"),
    ]),
    # Microsoft esta partido a proposito: parte de sus dominios tienen IPv6 y
    # abren, y parte no. Mostrarlo evita la objecion de "pero Office si me
    # abre": lo que no abre es Power BI y OneDrive, que son los que se usan.
    ("Herramientas de trabajo", [
        ("Power BI",                         "app.powerbi.com"),
        ("OneDrive",                         "onedrive.live.com"),
        ("GitHub",                           "github.com"),
        ("Overleaf (redaccion de informes)", "www.overleaf.com"),
        ("Microsoft 365 (portal)",           "m365.cloud.microsoft"),
        ("Inicio de sesion Microsoft",       "login.microsoftonline.com"),
        ("Python (PyPI)",                    "pypi.org"),
        ("Zoom",                             "zoom.us"),
    ]),
    ("Sitios populares (para contraste)", [
        ("Google",                           "www.google.com"),
        ("YouTube",                          "www.youtube.com"),
        ("Facebook",                         "www.facebook.com"),
        ("Instagram",                        "www.instagram.com"),
        ("WhatsApp Web",                     "web.whatsapp.com"),
        ("Wikipedia",                        "es.wikipedia.org"),
        ("Netflix",                          "www.netflix.com"),
    ]),
]


def resolver(host, familia):
    try:
        return sorted({x[4][0] for x in socket.getaddrinfo(host, 443, familia)})
    except OSError:
        return []


def conecta(host, familia):
    dirs = resolver(host, familia)
    if not dirs:
        return None                      # no publica ese protocolo
    s = socket.socket(familia, socket.SOCK_STREAM)
    s.settimeout(ESPERA)
    try:
        s.connect((dirs[0], 443))
        return True
    except OSError:
        return False
    finally:
        s.close()


def revisar(par):
    nombre, host = par
    v4 = conecta(host, socket.AF_INET)
    v6 = conecta(host, socket.AF_INET6)
    return nombre, host, v4, v6


def main():
    print("D10 - que se alcanza desde esta red\n")
    total_mal = total = 0
    filas = []
    with hilos.ThreadPoolExecutor(max_workers=12) as pool:
        for grupo, lista in SITIOS:
            res = list(pool.map(revisar, lista))
            filas.append((grupo, res))

    for grupo, res in filas:
        print(f"\n{grupo}")
        print("  " + "-" * 68)
        for nombre, host, v4, v6 in res:
            total += 1
            abre = bool(v4) or bool(v6)
            if not abre:
                total_mal += 1
            marca = "  ABRE  " if abre else "NO ABRE "
            via = []
            if v6 is True:
                via.append("IPv6")
            if v4 is True:
                via.append("IPv4")
            if via:
                detalle = "por " + " y ".join(via)
            elif v4 is None and v6 is None:
                detalle = "el nombre no resuelve"
            elif v6 is None:
                detalle = "solo publica IPv4"
            else:
                detalle = "publica IPv6 pero no responde por ahi"
            print(f"  [{marca}] {nombre:<34} {detalle}")

    print("\n" + "=" * 72)
    print(f"  {total - total_mal} de {total} sitios abren.  "
          f"{total_mal} NO abren.")
    print("  Los que no abren son los que dependen de IPv4. No estan bloqueados")
    print("  ni caidos: esta red no tiene salida IPv4. Desde una red con IPv4")
    print("  abren todos.")


if __name__ == "__main__":
    sys.exit(main())
