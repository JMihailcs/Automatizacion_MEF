#!/usr/bin/env python3
"""D3 - Cifras listas para contrastar contra la Consulta Amigable del MEF.

Hasta ahora se valido el METODO (las reglas de agregacion, el filtro, el
esquema) pero nunca las CIFRAS contra la fuente oficial. Este script imprime
los numeros del parquet en la misma forma en que los muestra la Consulta
Amigable, para poder compararlos a ojo sin exportar nada.

  python diagnostico/d3_contraste.py                  2023, Region Cusco
  python diagnostico/d3_contraste.py --anio 2019
  python diagnostico/d3_contraste.py --ejecutora UNSAAC

Por que a mano y no automatizado: la Consulta Amigable de INGRESOS no ofrece
departamento entre sus dimensiones (solo Sector, Nivel de Gobierno, Rubro y
Generica), asi que llegar a Cusco exige bajar por ejecutora simulando los
postbacks de ASP.NET. Ademas el sitio esta detras de Incapsula. Para una
verificacion que se hace una vez, no compensa.

Donde mirar:
  https://apps5.mineco.gob.pe/transparenciaingresos/Navegador/default.aspx
  Consulta de Ingresos -> elegir el anio -> Nivel de Gobierno -> Pliego ->
  Unidad Ejecutora -> Rubro
"""
import collections, os, sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "app"))
import tema  # noqa: E402

PARQUET = os.path.join(RAIZ, "datos", "procesados", "cusco_ingresos.parquet")
COLS = ("ANO_DOC", "NIVEL_GOBIERNO_NOMBRE", "PLIEGO_NOMBRE", "SEC_EJEC",
        "EJECUTORA_NOMBRE", "RUBRO", "RUBRO_NOMBRE",
        "MONTO_PIA", "MONTO_PIM", "MONTO_RECAUDADO")


def tabla(titulo, filas, ancho=44):
    print(f"\n{titulo}")
    print(f"  {'':<{ancho}} {'PIA':>17} {'PIM vigente':>17} {'Recaudado':>17}")
    print("  " + "-" * (ancho + 54))
    tot = [0.0, 0.0, 0.0]
    for etiqueta, v in filas:
        for j in range(3):
            tot[j] += v[j]
        print(f"  {etiqueta[:ancho]:<{ancho}} {tema.miles(v[0]):>17} "
              f"{tema.miles(v[1]):>17} {tema.miles(v[2]):>17}")
    print("  " + "-" * (ancho + 54))
    print(f"  {'TOTAL':<{ancho}} {tema.miles(tot[0]):>17} "
          f"{tema.miles(tot[1]):>17} {tema.miles(tot[2]):>17}")


def main():
    anio, patron = 2023, "REGION CUSCO-SEDE CENTRAL"
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == "--anio" and i + 1 < len(args):
            anio = int(args[i + 1])
        elif a == "--ejecutora" and i + 1 < len(args):
            patron = args[i + 1]
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0

    import pyarrow.parquet as pq
    if not os.path.exists(PARQUET):
        print(f"no existe {PARQUET}. Correr primero la actualizacion.",
              file=sys.stderr)
        return 1
    t = pq.read_table(PARQUET, columns=list(COLS))
    col = {n: t[n].to_pylist() for n in COLS}
    n = t.num_rows

    anios = sorted({x for x in col["ANO_DOC"]})
    if anio not in anios:
        print(f"el parquet no tiene {anio}. Tiene: {anios[0]}-{anios[-1]}",
              file=sys.stderr)
        return 1

    print(f"D3 - cifras del parquet para contrastar, año {anio}")
    print(f"     fuente: {os.path.basename(PARQUET)}")

    nivel = collections.defaultdict(lambda: [0.0, 0.0, 0.0])
    ejec = collections.defaultdict(lambda: [0.0, 0.0, 0.0])
    rubro = collections.defaultdict(lambda: [0.0, 0.0, 0.0])
    cual = None
    for i in range(n):
        if col["ANO_DOC"][i] != anio:
            continue
        m = (col["MONTO_PIA"][i], col["MONTO_PIM"][i], col["MONTO_RECAUDADO"][i])
        v = nivel[col["NIVEL_GOBIERNO_NOMBRE"][i]]
        for j in range(3):
            v[j] += m[j]
        e = col["EJECUTORA_NOMBRE"][i]
        v = ejec[(col["SEC_EJEC"][i], e)]
        for j in range(3):
            v[j] += m[j]
        if patron.upper() in e.upper():
            cual = (col["SEC_EJEC"][i], e)
            v = rubro[(col["RUBRO"][i], col["RUBRO_NOMBRE"][i])]
            for j in range(3):
                v[j] += m[j]

    tabla("1) Cusco por nivel de gobierno",
          sorted(((k, v) for k, v in nivel.items()), key=lambda x: -x[1][2]), 30)

    tabla("2) Las diez ejecutoras de Cusco con mas recaudado",
          [(f"{k[0]} {k[1]}", v) for k, v in
           sorted(ejec.items(), key=lambda x: -x[1][2])[:10]])

    if rubro:
        tabla(f"3) {cual[0]} · {cual[1]} — por rubro",
              [(f"{k[0]} {k[1]}", v) for k, v in
               sorted(rubro.items(), key=lambda x: -x[1][2])])
    else:
        print(f"\n3) ninguna ejecutora coincide con «{patron}» en {anio}.")

    print("\n" + "=" * 78)
    print("  Comparar contra:")
    print("  https://apps5.mineco.gob.pe/transparenciaingresos/Navegador/default.aspx")
    print(f"  Consulta de Ingresos -> año {anio} -> Nivel de Gobierno ->")
    print("  Pliego -> Unidad Ejecutora -> Rubro")
    print("\n  Si el PIM vigente coincide, la regla de agregación del plan (§5)")
    print("  queda probada contra la fuente y no contra un razonamiento.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
