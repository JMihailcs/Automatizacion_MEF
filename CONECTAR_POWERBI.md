# Conectar el parquet y limpiar el modelo

Analizado el 2026-12-07 sobre `OBSERVATORIO CANON GASIFERO 2026`. Todo esto se
hace **en Power BI Desktop**: el modelo del `.pbix` son 377 MB en formato
comprimido de Analysis Services y no se puede editar desde fuera.

## Antes de tocar nada

**Guarda una copia del `.pbix`.** Lo que sigue borra tablas y no hay deshacer
una vez guardado.

---

## 1. Conectar el parquet

Las dos tablas más usadas del modelo son las que generamos nosotros:

| Tabla | Referencias en gráficos |
|---|---|
| `Gastos_Cusco_Consolidado` | 44 |
| `Ingresos_Cusco_Consolidado (2)` | 22 |

**Ya verifiqué que encajan.** Las columnas que usan los visuales existen todas
en nuestro parquet:

| Tabla | Columnas que usan los gráficos |
|---|---|
| Ingresos | `ANO_DOC`, `PROVINCIA_EJECUTORA_NOMBRE`, `DISTRITO_EJECUTORA_NOMBRE`, `TIPO_RECURSO_NOMBRE`, `MONTO_RECAUDADO` |
| Gastos | `ANO_EJE`, `NIVEL_GOBIERNO_NOMBRE`, `DISTRITO_EJECUTORA_NOMBRE`, `FUNCION_NOMBRE`, `META_NOMBRE`, `MONTO_DEVENGADO` |

El procedimiento, por cada una:

1. **Inicio → Transformar datos** para abrir el editor de Power Query.
2. Selecciona la consulta (`Ingresos_Cusco_Consolidado` o la de gastos).
3. **Origen** en los pasos aplicados de la derecha, y cambia el origen a:
   `Documentos\MefCusco\cusco_ingresos.parquet` (o `cusco_gastos.parquet`).
4. Revisa que los pasos posteriores sigan funcionando. Si el original venía de
   varios CSV unidos, **los pasos de unión sobran**: nuestro parquet ya trae
   los 18 años consolidados.
5. **Cerrar y aplicar.**

> Nuestro parquet trae las columnas originales del MEF **más cuatro
> derivadas**: `MONTO_PIM_VIGENTE` (el PIM acumulado, que es el PIM vigente de
> verdad), `FECHA`, `FECHA_CORTE` y `ARCHIVO_ORIGEN`. No estorban, y
> `MONTO_PIM_VIGENTE` puede reemplazar cálculos que hoy se hagan en DAX.

---

## 2. Limpiar el modelo

De las **48 tablas, solo 15 alimentan algún gráfico**. Las otras 33 no las
referencia ningún visual.

### ⚠ Antes de borrar

Que un visual no la use **no significa que nadie la use**: una medida DAX puede
referenciarla y yo no puedo leer las medidas, porque viven comprimidas en el
modelo.

Por eso: **borra de a pocas y revisa**. Power BI avisa si una medida queda
rota. Si pasa, deshaz esa tabla y déjala.

Hay seis medidas de gastos y cinco de ingresos en juego, algunas con nombres
que sugieren que leen de estas tablas —`ratio inversion infraestructura
economica` suena a la tabla `RATIO INVERSIÓN...`—.

### Las 15 que SÍ se usan — no tocar

| Tabla | Usos |
|---|---|
| `Gastos_Cusco_Consolidado` | 44 |
| `Ingresos_Cusco_Consolidado (2)` | 22 |
| `RENAMU municipios karol xlsx - 2009 (1)` | 16 |
| `Dim_anio` | 14 |
| `base_unificada_completa PERCAPITA` | 10 |
| `Dim_provincia` | 6 |
| `Dim_distrito` | 6 |
| `CUI_Coincidentes` | 6 |
| `ultimo empleo formal` | 6 |
| `Tabla_PROYECTOS INTERSECTADOS` | 4 |
| `ultimos proyectos` | 3 |
| `panel gasto municipal  F1` | 1 |
| `Poblacion_INEI_2007_2026_ORDENADO xlsx - Sheet1 (2)` | 1 |
| `canon percapita ultimo` | 1 |
| `empleo_panel_cusco_2007_2025 xlsx - Sheet1` | 1 |

### Las 33 huérfanas

`BASURA` son residuos evidentes de pruebas. `REVISAR` son las que parecen
trabajo real que quedó desconectado: antes de borrarlas conviene preguntar si
se abandonaron o si se pensaban reconectar.

| Tabla | |
|---|---|
| `Copia de SECTORES MINERIA - AGROPECUARIO - Rutas de acceso a Machu Picchu me (2)` | REVISAR |
| `Copia de SECTORES MINERIA - AGROPECUARIO - Rutas de acceso a Machu Picchu mensua` | REVISAR |
| `DATA PERSONAL MUNICIP  - Hoja1` | BASURA  |
| `Dim_CUI_Unicos` | REVISAR |
| `Dim_Mes` | REVISAR |
| `Dim_mesesitos` | REVISAR |
| `FICHA TECNICA DE INDICADORES - Hoja 1` | BASURA  |
| `LEON CON LUCES XDDD` | BASURA  |
| `Proyectos_Todos` | REVISAR |
| `Proyectos_Todos (CON CONTEO EJECUTADO` | REVISAR |
| `RATIO INVERSIÓN EN INFRAESTRUCTURA PRODUCTIVA ENTRE CANON EJECUTADO1 xlsx - Hoja` | REVISAR |
| `Resumen Ejecución Promedio` | REVISAR |
| `SOLO PORCENTAJES PARA GRAFICO GINI` | REVISAR |
| `Scatter_MesAnio` | REVISAR |
| `Sheet1` | BASURA  |
| `Sheet1 (2)` | BASURA  |
| `TABLA NBIS` | REVISAR |
| `TEMPERATURA DEPARTAMENTOS` | BASURA  |
| `Tabla_Correlacion` | REVISAR |
| `Tabla_Devengado_Año` | REVISAR |
| `Todas las tablas` | BASURA  |
| `canon per capita tabla` | BASURA  |
| `canon_gasifero_2007-2026 xlsx - Matriz_Panel_T1` | REVISAR |
| `correlacion canon empleo` | REVISAR |
| `deepseek_csv_20260903_f6eff1 (1)` | BASURA  |
| `df_final_calculado` | REVISAR |
| `gasto region cusco` | REVISAR |
| `ingreso regioncusco` | REVISAR |
| `monto y poblacion (3)` | REVISAR |
| `nueva panel empleo` | REVISAR |
| `panel_pia_pim_2007_2025 2` | REVISAR |
| `poblacion limpio xlsx - Sheet1` | REVISAR |
| `pobreza monetaria 3 años` | REVISAR |

---

## 3. Comprobar que no se rompió nada

1. Recorre las **ocho páginas** y mira que ningún visual muestre error.
2. Contrasta las cifras contra el parquet. Para 2026, pliego 446, nuestro dato
   —ya verificado contra la Consulta Amigable del MEF— es:
   PIA `890.919.412`, PIM `1.265.641.274`, Recaudado `1.289.985.065`.
3. Si algo no cuadra, el problema está en los pasos de Power Query que
   quedaron del origen anterior, no en el parquet.

---

## Lo que queda sin automatizar

Cuatro fuentes siguen siendo Excel cargado a mano, con 24 usos entre todas:

| Tabla | Usos | Qué es |
|---|---|---|
| `RENAMU municipios karol.xlsx` | 16 | Registro Nacional de Municipalidades (INEI) |
| `ultimo empleo formal` | 6 | empleo formal, mensual, por sexo |
| `Poblacion_INEI_2007_2026.xlsx` | 1 | población por provincia (INEI) |
| `empleo_panel_cusco_2007_2025.xlsx` | 1 | empleo informal, anual |

Más los proyectos de inversión —`CUI_Coincidentes`, `ultimos proyectos`,
`Tabla_PROYECTOS INTERSECTADOS`, 13 usos— que vienen del Banco de Inversiones.
