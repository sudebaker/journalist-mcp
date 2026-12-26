# Mantenimiento incremental y alertas

Operador de línea de comandos para Linux. Cada trabajo tiene una fuente, un ámbito y un directorio de estado propios. Los estados de cobertura se refieren exclusivamente al ámbito configurado. No hay tareas programadas por defecto, canales de envío, cambios de permisos del MCP ni sustitución automática de los documentos servidos.

## Uso

Con las dependencias del repositorio, desde su raíz, preparar un fichero JSON de trabajo como los de abajo, con rutas absolutas locales. Mantener las conexiones en el entorno del proceso. Usar cuentas de lectura para las auditorías y separar la cuenta de escritura de BORME.

```sh
export PYTHONPATH=tools
umask 077
JOB=/ruta/privada/trabajo.json
STATE=/ruta/privada/estado-trabajo
mkdir -p "$STATE"
python -m maintenance plan "$JOB" --state-dir "$STATE"
python -m maintenance run "$JOB" --state-dir "$STATE"
python -m maintenance check "$JOB" --state-dir "$STATE" --deadline-hours 26
```

* `plan` examina el inventario sin consultas a los portales ni escrituras. Requiere las conexiones locales de lectura de la fuente cuando proceda.
* `run` registra una auditoría. Solo `run --apply` permite actuar sobre BORME o el registro catalán. La reserva mínima en MiB se comprueba en el sistema de archivos del archivo de origen. Si falta espacio se bloquea la actuación. Dimensionar aparte la base de datos, WAL y temporales.
* `check` lee únicamente el estado. Ejecutarlo desde un supervisor independiente. La primera ejecución ausente o un retraso igual o superior al límite produce `missed_run`. Una ejecución puntual puede haber fallado, por lo que también se devuelven sus alertas.
* Estado privado 0700, fichero 0600, sustitución atómica y bloqueo local por directorio. La huella del JSON vincula ámbito y política. Si cambian, conservar el estado anterior y comenzar en un directorio distinto. Usar un único escritor por trabajo. Evitar ejecuciones simultáneas desde varias máquinas.

## Fuentes

Cada línea siguiente es un trabajo independiente con valores de ejemplo.

```jsonl
{"source":"borme","province":"09","start":"2025-01-01","end":"2025-12-31","archive":"/srv/archivo/borme","min_free_mib":2048,"offline":true}
{"source":"bdns","impact_region":77,"start":"2025-01-01","end":"2025-12-31","warning_hours":24}
{"source":"placsp_minor","start":"2025-01","end":"2025-12","archive":"/srv/archivo/placsp","min_free_mib":8192,"max_age_hours":720}
{"source":"rpc_cat","source_id":"0000000001:DEMO/01","archive":"/srv/archivo/rpc","base_sha256":"REEMPLAZAR_POR_SHA256_DEL_MANIFIESTO","min_free_mib":128,"max_age_hours":24}
```

**BORME** usa `BORME_READ_DSN`. Para aplicar, indicar también `BORME_WRITE_DSN` y `BORME_ARCHIVE` coincidente. Hasta 366 días de publicación pasados por provincia registral. Se admite `end` igual a `yesterday` según Madrid. Elegir un comienzo y rotar el ámbito antes de superar el límite. Se procesa un día pendiente o fallido por vez, rotando entre ellos y volviendo a consultar el inventario. Se conservan las categorías sin edición y sin documento provincial. Un día ya contabilizado no se vuelve a descargar. La auditoría lee el libro de cobertura, sin releer todos los XML. Con `offline:true` solo se utiliza la caché y un fallo de caché queda registrado. En línea se aplican los límites del [operador BORME](borme-archivo.md) y un máximo de 300 segundos del subproceso. Una corrección oficial requiere revisión explícita.

**BDNS** usa [la auditoría existente](bdns-history.md) con `BDNS_READ_DSN`, fecha de concesión, región de impacto oficial y 1–168 horas de preaviso. Elegir el identificador de la región en la fuente. Hasta 366 días pasados, admite `yesterday`. Separa páginas mezcladas, capturas parciales, ausencias, caducidad, conflictos y salida de la ventana permitida. Mantener la renovación, supresión y purga en el operador BDNS autorizado. Una concesión no acredita pago.

**PLACSP** usa `PROCUREMENT_DATABASE_URL` con el [inventario de contratación](procurement-foundation.md). Perfiles (`placsp_profiles`) y menores por separado, hasta 24 meses de publicación o actualización. Se admite `end` igual a `current`. Se verifica el ZIP oficial local y se informa de la fecha de comprobación remota, errores, necesidad de replay y cambios de hash a partir del segundo control. Un mes ausente puede corresponder a publicación solo anual. Verificar el catálogo antes de usar `procurement.backfill` con un mes y modo `refresh` o `replay`. Este monitor no descarga paquetes, ni suma canales ni determina cobertura por adjudicación.

**Registro catalán** usa [RPC de Cataluña](procurement-execution.md), conjunto `hb6v-jcbf`. Partir de un manifiesto de un expediente ya revisado, generado por `procurement.rpc_cat`. Guardar una copia exacta con su SHA-256 como nombre en el archivo privado junto a los originales. Fijar ese hash en `base_sha256`. El último registro del manifiesto es la referencia inicial.

```sh
python -m maintenance run "$JOB" --state-dir "$STATE" --apply
```

Al vencer el intervalo se lee una respuesta de hasta 40 filas con una fila adicional de control y límite de 128000 bytes. Se compara cada identificador y su contenido. Ante una baja, rectificación, duplicación o exceso se conserva la referencia anterior y se requiere contraste. No se deducen retiradas de filas ausentes. Un conjunto construido mezclando revisiones que omita una fila previa se rechaza incluso con HTTP 200. No hay paginación remota. Una omisión de filas nuevas desconocidas es indetectable por este método y la cobertura sigue siendo parcial. Un cambio admisible crea un manifiesto inmutable adicional. Revisar la nueva huella antes de cualquier publicación. Al llegar al límite de tamaño o 100 versiones se requiere rotación manual. Una rectificación legítima exige revisar los originales y fijar una nueva base en otro trabajo.

## Supervisión

Recoger el JSON de cada ejecución, incluso cuando la salida sea distinta de cero. Código 0 sin incidencias, 1 con alertas y 2 ante indisponibilidad, bloqueo o error operativo. Registrar también stderr en el supervisor. Enviar al canal elegido los elementos de `events` de `run`. Una incidencia se abre una vez por trabajo y código, con `opened` y `resolved` al desaparecer. Los contadores actuales permanecen en `alerts`. Las transiciones de estado de una fecha pueden cerrar un código y abrir otro. Un error de lectura conserva los avisos anteriores. El supervisor debe comprobar además el estado activo para cubrir pérdidas de salida, ya que el operador no garantiza entrega externa.

Los eventos informativos `indexed`, `version_added` y `version_observed` identifican novedades documentales. No indican irregularidad. `checked_at` marca el intento del operador, `last_audit` la última auditoría completada. En RPC, `accepted` identifica el manifiesto, `accepted_at` la captura de la versión y `verified_at` la última comprobación coherente. Una respuesta idéntica puede avanzar la comprobación sin crear versión.

Como pauta inicial usar un control diario, supervisión independiente a las 26 horas y auditorías BDNS más frecuentes que el preaviso. Ajustar la cadencia a los límites publicados y revisar los errores antes de reintentar. Un día BORME por ejecución cubre el ritmo diario solo si no existe retraso previo. Para detener el mantenimiento basta con dejar de invocar el operador. Preservar el directorio de estado y los originales para su reanudación.
