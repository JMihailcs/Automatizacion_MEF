# CEE Datos

Trae las fuentes públicas que usa el Centro de Estudios Empresariales de la
Cámara de Comercio del Cusco, las deja listas para Power BI y para análisis, y
**explica dentro de la propia aplicación** cómo se hizo cada cosa.

## Qué hace

**AUTOMATIZACIONES** — descarga y procesa. Ingresos y gastos del MEF filtrados
a Cusco, y nueve tablas derivadas, con el Banco de Inversiones y la población
del INEI. Cada pestaña tiene un botón **CÓMO FUNCIONA** que muestra los pasos,
las reglas con su evidencia, qué produce y qué puede fallar.

**DATOS** — el catálogo. Para quien llega al CEE y necesita saber si estos
datos le sirven: qué contesta cada fuente, cuál es la unidad de observación,
qué advertencias tiene y qué significa cada campo. Las fichas van agrupadas por
tema, con un filtro para ver solo las que se actualizan. Solo están las tablas
que usa el informe de Power BI, y cada una tiene su botón: **DESCARGAR** si no
está en la carpeta (o no es el archivo revisado), **ACTUALIZAR** si está y
puede cambiar, y ninguno si es un dato cerrado que ya está. Con ACTUALIZAR, la
ficha dice también hace cuánto se actualizó («Última actualización: hace 20
días»), o «sin fecha» si no hay una confiable; en las tablas calculadas es la
fecha del último cálculo. Nadie tiene que traer archivos a mano. El empleo
formal del MTPE se baja mes por mes de
datosabiertos.gob.pe y se filtra a Cusco. Desde cero son 116 GB y muchas
horas (se puede detener y sigue donde quedó). Si la carpeta ya tiene la tabla
del equipo, ACTUALIZAR reutiliza sus meses y baja solo los que faltan (hoy
18 GB); después, solo los meses nuevos o republicados.

## Para quien herede esto

Lo importante no es el código, son **las reglas**. Salieron de medir contra la
fuente oficial, no de suponer. Están en tres sitios, y los tres se mantienen
solos desde el código:

| Dónde | Qué hay |
|---|---|
| Botón **CÓMO FUNCIONA** en la app | la metodología de cada automatización |
| `DICCIONARIO.md` junto a los parquet | qué es cada tabla y cada campo |
| `PLAN.md` en este repositorio | el registro completo: qué se midió, qué se encontró y por qué se decidió así |

`PLAN.md` es el documento central. Tiene más de 30 secciones y cada una
registra una medición con su resultado, **incluidos los errores propios y sus
correcciones**. Si algo no cuadra, empieza por ahí.

## Las reglas que más cuesta redescubrir

- **`MONTO_PIM` es el ajuste del mes**, no el presupuesto vigente. El vigente
  es la suma de los doce meses. Verificado contra la Consulta Amigable: 39
  cifras, todas exactas.
- **«Cusco» es dónde está registrada la unidad ejecutora**, no dónde ocurre el
  gasto. La SUNAT recauda en Cusco y no aparece.
- **Canon gasífero** = rubro 18 + `TIPO_RECURSO` en (7, 8, M, N) + proyectos
  que empiezan en 2. Reproduce la tabla del tablero en 56 550 de 56 550 casos.
- **Los códigos son texto.** `'08'` debe seguir siendo `'08'`.

## Cómo se trabaja

```
.venv/bin/python app/interfaz_qt.py          abre la aplicación
.venv/bin/python app/flujo.py --help         el flujo por línea de comandos
.venv/bin/python app/derivadas.py --help     las tablas derivadas
for f in pruebas/*.py; do python "$f"; done  las pruebas
```

Al tocar algo, correr las pruebas. Son rápidas y cubren justo lo que ya se
rompió alguna vez.

## Publicar una versión

```
# 1. subir VERSION en app/version.py
# 2. escribir la sección correspondiente en NOVEDADES.md
# 3. git tag vX.Y.Z && git push origin vX.Y.Z
```

GitHub Actions compila el instalador en Windows, comprueba que no falte ningún
módulo en el `.spec` y publica la release con las notas de `NOVEDADES.md`, que
son las que la aplicación muestra en ACTUALIZACIONES.

> **Si cambia el dueño del repositorio**, hay que actualizar `REPO` en
> `app/version.py`: es de ahí de donde la aplicación instalada busca sus
> actualizaciones.
