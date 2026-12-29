# Mantenimiento incremental y alertas

Operador de línea de comandos para Linux. Cada trabajo tiene una fuente, un ámbito y un directorio de estado propios. Los estados de cobertura se refieren exclusivamente al ámbito configurado. No hay tareas programadas ni envíos por defecto, tampoco hay cambios de permisos del MCP ni sustitución automática de los documentos servidos.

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
* `run` registra una auditoría. `run --apply` permite actuar sobre BORME A, BORME C y el registro catalán. BDNS y PLACSP requieren además una política de renovación. La reserva mínima en MiB se comprueba en el sistema de archivos del archivo de origen. Si falta espacio se bloquea la actuación. Dimensionar aparte la base de datos, WAL y temporales.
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

**BDNS** usa [la auditoría existente](bdns-history.md) con `BDNS_READ_DSN`, fecha de concesión, región de impacto oficial y 1–168 horas de preaviso. Elegir el identificador de la región en la fuente. Hasta 366 días pasados, admite `yesterday`. Separa páginas mezcladas, capturas parciales, ausencias, caducidad, conflictos y salida de la ventana permitida. Mantener la supresión y purga en el operador BDNS autorizado. Una concesión no acredita pago.

**PLACSP** usa `PROCUREMENT_DATABASE_URL` con el [inventario de contratación](procurement-foundation.md). Perfiles (`placsp_profiles`) y menores por separado, hasta 24 meses de publicación o actualización. Se admite `end` igual a `current`. Se verifica el ZIP oficial local y se informa de la fecha de comprobación remota, errores, necesidad de replay y cambios de hash a partir del segundo control. Un mes ausente puede corresponder a publicación solo anual. Verificar el catálogo antes de usar `procurement.backfill` con un mes y modo `refresh` o `replay`. La auditoría local no descarga paquetes. Los canales se mantienen separados y no se determina cobertura por adjudicación.

**Histórico mensual de PLACSP.** Para cada mes, el [inventario](../tools/procurement/inventory.py) separa el ZIP de referencia de `historical_archives`. Lee una vez por huella histórica y mes los ZIP con localizador local por SHA-256, URL oficial exacta y lote oficial procesado, incluidas versiones de analizadores anteriores. El coste local aumenta con los bytes conservados. Se excluyen otros orígenes, lotes fallidos, copias sin verificar y objetos remotos. El contador `verified_archives` sigue midiendo los ZIP de referencia.

En mantenimiento, revisar `details.packages[].historical_archives` por mes y huella. Los avisos `historical_missing`, `historical_corrupt`, `historical_unsafe`, `historical_unreadable` e `historical_inconsistent` distinguen ausencia, alteración, ruta o tamaño no seguros, error de lectura y tamaños contradictorios entre lotes. Se cuentan por original. Un fallo histórico por sí solo no programa una descarga ni impide renovar el vigente cuando corresponda.

- Si procede conservar el original, recuperar una copia íntegra de procedencia conocida. Contrastar tamaño y SHA-256 con el lote, aislar cualquier copia dañada y restaurar el archivo privado bajo su huella. Repetir la auditoría y comprobar la cita. No reimportar el ZIP como nueva publicación. El operador detecta la recuperación y no restaura automáticamente.
- Si existe una supresión ya autorizada, el trabajo del canal admite una lista opcional `historical_removals`. Cada elemento contiene `period` (AAAA-MM), `sha256` del ZIP y `decision_sha256` del documento de decisión, ambas huellas completas en hexadecimal minúsculo. Conservar la decisión por separado y usar un nuevo directorio de estado al cambiar la política. Se valida el formato y se registra la declaración del operador. La autorización se comprueba fuera del sistema.
- Solo una ausencia histórica coincidente se identifica como `declared_removed`. Si el objeto está presente o su ausencia no se puede confirmar, aparece `historical_removal_mismatch` además de cualquier fallo de integridad. La declaración nunca exime al vigente ni elimina archivos. Una baja Atom o una URL inaccesible no justifican una excepción. El inventario sin política informa del estado físico.

**Registro catalán** usa [RPC de Cataluña](procurement-execution.md), conjunto `hb6v-jcbf`. Partir de un manifiesto de un expediente ya revisado, generado por `procurement.rpc_cat`. Guardar una copia exacta con su SHA-256 como nombre en el archivo privado junto a los originales. Fijar ese hash en `base_sha256`. El último registro del manifiesto es la referencia inicial.

```sh
python -m maintenance run "$JOB" --state-dir "$STATE" --apply
```

Al vencer el intervalo se lee una respuesta de hasta 40 filas con una fila adicional de control y límite de 128000 bytes. Se compara cada identificador y su contenido. Ante una baja, rectificación, duplicación o exceso se conserva la referencia anterior y se requiere contraste. No se deducen retiradas de filas ausentes. Un conjunto construido mezclando revisiones que omita una fila previa se rechaza incluso con HTTP 200. No hay paginación remota. Una omisión de filas nuevas desconocidas es indetectable por este método y la cobertura sigue siendo parcial. Un cambio admisible crea un manifiesto inmutable adicional. Revisar la nueva huella antes de cualquier publicación. Al llegar al límite de tamaño o 100 versiones se requiere rotación manual. Una rectificación legítima exige revisar los originales y fijar una nueva base en otro trabajo.

## Supervisión

Recoger el JSON de cada ejecución, incluso cuando la salida sea distinta de cero. Código 0 sin incidencias, 1 con alertas y 2 ante indisponibilidad, bloqueo o error operativo. Registrar también stderr en el supervisor. Enviar al canal elegido los elementos de `events` de `run`. Una incidencia se abre una vez por trabajo y código, con `opened` y `resolved` al desaparecer. Los contadores actuales permanecen en `alerts`. Las transiciones de estado de una fecha pueden cerrar un código y abrir otro. Un error de lectura conserva los avisos anteriores. El supervisor debe comprobar además el estado activo para cubrir pérdidas de salida, ya que el operador no garantiza entrega externa.

Los eventos informativos `indexed`, `version_added` y `version_observed` identifican novedades documentales. No indican irregularidad. `checked_at` marca el intento del operador, `last_audit` la última auditoría completada. En RPC, `accepted` identifica el manifiesto, `accepted_at` la captura de la versión y `verified_at` la última comprobación coherente. Una respuesta idéntica puede avanzar la comprobación sin crear versión.

Como pauta inicial usar un control diario, supervisión independiente a las 26 horas y auditorías BDNS más frecuentes que el preaviso. Ajustar la cadencia a los límites publicados y revisar los errores antes de reintentar. Un día BORME por ejecución cubre el ritmo diario solo si no existe retraso previo. Para detener el mantenimiento basta con dejar de invocar el operador. Preservar el directorio de estado y los originales para su reanudación.

## Seguimiento de relaciones societarias en BORME C

El trabajo `borme_groups` lee el calendario y sumario oficiales del BOE y
examina «Fusiones y absorciones de empresas» (sección C, apartado 003).
El ámbito es la fecha de publicación nacional. Para localizar un NIF hay
que leer los XML de ese apartado, pues el sumario no identifica fiscalmente
a las sociedades. No se consultan otras secciones, personas ni provincias.
Los originales pueden contener datos personales. Reservar un archivo privado
0700 para el operador y aplicar las reglas de acceso, conservación y retirada
de la fuente. No montar ese archivo en el MCP.

Ejemplo ficticio de trabajo para un único día cerrado:

```json
{
  "source": "borme_groups",
  "archive": "/ruta/privada/grupos",
  "min_free_mib": 512,
  "start": "2025-01-07",
  "end": "2025-01-07",
  "max_age_hours": 168,
  "nifs": ["A12345674"],
  "watch": []
}
```

* Usar de 1 a 31 días anteriores a hoy en Madrid. `yesterday` como final
  permite crecer hasta 31 días desde el inicio. Rotar a un nuevo trabajo y
  directorio de estado antes de superar el límite. Conservar los anteriores.
* Hasta 40 NIF societarios A/B válidos. En `watch` se admiten hasta 12
  referencias anteriores revisadas, cada una con `cve` y `sha256` y XML
  presente como `<sha256>.xml` en el archivo. Se puede vigilar exclusivamente
  esos anuncios dejando `nifs` vacío. Ambos filtros no pueden estar vacíos.
* Ejecutar `plan`, `run --apply` y `check` como al inicio de esta guía.
  En modo manual solo `run --apply` adquiere documentos, con una fecha por invocación, hasta
  cuatro XML de 512000 bytes más calendario y sumario de 2 MiB cada uno,
  sin redirecciones y con un segundo entre solicitudes. No instala tareas.
  Una fecha con más de 80 anuncios requiere revisión fuera de este flujo.
* Repetir mientras haya `pending_days` respetando los límites del BOE.
  La misma revisión reanuda los XML pendientes previa comprobación del
  sumario. Una nueva huella reinicia la selección. Los días verificados
  no vuelven a descargarse hasta vencer `max_age_hours`. Entonces se vuelven
  a comprobar los XML, incluso si el sumario coincide. Verificar los días
  con margen suficiente para la cadencia y número de anuncios.
* `no_issue` exige confirmación en calendario. `no_notices` indica edición
  sin anuncios del apartado. `observed` señala la lectura de los CVE
  enumerados. El monitor no puede detectar una omisión en el primer sumario
  que recibe. Un fallo o la desaparición de un CVE conocido conserva la
  versión anterior y abre `incomplete_revision`. Comprobar `verified_at_by_day`
  por separado de `checked_at`. Ante un error persistente revisar la fecha
  pendiente, que bloquea el avance del trabajo. Un fallo de integridad local
  requiere recuperar el original por huella y cotejarlo.
* El inventario `<ledger>.json` enlaza cada día con sus originales y, en
  revisiones, con `previous_ledger`. `pending_pin` identifica un borrador
  incompleto. Los eventos informan de candidatas de titularidad por NIF
  (`ownership_candidate`), menciones fiscales sin relación acreditada
  (`unresolved_identifier_match`), revisiones y cambios de versión.
  `no_supported_identifier` y `unsupported` dejan la relación sin resolver.
* Las sustituciones se contrastan con `watch` y candidatas de días anteriores
  del mismo inventario, hasta 40 antecedentes. `watch_truncated` exige acotar
  la selección. `replacement_candidate` solo propone excluir un anuncio
  concreto tras cotejar los roles, el diario, la fecha y el párrafo expreso.
  Una denominación nunca sirve para transferir identidad. Revisar a mano
  `revision_review`, homónimos, sucesiones y otros formatos de rectificación.

### Revisión antes de servir

Cuando `run --apply` devuelve `proposal_sha256`, el archivo inmutable
`<proposal_sha256>.review.json` es un borrador para el
[compilador de grupos](expediente-mcp.md). `plan` puede calcular la huella
sin escribir el archivo. `ambiguous_proposal` obliga a revisar versiones,
duplicados o volumen. Una propuesta puede contener solo exclusiones. Nunca
usar una selección parcial para sustituir automáticamente el catálogo.

Cotejar originales y párrafos, integrar las decisiones aceptadas en una copia
de la revisión anterior y generar un catálogo nuevo con
`python -m procurement.company_groups "$ARCHIVO_XML" "$REVISION_JSON" "$CATALOGO_NUEVO"`.
El lector requiere aprobación y configuración explícita de la ruta y la
huella. Conservar la versión previa para revertir. Ninguna declaración
acredita por sí misma la inscripción, la vigencia actual ni la transferencia
de contratos o ayudas.

## Programación y avisos persistentes

El operador programado reutiliza los trabajos anteriores. Configurar un fichero por
ámbito y un directorio de estado nuevo, separado del operador manual. Ejemplo
de auditoría local sin escritura en la fuente ni llamadas a su portal.

```json
{
  "job": {"source":"bdns","impact_region":77,"start":"2025-01-01","end":"2025-01-07","warning_hours":48},
  "interval_minutes": 60,
  "deadline_minutes": 90,
  "apply": false
}
```

Definir un intervalo de al menos cinco minutos y un plazo mayor, hasta 44640
minutos. Incluir margen para la duración del proceso y el redondeo del temporizador.
Cambiar cualquier campo requiere un estado nuevo. Drenar la cola anterior con
su configuración original antes de retirar ese trabajo.

```sh
export PYTHONPATH=tools
umask 077
CFG="$HOME/.config/journalist-mcp/control.json"
STATE="$HOME/.local/state/journalist-mcp/control"
mkdir -p "$STATE"
python -m maintenance_schedule tick "$CFG" --state-dir "$STATE"
python -m maintenance_schedule status "$CFG" --state-dir "$STATE"
python -m maintenance_schedule notify "$CFG" --state-dir "$STATE"
```

* `tick` ejecuta como máximo una vez por intervalo. Guarda el estado del
  operador y sus avisos en una sola sustitución de `schedule.json`. La escritura
  de la fuente es independiente. Tras una interrupción puede repetirse una
  comprobación y hay que contrastar su inventario.
* `status` lee la situación. `notify` supervisa los retrasos incluso durante
  un trabajo largo y encola `missed_run` hasta que se registre otro intento.
  Ejecutar primero `tick` para evitar un aviso inicial por falta de intentos.
  Sin canal no se consume la cola. Si se detienen ambos relojes se detectará
  el retraso al volver. Supervisar desde fuera la máquina y los dos procesos.
* `notify --channel stdout` entrega al flujo local y retira cada mensaje tras
  escribirlo. `--channel webhook` hace POST JSON a `MAINTENANCE_WEBHOOK`
  por HTTPS, sin redirecciones, proxy, credenciales en URL ni parámetros de
  consulta. HTTP solo para pruebas en 127.0.0.1 o ::1. Token Bearer opcional
  en `MAINTENANCE_WEBHOOK_TOKEN`. El receptor debe persistir antes del 2xx
  y deduplicar por `Idempotency-Key` (campo `id`). Puede recibir repeticiones.
  Se entrega la huella de configuración, fuente, secuencia, hora y eventos
  reducidos. Consultar el estado privado para conocer el alcance.
* Máximo ocho mensajes por intento, en orden. Ante fallo se conserva el primero
  con espera exponencial de 1 a 60 minutos. A partir de 254 mensajes se frenan
  las ejecuciones, reservando espacio para transiciones. Revisar destino,
  permisos y disco, reanudar la entrega y verificar `pending=0`. Código 1
  indica incidencias o cola pendiente, 2 fallo operativo. Supervisar también
  los fallos de entrega por un canal independiente.

### Autorizar renovaciones

Con `apply:true` se ejecutan las acciones de `run --apply`. Para BDNS y
PLACSP añadir dentro de `job` el campo `"renewal":"existing"` para renovar
unidades existentes o `"renewal":"extend"` para incluir además ausencias
dentro del rango explícito. Se rota entre unidades elegibles. Usar un único
escritor por ámbito y evitar solapamiento con otros programas de renovación.

* BDNS requiere `BDNS_WRITE_DSN` para la misma base que el lector. Un día
  por intento y hasta tres páginas por día. Se atienden capturas próximas
  a caducar, caducadas o fallidas. Con 48 horas de preaviso e intervalo de
  una hora caben como máximo 48 días simultáneamente pendientes antes de
  caducar, menos si hay fallos. Dimensionar y escalonar antes de ampliar.
  Ante truncamiento, marcas Last-Modified incompatibles, pérdida de códigos
  conocidos o cambios de día o beneficiario se revierte la renovación y se
  abre `update_failed`. La captura anterior sigue caducando a los siete días.
  Revisar de inmediato posibles retiradas y aplicar el protocolo de supresión
  y purga de BDNS. Sin una versión global publicada es imposible descartar
  toda mezcla de páginas o detectar todas las omisiones en origen.
* PLACSP requiere archivo privado y rol de ingesta en `PROCUREMENT_DATABASE_URL`.
  Un mes por intento, límite de adquisición de 900 segundos. Verificar el
  catálogo antes de descargar es obligatorio. Una ausencia de enlace abre
  `listing_unconfirmed`. El cambio de parser usa replay local verificado.
  Paquetes anuales, agregados, archivos dañados o solo locales y lotes sin
  versión procesada que requieran reparación quedan para revisión manual.
  Prever lectura y verificación de los ZIP de todo el rango en cada auditoría.
  Restringir el rango y la frecuencia según su coste.
* Un fallo de renovación queda asociado a la unidad afectada aunque otra se
  recupere. Si se repara manualmente y queda fuera de rotación, contrastar
  el inventario antes de cerrar el trabajo y abrir un estado nuevo.

### Plantillas opcionales de systemd de usuario

[Unidades](../deployments/systemd/) para una instalación dedicada en
`~/.local/share/journalist-mcp` con dependencias en `.venv`. Preparar antes
el estado 0700 y la configuración del ejemplo. Reservar ficheros privados
0600 en `~/.config/journalist-mcp/` con variables de la fuente en
`control.worker.env` y únicamente el canal y destino en `control.notify.env`.
Por defecto los avisos van al diario local. Para envío remoto establecer
`MAINTENANCE_CHANNEL=webhook` y las variables anteriores en el segundo fichero.
Proteger el diario del operador. Comprobar que el gestor de usuario está
disponible durante todo el periodo requerido.

```sh
mkdir -p ~/.config/systemd/user
cp deployments/systemd/journalist-*@.* ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user start journalist-maintenance@control.service
systemctl --user enable --now journalist-maintenance@control.timer journalist-notify@control.timer
systemctl --user list-timers 'journalist-*@control.timer'
```

El temporizador consulta cada cinco minutos si toca ejecutar y el supervisor
cada minuto. Los límites de proceso son 50 minutos y 110 segundos. Para
detener la programación conservar archivos y estado, dejar terminar cualquier
ejecución en curso y verificar la cola antes de cambiar de configuración.

```sh
systemctl --user disable --now journalist-maintenance@control.timer journalist-notify@control.timer
```
