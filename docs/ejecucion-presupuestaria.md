# Ejecución presupuestaria · primer bloque de la fase 3

Origen de los datos: Ministerio de Hacienda e Intervención General de la Administración del Estado (IGAE). Revisión del 27/12/2026. Extracción propia sin patrocinio institucional. [Aviso de Hacienda](https://www.hacienda.gob.es/es-es/paginas/avisolegal.aspx) y [aviso de IGAE](https://www.igae.pap.hacienda.gob.es/sitios/igae/es-ES/Ayuda/Paginas/AvisoLegal.aspx). Mantener origen, fechas, metadatos y alcance de las transformaciones. Revisar condiciones específicas antes de reutilizar nuevas publicaciones.

## Alcance comprobado

Los enlaces exactos y huellas SHA-256 están en [releases.yaml](../tools/budget_execution/releases.yaml). Los originales se conservan fuera de Git.

- [IGAE, operaciones de ejecución 2025](https://www.igae.pap.hacienda.gob.es/sitios/igae/es-ES/Contabilidad/ContabilidadPublica/CPE/EjecucionPresupuestaria/Paginas/imoperacionesejecucion2025.aspx). Cuadros de noviembre y diciembre, GTOS 009. El índice oficial fija el año y la cabecera el día y mes. Total F95 y G95 para obligaciones reconocidas netas y pagos realizados. Se excluyen artículos y subtotales.
- [CIMCANET](https://serviciostelematicosext.hacienda.gob.es/SGCIEF/Cimcanet/aspx/consulta/consulta.aspx). Ejercicio 2026, septiembre y octubre, fichero Excel individual de cada una de las 17 comunidades, hoja Ejecución Gastos, datos homogéneos. Total G23 y H23 para obligaciones reconocidas y pagos del ejercicio corriente. Se excluyen pagos de ejercicios cerrados. No se usa la serie agregada para completar campos por analogía.

Los dos ámbitos tienen perímetros y fechas distintos. No compararlos como si fueran administraciones equivalentes. Las columnas son importes acumulados en miles de euros y créditos al corte. No sumar cortes, ni el total con los capítulos, ni atribuir pagos presupuestarios a contratistas. Los importes se devuelven como texto decimal. Un guion se representa como null y suspende la conciliación de esa medida. Una celda vacía, una fórmula, una columna incompatible o la falta de un capítulo invalidan la admisión. El control de suma de nueve capítulos menos total admite el margen de redondeo de diez cifras publicadas (5 unidades en IGAE y 0,05 en CIMCA, en miles de euros). Siempre prevalece el total publicado.

## Operador

Desde la raíz, con las dependencias de deployments/requirements.txt, usar un directorio privado nuevo. Cada ejecución solicita una sola distribución. La ruta es de operador y nunca se recibe del cliente MCP.

```sh
export PYTHONPATH="$PWD/tools"
umask 077
dir=$(mktemp -d)
export BUDGET_ARCHIVE="$dir/cortes.db"
python3 -m budget_execution.ingest "$BUDGET_ARCHIVE" Estado 2025-12
python3 -m budget_execution.ingest "$BUDGET_ARCHIVE" 'Castilla-La Mancha' 2026-10
```

- Para admitir un original ya obtenido añadir `--original /ruta/al/original.xlsx`. La huella debe coincidir con la distribución revisada antes de abrir el XLSX. Una copia idéntica no acredita comprobación remota reciente.
- La ejecución normal reutiliza la edición íntegra o vuelve a procesar los bytes locales cuando cambia el parser. Con `--refresh` se pide el archivo completo al origen permitido, sin redirecciones, con un máximo de 2 MB. Un cambio de huella requiere revisión humana antes de aceptar otra versión. No hay actualización automática del manifiesto.
- Un único archivo SQLite contiene originales por huella, extracciones por ámbito, huella y parser, y comprobaciones. Publicación transaccional. Un fallo conserva la última edición válida del mismo parser y deja registro. Si falta el nuevo parser, ejecutar el operador antes de cambiar el lector. Para revertir, restaurar la revisión de código y manifiesto compatible con la edición previa. No purgar originales. Archivo local para la prueba acotada, sin servicio ni sincronización entre réplicas.
- Para ampliar, verificar el enlace de la tabla oficial, año, área, unidad, capítulos y notas. Revisar la distribución, actualizar el manifiesto, el catálogo y su versión, y las opciones de la herramienta cuando proceda. No construir enlaces a partir del patrón del mes anterior.

## MCP

Habilitar expresamente el grupo `budget-research` en la instancia de prueba. Montar la copia del archivo en solo lectura e indicar BUDGET_ARCHIVE al proceso. El grupo `official-catalog` descubre las referencias revisadas independientemente de los permisos o datos locales. Sin configuración de archivo, la herramienta informa unavailable.

1. official_sources con `{"topic":"presupuestos","territory":"Castilla-La Mancha","period":"2026-10","measure":"pagos"}`.
2. budget_execution con `{"territory":"Castilla-La Mancha","period":"2026-10","chapter":"2"}`. Omitir chapter para obtener solo el total publicado.
3. Citar editor, URL, SHA, periodo, hoja, etiqueta de fila y celdas. checked del catálogo, accepted_at de la edición y last_check del operador son fechas distintas del periodo presupuestario. freshness sigue siendo unknown porque no se consulta al origen durante la lectura.

outside_reviewed_scope indica un periodo fuera de la selección, not_imported una edición ausente, unavailable un archivo inaccesible o inconsistente, last_good una edición anterior tras fallo y available una edición validada localmente. Ningún estado sin datos equivale a importe cero.

## Validación

Pruebas offline en tests/common/test_budget_execution.py. El ensayo aislado usó los 36 documentos descargados desde los índices oficiales, admisión por huella, repetición sin acceso al origen y reprocesamiento local. Para reproducir la lectura con los 36 cortes cargados, llamar desde Python a `tests.tools.test_official_sources_mcp.run_server(directorio_temporal_path, archivo)`. El servidor temporal requiere Go y Python, usa loopback y una credencial efímera. Incluye rechazo anónimo y un periodo fuera de alcance. No comprueba una instalación persistente.

Control de granularidad independiente. Los primeros 4096 bytes de los dos CSV de la [matriz](matriz-fuentes-oficiales.md) coincidieron con las huellas parciales previas. Navarra distingue obligaciones y pagos por partida, Canarias solo identifica importe presupuestario en esa distribución. No hay conciliación numérica válida con los cortes iniciales de Estado y Castilla-La Mancha por territorio, ejercicio y perímetro. No se han importado esos CSV.

## Ampliación autonómica del 27/12/2026

El selector de [Hacienda](https://serviciostelematicosext.hacienda.gob.es/SGCIEF/Cimcanet/aspx/consulta/consulta.aspx) ofreció por mes 17 documentos autonómicos y el total de comunidades. No se incluye el agregado, Ceuta, Melilla ni otros meses. El código de comunidad en el enlace pertenece a CIMCANET. No utilizarlo como código del INE. Se contrasta el código, el ejercicio y el mes con el ámbito del catálogo y la cabecera de la hoja de gastos. La denominación de consulta es la de official_sources, por ejemplo Euskadi para País Vasco, Comunidad de Madrid para Madrid y Comunitat Valenciana para C. Valenciana.

Para conocer los cortes disponibles usar official_sources con `{"topic":"presupuestos","territory":"Euskadi","measure":"pagos","period":"2026-10"}`. Consultar después budget_execution con `{"territory":"Euskadi","period":"2026-10","chapter":"total"}`. La respuesta limita reviewed_releases al territorio solicitado. La versión 3 del extractor requiere volver a ejecutar el operador por corte. Cuando está el original íntegro se reprocesa desde el archivo, sin acceso al portal. Mantener el lector anterior hasta terminar esa operación sobre una copia aislada.

- Las etiquetas de las seis medidas conservan las marcas originales. notes contiene referencias a pie de tabla y notas aclaratorias de la misma comunidad y corte. No confundir un texto de remisión con la propia explicación. unresolved_markers indica las marcas cuya explicación no se localizó en la hoja correspondiente. No se deduce su contenido.
- En ambos cortes de Euskadi, Notas Aclaratorias!A11 indica que los compromisos de gasto son estimaciones. En Cataluña se remite a una nota en Ejecución Gastos!A24 y en Extremadura y Madrid aparece una marca en B10. En esos seis libros no se localizó la explicación de (*) en las celdas revisadas. Examinar también las notas metodológicas y el perímetro antes de comparar comunidades.
- En el ensayo aislado se cotejaron 34 libros por 10 filas (nueve capítulos y el total) por seis importes contra las coordenadas del original. Coincidieron 2040 valores. En las 204 comparaciones suma de capítulos menos total hubo 190 diferencias nulas, ocho de −0,01 y seis de +0,01 miles de euros. No se corrigió el dato publicado.
- Se comprobaron los 36 cortes por MCP autenticado, incluidos los dos de IGAE, y una consulta fuera del ámbito. Una segunda ejecución del operador reutilizó las 36 ediciones. No se comprobó un despliegue permanente.
