#!/usr/bin/env python3
"""Version y canal de actualizaciones. Unica fuente de verdad.

La leen: la ventana (para mostrarla), el buscador de actualizaciones (para
comparar contra GitHub), el .spec de PyInstaller y el script de Inno Setup.
Subir de version = tocar ESTE archivo y nada mas.
"""
VERSION = "1.5.0"

# Repositorio de GitHub desde donde se bajan las actualizaciones.
# Formato "usuario/repositorio". Vacio = la app no busca actualizaciones.
# El repositorio tiene que ser PUBLICO: si fuera privado la app necesitaria un
# token metido adentro, y un token repartido en cada instalacion es un token
# filtrado.
REPO = "JMihailcs/Automatizacion_MEF"

NOMBRE = "CEE Datos"
DESCRIPCION = "Fuentes publicas de Cusco, listas para analisis"
PUBLICADOR = "Centro de Estudios Empresariales · Cámara de Comercio del Cusco"


def como_tupla(v):
    """'1.2.3' o 'v1.2.3' -> (1, 2, 3). Sirve para comparar versiones."""
    v = (v or "").strip().lstrip("vV")
    partes = []
    for p in v.split(".")[:3]:
        num = ""
        for c in p:
            if not c.isdigit():
                break
            num += c
        partes.append(int(num) if num else 0)
    while len(partes) < 3:
        partes.append(0)
    return tuple(partes)
