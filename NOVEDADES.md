# Novedades

Lo que cambia en cada versión, en orden. El instalador toma de acá las notas
que se ven dentro de la app, en ACTUALIZACIONES.

## 1.9.1

**Cada tabla de DATOS dice cuándo se actualizó por última vez.** Junto al botón ACTUALIZAR aparece «Última actualización: hace N días» (o hoy, ayer, meses o años), y al pasar el mouse se ve la fecha exacta. Si la aplicación no tiene una fecha confiable, dice «sin fecha» hasta que la tabla se vuelva a actualizar. En las tablas calculadas es la fecha del último cálculo. No cambia ninguna tabla ni ninguna medida.

## 1.9.0

**Todas las descargas muestran su avance.** «MTPE · Empleo formal» y las tablas fijas tienen una barra en su propia ficha de DATOS. En la del MTPE se ve qué está haciendo, en qué mes va, cuántos MB lleva y el avance total. Los archivos de población muestran la barra y los MB en AUTOMATIZACIONES. La actualización del programa dice cuánto lleva en el aviso de versión nueva. No cambia ninguna tabla ni ninguna medida.

## 1.8.0

**La ficha «MTPE · Empleo formal» ya tiene su botón.** DESCARGAR y ACTUALIZAR
bajan la planilla electrónica desde el portal de datos abiertos del Estado y
se quedan solo con Cusco. Si en tu carpeta ya está la tabla del equipo,
ACTUALIZAR la reutiliza y baja solo los meses que faltan (hoy, unos 18 GB, de
2 a 4 horas); no borres `ultimo empleo formal.parquet`. Desde cero son unos
116 GB y de 14 a 23 horas. Se puede DETENER: lo ya procesado queda y el
próximo clic sigue desde ahí. Mientras baja, las demás fichas se pueden usar
igual. Cerrá Power BI hasta que termine. La medida del informe no cambia.

## 1.7.0

**Cada tabla de DATOS tiene su propio botón.** Ya no hace falta traer ningún
archivo a mano: cada ficha dice DESCARGAR si el archivo no está en la carpeta
elegida (o si lo que hay no es el revisado), y ACTUALIZAR si la fuente puede
traer cambios. Las tablas fijas, una vez descargadas, se quedan sin botón. Las
que se calculan piden solo lo que les falte y arman lo necesario.

**El catálogo se redujo a las 14 tablas que usa el tablero de Power BI.** Se
dejaron de producir `censo_empleo`, `CUI_Coincidentes` y `panel_distrital`. Si
ya tenías esos archivos en tu carpeta, la aplicación no los borra: simplemente
no los vuelve a generar.

**Tabla nueva: `proyectos_canon`**, que reemplaza a la antigua `Proyectos_Todos`
armada a mano.

**Población corregida.** El valor de 2016 que aparecía multiplicado por 10 en
varios distritos quedó arreglado, y la serie ahora cubre 2007-2026 en una sola
tabla. 2016 se estima como el promedio de 2015 y 2017; en los distritos sin
dato de 2015 esa celda queda vacía en lugar de calcularse con un cero.

**Canon per cápita, solo con plata municipal.** El nuevo `canon_per_capita` ya
no mezcla el canon gasífero de otros niveles de gobierno (Gobierno Regional,
Plan COPESCO, universidades) y excluye los SALDOS DE BALANCE, que son plata de
años anteriores vuelta a registrar. Se calcula desde 2009.

**ACTUALIZAR en Banco de Inversiones vuelve a consultar los proyectos que
todavía pueden cambiar**, no solo los nuevos.

**El empleo formal del Ministerio de Trabajo (MTPE) todavía no tiene botón
propio**: su descarga automática llega en una próxima versión.

**Después de instalar esta versión**, abrí DATOS y presioná DESCARGAR en las
tablas que muestren ese botón, antes de refrescar el informe de Power BI.
ACTUALIZAR es opcional: puede tardar bastante, así que no hace falta esperarlo
para refrescar el informe.

## 1.6.1

**El Banco de Inversiones se descarga mucho más rápido.** Ahora hace hasta 4
consultas a la vez en lugar de una por una: la primera descarga completa pasa
de más de dos horas a unos 40 minutos.

Si el servidor del MEF empieza a fallar, la aplicación baja sola el ritmo y lo
recupera cuando vuelve a responder bien. Se sigue pudiendo cortar y retomar
sin perder lo avanzado, y las veces siguientes solo pide los proyectos nuevos.

## 1.6.0

**Tabla nueva: `censo_empleo`.** Cuántas personas trabajan en cada distrito de
Cusco, según los censos de 2007 y 2017: por categoría de ocupación (empleado,
obrero, independiente...) y por tamaño del centro de trabajo. Se descarga del
INEI con el resto de las tablas derivadas, en unos segundos.

Está pensada para reemplazar a la tabla de empleo del tablero, que contaba 2,2 veces más
ocupados que el censo y tenía distritos con más trabajadores que habitantes.

**Lo que conviene saber antes de usarla:**

- Son **dos momentos**, no una serie anual. El censo 2025 todavía no trae las
  preguntas de empleo.
- **No separa empleo formal e informal**, porque el censo no lo pregunta.

**Se descarga una sola vez**, porque un censo cerrado no cambia. Y si el portal
del INEI está caído, las demás tablas se generan igual y ésta se reintenta en
la próxima corrida.

## 1.5.0

**La aplicación se llama ahora CEE Datos.** Dejó de ser solo del MEF: también
trae el Banco de Inversiones, la población del INEI, y pronto el censo y el
MTPE. Se instala encima de la anterior, sin duplicarse ni perder lo que ya
estaba configurado.

**Dos secciones.** Arriba se elige entre AUTOMATIZACIONES y DATOS.

*AUTOMATIZACIONES* es lo de siempre: ingresos, gastos y tablas derivadas, con
el botón grande que lo corre todo.

*DATOS* es nuevo. Es el catálogo de las nueve fuentes, pensado para quien
llega al CEE y necesita saber si estos datos le sirven para su investigación.
Cada ficha empieza por **qué preguntas puede contestar**, sigue con la unidad
de observación y el período, después las advertencias, y al final los campos
con su significado.

También aparecen las fuentes que **todavía no están conectadas** —el censo y
el MTPE—, con su estado. Saber que algo existe y falta también es información.

**CÓMO FUNCIONA.** Un botón nuevo en cada automatización que despliega su
metodología: los pasos uno por uno, las reglas con la evidencia de por qué son
esas, qué archivos produce, y qué puede fallar con el mensaje de error y su
causa.

> Esto existe por una razón concreta: **que alguien pueda arreglar esto sin
> que quien lo hizo esté presente.** Si el MEF cambia una columna dentro de
> tres años, la persona que se siente frente a la laptop tiene que poder
> entender qué hace el programa y por qué.

**El diccionario de datos ahora sale de la misma fuente que la pantalla.**
Antes el `DICCIONARIO.md` tenía su propio texto y habría terminado diciendo
cosas distintas a la app. Ahora los dos leen lo mismo.

## 1.4.1

**Arreglo: la pestaña de tablas derivadas podía caerse entera.** Si alguna
fila del MEF traía un código en blanco o con espacios, el cálculo del canon
abortaba y se perdía la corrida completa.

No era un caso teórico: el MEF escribe el código de departamento como un
espacio en blanco en algunas filas de 2007 y 2012. Bastaban unas pocas para
tumbar las nueve tablas. Ahora esas filas simplemente no entran al filtro, que
es lo correcto, y el resto se genera igual.

**Tabla nueva: `panel_municipal`.** Presupuesto y ejecución de cada
municipalidad distrital —PIA, PIM, devengado y porcentaje de ejecución—, con
todos los rubros, no solo el canon. Son 2 013 filas, 116 distritos por 18 años.

No se confunde con `panel_distrital`: aquella mira **solo el canon**; ésta, el
**presupuesto municipal completo**.

Se comprobó contra la tabla que el tablero venía usando: de las 1 897 filas
entre 2009 y 2025, el PIA coincide en **las 1 897**, el PIM en el 97,8 % y el
devengado en el 93,3 %. Lo que no coincide son centésimas de punto, y
corresponde a meses que el MEF revisó después de que se armara aquella tabla.

## 1.4.0

**Una sola carpeta para todo.** Antes había que decirle a la aplicación dónde
iba cada archivo por separado, y era fácil terminar con el parquet de ingresos
en un sitio, el de gastos en otro y las tablas derivadas en un tercero. Ahora
se elige **una carpeta** y ahí va todo lo que Power BI lee. El botón dice
CARPETA en las tres pestañas.

**No hay que volver a configurar nada.** Al abrir esta versión, la carpeta se
deduce de lo que ya tenías elegido.

**Y los archivos que no se descargan, se buscan ahí mismo.** La población del
INEI y el volcado del Banco de Inversiones se dejan en esa carpeta y la
aplicación los encuentra sola, por su contenido, sin importar cómo se llamen.

**Se corrigió la población, y las cifras cambian.** La tabla que se venía
usando daba para Cusco **1.777.650 habitantes en 2007**. El censo del INEI de
ese año dice **1.171.403**: un 52 % de más.

La causa: de las 13 provincias, 8 tienen un distrito capital que se llama
igual que la provincia (Cusco, Anta, Calca, Acomayo, Espinar, Paruro,
Paucartambo, Urubamba). En esos 8, el distrito cargaba la población de **toda
la provincia**. El distrito de Cusco figuraba con 390.059 habitantes, más que
su provincia entera.

| | Antes | Ahora | Censo INEI |
|---|---:|---:|---:|
| Cusco, 2007 | 1.777.650 | **1.247.503** | 1.171.403 |
| Distrito de Cusco, 2007 | 390.059 | **115.867** | 108.798 |

> **Esto importa para quien ya esté usando el tablero.** Todas las cifras por
> habitante estaban mal, y el error no era parejo: golpeaba solo a esos 8
> distritos, justo los más poblados. Conviene revisar cualquier conclusión que
> se haya sacado de ellas.

**Dos tablas nuevas**, que se generan en la pestaña DERIVADAS:

- **`poblacion_distrital`** — la población ya corregida, 116 distritos por 20 años.
- **`panel_distrital`** — una fila por distrito y año con lo que recibió de
  canon y qué hizo con eso: cuánto ejecutó, cuánto gastó en diciembre, cuántos
  proyectos tiene y cuántos no movieron un sol en el año.

**Un arreglo:** si la consulta al Banco de Inversiones estaba desactivada, la
aplicación ignoraba el archivo del Banco aunque estuviera en la carpeta.

## 1.3.0

**Pestaña nueva: TABLAS DERIVADAS.** Genera las tablas de apoyo que el tablero
calcula a partir de ingreso y gasto. No descarga nada del MEF: lee los dos
parquet que la app ya produjo. Son seis:

| Tabla | De dónde sale |
|---|---|
| `banco_inversiones` | consulta pública del Banco de Inversiones |
| `Dim_anio` | los años con dato |
| `Dim_provincia` | las 13 provincias |
| `Dim_distrito` | los 116 distritos |
| `CUI_Coincidentes` | los proyectos que están en el MEF y en el Banco |
| `ultimos proyectos` | canon gasífero por proyecto y año |

Las cinco últimas se verificaron contra las tablas que ya usaba el tablero:
`Dim_provincia`, `Dim_distrito` y `CUI_Coincidentes` dan conjuntos **idénticos**,
y el monto de `ultimos proyectos` coincide en **56 550 de 56 550** casos. Esa
tabla además suma los proyectos de 2026, que la anterior no cubría.

**El Banco de Inversiones ya no se carga a mano.** Se creía que hacían falta
credenciales de operador; no es así. La app consulta proyecto por proyecto y
arma la tabla sola. La primera vez tarda cerca de hora y media porque son unos
20 000 proyectos, **se puede cortar y seguir después**, y a partir de la
segunda vez solo consulta los nuevos del mes: cuestión de segundos.

**Los archivos descargados ya no se pierden de vista.** Antes vivían en una
carpeta del sistema distinta según cómo se abriera la app, así que la misma
máquina podía terminar con dos copias que no se veían entre sí y volvía a
descargar lo que ya tenía. Ahora todo queda junto al `.parquet`:

```
Documentos\MefCusco\
  cusco_ingresos.parquet
  cusco_gastos.parquet
  crudos\     <- los archivos del MEF
  anios\      <- un resumen por año ya procesado
```

**Si ya tenías descargas a medias, no se pierden.** Al abrir esta versión se
mudan solas a la carpeta nueva y la descarga sigue donde iba. Conviene cerrar
la versión anterior antes de instalar esta.

**Y ahora dice por qué descarga.** Si vuelve a bajar un año que ya tenías, el
registro explica cuál de las tres razones fue: no estaba guardado, el guardado
era de una versión vieja, o el MEF volvió a publicar el archivo.

**El gráfico cambió de forma.** De barras a una línea con área y degradado,
como los gráficos de cotización. Al pasar el cursor aparece una guía vertical
y se resalta el año. Con 18 años, la trayectoria se lee mejor que 18 barras
sueltas: un hueco en la serie salta a la vista.

## 1.2.0

Comprueba que haya espacio en disco antes de empezar a descargar, y arma el
resumen de varios años con pyarrow (18 años pasaron de minutos a menos de un
segundo).

## 1.1.3

El diálogo de actualizaciones dice **por qué** no pudo consultar, en vez de
fallar en silencio.

## 1.1.2

Arregla un `NoneType object is not callable` al traer varios años a la vez.

## 1.1.1

Acento en el nombre del publicador y desambigua la versión 1.1.0.

## 1.1.0

Primera versión del canal de actualizaciones.
