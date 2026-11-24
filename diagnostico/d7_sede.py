#!/usr/bin/env python3
"""D7 - Que significa DEPARTAMENTO_EJECUTORA, medido sobre el dato COMPLETO.

El campo dice donde esta REGISTRADA la unidad ejecutora en el SIAF, no donde
hay una sede. Este script vuelve a medir las cinco afirmaciones de PLAN.md
§3 y §4 para que no queden como razonamiento:

  D7.1  el filtro por codigo no tiene modo de fallo silencioso
  D7.2  la SUNAT tiene sede en Cusco y CERO filas bajo el codigo 08
  D7.3  las nacionales que si figuran en Cusco traen montos que no miden nada
  D7.4  el 90% del recaudado nacional esta registrado en Lima
  D7.5  no se fuga ninguna entidad cusquena registrada en otro departamento

Si D7.2 o D7.5 cambian de resultado, la etiqueta del entregable hay que
revisarla: significaria que el MEF empezo a desagregar por sede.

  python3 diagnostico/d7_sede.py datos/crudos/2026-Ingreso-Diario.csv
"""
import collections, csv, re, sys

DEPTO_CUSCO = "08"
I_MES, I_NIVEL, I_SECTOR_N, I_PLIEGO_N = 1, 2, 5, 7
I_EJEC_N, I_DEPTO, I_DEPTO_N = 10, 11, 12
I_PIA, I_PIM, I_REC = 33, 34, 35
ESPERADO = [(I_NIVEL, "NIVEL_GOBIERNO"), (I_SECTOR_N, "SECTOR_NOMBRE"),
            (I_PLIEGO_N, "PLIEGO_NOMBRE"), (I_EJEC_N, "EJECUTORA_NOMBRE"),
            (I_DEPTO, "DEPARTAMENTO_EJECUTORA"),
            (I_DEPTO_N, "DEPARTAMENTO_EJECUTORA_NOMBRE"),
            (I_PIA, "MONTO_PIA"), (I_PIM, "MONTO_PIM"), (I_REC, "MONTO_RECAUDADO")]

# Nombres inequivocamente cusquenos, con limite de palabra. Sin el limite,
# ANTA capturaba SANTA y HUANTAR, y URUBAMBA capturaba CHURUBAMBA.
CUSQUENO = re.compile(r"\b(CUSCO|CUZCO|QUILLABAMBA|MACHU ?PICCHU|QUISPE TITO"
                      r"|LA CONVENCION|VILCANOTA|SICUANI|VRAEM)\b")
SUNAT = re.compile(r"SUNAT|SUPERINTENDENCIA NACIONAL DE ADUANAS")

def num(s):
    s = s.strip()
    if s in ("", "-"):
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0

def acum():
    return collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])

def suma(dd):
    t = [0, 0.0, 0.0, 0.0]
    for v in dd.values():
        for i in range(4):
            t[i] += v[i]
    return t

def tabla(dd, n, ancho=62):
    """Imprime los n grupos con mas recaudado, mas el total de todos."""
    for k, v in sorted(dd.items(), key=lambda kv: -kv[1][3])[:n]:
        etq = " | ".join(str(x) for x in k)[:ancho]
        print(f"  {etq:<{ancho}} {v[0]:>6,} {v[1]:>15,.0f} {v[2]:>15,.0f} {v[3]:>16,.0f}")
    t = suma(dd)
    print(f"  {'TOTAL (%d grupos)' % len(dd):<{ancho}} {t[0]:>6,} {t[1]:>15,.0f} "
          f"{t[2]:>15,.0f} {t[3]:>16,.0f}")

def cabecera(ancho=62):
    print(f"  {'':<{ancho}} {'filas':>6} {'PIA':>15} {'PIM':>15} {'RECAUDADO':>16}")

def main(ruta):
    tot = malformadas = depto_vacio = 0
    deptos = collections.Counter()      # (codigo, nombre) -> filas
    sunat = acum()                      # donde vive la SUNAT
    sunat_en_cusco = 0
    nac_cusco = acum()                  # nivel E dentro de Cusco, por ejecutora
    nac_depto = acum()                  # nivel E, por departamento
    fuera = acum()                      # nombre cusqueno, depto != 08

    with open(ruta, encoding="utf-8", errors="replace", newline="") as f:
        lector = csv.reader(f)
        cab = next(lector)
        for idx, col in ESPERADO:
            if cab[idx] != col:
                sys.exit(f"ABORTA: columna {idx} es {cab[idx]!r}, se esperaba {col!r}. "
                         "El MEF cambio el esquema.")

        for fila in lector:
            tot += 1
            if len(fila) != 36:
                malformadas += 1
                continue
            depto = fila[I_DEPTO].strip()
            nivel = fila[I_NIVEL].strip()
            ejec, pliego = fila[I_EJEC_N], fila[I_PLIEGO_N]
            pia, pim, rec = num(fila[I_PIA]), num(fila[I_PIM]), num(fila[I_REC])

            if not depto:
                depto_vacio += 1
            deptos[(depto, fila[I_DEPTO_N])] += 1

            def mete(dd, clave):
                a = dd[clave]
                a[0] += 1; a[1] += pia; a[2] += pim; a[3] += rec

            if SUNAT.search(ejec) or SUNAT.search(pliego):
                mete(sunat, (depto, fila[I_DEPTO_N], ejec[:46]))
                if depto == DEPTO_CUSCO:
                    sunat_en_cusco += 1
            if nivel == "E":
                mete(nac_depto, (depto, fila[I_DEPTO_N]))
                if depto == DEPTO_CUSCO:
                    mete(nac_cusco, (fila[I_SECTOR_N][:22], ejec[:38]))
            if depto != DEPTO_CUSCO and (CUSQUENO.search(ejec) or CUSQUENO.search(pliego)):
                mete(fuera, (depto, fila[I_DEPTO_N], nivel, ejec[:34]))

    print(f"archivo              : {ruta}")
    print(f"filas totales        : {tot:,}")
    print(f"filas malformadas    : {malformadas:,}")
    print()

    print("=== D7.1  el filtro por codigo no debe poder fallar en silencio ===")
    cusqueros = [(c, n) for (c, n) in deptos if "CUSC" in n.upper() or "CUZC" in n.upper()]
    print(f"  codigos de departamento distintos : {len(deptos)}")
    print(f"  filas con el campo vacio          : {depto_vacio:,}")
    print(f"  codigos cuyo nombre dice Cusco    : {[c for c, _ in cusqueros]}")
    ok = depto_vacio == 0 and cusqueros == [(DEPTO_CUSCO, "CUSCO")]
    print("  OK - '08' apunta unicamente a Cusco y no hay filas sin departamento"
          if ok else "  FALLA - revisar: el codigo de Cusco dejo de ser unico o hay campos vacios")
    print()

    print("=== D7.2  la SUNAT tiene sede en Cusco y no aparece en el corte ===")
    cabecera()
    tabla(sunat, 10)
    print(f"  filas de SUNAT bajo el codigo 08  : {sunat_en_cusco}")
    print("  OK - cero filas. Una entidad CON SEDE en Cusco es invisible al filtro."
          if sunat_en_cusco == 0 else
          f"  CAMBIO - ahora hay {sunat_en_cusco} filas. Revisar la etiqueta de §4.")
    print()

    print("=== D7.3  nivel nacional (E) dentro de Cusco, por ejecutora ===")
    cabecera()
    tabla(nac_cusco, 20)
    print("  Las universidades son el nivel nacional en Cusco. El resto son")
    print("  oficinas desconcentradas con montos que no miden ninguna operacion:")
    print("  su presupuesto real vive en el pliego de Lima.")
    print()

    print("=== D7.4  nivel nacional (E): recaudado por departamento ===")
    cabecera(46)
    tabla(nac_depto, 8, 46)
    t_nac = suma(nac_depto)
    lima = [v for k, v in nac_depto.items() if k[0] == "15"]
    if lima and t_nac[3]:
        print(f"  Lima concentra {100*lima[0][3]/t_nac[3]:.1f}% del recaudado del nivel nacional.")
    print()

    print("=== D7.5  ninguna entidad cusquena registrada en otro departamento ===")
    cabecera()
    tabla(fuera, 15)
    t_f = suma(fuera)
    print(f"  {t_f[0]:,} filas, {t_f[3]:,.0f} de recaudado fuera del codigo 08.")
    print("  Esperado: solo mancomunidades multidepartamentales, montos despreciables.")
    print("  Si aparece una ejecutora cusquena de peso, el filtro deja de ser completo.")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "datos/crudos/2026-Ingreso-Diario.csv")
