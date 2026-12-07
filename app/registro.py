#!/usr/bin/env python3
"""Registro append-only de cortes. Lo unico del proyecto que NO se reemplaza.

PLAN.md §6: el MEF republica el anio entero cada vez, asi que el parquet se
reemplaza completo. El problema es que si el MEF REVISA CIFRAS HACIA ATRAS, el
tablero cambia en silencio y nadie se entera. Este log guarda los totales por
mes de cada corte; comparar el corte nuevo contra el anterior delata la
revision.

De paso contesta la pregunta abierta §8.4: ¿cambia el corte de Cusco todos los
dias? Con dos semanas de registro se sabe si conviene correr diario o semanal.
"""
import csv, datetime, os

# "principal" es el monto que encabeza el conjunto: recaudado en ingreso,
# devengado en gasto. Los registros viejos lo llamaban "recaudado"; al leer se
# aceptan los dos nombres para no perder la historia ya acumulada.
# La clave es ANIO + MES, no solo el mes: con la serie historica, enero de
# 2023 y enero de 2026 caerian en el mismo cajon y cualquier comparacion daria
# diferencias de miles de millones que no serian revisiones de nada.
CAMPOS = ["fecha_ejecucion", "archivo", "corte_mef", "etag",
          "anio", "mes", "filas", "pia", "pim_vigente", "principal"]


def anexar(ruta, info_corte, resumen):
    """Agrega una fila por mes. Nunca reescribe lo anterior."""
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    nuevo = not os.path.exists(ruta)
    ahora = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    with open(ruta, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        if nuevo:
            w.writeheader()
        for (anio, mes), v in resumen["por_mes"].items():
            w.writerow({"fecha_ejecucion": ahora,
                        "archivo": info_corte.get("nombre", ""),
                        "corte_mef": info_corte.get("modificado", ""),
                        "etag": info_corte.get("etag", ""),
                        "anio": anio, "mes": mes, "filas": v[0],
                        "pia": round(v[1], 2), "pim_vigente": round(v[2], 2),
                        "principal": round(v[3], 2)})
    return ruta


def _ultima_corrida(ruta):
    """Los totales por mes de la corrida anterior, o None si no hay historia."""
    if not os.path.exists(ruta):
        return None
    filas = []
    with open(ruta, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            filas.append(r)
    if not filas:
        return None
    ultima = max(r["fecha_ejecucion"] for r in filas)
    previas = [r for r in filas if r["fecha_ejecucion"] == ultima]
    return {"cuando": ultima,
            "corte": previas[0]["corte_mef"],
            "meses": {(int(r.get("anio") or 0), int(r["mes"])):
                      (float(r["pim_vigente"]),
                       float(r.get("principal") or r.get("recaudado") or 0))
                      for r in previas}}


def revisiones(ruta, resumen, tolerancia=0.01):
    """Avisos si el MEF cambio un mes YA CERRADO respecto del corte anterior.

    El mes mas alto de la corrida anterior se excluye: todavia estaba
    abriendose, que crezca es lo normal.
    """
    previo = _ultima_corrida(ruta)
    if not previo or not previo["meses"]:
        return []
    abierto = max(previo["meses"])          # el (anio, mes) mas reciente
    avisos = []
    for (anio, mes), (pim_v, rec_v) in sorted(previo["meses"].items()):
        if (anio, mes) == abierto:
            continue
        actual = resumen["por_mes"].get((anio, mes))
        if actual is None:
            # el anio puede no estar en esta corrida: no es una revision
            if anio in {a for a, _ in resumen["por_mes"]}:
                avisos.append(f"{anio}-{mes:02d} estaba en el corte anterior "
                              "y ya no esta.")
            continue
        d_pim, d_rec = actual[2] - pim_v, actual[3] - rec_v
        if abs(d_pim) > tolerancia or abs(d_rec) > tolerancia:
            avisos.append(
                f"{anio}-{mes:02d} revisado por el MEF: "
                f"PIM {d_pim:+,.0f} / ejecutado {d_rec:+,.0f}")
    if avisos:
        avisos.insert(0, f"comparado contra el corte del {previo['corte']} "
                         f"(leido el {previo['cuando'][:16]}):")
    return avisos
