# R1 · Capacidad de adquisición histórica

Versión 1 · 29/12/2026 · [Plan de retorno](../retorno-plan.md) · MCP 4f42527 · [Agent b080d92](https://github.com/sudebaker/journalist-agent/tree/b080d92)

**De 116 distribuciones y rutas por ámbito, 82 permiten recuperar información anterior y 62 tienen al menos una muestra histórica acreditada.** La primera brecha medible está entre esas dos cifras. Para 20 rutas existe un mecanismo sin una muestra real verificada en esta revisión. Otras 14 solo devuelven un estado actual o un directorio y 20 siguen sin poder evaluarse. Las cifras describen el sistema y las pruebas disponibles. No dependen de que un servidor conserve hoy los ficheros.

[Tabla por distribución](adquisicion.csv) · [Recuentos completos por materia](denominadores.csv) · [350 celdas y pendientes](matriz.csv) · [62 manifiestos y sus funciones](capacidades.csv)

## Qué cuenta cada fila

La clave estable es `distribucion`. Se separan canales, frecuencias, ámbitos con distribución propia y formatos con procedimientos distintos. Los 34 libros de CIMCANET forman 17 series territoriales de dos cortes. Los ZIP anuales y mensuales de PLACSP tienen procedimientos distintos. Los ejercicios de Madrid y Cataluña en publicidad se separan por sus originales y controles de edición. Un cambio de herramienta sobre el mismo recurso no multiplica la fuente. Las filas de directorio o distribución desconocida conservan la carencia en el denominador.

Las [51 fichas](fichas.csv) explican 74 filas. Hay **42 sin ficha propia**, de las cuales 29 admiten histórico y nueve lo han demostrado. Las nueve son los dos sumarios diarios de Agent, tres rutas de boletines enlazadas desde fiscalización y cuatro distribuciones de publicidad de Castilla y León, Euskadi y Madrid. Una ficha de concesiones BDNS no se ha extendido a planes, convocatorias, sanciones o minimis. Las rutas europeas y humanitarias se conservan por tener adaptador, sin asignarles cobertura española. Los portales de referencia sin distribución identificada quedan en las celdas como pistas, fuera del recuento de adaptadores.

La matriz conserva la clasificación original. Sus columnas finales distinguen 52 celdas con muestra histórica directa, 12 con distribución directa por comprobar, 147 solo con ruta o pista, 138 sin editor específico confirmado y una muestra descartada. Las coincidencias de materia o ámbito no acreditan presencia de una entidad. Una pista de boletín tampoco demuestra cobertura de nombramientos. Se conservan las prioridades aplazadas sin activar agregados ni iniciar investigación judicial.

## Cómo leer las pruebas

**S** indica evidencia positiva al nivel definido en cada columna. **N** indica una limitación conocida de esa vía o un descarte explícito. **NE** significa que la evidencia no permite pronunciarse. El guion largo indica que no hay relación identificada en esa columna.

| Indicador | Criterio y resultado |
|---|---|
| Histórico | 82 rutas aceptan fecha, intervalo, edición o identificador retrospectivo, incluida admisión manual. No todas permiten descubrir registros sin conocer previamente una clave. |
| Demostrado | 62 tienen original histórico o extracción real contrastada. Una prueba sintética, una URL o una respuesta vacía no bastan. |
| Incremental | 32 disponen de planificación o actualización acotada de una unidad o versión. Incluye actualización de PDF conocidos con revisión del operador. |
| Recuperación | 29 tienen prueba identificada de recuperación o conservación de la última edición válida en el mecanismo compartido. No se repitió por territorio. |
| Serie mantenida | 0 acreditadas de extremo a extremo, 14 rutas de estado actual y 102 NE. Se exige calendario o universo definido, continuidad comprobada y renovaciones sucesivas verificables. Una tarea programada o varios años observados no demuestran esas tres condiciones. |
| Consulta probada | 56 tienen lectura positiva de datos reales documentada mediante herramienta o MCP. De ellas 51 también tienen histórico demostrado. Las cuatro distribuciones BDGEL y la consulta de INVENTE son observaciones actuales. |

El coste es una estimación relativa del trabajo por distribución. Medio implica selección, llamada o transformación acotada. Alto implica paquetes grandes, extracción especializada o revisión documental. Los selectores sin procedimiento siguen por estimar. La revisión de una ficha no renueva su licencia ni certifica que siga disponible. El campo `entrada` identifica el módulo, herramienta o patrón de llamada. Los argumentos y límites completos se conservan en la referencia de prueba. Los módulos Python se resuelven desde `tools` y los ejecutables de Agent desde su repositorio.

## Resultados por materia

Cada columna cuenta filas con S sobre el total de su fila. Los recuentos se solapan. El [CSV](denominadores.csv) desglosa también N, NE y recuperación. Los ceros con total cero indican materias pendientes de una distribución específica.

| Materia | Total | Sin ficha | Histórico | Demostrado | Incremental | Serie mantenida | Consulta |
|---|---:|---:|---:|---:|---:|---:|---:|
| presupuestos | 23 | 0 | 19 | 19 | 0 | 0 | 19 |
| convenios | 11 | 0 | 1 | 1 | 0 | 0 | 1 |
| contratación | 15 | 11 | 12 | 4 | 3 | 0 | 2 |
| subvenciones | 11 | 10 | 9 | 1 | 1 | 0 | 1 |
| publicidad | 6 | 4 | 6 | 6 | 0 | 0 | 1 |
| fiscalización | 14 | 0 | 14 | 14 | 13 | 0 | 14 |
| sociedades y entidades | 9 | 3 | 3 | 2 | 2 | 0 | 5 |
| nombramientos | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| intereses | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| grupos de interés | 1 | 1 | 0 | 0 | 0 | 0 | 0 |
| urbanismo y patrimonio | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| resoluciones y sanciones | 12 | 1 | 12 | 11 | 11 | 0 | 11 |
| estadística | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| boletines | 6 | 6 | 5 | 4 | 2 | 0 | 2 |
| catálogos transversales | 5 | 5 | 0 | 0 | 0 | 0 | 0 |
| TOTAL | 116 | 42 | 82 | 62 | 32 | 0 | 56 |

## Comprobaciones que cambian la decisión

**Contratación.** En PLACSP hay dos canales prioritarios y dos frecuencias por canal. Las [72 URL observadas](placsp.csv) incluyen años solapados con meses. La evidencia de ensayo acredita los paquetes anuales de 2024 de ambos canales y los 24 meses de 2025 y 2026 de cada canal, con diciembre de 2026 todavía abierto. Se contrastaron las 50 huellas con el lote oficial de su periodo. El perfil anual de 2024 excedió el límite inicial de expansión. La admisión posterior por recibo, lote 54, registró 650.795 observaciones y se contrastó por MCP. Para menores, el [ensayo de comprador](../contraste-local.md) verifica la consulta por identidad. Las observaciones no son contratos únicos. El [operador de actualización](../mantenimiento-incremental.md) de paquetes mensuales requiere distinguir archivo válido y última validación frente al editor. No se ha trasladado ese resultado al anual.

**BDNS.** La vía de rango de [bdns_fetch](../../tools/bdns/main.py) limita cada categoría a dos páginas y 50 resultados. El [archivo diario](../bdns-history.md) tiene otra finalidad. La prueba regional cubría 1.086 fechas, con 1.085 capturas del filtro de impacto y una mezcla de ámbitos el 30/12/2025. Todas figuraban parciales. El temporizador observado no demuestra renovaciones sucesivas ni cobertura nacional. La prueba de consulta por NIF resultó positiva. La de nombre agotó el plazo. No convertir ese fallo en cero ni equiparar una concesión con un pago.

**BOE y BORME.** El [recolector de Agent](https://github.com/sudebaker/journalist-agent/blob/b080d92/pkg/agent/historical.go) contabiliza como procesada una fecha sin datos cuando no hay error. En el ensayo de 2024 se verificó la fecha interna, URL de origen y contenido diario de 314 sumarios BOE y 251 BORME sobre 366 días. Para BORME, la comparación por fecha con la provincia 09 dio 99 días indexados, 152 con edición sin documento provincial y 115 sin edición. Coinciden los 251 días con edición. El [archivo de MCP](../borme-archivo.md) conserva XML, provincia y versión de análisis. El sumario de Agent permite situar una edición, pero no sustituye ese índice. No extrapolar a otras provincias ni a la sección C.

**Series documentales.** Se mantienen los [45 documentos de 50 cortes dirigidos de 25 organismos](../validacion-historica.md), incluidas las recuperaciones posteriores. En la auditoría de continuidad solo ocho de 76 vistas anuales agotaron los enlaces de continuación observados. No se deduce exhaustividad. Los [operadores de actualización](../actualizacion-documental.md) para OCEX, Castilla y León y recursos trabajan con originales identificados. El Tribunal de Cuentas usa otra vía. El buscador del TACRC requiere intervención humana. Los resultados negativos y el motivo de cada corte incompleto permanecen en la matriz.

**Presupuestos y publicidad.** Se conserva la prueba de [36 cortes presupuestarios](../ejecucion-presupuestaria.md), incluidos los dos de IGAE que no pudieron repetirse desde Chiqui. En [publicidad](../institutional-ads.md) se identificaron seis distribuciones de cuatro editores con originales cotejados por huella y con distinta granularidad. Solo Cataluña aparece en el registro. No sumar bruto y neto ni interpretar un soporte como adjudicatario.

## Contraste entre MCP y Agent

El [lanzador histórico](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/historical-backfill/main.go) admite seis identificadores. BOE y BORME tienen vía diaria y contratación tiene ZIP mensual. Para los otros tres, [PSCP](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/pscp-agent/main.go) consume un feed vivo y [datos.gob.es](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/datosgob-agent/main.go) y [CKAN](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/ckan-agent/main.go) consultan catálogos actuales. Lanzar esas tres rutas con fechas no reconstruye estados anteriores. Tampoco se ha probado que el lanzador traduzca todos los parámetros a los argumentos de cada ejecutable.

- El canal de menores [PSCP en MCP](../../tools/pscp/main.py) resuelve 1143 por el catálogo. En Agent la constante de menores mezcla 1143 con el nombre de agregados sin menores. No atribuirle cobertura de menores.
- [TED de MCP](../../tools/ted/main.py) consulta anuncios. [Agent](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/ted-agent/main.go) busca un conjunto del catálogo europeo. [FTS de MCP](../../tools/fts/main.py) consulta financiación humanitaria de OCHA y [FTS de Agent](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/fts-agent/main.go) apunta a transparencia financiera de la UE.
- [Cohesión de MCP](../../tools/cohesion/main.py) usa 7twf-r3rc por ciclo. [Agent](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/cohesion-agent/main.go) prevé emji-38wd por fecha de inicio. Con la [configuración versionada](https://github.com/sudebaker/journalist-agent/blob/b080d92/config.yaml) reutiliza la URL completa como identificador. Se mantiene NE hasta comprobar la dirección efectiva.
- Los perfiles observados anunciaron 19 y 15 herramientas respectivamente. Las columnas de sesión cruzan esos nombres con los lectores de cada distribución. La [mesa manual](https://github.com/sudebaker/journalist-agent/blob/b080d92/internal/desk/explore.go) y la [ruta oficial](https://github.com/sudebaker/journalist-agent/blob/b080d92/internal/desk/official.go) indican compatibilidad en código. Ninguna sesión observada anunció official_sources. El permiso efectivo de un periodista concreto queda NE. No se cambió la configuración.

## Registro de las cinco fases

| Fase nacional | Evidencia y límite al cierre de esta revisión |
|---|---|
| 1 · Inventario | Primera pasada conservada. Las 350 celdas tienen estado y acción motivada. Quedan 138 sin editor específico confirmado. |
| 2 · Catálogo | Las 51 fichas se explican en la tabla. Faltan 42 referencias propias para el universo ampliado, incluidas rutas externas y de catálogo que no procede activar automáticamente. |
| 3 · Adquisición | 20 rutas con mecanismo histórico sin muestra demostrada. Los ensayos de actualización y recuperación no cierran una serie. Se conserva el [contrato documental y la prueba de permisos](acceso.md) de #84–85 y la [conciliación de reediciones](../../tests/common/test_agreements.py) de #86. |
| 4 · Contraste | [Comprador](../contraste-local.md) y [convocatoria y decisión individual](../contraste-bdns.md), incluida #83. Las búsquedas por [denominación](../adjudicatarias-por-nombre.md) y [geografía](../filtros-geograficos.md) de #87–88 acotan muestras. Falta demostrar descubrimiento sin claves iniciales. |
| 5 · Evaluación | [Agent](https://github.com/sudebaker/journalist-agent/blob/b080d92/docs/mesa-catalogo.md) acredita encargos acotados y las [pruebas de interfaz](acceso.md) son independientes. Falta evaluación ciega comparable contra la línea base. |

## Validación y siguiente decisión

Se contrastaron claves, perfiles, correspondencias inversas y sumas de cada indicador con los CSV. De 178 pruebas seleccionadas, 173 pasaron en aislamiento y cinco dependían de red. En la repetición acotada pasaron cuatro y [la consulta BDNS por nombre](../../tests/tools/test_bdns_search.py) alcanzó el límite de tiempo. Total de casos únicos, 177 superados y uno pendiente. No se repitieron descargas históricas ni se usaron servicios de pago.

La selección de pruebas fue la siguiente. Contiene consultas remotas y no forma parte de la generación de las tablas.

```bash
python3 -m pytest -q -rs --tb=short tests/tools/test_{stability,boe_search,borme_search,bdns_search,contratacion_search,ted_search,transparency_search,doue_search}.py tests/common/test_{official_sources,agreements,bdgel,budget_execution,incremental_reports,listing_coverage}.py tests/procurement/test_{group_monitor,rpc_cat,local_register,execution,inventory,backfill}.py
```

El primer punto para contrastar antes de ampliar fuentes es la discrepancia entre fecha solicitada y edición realmente obtenida en tres de seis rutas del lanzador. Para los demás huecos, filtrar `historico=S` y `demostrado=NE` y consultar la columna `siguiente`. El estado de R1 queda pendiente de revisión de cierre. No se inicia R2.
