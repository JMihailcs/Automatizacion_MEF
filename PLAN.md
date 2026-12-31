# Automatización MEF — Ingresos públicos de Cusco

Automatizar lo que hoy un economista de la Cámara hace a mano: bajar el
presupuesto y ejecución de ingresos del MEF, quedarse con Cusco, y dejar un
`.parquet` que alimenta un Power BI.

**Estado: automatización andando** (botón en Windows → `.parquet`). El
diagnóstico D3 y D4 sigue pendiente: ver §7.

Todo lo que sigue está medido contra la fuente real —el corte del 2026-11-23,
con las verificaciones de §3 y §4 hechas el 2026-11-24 sobre ese mismo
archivo— salvo donde se diga que es hipótesis.

---

## 1. La fuente

Dataset: **Presupuesto y Ejecución de Ingreso**, portal de datos abiertos del
MEF. Origen declarado: la **Consulta Amigable** del Portal de Transparencia
Económica, que a su vez sale del SIAF. Es contabilidad pública, no estadística
económica — ver §4.

- Página: https://datosabiertos.mef.gob.pe/dataset/presupuesto-y-ejecucion-de-ingreso
- `dataset_id`: `f469898c-ee4b-4f42-bfea-38ca7d9b9842`

### Descarga directa (lo que se usa)

Las URLs son predecibles, no hace falta pasar por la web:

```
https://fs.datosabiertos.mef.gob.pe/datastorefiles/2026-Ingreso-Diario.csv
https://fs.datosabiertos.mef.gob.pe/datastorefiles/2026-Ingreso-Mensual.csv
https://fs.datosabiertos.mef.gob.pe/datastorefiles/<AÑO>-Ingreso.csv        (2009-2024)
```

El servidor responde `Last-Modified`, `ETag` y `Content-Length`, y acepta
`Range` (HTTP 206). **Un HEAD de un segundo dice si vale la pena bajar 371 MB.**

### API del portal (para catálogo, no para datos)

El portal es un SPA de Angular; `/api/3/action/...` de CKAN **no existe**.
La API real:

```
POST https://datosabiertos.mef.gob.pe/Rest/PortalWebDatasetDetalle/v1.0/getDatasetDetalle
     {"dataset":"presupuesto-y-ejecucion-de-ingreso"}
```

Devuelve los recursos con su `resource_id` y su `resource_url`. Sirve para
detectar que el MEF agregó el archivo de 2027 sin tener que adivinar la URL.

`resource_id` de los dos que importan:

| Recurso | resource_id |
|---|---|
| 2026-Ingreso-Mensual.csv | `4723b94f-6b96-4b76-b990-d596c8da4cce` |
| 2026-Ingreso-Diario.csv  | `534994e6-2422-4e3e-97aa-bb56acb80c97` |

### Lo que NO funciona (probado, no supuesto)

`https://api.datosabiertos.mef.gob.pe/DatosAbiertos/v1/dump?id=<res>&filters={...}`
promete filtrado del lado servidor. **Devuelve solo el encabezado, cero filas.**
Y `datastore_search` devuelve `records: null`. El datastore no está poblado para
este recurso.

> **Consecuencia:** no hay forma de pedirle Cusco al MEF. Hay que bajar el CSV
> completo y filtrar localmente. Todo el diseño cuelga de este hecho.

---

## 2. Mensual vs Diario — resuelto

«Diario» **no** significa granularidad diaria. Los dos archivos tienen las
**mismas 36 columnas**, el mismo grano (`MES_DOC`) y filas idénticas. La
diferencia es la frescura.

| Archivo | Última modificación | Tamaño | Meses que contiene |
|---|---|---|---|
| 2026-Ingreso-**Mensual** | 22 oct 2026 | 305 MB | enero → **septiembre** |
| 2026-Ingreso-**Diario** | 23 nov 2026, 09:01 Lima | 371 MB | enero → **noviembre** |

El diario se regenera a diario (2025 y 2026 con un minuto de diferencia: es un
batch). El mensual llevaba un mes sin tocarse y va dos meses atrás.

**Decidido: producción lee solo el diario.** El mensual se baja una vez como
verificación (ver D5) y después no se toca.

### Estructura interna del archivo

Va seccionado por nivel de gobierno, y dentro de cada sección ordenado por
departamento:

| Posición | Sección |
|---|---|
| ~0-20 % | Gobiernos regionales |
| ~20-95 % | Gobiernos locales |
| ~95-100 % | Gobierno nacional (casi todo Lima) |

Cusco aparece en dos bloques contiguos. **No usar esto para bajar solo un
tramo por `Range`**: el orden no está documentado, cambia cada día al
regenerarse, y un cambio silencioso produciría datos parciales sin error. Se
baja entero.

Velocidad medida: ~3 MB/s sostenido. Un `Range` suelto bajó a 381 KB/s, así
que no sirve para estimar.

### El servidor se cuelga a media transferencia

Medido el 2026-11-23, en la primera descarga completa que se intentó: curl se
detuvo a los **300 MB de 371** y quedó 18 minutos **sin recibir un solo byte y
sin que el servidor cerrara la conexión**. No hubo error; simplemente dejó de
llegar data.

Por eso toda descarga va por `diagnostico/bajar.sh`, que:

- aborta una conexión estancada (`--speed-limit 50000 --speed-time 20`) en vez
  de esperar indefinidamente;
- reanuda desde donde quedó (`-C -`) y reintenta hasta 20 veces;
- **compara los bytes finales contra `Content-Length` y aborta si no coinciden.**

Esa última verificación no es opcional. Una descarga truncada no da error: da
menos filas, y el parquet queda silenciosamente incompleto.

---

## 3. El esquema

36 columnas. Dimensiones jerárquicas más tres montos:

```
ANO_DOC, MES_DOC
NIVEL_GOBIERNO(_NOMBRE)         R / M / E  -> regional, local, nacional
SECTOR(_NOMBRE), PLIEGO(_NOMBRE)
SEC_EJEC, EJECUTORA(_NOMBRE)    la entidad con chequera propia
DEPARTAMENTO_EJECUTORA(_NOMBRE) <- el filtro. Cusco = '08'
PROVINCIA_EJECUTORA(_NOMBRE), DISTRITO_EJECUTORA(_NOMBRE)
FUENTE_FINANCIAMIENTO(_NOMBRE), RUBRO(_NOMBRE), TIPO_RECURSO(_NOMBRE)
GENERICA / SUBGENERICA / SUBGENERICA_DET / ESPECIFICA / ESPECIFICA_DET (+_NOMBRE)
MONTO_PIA, MONTO_PIM, MONTO_RECAUDADO
```

**Filtrar por `DEPARTAMENTO_EJECUTORA = '08'`, el código — nunca por el
nombre.** El código es estable; el nombre viaja como texto y basta un acento o
un cambio de encoding para que el filtro devuelva cero en silencio, que es el
peor modo de fallo en algo automatizado.

Verificado el 2026-11-24 sobre el archivo completo: **25 códigos de
departamento distintos, cero filas con el campo vacío**, y `'08'` apunta
únicamente a Cusco. Por ese lado el filtro no tiene modo de fallo silencioso.

---

## 4. Qué significa «Cusco» aquí

`DEPARTAMENTO_EJECUTORA` es **dónde está registrada la unidad ejecutora en el
SIAF** — la que tiene chequera propia. No es dónde hay una sede, y no es dónde
ocurrió la actividad económica. Los dos matices importan y están medidos abajo.

Medido sobre el corte completo (58.883 filas, D2):

| Nivel de gobierno | PIA | PIM vigente | Recaudado |
|---|---|---|---|
| Gobiernos locales | 3.280 M | 4.233 M | 3.783 M (89 %) |
| Gobiernos regionales | 891 M | 1.267 M | 1.180 M (93 %) |
| Gobierno nacional | 321 M | 299 M | **1.598 M (535 %)** |

El nivel nacional en Cusco son, casi en su totalidad, **las universidades
públicas** — UNSAAC, Intercultural de Quillabamba, Diego Quispe Tito, del
VRAEM — que por ley reciben una parte del canon. El resto son oficinas
desconcentradas (Zona Registral, Poder Judicial, INPE, Ministerio Público) con
montos cercanos a cero.

### Lo que queda fuera — medido, no supuesto

Medido el 2026-11-24 sobre el archivo completo del corte del 2026-11-23.

**La SUNAT no aparece en Cusco.** Tiene Intendencia Regional en Cusco, y sus
tres ejecutoras están registradas íntegramente en Lima:

| Ejecutora | Depto. registrado | Recaudado |
|---|---|---|
| SUNAT (sus 3 ejecutoras) | **15 — LIMA** | 109.729.640 |
| SUNAT bajo el código `08` | — | **cero filas** |

Es el caso que prueba la distinción: una entidad **con sede en Cusco** puede
ser completamente invisible al filtro.

**Y las nacionales que sí figuran en Cusco traen montos que no describen nada.**
No son sus presupuestos en Cusco; es lo poco que quedó registrado contra una
ejecutora con código 08, mientras el resto vive en su pliego de Lima:

```
CORTE SUPERIOR DE JUSTICIA DE CUSCO                    1,732
INPE-OFICINA REGIONAL SUR ORIENTE CUSCO                    1
X DIRECCION TERRITORIAL DE POLICIA - CUSCO            28,729
MINISTERIO PUBLICO - GERENCIA ADMIN. DE CUSCO         84,000
```

Un sol de ingreso para todo el INPE Sur Oriente no mide ninguna operación real.

En el agregado del nivel nacional (`E`): de 50.539 M de recaudado, **45.345 M
(90 %) está registrado en Lima**. Cusco tiene 1.598 M, y son casi enteramente
las cuatro universidades.

En las 36 columnas no existe ningún campo que diga dónde ocurrió la actividad.

**Lo que el filtro *no* deja fuera.** Barrí las 796.409 filas buscando toda
ejecutora o pliego con nombre inequívocamente cusqueño (CUSCO, CUZCO,
QUILLABAMBA, MACHUPICCHU, LA CONVENCION, QUISPE TITO, SICUANI, VILCANOTA)
registrada **fuera** del código 08. Aparecen **dos, y suman 300.064 soles**:
las mancomunidades NORVRAEM (registrada en Junín) y Cuenca del Mantaro
(Huancavelica), ambas multidepartamentales por diseño.

> No hay fuga de entidades cusqueñas, y no existe un filtro mejor en este
> dataset. Lo que falta son las nacionales que operan en Cusco sin ejecutora
> propia allí — y eso no se arregla cambiando el filtro, porque el dato no
> está en el archivo.

**El canon no lo genera Cusco.** El segundo rubro más grande es *Canon y
Sobrecanon, Regalías* — para Cusco, sobre todo gas de Camisea. Es plata
transferida. Si sube el precio del gas, los «ingresos de Cusco» suben sin que
en Cusco pase nada.

### Anomalía abierta: el recaudado supera al PIM

En el agregado de Cusco 2026 el recaudado (6.561 M) **supera al PIM vigente**
(5.798 M): 113 % de avance. Desglosado, la desviación se concentra en:

| Dónde | PIM | Recaudado | % |
|---|---|---|---|
| Gobierno nacional (universidades) | 299 M | 1.598 M | 535 % |
| Canon y sobrecanon, regalías | 3.713 M | 4.479 M | 121 % |
| Donaciones y transferencias | 190 M | 345 M | 182 % |

Gobiernos locales (89 %) y regionales (93 %) se ven normales. La explicación
más probable es un **desfase temporal**: el canon llega y se registra como
recaudado antes de que el presupuesto se modifique formalmente para
incorporarlo. Pero 710 M recaudados contra 53 M de PIM en la Universidad
Intercultural de Quillabamba es demasiado extremo para darlo por explicado.

**Esto es lo primero que hay que verificar en D3**, y puede ser el verdadero
origen de la queja del economista — no la identidad PIA/PIM. Caso de prueba
concreto: *Universidad Nacional Intercultural de Quillabamba, canon, 2026*.

> Rotular el entregable **«ingresos de unidades ejecutoras registradas en
> Cusco»**. No «ingresos de Cusco», y tampoco «entidades con sede en Cusco»:
> la SUNAT tiene sede en Cusco y no está en el corte. Y llevar
> `NIVEL_GOBIERNO_NOMBRE` y `RUBRO_NOMBRE` al parquet como dimensiones de
> primera clase, para que se pueda separar lo transferido de lo recaudado
> localmente.

Si lo que se quiere es recaudación tributaria generada en Cusco, **este dataset
no la responde** y hay que ir a SUNAT (Nota Tributaria, por departamento).
Pendiente de confirmar con el economista.

---

## 5. El hallazgo central: cómo se agregan los montos

Esto explica el síntoma reportado («el PIA más los ajustes no da el PIM»).

| Columna | Qué es | Cómo se agrega |
|---|---|---|
| `MONTO_PIA` | Presupuesto de apertura. Stock anual, **solo existe en enero** | tomar enero (los demás meses son 0) |
| `MONTO_PIM` | **El ajuste hecho ese mes**, NO el presupuesto vigente | **sumar acumulando** |
| `MONTO_RECAUDADO` | Flujo del mes | sumar |

Prueba de que `MONTO_PIM` son ajustes y no saldos: **hay meses con PIM
negativo** (anulaciones presupuestales). Un presupuesto vigente no puede serlo.

Caso real de la muestra:

```
ejecutora 080804, rubro 09, generica 1
  mes  1   PIA 800,000   PIM 800,000   -> vigente   800,000
  mes  3                 PIM 307,438   -> vigente 1,107,438
  mes  4                 PIM 574,800   -> vigente 1,682,238
  mes 11                 PIM 789,244   -> vigente 2,584,370
```

Y otra partida con **PIA = 0** que termina con 45 millones de PIM puro ajuste:
típico del canon, que no se presupuesta en apertura porque no se sabe cuánto
llegará.

### Por qué no le cuadra al economista — hipótesis

**El PIM de enero no es igual al PIA: ya trae ajustes de enero adentro.**
Con los números de la muestra (NO son los de Cusco completo, no citarlos):

```
PIA                                      885,154,167
PIM de enero                             906,571,008
  -> ajuste ya incluido en enero          21,416,841   <-- el que se pierde de vista
ajustes de los meses 2 a 11              105,822,780

Lo que probablemente hace hoy:
  PIA + ajustes(feb..nov) = 990,976,947
  contra "el PIM" (enero) =  906,571,008     NO CUADRA (dif. 84,405,939)

Lo correcto:
  PIM vigente = suma de TODOS los MONTO_PIM = 1,012,393,788
              = 885,154,167 + 21,416,841 + 105,822,780
```

Variante peor: si toma el PIM del **último mes** como «el PIM», obtiene 17,6
millones contra un PIA de 885 millones — error de dos órdenes de magnitud.

**Es hipótesis hasta que se vea su archivo (D4).**

### Los números reales de Cusco 2026 (D2, archivo completo)

Estos sí se pueden citar — salen del corte entero, no de una muestra. Corte del
archivo del 2026-11-23, meses de enero a noviembre:

```
PIA                               4,491,548,542
PIM de enero                      4,861,739,533
  ajuste ya incluido en enero       370,190,991
  ajustes de los meses 2..11        936,624,096
PIM VIGENTE (suma de todos)       5,798,363,629   <-- este es el PIM
RECAUDADO acumulado               6,560,984,043
```

Si el economista reporta un PIM distinto de **5.798.363.629**, la diferencia
dice qué está haciendo: ~4.861 M = tomó el PIM de enero; ~4.491 M = confundió
PIM con PIA; ~132 M = tomó el PIM del último mes.

---

## 6. Decisiones tomadas

| Decisión | Por qué |
|---|---|
| **Foto + registro de cortes** | El MEF republica el año entero cada vez; no publica incrementos. El parquet de Power BI se **reemplaza** completo — no hay duplicados que evitar. Al lado, un log append-only minúsculo (`fecha_corte`, `MES_DOC`, totales) que delata cuando el MEF **revisa cifras hacia atrás**. Sin él, una revisión cambia el tablero en silencio. |
| **Diario en producción** | Tiene todo lo del mensual y dos meses más. |
| **Comparación única contra el mensual** | Para validar que el diario no difiere del consolidado. Una vez, no recurrente. |
| **Filtro por código `'08'`** | El nombre falla en silencio ante un cambio de encoding. |
| **Descarga completa, sin trucos de Range** | El orden interno no está documentado y cambia a diario. |

---

## 7. Plan de diagnóstico

Antes de automatizar nada: saber si el proceso manual actual está bien.

| # | Paso | Estado |
|---|---|---|
| **D1** | Bajar el diario 2026 completo y extraer el corte de Cusco | **hecho** 2026-11-23, 796.409 filas, 58.883 de Cusco |
| **D2** | Verificar las tres reglas sobre el dato completo | **hecho — las 3 pasan** (`diagnostico/d2_resultado.txt`) |
| **D3** | Contrastar contra la Consulta Amigable del MEF | **hecho — coincide al céntimo** 2026-12-07 |
| **D4** | Reproducir el número del economista | **bloqueado: falta su archivo** |
| **D5** | Diario contra mensual para un mes cerrado | pendiente |
| **D6** | Escribir las reglas de agregación junto al parquet | **hecho** — `LEEME_diccionario.md` se regenera en cada corrida |
| **D7** | Qué significa `DEPARTAMENTO_EJECUTORA`: sede vs. registro SIAF | **hecho — las 5 pasan** (`diagnostico/d7_resultado.txt`) |

### D2 — correr

```bash
cd <carpeta del proyecto>
python3 diagnostico/d2_verificar.py datos/crudos/2026-Ingreso-Diario.csv
```

Valida tres cosas y aborta si el MEF cambió el esquema:

1. `MONTO_PIA` es 0 fuera de enero, **sin una sola excepción**;
2. existen `MONTO_PIM` negativos (prueba de que son ajustes);
3. la clave natural no se repite dentro de un mismo mes.

Si alguna falla, la lectura de §5 está mal y hay que rehacer el plan antes de
escribir una línea de automatización.

### D7 — correr

```bash
python3 diagnostico/d7_sede.py datos/crudos/2026-Ingreso-Diario.csv
```

Vuelve a medir las cinco afirmaciones de §3 y §4 sobre el archivo completo.
**Las dos que hay que mirar al cambiar de corte son D7.2 y D7.5:** si la SUNAT
empieza a tener filas bajo el código 08, o aparece una ejecutora cusqueña de
peso registrada en otro departamento, la etiqueta del entregable cambió de
significado y §4 hay que reescribirlo.

### D3 — la prueba de oro: PASÓ

Verificado el **2026-12-07** contra «Consultar el Ingreso Presupuestal
(Actualización Diaria)», pliego 446, en **dos años**:

| Año | Unidades comparadas | Cifras | Resultado |
|---|---|---|---|
| 2026 | pliego + 3 ejecutoras | 12 | **todas iguales** |
| 2023 | pliego + 8 ejecutoras | 27 | **todas iguales** |

**39 cifras sin una sola diferencia.** Los dos años vienen de archivos con
nombres distintos en la fuente —`2023-Ingreso.csv` y `2026-Ingreso-Diario.csv`—
así que valida también la resolución de nombres por año.

Detalle de 2026:

| | PIA | PIM | Recaudado |
|---|---:|---:|---:|
| Pliego 446 | 890.919.412 | 1.265.641.274 | 1.289.985.065 |
| 001-789 Región Cusco-Sede Central | 580.794.257 | 715.213.624 | 704.604.452 |
| 002-790 Plan Copesco | 29.141.303 | 78.725.125 | 80.311.371 |
| 200-795 Transportes | 108.089.742 | 144.600.433 | 199.261.763 |

> **La regla de agregación del PIM queda probada contra la fuente.** Lo que el
> MEF llama «PIM» en su propia consulta es la **suma de todos los ajustes
> mensuales**, no el PIM de enero ni el del último mes. Era una deducción a
> partir de que existen meses con PIM negativo (§5); ahora es un hecho medido.

De paso valida el filtro por código, el parseo de las 36 columnas, los tipos y
la agregación completa: si alguna de esas cosas estuviera mal, no cuadrarían
cuatro ejecutoras en tres columnas cada una.

Casos incómodos que también cuadraron en 2023, y que habrían delatado
cualquier error de agregación:

| Ejecutora | PIA | PIM | Recaudado |
|---|---:|---:|---:|
| 300-796 Educación | 157.302 | 279.086 | 14.089.620 |
| 312-1644 UGEL Cusco | 115.752 | 579.802 | 551.879 |
| 200-795 Transportes | 107.383.552 | 103.152.698 | 97.243.635 |

Para repetirlo en otro año o con otra ejecutora:
`python diagnostico/d3_contraste.py --anio 2019`

### Lo que decía antes de verificarlo

Dos cosas que verificar, en este orden:

1. **La anomalía del recaudado > PIM.** Caso concreto: Universidad Nacional
   Intercultural de Quillabamba, canon, 2026. Si la Consulta Amigable muestra
   lo mismo, el dato es correcto y hay que explicarlo (desfase presupuestal).
   Si no, nuestra agregación está mal.
2. **La regla del PIM acumulado**, abajo.


La Consulta Amigable del MEF muestra el PIM vigente **ya calculado**. Se elige
una ejecutora concreta (p. ej. el Gobierno Regional del Cusco, un rubro) y se
compara la suma acumulada contra lo que muestra la web. Si cuadra, la regla de
agregación queda probada contra la fuente misma y no contra un razonamiento.

### D4 — lo que falta pedirle al economista

- Su archivo: el Excel, el Power BI, el proceso que sigue hoy.
- Una cifra concreta contra la cual comparar, p. ej. **el PIM vigente de Cusco
  2026 según él**.
- Y la pregunta de §4: **¿quiere el presupuesto de ingresos de las entidades
  públicas de Cusco, o la recaudación tributaria generada en Cusco?** Si es lo
  segundo, el proyecto cambia de fuente.

---

## 8. Decisiones de la automatización

Lo que en la primera vuelta eran preguntas abiertas. Implementado y probado el
2026-11-24, salvo donde se diga.

| # | Pregunta | Decisión |
|---|---|---|
| 1 | **Dónde corre** | En la máquina Windows, a mano: doble clic en `Actualizar_MEF.bat` y un botón. No hay cron ni nube: el economista decide cuándo. `app/flujo.py` corre igual sin ventana, así que una tarea programada se agrega después sin tocar nada. |
| 2 | **Escritura atómica** | `.tmp` + `os.replace()`, con 5 reintentos. Si Power BI tiene el parquet tomado, **el parquet anterior queda intacto** y el dato nuevo espera en el `.tmp`. Probado con el bloqueo simulado; falta verlo contra Power BI real. |
| 3 | **Layout del parquet** | Un archivo único, las 36 columnas del MEF más 4 derivadas. Sin particionar: el corte de Cusco son 59 mil filas y el parquet pesa **1 MB** (el CSV filtrado pesa 27 MB). El argumento del ancho no aplica a este tamaño, y descartar una columna que después haga falta cuesta más. |
| 4 | **Cadencia real** | El registro de cortes ya arrancó. **En la primera comparación el MEF había revisado octubre**, un mes cerrado: PIM +61.993 y recaudado +5.820.773 entre el corte del 23 y el del 24 de noviembre. O sea que sí cambia a diario y hacia atrás. |
| 5 | **Integridad de la descarga** | Resuelto. Reanuda, verifica contra `Content-Length` y aborta si no cuadra. Al agotar reintentos **deja el parquet viejo y avisa**, que era la recomendación. |
| 6 | **Histórico 2009-2025** | Por ahora solo el año corriente. La arquitectura no lo impide: `descargar.obtener(anio=...)` ya acepta cualquier año. |
| 7 | **Cambio de año** | No hay año hardcodeado: se prueba el del sistema y se cae al anterior si el MEF todavía no lo publicó. Verificado — `2027-Ingreso-Diario.csv` hoy da 404 y el flujo usa 2026. |
| 8 | **Dependencias** | venv propio con **pyarrow** y nada más. No usa pandas: con 59 mil filas, `csv` de la biblioteca estándar más pyarrow alcanza, y el venv en Windows queda mucho más liviano. |

### Lo que sigue sin resolver

1. **El parquet vive en una sola máquina.** Es consecuencia de la decisión 1.
   Si el tablero tiene que abrirse desde otra PC, hay que apuntar el destino a
   OneDrive — la interfaz ya deja elegir la ruta, pero **OneDrive puede
   sincronizar un archivo a medio escribir** y eso no está probado.
2. **El bloqueo de Power BI está probado en simulacro, no contra Power BI.**
3. **La anomalía del recaudado > PIM sigue abierta** (§4). El parquet la
   arrastra tal cual, porque el dato del MEF es ese. D3 no se hizo.

---

## 9. Estructura

```
Automatizacion_MEF/
├── Actualizar_MEF.bat           <- DOBLE CLIC ACA (Windows)
├── PLAN.md                      este archivo
├── requisitos.txt               pyarrow
├── config.json                  (se genera) la ruta del parquet elegida
├── app/
│   ├── interfaz_qt.py           la ventana (PySide6) <- la que se usa
│   ├── conjuntos.py             ingreso y gasto: en que se diferencian
│   ├── stepper.py               el grafo de pasos, dibujado con QPainter
│   ├── tema.py                  paleta y tipografias: todo el aspecto sale de aca
│   ├── flujo.py                 orquesta todo; corre tambien sin ventana
│   ├── descargar.py             descarga reanudable y verificada (bajar.sh en Python)
│   ├── procesar.py              filtra Cusco, deriva columnas, escribe el parquet
│   ├── registro.py              log append-only de cortes y revisiones
│   ├── rutas.py                 donde va cada archivo segun instalada o no
│   ├── version.py               VERSION y REPO: unica fuente de verdad
│   └── actualizar.py            busca versiones nuevas en GitHub Releases
├── empaquetar/
│   ├── LEEME.md                 como compilar y publicar (leer esto primero)
│   ├── MefCusco.spec            receta de PyInstaller
│   ├── instalador.iss           script de Inno Setup
│   ├── construir.ps1            un comando: empaqueta y compila el instalador
│   ├── Construir.bat            lo anterior, con doble clic
│   └── icono.ico
├── pruebas/
│   ├── probar_descarga.py       4 pruebas contra un servidor que imita las fallas del MEF
│   └── probar_actualizacion.py  12 pruebas del buscador de actualizaciones
├── datos/
│   ├── publicados/              las tablas aprobadas para el repositorio (§35.4)
│   ├── crudos/                  los CSV del MEF tal como vienen (+ .meta.json del corte)
│   └── procesados/
│       ├── cusco_ingresos.parquet    <- lo que lee Power BI
│       ├── LEEME_diccionario.md      las reglas de agregacion (se regenera)
│       └── registro_cortes.csv       append-only: un bloque por corrida
└── diagnostico/
    ├── bajar.sh                 version bash original (no corre en Windows)
    ├── d1_corte.txt             Last-Modified/ETag del primer archivo bajado
    ├── d2_verificar.py          valida las tres reglas de agregacion
    ├── d2_resultado.txt         su salida sobre el corte del 2026-11-23
    ├── d7_sede.py               mide que es DEPARTAMENTO_EJECUTORA (sede vs SIAF)
    ├── d7_resultado.txt         su salida sobre el mismo corte
    └── d9_red.py                por que una red bloquea el MEF (correr donde falla)
```

### Cómo se usa

En Windows, doble clic en **`Actualizar_MEF.bat`**. La primera vez arma el
entorno (tarda un par de minutos); después abre la ventana. El botón
«Actualizar datos» hace todo: consulta qué publicó el MEF, baja si hay algo
nuevo, filtra Cusco, reemplaza el parquet y registra el corte.

Sin ventana, para una tarea programada:

```bash
python app/flujo.py                            # usa la ruta de config.json
python app/flujo.py --parquet D:\BI\cusco.parquet
python app/flujo.py --anio 2025
```

Las pruebas del módulo de descarga:

```bash
python pruebas/probar_descarga.py
```

> Si copias la carpeta desde Linux, **borra `.venv` antes**: el `.bat` lo
> rearma solo, y el de Linux no sirve en Windows.

---

## 10. Distribución y actualizaciones

La app se instala en la máquina destino con un instalador propio y se
actualiza sola desde GitHub. El detalle operativo está en
**`empaquetar/LEEME.md`**; acá queda solo por qué es así.

| Decisión | Por qué |
|---|---|
| **PyInstaller `--onedir` + Inno Setup** | `--onefile` descomprime todo en una carpeta temporal en cada arranque y los antivirus lo marcan mucho más seguido. |
| **Se compila en Windows** | PyInstaller no cruza plataformas. Desde Linux se escriben el `.spec` y el `.iss`, pero el `.exe` se genera allá. |
| **No se usa el Python «embebible»** | No trae tkinter. Para una app con ventana obligaría a copiar a mano las DLL de Tcl/Tk. |
| **Actualización = bajar el instalador y correrlo** | Windows mantiene el `.exe` bloqueado mientras corre: no puede sobreescribirse a sí mismo. Inno cierra, reemplaza y vuelve a abrir. |
| **`AppId` con GUID fijo** | Es lo que hace que una versión nueva se instale *encima* y no aparezca dos veces en «Aplicaciones instaladas». |
| **Repositorio público** | Uno privado obligaría a repartir un token de GitHub dentro de cada instalación, o sea a filtrarlo. |

### El bug que solo aparece instalada

Instalada, la app vive en Archivos de programa, que es de **solo lectura** para
el usuario. El código escribía `config.json`, los CSV crudos y el registro
junto al script, lo que falla ahí por permisos. `app/rutas.py` resuelve dónde
va cada cosa según el caso:

| | Desde el código | Instalada |
|---|---|---|
| `config.json` | la carpeta del proyecto | `%APPDATA%\MefCusco` |
| CSV crudos y registro | la carpeta del proyecto | `%LOCALAPPDATA%\MefCusco` |
| el `.parquet` | `datos/procesados/` | `Documentos\MefCusco` |

El parquet va a Documentos a propósito: es el archivo que alguien tiene que
encontrar para apuntarle Power BI.

### Smart App Control bloquea el instalador

Medido el 2026-12-07 en la máquina destino: Windows 11 tiene **Smart App
Control** activo y bloqueó parte de la instalación. No es SmartScreen —que
advierte y deja continuar—: este **bloquea**, y solo admite ejecutables
firmados por un editor de confianza o con reputación ya establecida.

Nuestro instalador no es ninguna de las dos cosas: lo compila un runner de
GitHub y nadie lo firma.

> **La consecuencia que no habíamos previsto:** la reputación se asocia al
> archivo, no al programa, así que **cada versión nueva vuelve a ser
> bloqueada**. Eso deja la cadena de actualizaciones automáticas bastante
> menos útil de lo que se diseñó: la app puede descargar el instalador y que
> Windows no lo deje correr.

| Opción | Costo | Problema |
|---|---|---|
| Firmar el código | US$ 200-500 al año | con certificado normal hay que acumular reputación, que con dos instalaciones quizá nunca llegue; el EV es inmediato pero más caro |
| Apagar Smart App Control | gratis | **puerta de una sola dirección**: Windows no deja volver a encenderlo sin reinstalar el sistema |
| Convivir | gratis | hay que destrabar a mano cada versión |

Para saber qué se bloqueó: Seguridad de Windows → Protección contra virus y
amenazas → Historial de protección; o el Visor de eventos, en Registros de
aplicaciones y servicios → Microsoft → Windows → CodeIntegrity.

Lo que ya se hizo para no empeorarlo: el empaquetado es `--onedir` y **sin
UPX**, que son los dos factores que más disparan los falsos positivos.

### Sin probar

Nada de `empaquetar/` pudo probarse: se escribió desde Linux, donde no hay
PyInstaller para Windows, ni Inno Setup, ni PowerShell. **La primera
compilación hay que hacerla con tiempo.** Lo que sí está probado, con pruebas
que corren en cualquier plataforma, es cuándo la app decide actualizarse y la
verificación de la descarga.

---

## 11. La interfaz

Es **PySide6**, no Tkinter. Tk dibuja los widgets con su propio motor y se nota
en el foco, el scroll y el texto; Qt deja controlar cada pixel, que es lo que
hace falta para el grafo de pasos.

El proceso se muestra como un **grafo de cinco nodos que se encienden al
avanzar**, con la lógica del seguimiento de un envío: en todo momento se ve
qué quedó atrás, qué está pasando y qué falta.

```
CONSULTAR → DESCARGAR → FILTRAR → COMPARAR → PUBLICAR
```

Los pasos están declarados en `flujo.PASOS` y `flujo.correr()` los reporta por
el callback `paso(numero, estado, detalle)`. **La interfaz no interpreta el
texto del registro**, que sería frágil: recibe eventos. Un nodo puede quedar
`pendiente`, `curso`, `hecho`, `salteado` (no hizo falta: el archivo ya estaba
descargado) o `falla`.

### Colores

Muestreados del logo de la Cámara: el navy es **`#070734`**, con tonos medios
`#121247` y `#6F6F8E`. Ese navy es demasiado oscuro para marcar «esto está
pasando ahora» — sobre blanco se lee casi como negro —, así que queda como
tinta de los titulares y el acento interactivo es `#2A2AA8`: la misma familia,
con luz, corrida apenas hacia el cian para que lea como azul y no como violeta.

Todo el aspecto sale de `app/tema.py`. Cambiar un color es tocar un token.

### Lo que falta

- **El registro técnico todavía escribe los miles con coma** (`1,018,898`).
  Las cifras grandes de la tarjeta ya usan punto, que es lo correcto en
  español, vía `tema.miles()`. Falta barrer los mensajes de
  `descargar.py` y `procesar.py`.
- ~~**La ventana Qt no se probó en Windows.**~~ Corrió allí el 2026-12-07 con
  el `.bat`, que arma el entorno solo. Falta ver cómo se ve con Segoe UI.
- ~~**Dos segfaults de Qt al cerrar.**~~ **Resueltos y verificados el
  2026-12-07**: cierra con código 0 y sin volcado. El primero era el `QThread`
  destruido todavía corriendo —se arregló con cancelación cooperativa y un
  `closeEvent` que espera—; el segundo, la clase del hilo buscador definida
  **dentro de un método**, patrón que Shiboken maneja mal, más la ventana
  muriendo después de la `QApplication`.
- **PySide6 engorda el instalador.** Son unos 250 MB en disco antes de
  comprimir, sobre los 170 MB de pyarrow.
- **El gráfico y el diálogo de actualizaciones no se vieron en Windows**, solo
  en los renders que la propia app genera con `widget.grab()`.

---

## 12. La serie histórica 2009-2026

Medido el 2026-12-07 con peticiones `HEAD` y los encabezados por `Range`:

| | Archivos | Total | Esquema |
|---|---|---|---|
| **Ingreso** | 18 (2009-2026) | **7,4 GB** | **idéntico en los 18 años**, 36 columnas |
| **Gasto** | 18 (2009-2026) | **135 GB** | **idéntico en los 18 años**, 63 columnas |

Que el esquema no cambie en quince años era el riesgo grande y no se
materializó. Los nombres sí cambian: 2009-2023 son `<AÑO>-<Tipo>.csv`, 2024 es
`-Mensual` y 2025-2026 son `-Diario`; se prueban los tres y gana el que exista.

**Ingreso ya está cargado:** 1.062.365 filas de Cusco, parquet de 18,3 MB,
unos 25 minutos de descarga.

### Cómo se sostiene con 26 GB de disco

Cada año se descarga, se filtra, se guarda como un parquet de menos de 1 MB en
`datos/procesados/anios/`, y **el CSV crudo se borra**. Los años cerrados no
cambian, así que la corrida siguiente los reutiliza del caché y solo baja los
que el MEF tocó. Con la cadencia mensual acordada, eso son ~840 MB para
ingreso y ~20 GB para gasto.

> El parquet final se escribe año por año en streaming: 18 años de gasto no
> entran en memoria.

### Una anomalía en la serie larga

Las filas de Cusco caen de ~90.000 al año (2009-2011) a ~50.000 desde 2012, y
se quedan ahí. No es un error de descarga: el archivo de 2012 pesa 367 MB
contra 637 MB de 2011, así que el cambio está en la fuente. **Hay que
averiguarlo antes de que alguien lea la serie larga** y concluya que los
ingresos de Cusco se desplomaron en 2012, cuando lo que cambió es el nivel de
detalle que publica el MEF.

---

## 13. Gastos

Medido el 2026-11-24 con ventanas `Range` del archivo real (16.740 filas de
muestra de seis puntos distintos), sin descargar los 9,4 GB. **El conjunto ya
está implementado** (`app/conjuntos.py`), con las salvedades del final.

### No es ingreso con otro nombre

| | Ingreso | Gasto |
|---|---|---|
| Columnas | 36 | **63** |
| Año y mes | `ANO_DOC` / `MES_DOC` | **`ANO_EJE` / `MES_EJE`** |
| Mes de apertura (donde vive el PIA) | 1 (enero) | **0** |
| Montos | 3 | **7** |
| Dónde ocurre | solo `DEPARTAMENTO_EJECUTORA` | **además `DEPARTAMENTO_META`** |
| Tamaño | 390 MB | **9,4 GB** |

Dos de esas diferencias son trampas:

**El PIA del gasto está en el mes 0.** Los 1.218 registros de la muestra con
`MONTO_PIA` distinto de cero están todos en `MES_EJE = '0'`, un mes que en
ingreso no existe. Aplicar la regla de ingreso («PIA solo en enero») a gasto
devuelve **cero**, en silencio.

**`DEPARTAMENTO_META` existe y difiere de `DEPARTAMENTO_EJECUTORA`** en el
**9,52 %** de las filas de la muestra. Hay gasto dirigido a Cusco ejecutado
desde Lima: Autoridad Nacional del Agua, SERNANP, MIDIS/FONCODES. Es justo el
campo que §4 dice que no existe para ingreso: para gasto sí se puede saber a
dónde apunta la plata.

> **Decidido: el filtro es solo `DEPARTAMENTO_EJECUTORA`**, igual que ingreso,
> porque es lo que se pidió. Queda consciente que eso **deja fuera el gasto
> dirigido a Cusco ejecutado por entidades de otro departamento**.

`DEPARTAMENTO_META` igual viaja al parquet como una columna más —es una de las
63—, así que el tablero puede ver a qué departamento apunta cada gasto del
corte. Lo que no está es el gasto cuya ejecutora vive fuera de Cusco. Si en
algún momento se quiere, cambiar `cols_depto` en `app/conjuntos.py` lo
reincorpora y vuelve a aparecer la columna derivada `CUSCO_POR`.

### Dos bugs que solo aparecen con gasto

**El progreso desbordaba a 32 bits.** `Signal(int, int)` de Qt mapea al `int`
de C++, de 32 bits. El archivo de gasto son 9.491.964.776 bytes: llegaban como
902.030.184, y pasados los 2 GB el avance se volvía negativo
(`-2.040 de 902 MB`). Además lanzaba un `OverflowError` en cada emisión, o sea
unas diez mil veces por descarga. Con ingreso (390 MB) nunca se vio. Las
señales ahora son `Signal(object, object)`.

**Los reintentos no aguantaban una conexión intermitente.** Eran 20 intentos
con 5 segundos de espera fija; como sin red el fallo es instantáneo, los 20 se
quemaban en 100 segundos y abortaba. Ahora se cuentan los intentos **seguidos
sin bajar un solo byte** (12), la espera **crece al doble** hasta 2 minutos, y
cualquier avance reinicia el contador. Son unos 17 minutos de tolerancia a un
corte, y una descarga que se corte cien veces pero avance termina igual.
Probado en `pruebas/probar_descarga.py` (prueba E): 18 cortes, descarga
completa.

### La red del CEE no alcanza al MEF: no hay salida IPv4

Medido el 2026-12-03 en el CEE, en las dos bandas (las dos bandas, que comparten router):

```
IPv6 a Cloudflare : OK
IPv4 a Cloudflare : falla (ENETUNREACH 101)
IPv4 al MEF       : falla (ENETUNREACH 101)
NAT64             : no disponible
```

**No hay ningún bloqueo contra el MEF.** La red solo tiene salida IPv6, el MEF
solo publica IPv4 (no tiene registro AAAA), y no hay NAT64 que traduzca entre
ambos. Por eso Google y pypi funcionan —tienen IPv6— y el MEF no. Ninguna IPv4
pública es alcanzable: tampoco 1.1.1.1 ni 8.8.8.8.

Se descartó también que hubiera un proxy: no hay WPAD, y en la puerta de enlace
solo está abierto el puerto 80, que es su página de administración.

> **Es un bloqueo de despliegue.** La máquina destino está en el CEE, que es
> donde vive Power BI, y desde esa red la automatización no puede funcionar
> mientras el MEF no tenga IPv6, cosa que no depende de nosotros.

Lo que hay que pedir a sistemas es **una** de estas dos, y conviene decirlo con
esas palabras porque «desbloquear el MEF» no describe el problema:

1. habilitar **salida IPv4** en esa red, o
2. habilitar **NAT64 + DNS64**, que es el mecanismo estándar para que una red
   IPv6 alcance servidores que solo tienen IPv4.

Vale mencionarles que afecta a **cualquier servicio sin IPv6**, no solo al MEF,
así que probablemente haya más gente del CEE con fallas que nadie relacionó.

Mientras tanto, las dos salidas que no dependen de sistemas son usar un punto
de acceso del teléfono para las descargas, o generar el `.parquet` en otra
máquina y sincronizarlo por OneDrive, con los reparos de §10.

El diagnóstico `diagnostico/d9_red.py` reconoce este caso y lo nombra.

### Lo que falta, y es lo importante

1. **Las reglas de agregación de gasto NO están verificadas sobre el archivo
   completo.** Lo que hay son 16.740 filas de muestra. La muestra es
   *consistente* con las de ingreso —hay `MONTO_CERTIFICADO`, `DEVENGADO` y
   `GIRADO` negativos, o sea que son flujos con ajustes y no saldos— pero una
   muestra sesgada no prueba una regla. Falta el equivalente a D2.
2. **Nunca se descargó el archivo entero.** La ruta de gasto está probada
   contra un CSV sintético armado con filas reales, lo que valida la cañería
   (esquema, filtro, `CUSCO_POR`, PIM acumulado sobre 54 columnas de clave
   natural, escritura del parquet), **no la semántica**.
3. **La descarga de 9,4 GB sigue sin resolver como producto.** A la velocidad
   medida son entre 50 minutos y 2 horas, y el MEF regenera el archivo cerca de
   las 13:40-13:55 UTC: si la descarga cruza ese momento, el ETag cambia, no se
   puede reanudar y hay que empezar de cero. La interfaz avisa del peso, el
   nodo de descarga muestra el porcentaje en un anillo y hay un botón CANCELAR,
   pero **falta decidir la hora segura**.
   > Conviene arrancar **justo después** de la regeneración, no antes: así la
   > descarga tiene casi 24 horas de margen antes de que el archivo cambie.
4. **La descarga sobrevive a los cortes de red y al cierre del programa.** Lo
   bajado queda en disco con su ETag en un `.meta.json` al lado; al volver a
   presionar el botón reanuda desde ahí. Solo se pierde si el MEF republica.

---

## 14. Lo que enseñaron los parquet del tablero

El 17-12-2026 recibí las 49 tablas que alimentan hoy al tablero, en
`~/Downloads/bases completas parquet`. Son el estado real, no una suposición.
Lo que sigue está **medido sobre esos archivos**, no deducido.

### 14.1 La definición de «canon gasífero», recuperada del dato

Nunca estuvo escrita en ningún lado. Se recuperó probando filtros contra la
tabla `ultimos proyectos` hasta que cuadrara, y cuadra exacto:

```
RUBRO = 18                              (CANON Y SOBRECANON, REGALIAS, RENTA DE ADUANAS...)
TIPO_RECURSO IN ('7','8','M','N')       (los cuatro que nombran CANON GASIFERO)
PRODUCTO_PROYECTO LIKE '2%'             (solo proyectos de inversion, no productos)
```

Agrupando por `(ANO_EJE, PRODUCTO_PROYECTO)` y sumando `MONTO_DEVENGADO`,
reproduce `MONTO_TOTAL` en **56.550 de 56.550 claves, sin una sola diferencia**.
Los filtros vecinos no: `RUBRO=18` solo llega al 53,1 %, y sin filtro al 48,5 %.

Los cuatro `TIPO_RECURSO` bajo el rubro 18, con su devengado 2009-2026:

| Código | Nombre | Devengado |
|---|---|---|
| `N` | SUB CUENTA - CANON GASIFERO, REGALIAS | 24 658 458 159 |
| `M` | SUB CUENTA - CANON GASIFERO, RENTA | 9 626 374 807 |
| `8` | CANON GASIFERO, REGALIAS | 364 095 642 |
| `7` | CANON GASIFERO | 171 274 983 |

> **Cuidado con el código suelto.** `TIPO_RECURSO` solo significa algo junto a
> su `RUBRO`: el `7` es CANON GASIFERO bajo el rubro 18, pero SEGURO INTEGRAL
> DE SALUD bajo otro. Hay que filtrar por los dos, siempre.

> En ingreso aparece además una fila con `RUBRO=18`, `TIPO_RECURSO='8'` y
> nombre `SUBCUENTA - OTROS R.D.R` (3,4 millones sobre 49,9 mil millones).
> Es una etiqueta mal puesta en la fuente del MEF. Despreciable en monto, pero
> significa que el filtro por código no es perfectamente limpio.

### 14.2 `ESTADO_EJECUCION` no necesita al Banco de Inversiones

Era la duda que quedaba abierta. La columna es **derivada, no consultada**:

```
ESTADO_EJECUCION = 'CON EJECUCIÓN'  si MONTO_TOTAL > 0
                   'SIN EJECUCIÓN'  en caso contrario
```

65 297 filas con devengado positivo, 3 732 con cero o negativo, **cero
excepciones**. El criterio es financiero, no registral: «sin ejecución»
significa que el proyecto no devengó nada ese año, no que el portal lo declare
paralizado. El indicador de proyectos sin ejecución es reproducible solo con
datos del MEF.

Las 8 filas con `MONTO_TOTAL` negativo son anulaciones, y caen del lado
«SIN EJECUCIÓN» por el `> 0`.

### 14.3 Columnas muertas que hay que dejar de arrastrar

- **`PIM_TOTAL` vale 0 en las 69 029 filas** de `ultimos proyectos`. La columna
  existe y no tiene un solo dato.
- **`FASE_EJECUCION` es nula en las 69 029 filas.**
- `SITUACION` es nula en 19 136 (27 %) y `ESTADO` en 14.

### 14.4 El `'8'` contra el `'08'`

`Gastos_Cusco_Consolidado` trae `DEPARTAMENTO_EJECUTORA = '8'` en 17 de los 18
años, y `'08'` solo en 2012.

No es culpa del MEF. Se verificó contra el CSV crudo (`2024-Gasto-Mensual.csv`,
primeras filas): el MEF escribe `"01"`, `"08"`, con cero. El `'8'` lo produjo
el cargador de pandas de quien armó esos parquet, que leyó la columna como
entero y perdió el cero; 2012 se salvó porque algo en ese año forzó el tipo
texto.

**Nuestro filtro (`== '08'` sobre texto) es el correcto.** Pero el parquet nuevo
traerá `'08'` donde el viejo traía `'8'`, así que cualquier relación o filtro
del Power BI que dependa de ese código hay que revisarlo al conectar.

### 14.5 Empleo formal: la fuente no es la que yo había medido

La tabla `ultimo empleo formal` tiene **4 375 538 filas y 19 columnas**, ya
filtrada a Cusco (`DEPARTAMENTO` tiene un único valor), de **enero 2020 a
febrero 2025** (62 meses seguidos, sin huecos), procesada el 2026-07-22.

Los ZIP de datos abiertos del MTPE que yo había medido traen **14 columnas** y
no incluyen `TIPO_CONTRATO` ni separan `UUID_TRABAJADOR` de `UUID_EMPRESA`.
Esta tabla sí: `TIPO_CONTRATO` tiene 18 valores y está poblada en todos los
años (solo 0,6-1,3 % «NO DETERMINADO»). **La fuente real son los `.dta` de
STATA**, que publican el esquema completo — confirmado por el equipo, que usa
STATA para varias fuentes.

> **Corregido en §36.** El conjunto vigente del MTPE en datosabiertos.gob.pe
> publica un CSV por mes con las 16 columnas de esta tabla, `UUID_TRABAJADOR`
> y `UUID_EMPRESA` separados y `TIPO_CONTRATO` incluidos. No hacen falta los
> `.dta`: la app baja esos CSV.

La métrica del tablero está verificada:

```
Total_Empleos = DISTINCTCOUNT(UUID_TRABAJADOR) por mes
```

Coincide en **62 de 62 meses**. No es el conteo de filas: hay 4 338 381 pares
(mes, trabajador) distintos contra 4 375 538 filas, o sea 37 157 casos de una
persona con dos empleadores el mismo mes. Contar filas infla el empleo un 0,6 %.

En total: 229 898 trabajadores distintos y 20 590 empresas distintas.

### 14.6 Una inconsistencia de fondo en el scatter

`Scatter_MesAnio.Total_Devengado` es el devengado **de todos los rubros**, no
el del canon gasífero. Verificado: coincide 62/62 contra el gasto completo, y
0/62 contra el gasto filtrado a canon.

Enero 2020, por ejemplo: el scatter dice 202 256 931; el canon gasífero de ese
mes fue 19 638 600. Un orden de magnitud de diferencia.

> O sea que el gráfico rotulado como correlación entre canon y empleo está
> correlacionando **el gasto público total de Cusco** con el empleo formal. Hay
> que decidir si se corrige el dato o se corrige el rótulo. No es un error de
> cálculo, es un desajuste entre lo que mide y lo que dice que mide.

`Tabla_Devengado_Año` tampoco cuadra con ninguno de los tres filtros probados
(todo, rubro 18, canon gasífero). Queda sin reconciliar.

### 14.7 Las fuentes que faltaban, ya medidas

**`RENAMU municipios karol`** — 2 000 filas, 2009-2026 (18 años), 121 distritos
de las 13 provincias. La columna es `indice de transparencia`, entero con 43
valores distintos: **es un índice construido por el equipo**, no una variable
cruda del RENAMU. La grilla está incompleta (121 × 18 = 2 178 contra 2 000
filas). Ya no hace falta resolver el catálogo de encuestas del INEI para
replicarla; hace falta saber **cómo se calcula el índice**.

**`Poblacion_INEI_2007_2026`** — 2 320 filas = 116 distritos × 20 años, grilla
completa, sin nulos. Los distritos creados después de 2007 figuran con
población 0 en los años previos (p. ej. CIELO PUNCO en La Convención).

**`Gastos_Cusco_Consolidado`** — 10 756 716 filas × 63 columnas, 2009-2026.
Mismo esquema que produce nuestro pipeline. Es la referencia contra la cual
verificar el parquet de gasto sin bajar los 135 GB.

**`Ingresos_Cusco_Consolidado`** — 1 037 149 filas × 36 columnas, 2009-2026.

### 14.8 Qué cambia esto en el plan

1. El conjunto del MTPE apunta a los `.dta` de STATA, no a los ZIP/txt.
   (Superado: §36 baja los CSV mensuales del conjunto nuevo.)
2. `ESTADO_EJECUCION` sale de nuestro propio gasto: el Banco de Inversiones
   queda definitivamente fuera de la cadena.
3. Hay una constante nueva y verificada que debe vivir en el código:
   el filtro de canon gasífero de §14.1.
4. De las 49 tablas, la mayoría son derivadas de ingreso/gasto/empleo/población.
   El trabajo que queda no es conseguir más fuentes, es reproducir los cálculos.

---

## 15. Dónde vive el caché (y por qué volvía a descargar)

### 15.1 El problema

La carpeta del caché dependía de **cómo** se ejecutaba la app:

| | corriendo el `.bat` | corriendo el ejecutable instalado |
|---|---|---|
| CSV crudos | `<proyecto>\datos\crudos` | `%LOCALAPPDATA%\MefCusco\datos\crudos` |
| caché por año | `<proyecto>\datos\procesados\anios` | `%LOCALAPPDATA%\MefCusco\datos\procesados\anios` |

La misma máquina tenía **dos cachés que no se veían entre sí**. Quien corría el
`.bat` una vez y el ejecutable la siguiente descargaba todo de nuevo, aunque
estuviera en disco. No era un error de lógica: el ETag se guardaba bien, se
releía bien y se comparaba bien. Se comparaba contra la carpeta equivocada.

### 15.2 Lo que se hizo

Las dos carpetas ahora cuelgan **del parquet**, que es la única ruta que el
usuario eligió a propósito:

```
Documentos\MefCusco\
  cusco_ingresos.parquet
  cusco_gastos.parquet
  LEEME_ingreso.md
  crudos\                 <- los CSV del MEF
  anios\                  <- un parquet chico por año ya procesado
```

Si la persona mueve el parquet a `D:\BI\`, el caché se va con él. Si corre el
`.bat` y después el ejecutable, es el mismo caché.

`rutas.migrar_cache()` se ejecuta sola al arrancar el flujo y **mueve** lo que
hubiera en la ubicación vieja, así que nadie vuelve a descargar un año solo
porque cambió la carpeta. Es idempotente: la segunda vez no hace nada.

El registro de cortes se quedó donde estaba a propósito: es historial, no
caché. Perderlo significaría perder la comparación contra corridas anteriores.

### 15.3 Ahora dice por qué descarga

Antes, ver bajar de nuevo un año ya descargado no se distinguía de un error.
Ahora el motivo sale en el registro, que es una de las tres cosas posibles:

```
  2024: no esta en el cache (gasto_2024.parquet).
  2024: el cache es de una version anterior, sin ETag.
  2024: el MEF republico el archivo (cache 2621e5138-65f5... contra 2a40b112-660a...).
```

### 15.4 Lo que NO cambió, y conviene saber

**Los CSV crudos se siguen borrando cuando se piden varios años.** No es un
descuido: el histórico de gasto son 135 GB de CSV y no entran. Lo que queda es
el parquet por año, que es lo que de verdad evita volver a descargar.

Con **un solo año** los CSV se quedan en `crudos\`, que es el caso en que sirve
tenerlos a mano.

Y los años cerrados no necesitan su CSV nunca más: su parquet de año es
definitivo. El único que se vuelve a bajar cada mes es el año en curso, porque
el MEF lo regenera y su ETag cambia de verdad.

`probar_cache.py` cubre las once condiciones: que las carpetas cuelguen del
parquet, que el ETag sobreviva al viaje por el parquet, que con el mismo ETag
no descargue, que con otro sí, y que la mudanza del caché funcione y no se
repita.

---

## 16. El scatter, corregido

Lo de §14.6. `Scatter_MesAnio` graficaba el devengado de **todos los rubros**
bajo el rótulo «correlación canon–empleo».

`app/derivadas.py` lo reconstruye con el filtro correcto:

```
python app/derivadas.py scatter --gasto G.parquet --empleo E.parquet
```

El empleo no cambió (sigue siendo `DISTINCTCOUNT(UUID_TRABAJADOR)`, idéntico en
los 62 meses). El devengado sí:

| Mes | Empleos | Devengado antes | Devengado ahora | Razón |
|---|---:|---:|---:|---:|
| 01/2020 | 66 739 | 202 256 931 | 19 638 600 | 10,3x |
| 01/2021 | 56 971 | 191 995 564 | 13 072 138 | 14,7x |
| 01/2022 | 64 733 | 219 208 397 | 10 049 518 | 21,8x |
| 12/2022 | 75 631 | 1 315 827 363 | 534 172 705 | 2,5x |
| 12/2023 | 79 143 | 1 463 469 732 | 712 973 979 | 2,1x |
| 12/2024 | 82 854 | 1 214 848 934 | 401 494 342 | 3,0x |

En total, 13 012 millones contra 37 168 millones: el canon gasífero es el 35 %
de lo que se estaba graficando.

> **La distorsión no era pareja, y eso importa más que la escala.** Va de 2,1x
> a 21,8x según el mes. Si el error fuera un factor constante, la correlación
> tendría la misma forma y solo cambiaría el eje. Al variar diez veces entre
> meses, **la forma de la nube cambia**: cualquier conclusión que se haya
> sacado de ese gráfico hay que volver a sacarla.

El 17-12-2026 se reemplazó: `Scatter_MesAnio.parquet` es ahora el corregido.
El anterior quedó como `Scatter_MesAnio_ANTERIOR_todos_los_rubros.parquet`,
con el nombre diciendo qué tiene adentro, por si hace falta reproducir alguna
cifra vieja.

El parquet nuevo lleva en sus metadatos la regla con la que se armó, así que ya
no depende de que alguien recuerde:

```
que_es     empleo formal contra devengado de canon gasifero, por mes
empleo     DISTINCTCOUNT(UUID_TRABAJADOR)
devengado  SUM(MONTO_DEVENGADO) con RUBRO=18 y TIPO_RECURSO en ('7','8','M','N')
corrige    la version anterior sumaba TODOS los rubros, no solo canon gasifero
```

---

## 17. La serie empieza en 2004, no en 2009

Al intentar reconstruir `Tabla_Devengado_Año` apareció algo que invalida una
suposición del proyecto: **`ANIO_INICIAL = 2009` estaba mal.**

El MEF publica gasto e ingreso desde **2004**, bajo un patrón de nombre que
nuestro `candidatos()` ya probaba pero que nunca se había consultado para años
anteriores a 2009:

| Archivo | Tamaño |
|---|---:|
| `2004-Gasto.csv` | 1,26 GB |
| `2005-Gasto.csv` | 1,44 GB |
| `2006-Gasto.csv` | 1,48 GB |
| `2007-Gasto.csv` | 2,88 GB |
| `2008-Gasto.csv` | 3,54 GB |

(`2007-Gasto-Mensual.csv` y `2007-Gasto-Diario.csv` dan 404; el que existe es
el nombre pelado. Por eso no aparecían.)

### 17.1 Por qué no basta con bajar el número

Porque **el esquema cambia en 2009**. 2007 y 2008 traen **54 columnas**, no 63:
son el clasificador presupuestario anterior a la reforma.

| Lo que no está antes de 2009 | Lo que está en su lugar |
|---|---|
| `PROGRAMA_PPTO` | `PROGRAMA`, `SUBPROGRAMA` |
| `PRODUCTO_PROYECTO` ← **el CUI** | `ACTIVIDAD_PROYECTO`, `COMPONENTE` |
| `ACTIVIDAD_ACCION_OBRA` | `ACTIVIDAD_PROYECTO` |
| `DIVISION_FUNCIONAL`, `GRUPO_FUNCIONAL` | (no hay) |
| `GENERICA`, `SUBGENERICA`, `ESPECIFICA` | `GENERICA_GASTO`, `MODALIDAD_GASTO`, `ELEMENTO_GASTO` |
| `MONTO_CERTIFICADO`, `MONTO_COMPROMETIDO_ANUAL` | (no hay) |

Lo que **sí** sobrevive intacto es justo lo que hace falta para el canon:
`ANO_EJE`, `DEPARTAMENTO_EJECUTORA`, `RUBRO`, `TIPO_RECURSO`, `MONTO_PIA`,
`MONTO_PIM`, `MONTO_DEVENGADO`.

Pero sin `PRODUCTO_PROYECTO` no hay CUI, así que **para 2007-2008 no se puede
armar `ultimos proyectos` ni nada por proyecto**. Sí se puede el total por año.

### 17.2 Lo que hace el pipeline hoy si se le pide 2007

Aborta, y está bien que aborte: `leer_cusco` compara el encabezado contra el
esperado y se niega a seguir. No lee mal en silencio, que sería mucho peor.

Lo que se corrigió es el mensaje. Antes decía «el MEF cambió el esquema», que
es falso y manda a buscar un problema inexistente. Ahora reconoce el caso:

```
ABORTA: es el clasificador presupuestario anterior a la reforma de 2009,
no un cambio del MEF (gasto).
  columnas esperadas: 63, recibidas: 54
  faltan: ['PROGRAMA_PPTO', 'PRODUCTO_PROYECTO', ...]
  sobran: ['ACTIVIDAD_PROYECTO', 'COMPONENTE', 'PROGRAMA', ...]
La serie del MEF llega hasta 2004, pero antes de 2009 hay que mapear las
columnas viejas. Ver PLAN.md seccion 17.
```

`ANIO_INICIAL` se queda en 2009 **a propósito**: bajarlo sin mapear las
columnas solo cambiaría un error silencioso por un aborto en cada corrida del
histórico. Extender a 2004-2008 es trabajo pendiente, no un ajuste de constante.

> El tablero ya vive en 2007-2026 (`canon_gasifero_2007-2026`,
> `Poblacion_INEI_2007_2026`, `panel_pia_pim_2007_2025`). O sea que sus dos
> primeros años salieron de otro lado, y nuestro pipeline hoy no los cubre.

---

## 18. La pestaña de tablas derivadas

### 18.1 Primero, qué NO hay que hacer

De las 49 tablas del tablero, **17 alimentan los 105 visuales**. Las otras 32
son huérfanas: nadie las lee.

Esto se midió contando referencias de entidad en
`Report/definition/pages/*/visuals/*/visual.json`. Entre las huérfanas están
dos que ya se habían rehecho antes de medir: **`Scatter_MesAnio` y
`Tabla_Devengado_Año` no aparecen nombradas por ningún visual.** Pueden estar
colgando de una medida DAX dentro del `DataModel` (377 MB comprimidos que no
se pueden leer desde fuera de Power BI), o pueden ser restos. Quedaron
correctas, pero no se puede afirmar que alimenten un gráfico.

También son huérfanas `Dim_Mes`, `Dim_mesesitos`, `Dim_CUI_Unicos` y
`Tabla_Correlacion`. No se generan.

### 18.2 Lo que sí genera

Cinco tablas, todas con derivación verificada contra las del tablero:

| Tabla | Refs | Resultado de la verificación |
|---|---:|---|
| `Dim_anio` | 26 | 18 de 20 (faltan 2007-2008, §17) |
| `Dim_provincia` | 19 | **13 de 13, conjuntos idénticos** |
| `Dim_distrito` | 16 | **116 de 116, idénticos** |
| `CUI_Coincidentes` | 0 (eran 8) | **17 895, idénticos** |
| `ultimos proyectos` | 3 | **`MONTO_TOTAL` coincide en 56 550 de 56 550 claves** |

`ultimos proyectos` además **agrega 3 588 filas que la original no tiene, y
las 3 588 son de 2026**: el año en curso, que la tabla del tablero no cubre.
No es ruido, es la serie al día. Son 1 148 millones de soles en proyectos de
canon.

`CUI_Coincidentes` resultó ser la intersección de los CUI del gasto con los
del Banco de Inversiones: 17 895 de los 25 963 que tiene el gasto.

> **Actualización (§35).** El informe actual ya no carga
> `CUI_Coincidentes.parquet`: esa tabla es ahora «CUI de proyectos con canon y
> gasto», calculada dentro de Power BI como INTERSECT de `Gastos
> MEF[PRODUCTO_PROYECTO]` y `Proyectos con canon gasifero[CUI]`. La app dejó de
> generarla.

### 18.3 Cómo se comporta

No descarga nada: lee los dos parquet que la app ya produce. Si falta alguno,
lo dice y no arranca, en vez de fallar a mitad de camino.

Sin el archivo del Banco de Inversiones genera igual, avisando: omite
`CUI_Coincidentes` y deja vacías las 7 columnas registrales de
`ultimos proyectos`; las otras 13 salen completas del MEF. El botón CAMBIAR,
en esta pestaña, sirve para elegir ese archivo.

### 18.4 De dónde salió el archivo del Banco de Inversiones

La evidencia está en el archivo mismo, y **contradice lo que se había supuesto**
(que hacían falta credenciales de operador):

- `ESTADO = 'NO REGISTRADO'` en 13 634 filas, el mismo número exacto de nulos
  que `SITUACION` y `TIPO_FORMATO`. Es el resultado de **buscar** 54 915 CUI
  uno por uno: 13 634 no se encontraron. Un volcado de operador no devuelve
  «no registrado», devuelve lo que hay.
- `REGISTRO_CIERRE` tiene texto libre como
  `Fecha prevista de registro de cierre: 12/11/2018`. Eso es **texto copiado de
  una pantalla**, no una columna de base de datos.
- `FASE_EJECUCION` está vacía en las 54 915 filas: el campo estaba en la
  plantilla y nunca se llenó.

O sea que salió de la **consulta pública** del Banco de Inversiones, no de un
acceso privilegiado. Si es así, es automatizable. Conviene preguntárselo a
quien lo armó antes de invertir en replicarlo.

---

## 19. El Banco de Inversiones sí se automatiza

Se había supuesto que hacían falta credenciales de operador. **Es falso.** La
consulta pública responde por CUI sin login, sin token y sin captcha:

```
POST https://ofi5.mef.gob.pe/invierte/ConsultaPublica/traeListaInversiones
     COD_UNICO=2431519&DES_NOMBRE=
```

Devuelve JSON con 221 campos del proyecto.

### 19.1 Por qué el captcha no estorba

La página tiene uno, pero en `consultaInversiones.js`:

```js
if (flgVerCaptcha == 1 && cui == "") { ... }
```

**Solo se exige cuando se busca por nombre.** Buscando por código único no
interviene. Y además es `clientSideCaptcha`: se valida en el navegador
comparando contra `CaptchaElement.get()`, nunca en el servidor.

### 19.2 Lo que costó llegar

Tres cosas tapaban el camino y conviene dejarlas escritas:

1. **`ofi5.mef.gob.pe` parecía caído.** Daba `000` con `curl`. No está caído:
   la negociación TLS por defecto se cuelga. Con `--tlsv1.2` explícito responde.
2. **El certificado no valida.** El servidor manda su certificado **sin el
   intermedio**, así que da `unable to verify the first certificate`. Un
   navegador lo arregla solo bajando el intermedio por AIA; Python no.
   `banco.py` no valida la cadena, pero **sí comprueba de quién es el
   certificado** (`verificar_titular()` → `CN=*.mef.gob.pe`). Apagar la
   verificación y callarse habría sido peor.
3. **El root da 403.** Es el IIS negando el listado de directorio, no un
   bloqueo. Las rutas concretas responden 200.

### 19.3 El mapeo, verificado

| Columna del tablero | Campo del API |
|---|---|
| `ESTADO` | `DES_ESTADO` |
| `SITUACION` | `DES_SITUACION` |
| `TIPO_FORMATO` | `DES_TIPO_INVERSION` |
| `NOMBRE` | `DES_NOMBRE` |
| `COSTO_VIABLE` | `MONTO_VIABLE` |
| `COSTO_ACTUALIZADO` | `MONTO_ACTUALIZADO`, y si está vacío `MONTO_INVERSION` |

Contrastado contra el archivo que ya tenía la Cámara, sobre 18 CUI al azar:

```
  ESTADO              18/18
  SITUACION           18/18
  TIPO_FORMATO        18/18
  COSTO_VIABLE        18/18
  COSTO_ACTUALIZADO   18/18
  NOMBRE              14/18   <- las 4 difieren solo en espacios dobles
```

Un CUI que el Banco no tiene devuelve `[]` y se guarda como
`'NO REGISTRADO'`. Es exactamente lo que hizo quien armó el archivo original:
de sus 54 915 CUI, 13 634 salieron así. Esa fue la pista que llevó acá.

`FASE_EJECUCION` y `REGISTRO_CIERRE` no vienen en esta respuesta; habría que
pedir la ficha de cada proyecto. En el archivo original `FASE_EJECUCION` está
vacía en las 54 915 filas, así que no se pierde nada.

### 19.4 Cómo se comporta

Son ~20 000 consultas. Una por una eran cerca de hora y media la primera vez;
con 4 a la vez son unos 40 minutos. Por eso:

- **Reanudable.** Cada respuesta se anexa a un `.jsonl` al lado del parquet.
  Si se corta a la mitad, al volver arranca donde iba.
- **Incremental.** Las corridas siguientes leen el parquet anterior y solo
  piden los CUI nuevos: un puñado al mes, segundos en vez de horas.
- **Actualizable, solo a pedido.** ACTUALIZAR en la ficha «Banco de
  Inversiones» de DATOS (`refrescar=True`) vuelve a consultar los CUI que
  todavía pueden cambiar: todos menos CERRADO, ELIMINADO y DESACTIVADO
  PERMANENTE. Son unos 15 200 de 25 400, unos 25 minutos (estimado). Su avance
  va en otro archivo (`.refresco.jsonl`), así que al reanudar no confunde una
  fila vieja con una refrescada. Un CUI que falla conserva su fila. Con más de
  1 % de fallas la actualización queda abierta y la siguiente sigue con lo que
  faltó. La fecha de la última completa va en la metadata del parquet
  (`refrescado`) y se ve en la ficha.
- **Hasta 4 consultas a la vez** (`PARALELO`), cada una con pausa de 0,25 s
  después de responder, y 4 intentos por CUI con espera creciente. No es un
  sitio que convenga castigar, así que el ritmo se adapta solo: cada error
  parte a la mitad las consultas simultáneas y duplica la pausa (tope 5 s);
  50 respuestas buenas seguidas recuperan un paso. Solo el hilo principal
  escribe el `.jsonl`, así que las líneas nunca se mezclan; al cancelar, lo
  que estaba en vuelo se descarta y se vuelve a pedir la próxima vez.
  Cubierto por `pruebas/probar_banco.py`, sin salir a la red.
- Los NO REGISTRADO también se vuelven a mirar al actualizar, porque un
  proyecto puede entrar al Banco después.

Quedó como el paso 1 de la pestaña de derivadas, antes de `ultimos proyectos`,
que lo consume, con el anillo de progreso contando CUI en vez de bytes.

---

## 20. v1.3.0

Publicada el 17-12-2026. Lo que entra: la pestaña de tablas derivadas (§18),
el Banco de Inversiones automatizado (§19), el caché al lado del parquet (§15)
y el gráfico de área.

### 20.1 Un fallo que el empaquetado habría dejado pasar

El `.spec` de PyInstaller lista a mano los módulos propios, y **no tenía
`banco`, `cancelar`, `derivadas` ni `grafico`**.

`derivadas` y `banco` se importan **tarde**, dentro de una función, para que la
ventana pueda abrir aunque falte pyarrow. PyInstaller no los ve. O sea que el
instalador habría salido bien, la app habría abierto bien, y habría reventado
**al apretar el botón de la pestaña nueva**: el peor momento para enterarse,
porque ya está instalada en la máquina de otro.

No se arregló solo la lista. El flujo de compilación ahora **falla** si algún
módulo de `app/` no está en `MIOS`:

```powershell
$falta = $enApp | Where-Object { $spec -notmatch ('"' + $_ + '"') }
if ($falta) { throw "estos modulos de app/ no estan en MIOS del .spec: ..." }
```

Comprobado contra el `.spec` anterior: habría marcado los cuatro.

### 20.2 Las notas de versión se leen dentro de la app

`actualizar.py` muestra el `body` de la release en ACTUALIZACIONES. Hasta
ahora ese cuerpo eran los mensajes de commit autogenerados, que están escritos
para quien toca el código, no para quien usa el programa.

Ahora salen de `NOVEDADES.md`, con una sección por versión. El flujo extrae la
sección que corresponde y le pega abajo el tamaño y el SHA256 del instalador.
`generate_release_notes` quedó en `false`.

### 20.3 Lo que la compilación comprueba ahora

1. que el tag coincida con `VERSION`
2. las **cuatro** pruebas (antes dos)
3. que no falte ningún módulo en el `.spec`
4. que se genere el `.exe`
5. que Inno Setup produzca el instalador

---

## 21. El índice RENAMU: la pregunta cambió

Se venía diciendo «falta la fórmula del índice de transparencia». Al medirlo,
la pregunta resultó ser otra y más incómoda.

### 21.1 La fórmula sí se recuperó, pero de la tabla equivocada

`DATA PERSONAL MUNICIP - Hoja1` tiene una columna `INDICE DE TRANSPARECIA`
con rango 0-15, y 15 columnas binarias que son ítems del cuestionario RENAMU
(directorio, ordenanza, ámbito, personal ocupado, registro civil, basura,
destino de la basura, rentas, transferencias, gastos, vía de acceso, tiempo,
transporte, distritos que cruza ×2).

El índice es **la suma de esos 15 ítems**, verificado en **2 227 de 2 227
filas, sin una excepción**. Es un índice de *reporte*: cuántos datos entregó
la municipalidad, no qué tan transparente es.

**Esa tabla no alimenta ningún visual.** Y hay algo más: es de otro universo.
Sus filas son **municipalidades de centro poblado** —192 centros poblados en 75
distritos—, no las 116 municipalidades distritales que el mapa pinta. O sea
que ni siquiera podría ser el origen del dato del tablero.

El RENAMU en sí es una fuente legítima: censo anual del INEI, respuesta
obligatoria. Lo que no tiene es una variable de transparencia; lo que se
armó a partir de él es un índice de **respuesta a la encuesta**.

### 21.2 La que sí se usa se comporta de forma imposible

`RENAMU municipios karol xlsx - 2009 (1)` tiene 19 referencias en 8 visuales
—es la tercera más usada del tablero— y su `indice de transparencia` va de
**73 a 117**.

Primero: un índice que pasa de 100 no es un porcentaje, y 15 ítems no llegan
a 73. No es el mismo cálculo que §21.1.

Segundo, y esto es lo que importa:

| Año | Distritos | Valores distintos |
|---|---:|---|
| 2015 | 108 | 5 |
| 2016 | 110 | **2** (104 distritos comparten el 109) |
| 2017 | 110 | **1** — los 110 valen 94 |
| 2009 | 108 | 19 |
| 2023 | 116 | 20 |

**En 2017, los 110 distritos de Cusco tienen exactamente el mismo índice.** Un
indicador que mide algo propio de cada municipalidad no puede hacer eso. En
2016 tampoco: 104 de 110 comparten un valor.

Tercero: hay datos de **2026** para una encuesta anual que a esta altura no
está publicada.

### 21.3 Lo que hay que preguntar ahora

Ya no es «cuál es la fórmula». Es:

> ¿De dónde salen estos números? Porque en 2017 todos los distritos de Cusco
> tienen 94, y en 2016 casi todos tienen 109.

Hasta que eso se aclare, **no conviene automatizar esta tabla**: replicar un
cálculo sin saber si el dato es real sería darle respaldo técnico a algo que
quizá sea de relleno. En la misma carpeta hay otras señales en ese sentido
(`deepseek_csv_...` con una columna `VALOR_ALEATORIO`, `LEON CON LUCES XDDD`
con una columna `zcxbzcxbxzcbz`), así que la posibilidad de que haya datos de
prueba mezclados con los reales no es descabellada.

Si resulta que el dato es bueno y solo está mal construido para esos tres
años, la fuente es la encuesta RENAMU del INEI y la §21.1 muestra que armar
un índice de reporte desde su cuestionario es perfectamente factible.

---

## 22. Cómo debería medirse «el estado» de un distrito

Medido sobre el canon de 2025, 116 municipalidades distritales.

### 22.1 Una restricción del dato que hay que conocer antes de diseñar nada

**El presupuesto y la ejecución del canon viven en filas distintas, con
`TIPO_RECURSO` distinto.** En el rubro 18 de 2025:

| `TIPO_RECURSO` | Nombre | PIM | Devengado |
|---|---|---:|---:|
| `0` | CANON | 3 901 028 369 | 110 |
| `N` | SUB CUENTA - CANON GASIFERO, REGALIAS | 0 | 1 736 174 265 |
| `M` | SUB CUENTA - CANON GASIFERO, RENTA | 0 | 869 576 463 |
| `H` | SUB CUENTA - CANON MINERO | 0 | 441 520 596 |

El presupuesto se registra **sin desagregar**, como «CANON» a secas; la
ejecución se desagrega por subcuenta. O sea:

> **No existe un «% de ejecución del canon gasífero».** Quien lo calcule
> filtrando `TIPO_RECURSO` va a dividir un devengado real entre un PIM de
> cero. Las tasas de ejecución solo son válidas para el rubro 18 completo.

### 22.2 El % de ejecución, solo, no sirve

| | mín | p25 | mediana | p75 | máx |
|---|---:|---:|---:|---:|---:|
| % ejecutado | 47 | 85 | **89** | 93 | 99 |

Casi todos entre 85 y 93. No distingue, y además se puede inflar gastando mal
en diciembre con tal de llegar al número.

### 22.3 Los dos que sí distinguen

| | mín | mediana | máx |
|---|---:|---:|---:|
| % del gasto hecho en diciembre | -13 | **14** | 32 |
| % de proyectos sin ejecución | 3 | **29** | 60 |

Un año parejo pondría **8,3 %** en diciembre (1/12). La mediana es 14 % y hay
distritos en 32 %, casi cuatro veces lo parejo. Eso separa a quien gasta según
un plan de quien gasta para no devolver el dinero.

Y lo de proyectos sin ejecución es más duro todavía: hay municipalidades donde
**6 de cada 10 proyectos con presupuesto no movieron un sol en el año**.

### 22.4 Y miden cosas independientes

| Par | Correlación |
|---|---:|
| % ejecutado vs % en diciembre | **-0,10** |
| % ejecutado vs % proyectos sin ejecución | **-0,16** |
| % en diciembre vs % proyectos sin ejecución | **+0,10** |

Las tres cerca de cero: **no son el mismo indicador disfrazado**. Un tablero
que solo muestra el % ejecutado está tirando dos dimensiones reales.

Repartidos en cuadrantes por la mediana de las dos primeras: 26 / 32 / 32 / 26.
Ningún cuadrante vacío ni dominante, que es la condición para que un gráfico
de dispersión sea informativo y no decorativo.

### 22.5 La trampa de mezclar niveles de gobierno

`WANCHAQ` aparece primero con 746 millones de PIM. No es una municipalidad
grande: es **donde está registrado el Gobierno Regional** (Sede Central 457 M,
Transportes 129 M, Plan MERISS 56 M...).

Comparar Wanchaq con Colcha (624 mil) como si fueran pares no significa nada.
Hay que filtrar `NIVEL_GOBIERNO`:

| Nivel | PIM de canon 2025 |
|---|---:|
| Gobiernos locales | 2 842 231 250 |
| Gobiernos regionales | 786 087 053 |
| Gobierno nacional | 272 710 066 |

Entre solo gobiernos locales, el reparto va de 624 112 a 380 444 661
(Megantoni), que ya es una comparación con sentido.

---

## 23. Qué mediría de verdad la transparencia municipal

### 23.1 El problema de raíz

**Transparencia no es lo que hizo la municipalidad; es si un ciudadano puede
enterarse.** Son cosas distintas y el MEF solo mide la primera.

Y hay una razón de fondo por la que el MEF **nunca** va a medir la segunda: el
registro en el SIAF es obligatorio y automático. Una municipalidad aparece en
los datos del MEF **aunque no le cuente nada a nadie**. Un distrito puede
ejecutar el 95 % del canon, tener el portal vacío, no registrar una sola obra
y no contestar ningún pedido de información: en el MEF se ve impecable.

Por eso `panel_distrital` (§22) **no es un índice de transparencia** y no hay
que rotularlo así. Mide gestión del gasto, que es valioso y verificable, pero
es otra cosa.

### 23.2 Las fuentes que sí lo miden

Para medir divulgación hay que ir a donde se comprueba la divulgación:

**1. Portal de Transparencia Estándar** — `transparencia.gob.pe`.
Obligatorio por la Ley 27806 y el DS 063-2010-PCM. Cada entidad tiene su
página con secciones exigidas: presupuesto, personal, adquisiciones,
proyectos de inversión, contacto. **Que cada sección esté llena y al día es,
literalmente, la medida.**

Comprobado el 17-12-2026 que es alcanzable y legible por máquina:
`buscador/pte_transparencia_listado_entidades_poder.aspx?Tipo_Pod=5` lista los
gobiernos locales, cada uno con su `id_entidad`. Mismo patrón de trabajo que
el Banco de Inversiones (§19): una consulta por entidad.

**2. Infobras** — Contraloría. Las obras públicas deben registrarse con avance
físico y fotos.

> **Acá está la idea más fuerte.** El MEF dice que la municipalidad tiene N
> obras con presupuesto; Infobras dice cuántas están registradas. **La brecha
> entre las dos es objetiva, es pública, y es exactamente una falla de
> transparencia**: gastar en una obra que nunca se registró. Y ya tenemos el
> lado del MEF calculado en `panel_distrital.PROYECTOS`.

`pad.contraloria.gob.pe` no respondió; `apps.contraloria.gob.pe/ciudadano/` sí.
Hay que ubicar el punto de consulta correcto.

**3. SEACE / OSCE** — contrataciones. La proporción de adjudicaciones directas
frente a procesos abiertos es un indicador de integridad reconocido.

**4. Defensoría del Pueblo** — publica supervisiones del PTE con puntaje. Si
hay una reciente que cubra Cusco, **conviene usar ésa antes que puntuar por
nuestra cuenta**: es una fuente con autoridad y evita que la Cámara tenga que
defender una metodología propia.

### 23.3 Cómo lo armaría

**No construir un índice compuesto, al menos no al principio.** Un número de
0 a 100 esconde el mecanismo, no se puede auditar, y produce exactamente el
problema que tienen hoy: nadie sabe de dónde salió.

En su lugar, **tres o cuatro hechos comprobables por municipalidad**, cada uno
con su fuente y su fecha:

| Qué se muestra | De dónde sale | Es verificable |
|---|---|---|
| Secciones del PTE completas y al día | transparencia.gob.pe | sí, una por una |
| Obras en el MEF vs obras en Infobras | MEF + Contraloría | sí, es una resta |
| % de compras por adjudicación directa | SEACE | sí |
| Puntaje de la supervisión más reciente | Defensoría | sí, con su informe |

Si después quieren un número único para el mapa, que sea **la suma de esos
hechos**, con la fórmula escrita al lado del gráfico. Es lo mismo que hace el
índice de `DATA PERSONAL MUNICIP` (§21.1): sumar ítems binarios verificables.
Esa parte estaba bien pensada; el problema fue que el dato que llegó al
tablero no se corresponde con ningún cálculo que se pueda reproducir.

### 23.4 Mientras tanto

Si hoy hay que elegir entre mostrar el índice actual o `panel_distrital`:

- El índice actual muestra un número que **no se puede explicar ni reproducir**,
  y que en 2017 es idéntico para los 110 distritos.
- `panel_distrital` muestra gestión del gasto, **no transparencia**, pero cada
  cifra se puede rastrear hasta una fila del MEF.

Preferible lo segundo **con el título corregido**. Un gráfico honesto sobre
ejecución vale más que uno que dice «transparencia» y mide otra cosa.

---

## 24. Auditoría de las 8 páginas

El 17-12-2026, con el encargo de que cada gráfico diga lo que muestra, se
revisó de dónde sale el dato de cada página. Son 105 visuales en 8 páginas.

### 24.1 La población está inflada 52 %, y el mapa territorial depende de ella

`Poblacion_INEI_2007_2026_ORDENADO` da para Cusco **1 777 650 habitantes en
2007**. El censo del INEI de ese año dice **1 171 403**. En 2017: 1 928 150
contra 1 205 527 reales, un **+60 %**.

La causa es un cruce por nombre. De las 13 provincias, **8 tienen un distrito
capital que se llama igual que la provincia** (Cusco, Anta, Calca, Acomayo,
Espinar, Paruro, Paucartambo, Urubamba). En las 8, ese distrito carga la
población de **toda la provincia**:

| Provincia | Capital homónima | Resto de distritos | Participación |
|---|---:|---:|---:|
| CUSCO | 390 059 | 274 192 | **59 %** |
| ESPINAR | 66 825 | 35 322 | **65 %** |
| CALCA | 69 637 | 49 127 | **59 %** |
| ANTA | 58 608 | 41 153 | **59 %** |
| URUBAMBA | 60 354 | 41 455 | **59 %** |
| PAUCARTAMBO | 48 882 | 36 029 | **58 %** |
| ACOMAYO | 29 250 | 23 502 | **55 %** |
| PARURO | 33 133 | 29 367 | **53 %** |

Ocho provincias con la capital entre el 53 % y el 65 % del total no es un
patrón real: es el mismo error ocho veces. El distrito de Cusco solo (390 059)
**supera a toda su provincia** (367 791 en el censo).

La prueba definitiva son las otras 5 provincias, cuya capital tiene **otro
nombre** —Canas/Yanaoca, Canchis/Sicuani, Chumbivilcas/Santo Tomás, La
Convención/Quillabamba, Quispicanchi/Urcos—: **ninguna muestra la anomalía.**

> **CORREGIDO el 18-12-2026 — esta conclusión estaba de más.** Se afirmó que
> todas las cifras per cápita de TERRITORIAL estaban mal. **No lo están.** Al
> re-verificar se comprobó que las cuatro tablas per cápita del tablero
> —`base_unificada_completa PERCAPITA`, `canon percapita ultimo`,
> `monto y poblacion` y `df_final_calculado`— usan la población **correcta**
> en los 144 casos de distritos homónimos, sin una sola excepción. Paucartambo
> 2009 figura con 12 955 habitantes en todas, que es el valor bueno.
>
> La tabla inflada existe y está mal —eso se verificó por tres vías—, pero la
> referencia **un solo visual** y ninguna cuenta per cápita sale de ella. El
> daño real era mucho menor de lo que se dijo.
>
> Queda la lección: medir que una tabla está rota no basta para afirmar qué
> gráficos rompe. Hay que ir a ver quién la lee.

### 24.2 Estado de cada página

| Página | Fuente | Estado |
|---|---|---|
| RECAUDACIÓN | MEF ingresos | **sólida**, salvo `panel gasto municipal F1`, que no se pudo reproducir con ningún filtro |
| GASTOS | MEF gasto | **sólida**, salvo `canon per capita`, que depende de la población rota |
| INDICADOR FISCAL | MEF + proyectos | **sólida**, y sus tablas ya se generan solas |
| INDICADOR TERRITORIAL | población INEI | **sólida**: usa la población correcta; la tabla inflada la lee un solo visual |
| INDICADOR SOCIAL | panel de empleo | **sin verificar**: formal + informal ≠ ocupados en 624 de 1 235 filas |
| INDICADOR ECONÓMICO | MTPE empleo formal | **sólida**, métrica verificada en 62 de 62 meses |
| INDICADOR DE TRANSPARENCIA | RENAMU | **rota**: el índice se armó a criterio, sin análisis |
| METODOLOGÍA | texto | sin datos |

Dos páginas rotas, dos dependencias sin verificar, cuatro sólidas.

> Ese recuento quedó desactualizado: ver §24.1 (TERRITORIAL no estaba rota),
> §27 (SOCIAL sí lo está) y §28 (RECAUDACIÓN tampoco lo estaba). El recuento
> bueno es el de §28.4.

### 24.3 El patrón

Los tres problemas son el mismo tipo de error, y ninguno se ve en el tablero:

1. un índice inventado que nadie puede reproducir,
2. un cruce por nombre que duplica población,
3. una tabla cuyo número no sale de ninguna fuente identificable.

Los tres producen gráficos que se ven bien. **Ninguno falla, todos mienten.**
Por eso la regla que conviene adoptar: una cifra entra al tablero solo si se
puede rastrear hasta una fila de una fuente, y el procedimiento está escrito.

---

## 25. Población corregida, y una sola carpeta

### 25.1 El arreglo no necesitó ir al INEI

El dato correcto ya estaba en la carpeta. `poblacion limpio xlsx - Sheet1`
trae **2 580 filas con una columna `TIPO`**: 2 320 de `DISTRITO` y 260 de
`PROVINCIA`. La tabla que usaba el tablero se quedó, para los 8 distritos
homónimos, con la fila de **provincia**.

El arreglo es filtrar `TIPO = 'DISTRITO'`. Verificado:

| | Tabla rota | Corregida | Censo INEI |
|---|---:|---:|---:|
| Cusco 2007 | 1 777 650 | **1 247 503** | 1 171 403 |
| Distrito de Cusco 2007 | 390 059 | **115 867** | 108 798 |

El origen es además consistente consigo mismo: la suma de los 116 distritos
da el mismo total que la suma de las 13 provincias, **todos los años**. Y los
8 distritos que figuran en cero son los creados después de 2007 (Megantoni,
Inkawasi, Villa Kintiarina, Villa Virgen, Kumpirushiato, Cielo Punco,
Manitea, Asháninka), que es lo correcto.

`poblacion_distrital()` aborta si el archivo no trae `TIPO`, y avisa si el
total de 2007 pasa de 1 600 000, que sería señal de que volvieron a colarse
filas de provincia.

### 25.2 Una carpeta, no una ruta por archivo

Antes había una ruta por conjunto: el parquet de ingreso podía quedar en un
sitio, el de gasto en otro y las derivadas en un tercero. Ahora hay **una sola
carpeta** y ahí va todo lo que Power BI lee.

```json
{ "carpeta": "C:\\Users\\...\\Documents\\MefCusco" }
```

La configuración vieja **se migra sola**: se toma la carpeta del primer parquet
que exista, y si ninguno existe, la del que estuviera configurado. Nadie pierde
lo que ya había elegido. Cubierto en `probar_config.py`.

El botón de la interfaz pasa de elegir un archivo a elegir una carpeta, y dice
`CARPETA` en las tres pestañas.

### 25.3 Los insumos se buscan por su contenido

Hay fuentes que no se descargan y llegan como archivo: la población del INEI y
el volcado del Banco de Inversiones. En vez de pedir una ruta por cada una,
**se buscan dentro de esa misma carpeta, por su esquema y no por su nombre**.
El usuario deja el archivo ahí y la app lo encuentra, se llame como se llame.

`hallar_poblacion()` se salta su propia salida para no comerse la cola.

### 25.4 Lo que queda en la carpeta tras una corrida

| Archivo | Filas | Qué es |
|---|---:|---|
| `cusco_ingresos.parquet` | — | MEF ingresos |
| `cusco_gastos.parquet` | — | MEF gasto |
| `banco_inversiones.parquet` | 54 915 | consulta pública del Banco |
| `Dim_anio` / `Dim_provincia` / `Dim_distrito` | 18 / 13 / 116 | dimensiones |
| `CUI_Coincidentes.parquet` | 17 895 | MEF ∩ Banco |
| `ultimos proyectos.parquet` | 72 617 | canon por proyecto |
| `panel_distrital.parquet` | 2 013 | estado de cada distrito |
| `poblacion_distrital.parquet` | 2 320 | población corregida |

> **Pendiente:** `consultar_banco` controlaba por error si se *usaba* el
> archivo del Banco, no solo si se salía a preguntar. Con la consulta
> desactivada se ignoraba un archivo que estaba ahí. Corregido: ahora decide
> solo si se consulta.

---

## 26. v1.4.0

Publicada el 18-12-2026. Entra la población corregida (§25.1), las dos tablas
nuevas —`poblacion_distrital` y `panel_distrital` (§22)— y la carpeta única
(§25.2).

> **Es una versión que cambia números que ya se estaban mirando.** No agrega
> una función: corrige cifras per cápita que estaban mal desde el principio.
> Conviene que llegue a la máquina de la Cámara antes de que alguien decida
> algo con ellas.

### 26.1 Al publicar

El `push` del tag lo rechazó GitHub con un *Internal Server Error*. `main`
había subido bien; el tag entró al reintentar, sin tocar nada. Si vuelve a
pasar: comprobar `origin/main` antes de deshacer nada, porque lo normal es
que solo haya fallado el tag.

### 26.2 Lo que queda por delante

| | Qué | Estado |
|---|---|---|
| 1 | Población correcta | **hecho** |
| 2 | Transparencia (Portal de Transparencia Estándar) | pendiente |
| 3 | Verificar el panel de empleo (página SOCIAL) | pendiente |
| 4 | `panel gasto municipal F1` (página RECAUDACIÓN) | pendiente |

Y de antes: el MTPE (hecho en §36, sin los `.dta`), el MEF 2004-2008 con el
clasificador viejo, y conectar Power BI, que se dejó para el final.

El orden que conviene es **3 antes que 2**: el 3 es rápido y completa el
diagnóstico de las 8 páginas; el 2 es el que más trabajo tiene. Terminar de
saber qué está roto antes de arreglar lo más caro.

---

## 27. El panel de empleo: roto, pero de otra forma

Punto 3 de la auditoría. `empleo_panel_cusco_2007_2025` alimenta la página
INDICADOR SOCIAL.

### 27.1 La inconsistencia pequeña era una pista falsa

`formal + informal ≠ ocupados` en 624 de 1 235 filas, pero la mediana de la
diferencia es **31** y la mayoría son de −1 o −9. Eso es redondeo de factores
de expansión, no invención. Si fuera lo único, no habría problema.

### 27.2 Lo que sí es imposible

**En 2025 los ocupados son el 113 % de la población** de los distritos que la
tabla cubre. Y en **33 distritos hay más ocupados que habitantes**:

| Distrito | Ocupados 2025 | Población 2025 | Ratio |
|---|---:|---:|---:|
| PICHIGUA | 11 221 | 2 565 | **4,4x** |
| CONDOROMA | 3 031 | 800 | **3,8x** |
| CAPACMARCA | 9 377 | 4 037 | **2,3x** |
| RONDOCAN | 4 200 | 1 743 | **2,4x** |

El ratio sube sostenidamente: 85 % en 2007, 98 % en 2015, 115 % en 2021. Un
ratio ocupados/población creíble está entre **0,40 y 0,55**.

### 27.3 No es un error de escala: no se puede reescalar

| Año | mín | p25 | mediana | p75 | máx |
|---|---:|---:|---:|---:|---:|
| 2007 | 0,20 | 0,61 | 0,92 | 1,64 | 3,78 |
| 2025 | 0,30 | 0,66 | 0,99 | 2,00 | **6,95** |

Si todos los distritos estuvieran inflados por el mismo factor, bastaría
dividir. Van de 0,11 a 6,95. Y Pichigua pasa de 2 671 ocupados en 2022 a
11 027 en 2024, con la población **bajando**.

### 27.4 El diagnóstico

No está inventado como el RENAMU: está **sobre-desagregado**. La ENAHO es
representativa a nivel de región, no de distrito. Expandir sus factores hasta
el distrito produce exactamente esto —ratios disparatados, saltos de un año a
otro, conteos que superan a la población—, y se nota más cuanto más chico es
el distrito.

Las otras señales encajan: **falta 2016 entero**, la cobertura va de 59
distritos en 2007 a 77 en 2018, y **solo 35 de 97 distritos aparecen todos los
años**. Eso es una muestra, no un censo. Sumar sus distritos para un total de
Cusco mezcla el cambio real con el cambio de cobertura.

### 27.5 Y no hay reemplazo a nivel distrital

Lo incómodo: **el MTPE tampoco llega al distrito.** Su única columna
geográfica es `DEPARTAMENTO`. Sirve para la página ECONÓMICO, que es
departamental, pero no puede alimentar un mapa distrital.

> O sea que el empleo por distrito **no tiene fuente**. No es que esté mal
> calculado: no existe un dato que lo sostenga. La página SOCIAL pide algo que
> ninguna fuente peruana publica a ese nivel entre censos.

Opciones, en orden de honestidad:

1. **Mostrar empleo solo a nivel departamental**, con el MTPE, que está
   verificado. Se pierde el mapa, se gana que sea cierto.
2. **Usar el censo** (2007 y 2017) para empleo distrital, con dos puntos en el
   tiempo en vez de una serie. Es censo, no muestra: aguanta el distrito.
3. Dejar la serie actual con una advertencia visible de que son estimaciones
   de encuesta no representativas a nivel distrital. Lo menos recomendable:
   nadie lee las advertencias de un mapa.

### 27.6 Estado de la auditoría

| Página | Veredicto |
|---|---|
| RECAUDACIÓN | sólida, salvo `panel gasto municipal F1` (punto 4) |
| GASTOS | sólida |
| INDICADOR FISCAL | sólida |
| INDICADOR TERRITORIAL | **corregida** en la v1.4.0 |
| INDICADOR SOCIAL | **rota**: empleo sobre-desagregado, sin reemplazo distrital |
| INDICADOR ECONÓMICO | sólida |
| INDICADOR DE TRANSPARENCIA | **rota**: índice inventado |
| METODOLOGÍA | texto |

---

## 28. `panel gasto municipal`: sí se reproduce, y el error era mío

Punto 4 de la auditoría. En §22 se había dado esta tabla por **no
reproducible**: cuatro filtros probados, ninguno pasaba del 6 % de aciertos.
Era un error de quien la probó, no de la tabla.

### 28.1 El ubigeo sin rellenar

El cruce se hace por `ubigeo = 8 + provincia(2) + distrito(2)`. Los códigos
hay que **rellenarlos con ceros**, y la prueba anterior los concatenó tal cual.

Es el mismo artefacto del `'8'` contra el `'08'` de §14.4, otra vez: quien lee
los CSV con pandas convierte los códigos a entero y pierde el cero, así que el
mismo archivo trae `'01'` y `'1'` para la misma provincia según el año. Para el
distrito de Cusco hay **1.026.477 filas con `prov='1'`** y **51.136 con
`prov='01'`**.

Concatenar sin rellenar da `'811'` en vez de `'80101'`. No cruza con nada, y
el resultado se lee como «la tabla no se puede reproducir».

> Van dos veces que este mismo detalle produce una conclusión equivocada. Por
> eso `_ubigeo()` existe como función con el porqué escrito al lado, y
> `probar_derivadas.py` comprueba que `'1'/'1'` y `'01'/'01'` caigan en el
> mismo ubigeo.

### 28.2 La regla, verificada

```
NIVEL_GOBIERNO = 'M'          (gobiernos locales, todos los rubros)
agrupado por (ubigeo, anio)
sumando MONTO_PIA, MONTO_PIM, MONTO_DEVENGADO
```

Contra las 1.897 filas de 2009-2025 de `panel_pia_pim_2007_2025`:

| Columna | Coincide |
|---|---|
| `PIA` | **1 897 / 1 897 — 100 %** |
| `PIM` | 1 856 / 1 897 — 97,8 % |
| `Devengado` | 1 769 / 1 897 — 93,3 % |
| `% Ejecución` | 1 823 / 1 897 — 96,1 % |

Las diferencias que quedan son de **centésimas de punto** (Calca 2021:
44 868 015 contra 44 938 400, un 0,16 %). Es el MEF revisando meses cerrados
después de que se armara aquella tabla, que es justamente lo que §7 D3
documenta y lo que el registro de cortes vigila.

> Distinguir esto de lo de `Tabla_Devengado_Año` importa: allí las diferencias
> eran del 20 al 50 % y en los dos sentidos. Acá son del 0,02 %. Una es otra
> extracción; la otra es revisión normal.

Los únicos sin par son **2007 y 2008**, los dos años del clasificador viejo
(§17). No es un fallo de la regla: es que el parquet de gasto arranca en 2009.

### 28.3 Queda automatizada

`panel_municipal` es la novena tabla derivada. No se confunde con
`panel_distrital`: aquella mira **solo el canon** (rubro 18), ésta el
**presupuesto municipal completo**.

### 28.4 La auditoría, cerrada

| Página | Veredicto |
|---|---|
| RECAUDACIÓN | **sólida** (corregido: no estaba rota) |
| GASTOS | sólida |
| INDICADOR FISCAL | sólida |
| INDICADOR TERRITORIAL | corregida en la v1.4.0 |
| INDICADOR SOCIAL | **rota** — empleo sobre-desagregado, sin reemplazo distrital |
| INDICADOR ECONÓMICO | sólida |
| INDICADOR DE TRANSPARENCIA | **rota** — índice inventado |
| METODOLOGÍA | texto |

**Cinco sólidas, una corregida, dos rotas.** De las dos rotas, una no tiene
arreglo posible con fuentes existentes (el empleo distrital) y la otra
necesita construir el dato desde el Portal de Transparencia.

---

## 29. Re-verificación desde otros ángulos

Pedida el 18-12-2026 tras dos errores del mismo tipo. Encontró **un fallo
latente, una exageración propia y cuatro confirmaciones.**

### 29.1 Fallo latente: los códigos sucios tiraban la corrida

`_canon()` casteaba `RUBRO` a entero sin más. Probado contra lo que puede
venir:

| Valor | Antes | Ahora |
|---|---|---|
| `'18'`, `'00'` | OK | OK |
| `' 18'` | **ArrowInvalid** | OK |
| `''` | **ArrowInvalid** | OK |
| `'n/a'` | **ArrowInvalid** | OK |
| nulo | OK | OK |

No es hipotético: en 2007 y 2012 el MEF escribe `DEPARTAMENTO_EJECUTORA = ' '`.
Un puñado de filas sucias habría tirado la pestaña entera de derivadas.

`_codigo_entero()` deja en nulo lo que no sea numérico —así no coincide con
ningún filtro, que es lo correcto— y `TIPO_RECURSO` se compara recortado.
Verificado que el resultado sobre datos reales **no cambia**: las mismas
1 679 614 filas de canon.

### 29.2 Exageración propia: §24.1

Ver la corrección ahí. Resumen: la tabla de población está inflada, eso se
confirmó por tres vías, **pero ninguna cuenta per cápita del tablero la usa**.
Se afirmó un daño mayor del real.

### 29.3 Los códigos, contra el CSV crudo

Lo que mis tablas derivadas leen es **mi** parquet, que conserva los códigos
como texto del CSV. Así que lo que importa es el formato del origen, no el de
los parquet de la Cámara:

| Columna | En el CSV crudo | ¿Mi código aguanta? |
|---|---|---|
| `RUBRO` | `'00'`, `'09'`, `'18'` — con cero | sí, castea a entero |
| `TIPO_RECURSO` | `'0'`, `'7'`, `'18'` — sin cero | sí, compara como texto |
| `PRODUCTO_PROYECTO` | 7 caracteres, empieza en 1/2/3 | sí, `starts_with('2')` |
| `PROVINCIA`/`DISTRITO_EJECUTORA` | `'01'` — con cero | sí, `_ubigeo()` rellena a 2 |

### 29.4 Invariantes entre mis propias tablas

`panel_distrital` y `panel_municipal` comparten las 2 013 claves, y:

| Invariante | Violaciones |
|---|---|
| canon ≤ presupuesto municipal total | **0** |
| gasífero ≤ canon | **0** |
| diciembre ≤ devengado del año | **0** |
| proyectos sin ejecución ≤ proyectos | **0** |

### 29.5 Lo que se re-confirmó

- `ultimos proyectos` sigue reproduciendo **56 550 de 56 550** claves después
  de tocar `_canon()`.
- La población corregida coincide con la que usa `base_unificada` en **1 404
  de 1 404** distritos no homónimos.
- El filtro de canon gasífero da las mismas 1 679 614 filas.

### 29.6 La prueba que faltaba: el pipeline entero contra su tabla

Hasta ahora todo se había verificado sobre los parquet que trajo la Cámara.
**Nunca se había comprobado que nuestro pipeline produjera lo mismo.** Se
corrió completo para ingreso 2024 —bajando el CSV del MEF, filtrando Cusco
por el código `'08'`, escribiendo el parquet— y se comparó:

| | Nuestro pipeline | Su tabla | Diferencia |
|---|---:|---:|---:|
| Filas | 56 282 | 56 282 | **0** |
| `MONTO_PIA` | 5 023 610 485 | 5 023 610 485 | **0** |
| `MONTO_PIM` | 6 407 285 779 | 6 407 285 779 | **0** |
| `MONTO_RECAUDADO` | 8 018 855 179 | 8 018 855 179 | **0** |

Y mes a mes, los doce, **al sol**.

Eso valida de una sola vez la descarga, el filtro de Cusco, el mapeo de
columnas, la escritura del parquet y las reglas de agregación. Era la
suposición más grande que quedaba sin probar.

### 29.7 Lo que esto enseña

Los dos errores propios —el ubigeo sin rellenar y el alcance exagerado— son
del mismo tipo: **concluir de una medición más de lo que la medición dice.**
Que un cruce no coincida puede ser culpa del cruce. Que una tabla esté rota no
significa que rompa un gráfico, mientras nadie compruebe quién la lee.

---

## 30. ¿Se puede sacar el empleo distrital del censo?

Verificado el 18-12-2026 para decidir qué hacer con la página SOCIAL.

### 30.1 Son tres censos, no dos

| Censo | Base distrital | Estado |
|---|---|---|
| 2007 | REDATAM | viva |
| 2017 | REDATAM distrital y por manzana | viva |
| **2025** | `redatamcpv2025.inei.gob.pe` | **viva** |

El Censo 2025 (XIII de Población) ya se levantó y su base distrital está
publicada. O sea que la opción no deja el tablero con un dato de 2017: el
punto más reciente es de hace un año.

### 30.2 Las tres vías, probadas

**Microdatos descargables — NO.** El portal de microdatos del INEI
(`proyectos.inei.gob.pe/microdatos`) lista **78 encuestas** y **ninguna es el
censo de población**. Hay CENAGRO, ENDES, ENAHO, censo penitenciario,
universitario y económico; de población y vivienda, nada. Es coherente: el
microdato censal no se distribuye, se consulta agregado.

**REDATAM — sí, pero no es una API.** Responde en los tres censos
(`RpWebEngine.exe/Portal?BASE=CPV2017DI`, `BASE=CPV2025DI`). Es un *frameset*
con un motor de consulta por sesión del lado del servidor. No hay un endpoint
que devuelva JSON como el del Banco de Inversiones (§19): automatizarlo
significa manejar una aplicación web con estado.

**Cuadros publicados — bloqueados al script.** `censos.inei.gob.pe/cpv2007/
tabulados/` devuelve el cortafuegos del INEI:

```
Web Page Blocked!  URL: censos.inei.gob.pe/cpv2007/tabulados/
Client IP: ...  Attack ID: 20000008
```

Un navegador pasa; un script no.

### 30.3 La conclusión

**No se automatiza como el Banco de Inversiones, y casi da igual.**

La cadencia es generacional: tres puntos en veinte años, y el último acaba de
publicarse. El siguiente censo será alrededor de 2035. Extraer a mano una vez
por censo es perfectamente razonable —son tres extracciones en toda la vida
del tablero— y encaja con lo que la app ya hace: el archivo se deja en la
carpeta y `hallar_*()` lo reconoce por su esquema, igual que la población
(§25.3).

> El trabajo real no es automatizar: es **hacer la consulta bien una vez** y
> dejar escrito qué variable del censo se usó y con qué recorte.

### 30.4 De paso: el RENAMU sí es descargable

En ese portal de microdatos **sí está** el RENAMU
(«DIRECTORIO NACIONAL DE MUNICIPALIDADES DE CENTROS POBLADOS»). O sea que si
alguna vez se quiere rehacer bien un índice de cumplimiento de reporte
municipal —lo de §21.1, que estaba bien pensado—, el dato crudo se puede bajar.
No sirve para medir transparencia (§23), pero para capacidad institucional sí.

---

## 31. Documentar para investigación, no solo para el tablero

Encargo del 18-12-2026: estas tablas también se usan en estudios
econométricos e investigaciones, no solo en el Power BI.

Eso cambia qué significa «terminado». **Un tablero perdona la ambigüedad
porque siempre hay alguien al lado para explicar; una regresión no.** Si un
investigador cree que `MONTO_PIM` es el presupuesto vigente y filtra por un
mes, su coeficiente sale mal y nadie se entera nunca.

### 31.1 `DICCIONARIO.md`, al lado de los parquet

`app/documentar.py` lo escribe en cada corrida de la pestaña de derivadas.
Para cada tabla: **unidad de observación**, universo, definición de cada
columna con su unidad, y los cuidados específicos.

Se escribe aunque alguna tabla se haya omitido: también sirve saber que
existe y por qué falta.

### 31.2 Las seis trampas

La parte que más vale. Son las que **no dan error** y cambian los resultados:

1. **«Cusco» es dónde está registrada la unidad ejecutora**, no dónde ocurre
   el gasto. La SUNAT recauda en Cusco y no aparece.
2. **`MONTO_PIM` es el ajuste del mes**, no el presupuesto vigente. Filtrar
   por un mes devuelve el ajuste. Hay meses negativos y no son errores.
3. **El MEF revisa meses cerrados.** Dos descargas en fechas distintas no dan
   lo mismo. Sin citar la fecha de corte, un resultado no es reproducible.
4. **No existe una tasa de ejecución del canon gasífero** (§22.1).
5. **La serie empieza en 2009**, no en 2004 (§17).
6. **Los códigos son texto.** `'08'` debe seguir siendo `'08'`.

### 31.3 Y lo que estos datos NO pueden responder

Igual de importante, y es donde un investigador se mete en problemas:

- **Empleo por distrito**: ninguna fuente peruana lo publica entre censos
  (§27).
- **Transparencia municipal**: el SIAF registra lo que se gastó, no si se
  divulgó. El registro es obligatorio: una entidad aparece aunque no publique
  nada (§23.1).
- **Dónde ocurrió la actividad económica**: ver la trampa 1.

### 31.4 Cómo citar

El documento trae la cita sugerida, con la versión de la app que generó las
tablas y el recordatorio de incluir la fecha de corte del MEF.

---

## 32. El empleo distrital del censo: viable

Cerrando §30. REDATAM resultó más manejable de lo que parecía: el portal es
una cáscara, pero detrás hay endpoints directos.

```
RpWebStats.exe/Dictionary?BASE=CPV2017DI&ITEM=DICPOB   las 74 variables de población
RpWebStats.exe/AreaList?BASE=CPV2017DI&ITEM=AREAPOB    un valor POR ÁREA GEOGRÁFICA
RpWebStats.exe/CrossTab?BASE=CPV2017DI                 cruces
```

`AreaList` es la pieza: devuelve un valor por área, o sea **por distrito**.

### 32.1 Las variables existen

| Variable | Qué pregunta |
|---|---|
| `C5P16` | La semana pasada, ¿trabajó por algún pago? |
| `C5P17` | La semana pasada, ¿qué hacía? |
| `C5P21` | En su centro de trabajo se desempeñó como: |
| `C5P22` | En su centro de trabajo laboraron: |
| `PET` | Población en edad de trabajar |

`C5P16` da los ocupados. `C5P21` (categoría de ocupación) y `C5P22` (tamaño
del centro de trabajo) son las dos mitades de la definición de informalidad
del INEI. O sea que el corte formal/informal **sí se puede construir**, y por
distrito.

### 32.2 Qué falta

Armar la consulta concreta para los tres censos y dejar escrito qué variable
se usó y con qué recorte. Como son tres momentos en veinte años, hacerlo una
vez por censo es razonable; el archivo se deja en la carpeta y la app lo
reconoce por su esquema, igual que la población (§25.3).

---

## 33. El empleo distrital del censo, extraído

Cerrando §30 y §32. REDATAM no es una API, pero sí un formulario que se puede
rellenar desde fuera.

### 33.1 Son DOS censos, no tres

Corrige lo dicho en §30.1. Para **población** hay tres censos; para **empleo**
hay dos:

| Censo | Motor | Campos | Módulo de empleo |
|---|---|---|---|
| 2007 | `cgibin/RpWebEngine.exe/EasyList` | `COLVAR` / `OUTENT` / `SELECT` | **sí** |
| 2017 | `bininei/RpWebStats.exe/AreaList` | `VARIABLE` / `OUTPUT` / `SELECTION` | **sí** |
| 2025 | `redatamcpv2025.inei.gob.pe` | igual que 2017 | **no** |

La base de 2025 tiene 104 variables de población y la única de trabajo es
`PET` (edad para trabajar). Su cuestionario publicado salta de idiomas a
fecundidad: el módulo de empleo no está cargado.

### 33.2 Cómo se le pregunta

No hay endpoint que devuelva datos. Se abre sesión pidiendo el formulario, se
manda un POST, y la respuesta trae un `<iframe>` que apunta a un archivo
temporal de esa sesión. Ese temporal es la tabla.

```
POST .../AreaList?
  VARIABLE=Poblacio.C5P16   OUTPUT=Distrito   SELECTION=sels\Cusco.sel
  FORMAT=HTML   MODE=RUN
```

Dos detalles que costaron:

- **El temporal de 2007 trae un espacio en medio de la ruta** y `urllib` lo
  rechaza. Hay que codificarlo dejando en paz lo que ya es sintaxis de URL.
- **Los `<option>` no cierran etiqueta** en estas páginas. Un regex que espere
  `</option>` devuelve cero opciones y hace creer que el formulario se llena
  por JavaScript. No es así: están en el HTML.

### 33.3 El resultado

| | 2007 | 2017 |
|---|---:|---:|
| Distritos | 108 | 112 |
| Ocupados | 310 976 | 401 778 |
| Ocupados / población | **0,25** | **0,30** |
| Distritos con más ocupados que habitantes | **0** | **0** |

Esa última fila es la validación que importa. La tabla que se venía usando
daba, para los mismos años, 680 650 y 934 608: **2,2 veces** lo que cuenta el
censo, y con distritos imposibles.

### 33.4 No se publica un corte formal/informal

Y es deliberado. El censo **no pregunta por beneficios laborales ni por
registro de la empresa**, que es lo que define la informalidad. Cualquier
corte de ese tipo sería una convención nuestra — y este proyecto ya tuvo un
índice inventado que nadie pudo reproducir (§21).

Lo que se entrega es la categoría de ocupación tal como la escribe el censo,
más una agrupación **descriptiva** en `asalariado`, `independiente`,
`no remunerado` y `trabajador del hogar` (corregido en §34), y aparte el tamaño del centro de trabajo. Con eso el
investigador construye su propia definición y la escribe.

> **Un detalle que confunde si no se avisa:** `OCUPADOS_DISTRITO` no es la
> suma de `PERSONAS`. Son preguntas distintas: una pregunta si trabajó por un
> **pago**, la otra la categoría de quien trabajó, remunerado o no. En 2017:
> 401 778 contra 498 368.

### 33.5 El fallo de las dos escrituras

Los dos censos escriben la misma categoría distinto: 2007 dice «Trabajador
independiente o por cuenta propia» y 2017 «Trabajador**(a)** independiente o
por cuenta propia». Comparar en crudo mandaba a «otro» al **49 % de los
ocupados de 2017**.

`_normalizar()` quita la marca de género y los acentos antes de comparar, y
`probar_censo.py` comprueba las doce escrituras de las dos versiones.

---

## 34. v1.6.0: el censo, listo para publicarse

Revisado el 21-12-2026 con una descarga real. Los totales de §33.3 se
reproducen: 108 y 112 distritos, 310 976 y 401 778 ocupados, 2 200 filas, en
unos 10 segundos. Antes de publicar se corrigieron cuatro cosas:

1. **«Trabajador del hogar» estaba en `no remunerado`.** Es empleo doméstico
   en casa ajena y se paga. Eran 8 115 personas en 2007 y 3 167 en 2017. Ahora
   es un grupo propio. La prueba anterior daba por bueno el error.
2. **Si el INEI no respondía, se caía la corrida entera**, y se perdían la
   población y el diccionario, que van después. Ahora se omite y se avisa.
3. **Se volvía a descargar en cada corrida.** Un censo cerrado no cambia: se
   reutiliza el archivo. `REGLAS` en `censo.py` obliga a rehacerlo si cambia
   lo que se escribe. Una respuesta incompleta no se guarda.
4. **El catálogo prometía un corte formal/informal y el censo 2025**, que la
   tabla no trae (§33.1 y §33.4).

---

## 35. Nada a mano: el botón de DATOS y las tablas que usa el informe

Pedido: que nadie traiga archivos a mano. Cada ficha de DATOS tiene un solo
botón, según la carpeta elegida: **DESCARGAR** si el archivo no está,
**ACTUALIZAR** si está y la fuente puede cambiar, y **ningún botón** si está y
es un dato cerrado. Un dato cerrado solo cuenta como «está» si es el archivo
revisado: las dos tablas del repositorio se comparan por SHA-256, y
`poblacion_distrital.parquet` lleva en su metadata (`version_fuentes`) las
huellas de los archivos con que se armó. Así la copia que dejó la v1.6.1, con
el mismo nombre y el 2016 multiplicado por 10, vuelve a mostrar DESCARGAR.
Las tablas calculadas siguen la misma regla: DESCARGAR
baja los parquet del MEF que falten y calcula solo esa tabla y lo que necesite
(`derivadas.que_correr`). El catálogo queda en las 14 tablas que usa el
informe de Power BI; NBI, pobreza, luminosidad, centros poblados, Lorenz,
ficha técnica, censo de empleo y CUI_Coincidentes salen, y estos dos últimos
ya no se generan. Su código se retiró, junto con el de `panel_distrital` (§22)
y el lector de la copia de población (§24): `censo.py`, `cui_coincidentes`,
`panel_distrital`, `hallar_poblacion` y `derivadas.poblacion_distrital` ya no
existen, aunque las secciones anteriores los nombren. Tampoco se buscan ya
insumos dejados en la carpeta (§25.3).

### 35.1 Población: del INEI, con huella

El cuadro 2018-2026 de gob.pe (publicación 6894980) se comparó con la copia
del Observatorio (`poblacion_inei.parquet`): 1 149 de 1 161 celdas de Cusco
iguales; las 12 restantes son los cuatro distritos creados en 2021, que el
INEI marca «Distrito creado en 2021» y la copia ponía en 0. Ahora la tabla
sale de ese cuadro, verificado por SHA-256, cruzado por ubigeo y con los
nombres del MEF (los seis que el INEI escribe distinto coinciden con
`Dim_distrito` y `Dim_provincia` después de normalizar).

2007-2017 no tiene un archivo oficial descargable: el INEI publica 2007-2015
solo en PDF (Boletín Especial N° 18) y no se halló un archivo oficial para
2016 y 2017. Con aprobación, ese tramo se publicó en el repositorio
(`datos/publicados/poblacion_inei_2007_2017.parquet`: provincias y distritos
de Cusco, ubigeo, nombres, año y población) y la app lo baja con su huella,
como segunda entrada de `poblacion.FUENTES`. Si falta uno de los dos tramos,
o un año, la tabla no se escribe: corriendo todas las derivadas se omiten ella
y el canon per cápita, con el motivo, y las demás se terminan; si se pidió una
de esas dos, la corrida falla. En los dos casos el archivo anterior queda como
estaba. Sale de la copia del Observatorio:

- 2007-2015 coincide con el Boletín N° 18: los 1 089 valores de sus 13
  provincias y 108 distritos se compararon con el texto del PDF, fila por
  fila. Los 8 distritos que el boletín no trae figuran vacíos.
- 2016 es el promedio de 2015 y 2017: una estimación, no una cifra del INEI.
  Donde el promedio terminaba en ,5 la copia perdió el punto: 54 distritos y
  6 provincias valían 10 veces lo debido. Se arregló celda por celda con esa
  evidencia antes de publicar (solo donde 2016 = 10 × promedio y el promedio
  termina en ,5), nunca dividiendo en bloque.
- Solo hay 2016 donde 2015 y 2017 tienen dato. Inkawasi, Villa Virgen, Villa
  Kintiarina y Megantoni no tienen 2015, y la copia promediaba con ese 0: les
  daba la mitad de 2017 y duplicaba el canon per cápita. Su 2016 figura con 0
  en la tabla publicada, que la app lee como vacío.
- 2017 viene de la copia; no se localizó su fuente oficial.

Con los dos tramos, el canon per cápita cubre desde 2009 y los valores de
2025 no cambian.

### 35.2 Canon per cápita, solo municipal y sin saldos

Ingreso, `NIVEL_GOBIERNO` M, rubro 18, tipo de recurso con «CANON GASIFERO»,
sin la genérica SALDOS DE BALANCE, entre la población del INEI. 2025: Cusco
286, Wanchaq 130, Santa Ana 1 687, Calca 670 soles por persona, los valores
esperados. Con el monto de todas las entidades del distrito, Wanchaq, Cusco y
Santa Ana salían inflados por el Gobierno Regional, COPESCO y universidades.

### 35.3 Proyectos con canon por distrito

Reemplaza a «Proyectos_Todos (CON CONTEO EJECUTADO». Regla: gasto, rubro 18,
tipos 7/8/M/N, `NIVEL_GOBIERNO` M, CUI que empieza en 2, por (CUI, año,
provincia, distrito). Contra la copia (2012-2025): las mismas 54 915 claves,
TIPOS_RECURSO igual en todas, MONTO_TOTAL igual al céntimo en 54 625
(99,47 %). Las 290 restantes difieren poco y se concentran en 2024 (105) y
2013 (63), lo que es consistente con meses que el MEF revisó después. Los 4 285 nombres distintos son
caracteres mal codificados en la copia.

### 35.4 Las tablas sin fuente pública descargable

«Empleo formal e informal por distrito», el índice RENAMU de transparencia y
la población 2007-2017 (§35.1) son agregados por distrito (y provincia) y
año, sin datos de personas. Son las únicas tres tablas de datos aprobadas
para el repositorio (`datos/publicados/`); la app las baja de ahí y rechaza
un archivo cuya huella no sea la revisada.

## 36. El empleo formal del MTPE, bajado de la fuente oficial

La ficha «MTPE · Empleo formal» ya tiene botón: DESCARGAR sin
`ultimo empleo formal.parquet` en la carpeta, ACTUALIZAR con él.

### 36.1 La fuente

Plataforma Nacional de Datos Abiertos, conjunto «Puestos de trabajo
registrados en el sector formal asalariado privado - periodo primer semestre
2020 al segundo semestre 2025» (`app/mtpe.py`, `PAGINA`). La API de la
plataforma (`package_show`, compatible con CKAN) lista un CSV por mes,
2020-01 a 2025-12: 72 archivos, más un diccionario (xlsx) y metadatos (docx).
No hay `.dta`.

Cada CSV es de todo el país: UTF-8, separador `;`, fin de línea CRLF, y las
16 columnas de la tabla del informe en el mismo orden. Algunos campos van
entre comillas y llevan `;` dentro (por ejemplo, la primera fila de 2024-08,
2024-09, 2024-11 y 2024-12): hay que leerlos como CSV, no partir por `;`.

La app deja las filas con `DEPARTAMENTO` = CUSCO, agrega `periodo_mes`, `año`
y `mesnumero` a partir de `MES`, y guarda las 19 columnas como texto, como
la tabla anterior. `REMUNERACION` vacía queda nula.

### 36.2 Comprobado contra la tabla del equipo

Mismo número de filas, de trabajadores distintos, de empresas distintas y
los mismos valores en las 16 columnas, mes por mes (`REMUNERACION` comparada
como número):

| Mes | Filas | Trabajadores | Empresas |
|---|---:|---:|---:|
| 2020-01 | 67 150 | 66 739 | 9 582 |
| 2020-02 | 67 755 | 67 340 | 9 532 |
| 2020-03 | 67 862 | 67 448 | 9 299 |
| 2020-04 | 57 774 | 57 479 | 8 342 |
| 2020-05 | 49 475 | 49 234 | 7 876 |
| 2020-06 | 49 545 | 49 262 | 8 095 |
| 2021-06 | 61 509 | 60 952 | 9 297 |
| 2022-06 | 71 021 | 70 356 | 10 108 |
| 2023-06 | 77 622 | 76 874 | 10 790 |
| 2024-06 | 82 464 | 81 605 | 11 381 |
| 2025-01 | 79 050 | 78 425 | 11 751 |
| 2025-02 | 80 624 | 79 922 | 11 739 |

Los otros 50 meses de la tabla del equipo no se compararon: cada uno es
bajar 1,1 a 1,9 GB. 2025-03 a 2025-12 no están en esa tabla.

Dos diferencias que no cambian la cuenta:

- En la tabla del equipo, algunas `REMUNERACION` arrastran ruido de coma
  flotante (`842.1900000000001` donde el CSV dice `842.19`; 281 en 2020-01).
  Como número son iguales; la app guarda el texto del CSV.
- El CSV de 2024-06 trae un registro de 14 campos en vez de 16 (sin tamaño de
  empresa ni departamento). La tabla del equipo no lo tiene, y dejándolo
  fuera 2024-06 coincide fila por fila. La app lo deja fuera si su texto no
  dice CUSCO; si lo dice, o si un mes trae más de 100, se detiene sin
  escribir nada.

También se detiene si las filas leídas no son tantas como las líneas del CSV
(una comilla sin cerrar junta varias filas en una y se pierden sin dar error)
o si el mes no trae ninguna fila de Cusco. El CSV rechazado se borra: volver a
intentar lo baja de nuevo.

### 36.3 ACTUALIZAR

Cada mes se guarda en `mtpe_meses/` con el ETag y el tamaño con que se bajó,
y el archivo final lleva la lista en sus metadatos. ACTUALIZAR baja solo los
meses nuevos o republicados (otro ETag o tamaño); si nada cambió, no reescribe
el archivo.

La tabla del equipo no tiene ese registro. Un mes suyo se reutiliza tal cual
si el archivo tiene exactamente las 19 columnas, todas texto; ese mes tiene
filas, todas de CUSCO y con ese `MES`; y su único `FECHA_PROCESAMIENTO` es
igual al de la primera fila del CSV publicado, que se lee pidiendo solo los
primeros 16 KB. La tabla del equipo tiene `20260722` en todos sus meses, la
misma fecha que la primera fila de los 72 CSV publicados hoy. Probado contra
la tabla real (solo lectura): reutiliza los 62 meses (2020-01 a 2025-02) y
baja 10 (2025-03 a 2025-12); la revisión toma unos 2 minutos. Si esa lectura
falla por la red, se reintenta y al final se detiene: no se toma como «otra
fecha», que haría bajar el mes entero.

Un mes válido del archivo que el portal deja de listar se conserva y se nombra
al terminar, igual que un recurso del portal que no se reconoce (el
diccionario xlsx y los metadatos docx no cuentan). Si no se reconoce ningún
mes, se detiene sin escribir.

El ETag y el tamaño se consultan otra vez justo antes de bajar cada mes, y si
el MTPE lo republica durante la descarga esta se detiene y lo dice.

Mientras baja solo queda ocupada su ficha: las demás se pueden usar, porque
escriben otros archivos. La carpeta de salida no se puede cambiar.

### 36.4 Lo que cuesta, y por qué no hay algo más chico

- 116,3 GB los 72 meses (1,14 a 1,94 GB cada uno). El servidor dio de 1,4 a
  2,3 MB/s, y varias conexiones a la vez no suman más: desde cero son 14 a 23
  horas. Desde la tabla del equipo, 10 meses y 18,3 GB: de 2 a 4 horas.
- El servidor no comprime (pedido con gzip, br, deflate y zstd, responde
  igual), el conjunto no tiene ZIP ni archivo por semestre, y la API de datos
  (`datastore_search`) responde error 500: no hay filtro por departamento del
  lado del servidor.
- El conjunto anterior (2020-2023) sí trae ZIP de unos 73 MB por mes, pero
  con 14 columnas, sin `UUID_EMPRESA` ni `TIPO_CONTRATO`, y su `uuid` es uno
  por fila: en 2021-06 da 61 509 valores distintos para 60 952 trabajadores.
  No reproduce `DISTINCTCOUNT(UUID_TRABAJADOR)`.
- El servidor corta conexiones a mitad: un CSV leído al vuelo pierde filas
  sin avisar. Por eso se baja a disco con reanudación (`descargar.bajar`),
  se verifica el tamaño y recién se lee. En disco queda un solo mes a la vez.
- Su cortafuegos responde 418 al agente por omisión de Python; el de la app
  pasa.
