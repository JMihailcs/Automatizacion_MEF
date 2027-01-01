# -*- mode: python ; coding: utf-8 -*-
"""Receta de PyInstaller. Se corre SOLO en Windows (no cruza plataformas).

    pyinstaller empaquetar\\MefCusco.spec --noconfirm

Produce dist\\MefCusco\\ con el .exe y sus DLL. Es --onedir y no --onefile a
proposito: --onefile descomprime todo en una carpeta temporal en CADA arranque
(lento, y los antivirus lo marcan mucho mas seguido).
"""
import os, sys

RAIZ = os.path.abspath(os.path.join(SPECPATH, ".."))
APP = os.path.join(RAIZ, "app")
sys.path.insert(0, APP)
import version  # noqa: E402

# Varios se importan TARDE, dentro de una funcion, para que la ventana pueda
# abrir aunque falte pyarrow: `procesar` dentro de flujo.correr(), `derivadas`
# dentro del trabajador de esa pestana, `banco` dentro de derivadas.correr().
# PyInstaller suele detectar esos imports, pero aca se listan TODOS explicitos:
# si se le escapa uno, la app falla recien al apretar el boton, que es el peor
# momento para enterarse. Al agregar un modulo nuevo, agregarlo aqui.
MIOS = ["actualizado", "actualizar", "banco", "cancelar", "catalogo",
        "conjuntos",
        "derivadas", "descargar", "documentar", "flujo", "fuentes", "grafico",
        "metodologia", "mtpe", "panel_datos", "panel_metodo", "poblacion",
        "procesar",
        "registro",
        "rutas", "stepper", "tema", "version", "xlsx"]

recurso = None
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (
        VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable,
        StringStruct, VarFileInfo, VarStruct)
    v = version.como_tupla(version.VERSION) + (0,)
    recurso = VSVersionInfo(
        ffi=FixedFileInfo(filevers=v, prodvers=v, mask=0x3F, flags=0x0,
                          OS=0x40004, fileType=0x1, subtype=0x0),
        kids=[StringFileInfo([StringTable("0C0A04B0", [
                  StringStruct("CompanyName", version.PUBLICADOR),
                  StringStruct("FileDescription", version.DESCRIPCION),
                  StringStruct("FileVersion", version.VERSION),
                  StringStruct("ProductName", version.NOMBRE),
                  StringStruct("ProductVersion", version.VERSION),
                  StringStruct("LegalCopyright", version.PUBLICADOR)])]),
              VarFileInfo([VarStruct("Translation", [0x0C0A, 1200])])])

a = Analysis(
    [os.path.join(APP, "interfaz_qt.py")],
    pathex=[APP],
    binaries=[],
    # El icono tiene que VIAJAR dentro del paquete, no solo aplicarse al .exe:
    # la ventana lo carga en tiempo de ejecucion y sin esto no lo encuentra.
    datas=[(os.path.join(SPECPATH, "icono.ico"), "empaquetar")],
    hiddenimports=MIOS + ["pyarrow", "pyarrow.parquet", "pyarrow.lib"],
    hookspath=[],
    runtime_hooks=[],
    # pyarrow 26 no necesita numpy y el resto no se usa: sacarlos ahorra ~40 MB
    # tkinter se excluye: la ventana es Qt. PySide6-Essentials ya no trae
    # QtWebEngine, que es lo que mas pesa.
    excludes=["pandas", "numpy", "matplotlib", "scipy", "IPython", "pytest",
              "setuptools", "pip", "lib2to3", "pydoc_data",
              "tkinter", "tkinter.test", "PySide6.QtQuick", "PySide6.QtQml",
              "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtMultimedia"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="MefCusco",
    debug=False,
    strip=False,
    upx=False,            # UPX dispara falsos positivos de antivirus
    console=False,        # app de ventana: sin consola negra detras
    icon=os.path.join(SPECPATH, "icono.ico"),
    version=recurso,
)

coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="MefCusco")
