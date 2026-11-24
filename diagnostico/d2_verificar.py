#!/usr/bin/env python3
"""D2 - Verifica sobre el dato COMPLETO las tres reglas de agregacion.

Las reglas salieron de una muestra (dos ventanas Range del CSV). Este script
las vuelve a probar sobre el archivo entero. Si alguna falla, la lectura del
dataset esta mal y el plan hay que rehacerlo.

  python3 diagnostico/d2_verificar.py datos/crudos/2026-Ingreso-Diario.csv

De paso escribe el corte de Cusco en datos/procesados/cusco_<archivo>.csv
"""
import csv, collections, os, sys

DEPTO_CUSCO = "08"
# indices de columna (el CSV no cambia de orden; se valida contra el encabezado)
I_ANO, I_MES, I_DEPTO = 0, 1, 11
I_PIA, I_PIM, I_REC = 33, 34, 35
ESPERADO = ["ANO_DOC", "MES_DOC", "DEPARTAMENTO_EJECUTORA",
            "MONTO_PIA", "MONTO_PIM", "MONTO_RECAUDADO"]

def num(s):
    s = s.strip()
    if s in ("", "-"):
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0

def main(ruta):
    salida = os.path.join(os.path.dirname(ruta), "..", "procesados",
                          "cusco_" + os.path.basename(ruta))
    salida = os.path.normpath(salida)

    tot = cusco = malformadas = 0
    pia_fuera_enero = []          # violaciones de la regla 1
    pim_negativos = 0
    pim_neg_suma = 0.0
    por_mes = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    claves_mes = collections.Counter()   # (clave natural, mes) -> veces
    no_ascii = 0

    with open(ruta, encoding="utf-8", errors="replace", newline="") as f, \
         open(salida, "w", encoding="utf-8", newline="") as g:
        lector = csv.reader(f)
        escritor = csv.writer(g, quoting=csv.QUOTE_ALL)
        cab = next(lector)
        for col, idx in zip(ESPERADO, (I_ANO, I_MES, I_DEPTO, I_PIA, I_PIM, I_REC)):
            if cab[idx] != col:
                sys.exit(f"ABORTA: columna {idx} es {cab[idx]!r}, se esperaba {col!r}. "
                         "El MEF cambio el esquema.")
        escritor.writerow(cab)

        for fila in lector:
            tot += 1
            if len(fila) != 36:
                malformadas += 1
                continue
            if fila[I_DEPTO].strip() != DEPTO_CUSCO:
                continue
            cusco += 1
            escritor.writerow(fila)

            mes = int(fila[I_MES]) if fila[I_MES].strip().isdigit() else 0
            pia, pim, rec = num(fila[I_PIA]), num(fila[I_PIM]), num(fila[I_REC])

            if mes != 1 and pia != 0:
                if len(pia_fuera_enero) < 10:
                    pia_fuera_enero.append((mes, fila[8], fila[10][:40], pia))
                else:
                    pia_fuera_enero.append(None)
            if pim < 0:
                pim_negativos += 1
                pim_neg_suma += pim
            if "�" in fila[10]:
                no_ascii += 1

            m = por_mes[mes]
            m[0] += 1; m[1] += pia; m[2] += pim; m[3] += rec
            # clave natural = todo menos MES_DOC y los tres montos
            claves_mes[(tuple(fila[2:33]), mes)] += 1

    dup = sum(v - 1 for v in claves_mes.values() if v > 1)

    print(f"archivo              : {ruta}")
    print(f"filas totales        : {tot:,}")
    print(f"filas malformadas    : {malformadas:,}")
    print(f"filas de CUSCO (08)  : {cusco:,}  ({100*cusco/max(tot,1):.2f}%)")
    print(f"corte escrito en     : {salida}")
    print()
    print("=== D2.1  MONTO_PIA debe ser 0 fuera de enero ===")
    viol = len([x for x in pia_fuera_enero if x])
    if not pia_fuera_enero:
        print("  OK - ninguna fila con PIA fuera de enero")
    else:
        print(f"  FALLA - {len(pia_fuera_enero):,} filas violan la regla. Ejemplos:")
        for x in pia_fuera_enero[:10]:
            if x: print(f"    mes {x[0]:>2}  ejec {x[1]}  {x[2]}  PIA {x[3]:,.0f}")
    print()
    print("=== D2.2  MONTO_PIM debe tener negativos (prueba de que son ajustes) ===")
    if pim_negativos:
        print(f"  OK - {pim_negativos:,} filas con PIM negativo, suman {pim_neg_suma:,.0f}")
    else:
        print("  FALLA - ningun PIM negativo. Revisar si PIM es saldo y no ajuste.")
    print()
    print("=== D2.3  la clave natural no debe repetirse dentro de un mes ===")
    print(f"  {'OK - sin duplicados' if dup == 0 else f'FALLA - {dup:,} duplicados'}")
    print()
    if no_ascii:
        print(f"AVISO: {no_ascii:,} filas con caracteres ilegibles en EJECUTORA_NOMBRE.")
        print("       El archivo puede no ser UTF-8; probar latin-1 antes del parquet.")
        print()
    print("=== Cusco por mes ===")
    print(f"{'mes':>4} {'filas':>9} {'PIA':>18} {'PIM (ajuste)':>18} {'RECAUDADO':>18}")
    pia_t = pim_t = rec_t = 0.0
    for mes in sorted(por_mes):
        n, a, i, r = por_mes[mes]
        pia_t += a; pim_t += i; rec_t += r
        print(f"{mes:>4} {n:>9,} {a:>18,.0f} {i:>18,.0f} {r:>18,.0f}")
    print()
    print("=== Identidad presupuestal (Cusco 2026) ===")
    pia_ene = por_mes.get(1, [0,0,0,0])[1]
    pim_ene = por_mes.get(1, [0,0,0,0])[2]
    print(f"  PIA                          {pia_t:>18,.0f}")
    print(f"  PIM de enero                 {pim_ene:>18,.0f}")
    print(f"    ajuste ya incluido en ene  {pim_ene - pia_ene:>18,.0f}")
    print(f"    ajustes de meses 2..n      {pim_t - pim_ene:>18,.0f}")
    print(f"  PIM VIGENTE (suma de todos)  {pim_t:>18,.0f}   <-- este es el PIM")
    print(f"  RECAUDADO acumulado          {rec_t:>18,.0f}")
    if pim_t:
        print(f"  avance de recaudacion        {100*rec_t/pim_t:>17.1f}%")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "datos/crudos/2026-Ingreso-Diario.csv")
