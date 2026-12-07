#!/usr/bin/env python3
"""Donde van los archivos, segun la app corra instalada o desde el codigo.

Instalada, el programa vive en Archivos de programa, que es de SOLO LECTURA
para el usuario. Escribir ahi el config.json, los CSV crudos o el registro
falla por permisos. Asi que:

                      desde el codigo (desarrollo)   instalada
  config.json         en la carpeta del proyecto     %APPDATA%\\MefCusco
  datos/crudos        en la carpeta del proyecto     %LOCALAPPDATA%\\MefCusco
  registro_cortes     en la carpeta del proyecto     %LOCALAPPDATA%\\MefCusco
  parquet por defecto datos/procesados/              Documentos\\MefCusco

El parquet va a Documentos y no a LOCALAPPDATA a proposito: es el archivo que
la persona tiene que encontrar para apuntarle Power BI.
"""
import os, sys

APP = "MefCusco"
RAIZ_CODIGO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def recurso(nombre):
    """Ruta de un archivo que viaja CON el programa (el icono, por ejemplo).

    Instalada, PyInstaller descomprime esos archivos en una carpeta temporal
    que anuncia en sys._MEIPASS; buscarlos junto al codigo fuente no funciona.
    """
    base = getattr(sys, "_MEIPASS", None) or RAIZ_CODIGO
    return os.path.join(base, nombre)


def instalada():
    """True si corre dentro del ejecutable armado con PyInstaller."""
    return getattr(sys, "frozen", False)


def _base(variable, respaldo):
    if os.name == "nt":
        carpeta = os.environ.get(variable)
        if carpeta:
            return os.path.join(carpeta, APP)
    return os.path.join(os.path.expanduser(respaldo), APP)


def datos_usuario():
    """Cache y estado: pesado, reemplazable, no hace falta respaldarlo."""
    if not instalada():
        return RAIZ_CODIGO
    return _base("LOCALAPPDATA", "~/.local/share")


def config_usuario():
    """Preferencias: liviano, conviene que viaje con el perfil."""
    if not instalada():
        return RAIZ_CODIGO
    return _base("APPDATA", "~/.config")


def documentos():
    if os.name == "nt":
        perfil = os.environ.get("USERPROFILE")
        if perfil and os.path.isdir(os.path.join(perfil, "Documents")):
            return os.path.join(perfil, "Documents")
        if perfil and os.path.isdir(os.path.join(perfil, "Documentos")):
            return os.path.join(perfil, "Documentos")
    return os.path.expanduser("~")


def ruta_config():
    return os.path.join(config_usuario(), "config.json")


def carpeta_crudos():
    return os.path.join(datos_usuario(), "datos", "crudos")


def ruta_registro(clave="ingreso"):
    """Un registro por conjunto: ingreso y gasto no se comparan entre si."""
    return os.path.join(datos_usuario(), "datos", "procesados",
                        f"registro_cortes_{clave}.csv")


def carpeta_anios():
    """Cache de un parquet chico por anio ya procesado.

    Los anios cerrados no cambian: se procesan una vez y no se vuelven a
    descargar. Es lo que hace viable el historico, porque los CSV crudos se
    borran apenas se procesan (gasto son 135 GB entre 2009 y 2026).
    """
    return os.path.join(datos_usuario(), "datos", "procesados", "anios")


def parquet_por_defecto(nombre="cusco_ingresos.parquet"):
    if instalada():
        return os.path.join(documentos(), APP, nombre)
    return os.path.join(RAIZ_CODIGO, "datos", "procesados", nombre)


def asegurar():
    """Crea las carpetas que hagan falta. Idempotente."""
    for c in (os.path.dirname(ruta_config()), carpeta_crudos(), carpeta_anios(),
              os.path.dirname(ruta_registro("ingreso"))):
        os.makedirs(c, exist_ok=True)
