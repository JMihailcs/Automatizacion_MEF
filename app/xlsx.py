#!/usr/bin/env python3
"""Lee una hoja de un .xlsx sin dependencias: solo zipfile y xml.

El INEI publica la poblacion por distrito en Excel. Agregar openpyxl al
instalador por UNA tabla de 2 000 filas no se justifica: un .xlsx es un zip
con XML adentro, y para leer valores (no formatos ni formulas) alcanza con
esto. Devuelve texto tal como lo guarda Excel; convertir a numero es tarea de
quien llama, que sabe que columna es cual.
"""
import re
import zipfile
import xml.etree.ElementTree as ET

_M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS = {"m": _M}


def _columna(ref):
    """'C7' -> 2. La letra de la celda dice la columna; las vacias no vienen."""
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _texto(nodo):
    return "".join(t.text or "" for t in nodo.iter(f"{{{_M}}}t"))


def hojas(ruta):
    """{nombre de hoja: [fila, ...]}, cada fila una lista de str o None."""
    with zipfile.ZipFile(ruta) as z:
        nombres = z.namelist()
        compartidas = []
        if "xl/sharedStrings.xml" in nombres:
            raiz = ET.fromstring(z.read("xl/sharedStrings.xml"))
            compartidas = [_texto(si) for si in raiz.findall("m:si", _NS)]
        libro = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        destino = {r.get("Id"): r.get("Target") for r in rels}
        salida = {}
        for hoja in libro.find("m:sheets", _NS):
            t = destino[hoja.get(f"{{{_R}}}id")].lstrip("/")
            if not t.startswith("xl/"):
                t = "xl/" + t
            filas = []
            for fila in ET.fromstring(z.read(t)).iter(f"{{{_M}}}row"):
                vals = {}
                for c in fila.findall("m:c", _NS):
                    tipo, v = c.get("t"), c.find("m:v", _NS)
                    if tipo == "s" and v is not None:
                        val = compartidas[int(v.text)]
                    elif tipo == "inlineStr":
                        val = _texto(c)
                    else:
                        val = v.text if v is not None else None
                    vals[_columna(c.get("r"))] = val
                filas.append([vals.get(i) for i in range(max(vals) + 1)]
                             if vals else [])
            salida[hoja.get("name")] = filas
        return salida
