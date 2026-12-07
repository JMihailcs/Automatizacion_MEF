#!/usr/bin/env python3
"""Paleta y tipografias. Todo el aspecto de la app sale de aca.

Los colores salen del logo de la Camara de Comercio del Cusco, muestreado:
su navy es #070734, con tonos medios #121247 y #6F6F8E.

El navy del logo es demasiado oscuro para marcar "esto esta pasando ahora":
sobre blanco se lee casi como negro. Asi que el navy queda como TINTA (los
titulares, el texto fuerte) y el acento interactivo es un azul de la misma
familia pero con luz, corrido apenas hacia el cian para que lea como azul y
no como violeta.
"""

# --- marca -------------------------------------------------------------
NAVY        = "#070734"   # el del logo, exacto
TINTA       = "#0A0A33"   # titulares
TINTA_MED   = "#3D3D5C"   # texto corriente
TINTA_SUAVE = "#6F6F8E"   # secundario (tambien esta en el logo)
TINTA_TENUE = "#9FA0AE"   # metadatos (tambien esta en el logo)

# --- superficie --------------------------------------------------------
FONDO       = "#FFFFFF"
FONDO_ALT   = "#F7F7FB"
LINEA       = "#E4E4EC"
LINEA_FUERTE= "#C9C9D8"

# --- acento ------------------------------------------------------------
AZUL        = "#2A2AA8"
AZUL_HOV    = "#21218A"
AZUL_PRE    = "#1A1A6E"
AZUL_SUAVE  = "#ECECFA"

# --- grafico -----------------------------------------------------------
# AZUL (#2A2AA8) es demasiado oscuro para rellenar areas grandes: queda fuera
# de la banda de luminosidad que valida scripts/validate_palette.js. Para las
# barras se usa un paso mas claro del mismo tono, y el oscuro queda para la
# barra bajo el cursor.
GRAFICO        = "#4747C9"
GRAFICO_FUERTE = AZUL
GRAFICO_EJE    = "#D8D8E6"

# --- estados -----------------------------------------------------------
OK          = "#0E8A5F"
OK_SUAVE    = "#E6F4EE"
ERROR       = "#C0392B"
ERROR_SUAVE = "#FBEBE9"
AVISO       = "#A9690B"
AVISO_SUAVE = "#FDF3E3"

# --- tipografias -------------------------------------------------------
# En Windows cae en Segoe UI y Consolas; en Linux en lo que haya.
SANS = ["Segoe UI Variable Display", "Segoe UI", "Inter", "Helvetica Neue",
        "Noto Sans", "Liberation Sans", "DejaVu Sans", "Arial"]
MONO = ["Cascadia Mono", "Consolas", "JetBrains Mono", "Source Code Pro",
        "Noto Sans Mono", "DejaVu Sans Mono", "Liberation Mono", "Courier New"]


def miles(n, decimales=0):
    """4491548542 -> '4.491.548.542'. En español el separador de miles es el
    punto, no la coma: con coma, 4,491,548,542 se lee mal."""
    texto = f"{n:,.{decimales}f}"
    return texto.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def primera(disponibles, candidatas):
    for c in candidatas:
        if c in disponibles:
            return c
    return candidatas[-1]
