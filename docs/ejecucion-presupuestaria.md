# Ejecución presupuestaria · primer bloque de la fase 3

Origen de los datos: Ministerio de Hacienda e Intervención General de la Administración del Estado (IGAE). Revisión del 27/12/2026. Extracción propia sin patrocinio institucional. [Aviso de Hacienda](https://www.hacienda.gob.es/es-es/paginas/avisolegal.aspx) y [aviso de IGAE](https://www.igae.pap.hacienda.gob.es/sitios/igae/es-ES/Ayuda/Paginas/AvisoLegal.aspx). Mantener origen, fechas, metadatos y alcance de las transformaciones. Revisar condiciones específicas antes de reutilizar nuevas publicaciones.

## Alcance comprobado

Los enlaces exactos y huellas SHA-256 están en [releases.yaml](../tools/budget_execution/releases.yaml). Los originales se conservan fuera de Git.

- [IGAE, operaciones de ejecución 2025](https://www.igae.pap.hacienda.gob.es/sitios/igae/es-ES/Contabilidad/ContabilidadPublica/CPE/EjecucionPresupuestaria/Paginas/imoperacionesejecucion2025.aspx). Cuadros de noviembre y diciembre, GTOS 009. El índice oficial fija el año y la cabecera el día y mes. Total F95 y G95 para obligaciones reconocidas netas y pagos realizados. Se excluyen artículos y subtotales.
- [CIMCANET](https://serviciostelematicosext.hacienda.gob.es/SGCIEF/Cimcanet/aspx/consulta/consulta.aspx). Ejercicio 2026, septiembre y octubre, fichero Excel individual de Castilla-La Mancha, hoja Ejecución Gastos, datos homogéneos. Total G23 y H23 para obligaciones reconocidas y pagos del ejercicio corriente. Se excluyen pagos de ejercicios cerrados. No se usa la serie agregada para completar campos por analogía.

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

Pruebas offline en tests/common/test_budget_execution.py. El ensayo aislado usó los cuatro documentos descargados desde los índices oficiales, admisión por huella, repetición sin acceso al origen y reprocesamiento local. Para reproducir la lectura con los cuatro cortes cargados, llamar desde Python a `tests.tools.test_official_sources_mcp.run_server(directorio_temporal_path, archivo)`. El servidor temporal requiere Go y Python, usa loopback y una credencial efímera. Incluye rechazo anónimo y un periodo fuera de alcance. No comprueba una instalación persistente.

Control de granularidad independiente. Los primeros 4096 bytes de los dos CSV de la [matriz](matriz-fuentes-oficiales.md) coincidieron con las huellas parciales previas. Navarra distingue obligaciones y pagos por partida, Canarias solo identifica importe presupuestario en esa distribución. No hay conciliación numérica válida con los cuatro cortes anteriores por territorio, ejercicio y perímetro. No se han importado esos CSV.
