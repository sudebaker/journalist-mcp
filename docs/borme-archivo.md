# Archivo provincial de actos inscritos BORME-A

Esta CLI de operador separa la adquisición de la investigación. El archivo se alimenta exclusivamente del BOE. El [índice JSON de pruebas](borme-indice-local.md) conserva su etiqueta local y no es una entrada de esta CLI.

## Preparación

Usar una base PostgreSQL dedicada, un propietario sin privilegios de administración y un segundo rol de lectura sin herencias de escritura. Retirar los permisos públicos de conexión en la base nueva, conceder conexión al lector y configurar sus transacciones de solo lectura. No reutilizar el propietario ni las credenciales de contratación. El comando de migración crea el esquema `borme`, índices y permisos SELECT para el lector indicado. Verificar sus privilegios efectivos, especialmente si hereda otros roles.

Instalar las dependencias de `deployments/requirements.txt`. Desde la raíz del proyecto, establecer `PYTHONPATH=tools`. Inyectar `BORME_WRITE_DSN` únicamente al migrar o importar y `BORME_READ_DSN` al consultar. Configurar `BORME_ARCHIVE` como ruta absoluta privada fuera de Git, en un sistema de archivos local con enlaces duros. Los comandos de archivo y lectura de originales necesitan acceso a ese directorio. No pasar credenciales como argumentos.

Ejemplo de operación en una provincia y periodo de prueba

```sh
export PYTHONPATH=tools
python -m borme_search.archive migrate borme_reader
python -m borme_search.archive backfill 09 2025-01-01 2025-01-04
python -m borme_search.archive backfill 09 2025-01-01 2025-01-04 --offline
python -m borme_search.archive coverage 09 2025-01-01 2025-01-04
python -m borme_search.archive find 09 2025-01-01 2025-01-04 "Empresa ficticia SL"
python -m borme_search.archive notice "$CVE" "$NUMERO" "$SHA256"
```

Los intervalos son inclusivos, hasta 366 días pasados. La provincia es la de publicación registral. No inferirla del NUTS de ejecución. La búsqueda devuelve hasta 20 referencias de la versión activa por nombre normalizado completo. Si aparece `truncated`, acotar fechas. Las denominaciones homónimas permanecen separadas. Cada anuncio se identifica por CVE y número, con versiones por SHA y parser. El resultado no confirma identidad fiscal, continuidad ni vigencia.

## Adquisición y reanudación

El [calendario](https://www.boe.es/diario_borme/) y la [API de sumarios](https://www.boe.es/datosabiertos/documentos/APIsumarioBORME.pdf) determinan las fechas y los documentos, incluidos varios diarios el mismo día. Se excluye el índice alfabético 99. Cada XML debe coincidir con su fecha y CVE, y sus URL de XML y PDF con las del sumario oficial. El PDF firmado se referencia para cotejo. No se descarga ni se comprueba su firma.

- `no_issue` requiere un día sin publicación en el calendario. Un HTTP 404 o un calendario ambiguo produce fallo.
- `no_document` indica edición sin documento A para la provincia. `indexed` exige procesar todos los documentos correspondientes de esa fecha.
- `failed` y `pending` dejan cobertura parcial. Un día fallido no se incluye en los resultados aunque se hayan podido guardar algunos documentos. `requested_days_accounted` solo describe las fechas solicitadas bajo la versión del parser. La cobertura es la registrada en PostgreSQL y no sustituye una comprobación posterior del disco.

Solo se admite un escritor mediante bloqueo de sesión PostgreSQL. Se usa una solicitud simultánea, al menos 750 ms entre inicios, hasta tres intentos en errores transitorios, tiempos de conexión y lectura de 5 y 12 segundos, control de duración durante la lectura y 8 MiB por recurso. No se siguen redirecciones. El progreso registra cada 15 días las solicitudes y los XML analizados. Un intervalo con fallos termina con código 2.

Los originales se publican por SHA-256 en archivos privados antes de indexar. Cada documento y sus cabeceras se confirman en una transacción. El manifiesto diario se publica después. Repetir el intervalo verifica las huellas y omite descargar y analizar días válidos. Si el proceso se interrumpe tras registrar un XML, la siguiente ejecución reutiliza ese archivo. Una interrupción previa a confirmar la fila de archivo puede dejar un fichero sin referencia y requerir repetir la petición. `--offline` prohíbe la red. Un archivo con huella incorrecta requiere revisión y recuperación desde una copia íntegra. Para contrastar una corrección de origen o una respuesta inválida archivada, `--refresh-day` fuerza una nueva consulta de un único día. Las versiones previas, errores y manifiestos sustituidos se conservan. Al cambiar las reglas de extracción se debe incrementar VERSION.

Respaldar juntos la base y el directorio con la adquisición detenida. No purgar archivos por fecha. Restringir el acceso a cabeceras y originales, que pueden contener datos personales. No se indexan los párrafos de actos ni se enlazan personas.

## Consulta sin red

`find` proporciona la fecha, CVE, número, versión SHA y enlaces públicos. `notice` valida las huellas de XML y sumario, contrasta el enlace y recupera solo el anuncio exacto. Mantener el número de párrafo al citar los actos.

## Activación explícita del MCP

Inyectar en el entorno de un servidor aislado del perfil `procurement-research` los valores siguientes. Mantener los secretos fuera de Git y de los argumentos. No entregar al servidor la identidad de adquisición.

- `BORME_READ_DSN` identifica el rol lector con SELECT. El adaptador exige una transacción de solo lectura y rechaza roles con permisos de escritura sobre tablas del esquema.
- `BORME_ARCHIVE` es la ruta absoluta del archivo privado del mismo usuario. Exponer únicamente el directorio de originales mediante un montaje de solo lectura o `ReadOnlyPaths=` en systemd. Mantener fuera del montaje los archivos de credenciales. El adaptador abre los originales solo para lectura.
- `BORME_DEFAULT_PROVINCE` permite fijar el código registral de dos cifras cuando el cliente omite `borme_province`. Sin provincia por defecto, indicar el código en la llamada.

Al configurar el archivo, `borme_search` y `procurement_company_dossier` usan la sección A provincial local. El ejecutor excluye `BORME_WRITE_DSN` y solo pasa el lector a estas herramientas. El expediente reenvía el lector únicamente a la búsqueda local. No se registran herramientas nuevas. La consulta de BDNS en el expediente sigue siendo independiente y puede usar red.

Ejemplo de argumentos de `borme_search`

```json
{"target":"Empresa Ficticia SL","borme_province":"09","borme_mode":"archive"}
```

Sin fechas se toma el año natural del último día registrado de la provincia, aunque esté incompleto. Para otro año o intervalo de hasta 366 días usar `date_from` y `date_to` en la búsqueda o `borme_from` y `borme_to` en el expediente. La muestra local contiene hasta cinco anuncios, con truncamiento explícito. `not_found_in_scope` solo procede con todos los días contabilizados. `inconclusive` o `no_indexed_scope` con recuento nulo no prueban ausencia. Una conexión fallida o una huella inválida da error de fuente y conserva el resto del expediente. La cobertura se refiere al manifiesto procesado. Se comprueban en disco los documentos de los candidatos devueltos.

No hay salto automático a Internet. Para una consulta nacional independiente usar `borme_mode=online` con 1–3 días y sin provincia. La ejecución directa explícita tiene un techo de 20 segundos y el expediente mantiene 9 para BORME dentro de sus 23 segundos totales. Sin configuración ni argumentos nuevos sigue vigente el comportamiento previo. Para desactivar el archivo retirar las tres variables de la instancia.

### Validación aislada

Con las dependencias instaladas y el intérprete de prueba en PATH, ejecutar `go build -o /tmp/mcp-borme ./cmd/server` y `python tests/procurement/borme_archive_mcp_smoke.py /tmp/mcp-borme`. Esta prueba sustituye el almacenamiento por dos anuncios ficticios homónimos y simula las otras fuentes. Verifica autenticación, búsqueda y cronología sin consultar servicios externos.

## Operación incremental por fecha de publicación

El intervalo obligatorio comprende de 1 a 366 días ya cerrados en Europe/Madrid.
Se puede cruzar el 31 de diciembre. Para intervalos mayores, elegir bloques
explícitos. No hay calendario de ejecución automática ni ampliación por defecto.

Ejemplo de planificación de un intervalo ficticio de fin de año. Sustituir
provincia, fechas y presupuesto por los aprobados antes de ejecutar la escritura.

```sh
export PYTHONPATH=tools
python -m borme_search.archive coverage 09 2024-12-30 2025-01-04
python -m borme_search.archive plan 09 2024-12-30 2025-01-04 --max-days 2
python -m borme_search.archive update 09 2024-12-30 2025-01-04 --max-days 2
```

1. Con el lector, consultar `coverage` y `plan`. Ambos cuentan los documentos
   y anuncios activos en PostgreSQL. El plan detalla las primeras fechas
   pendientes o fallidas en orden cronológico (`selected`), las aplazadas
   (`deferred`) y las ya contabilizadas (`reusable_days`). Es una previsión
   de días, no de bytes ni de peticiones. Un día puede tener varios diarios.
2. Con el escritor, `update` recalcula el plan bajo el bloqueo de sesión.
   El máximo es de 31 fechas de trabajo por defecto, configurable de 1 a 366.
   Solo procesa las seleccionadas. No abre ni verifica los archivos de días
   ya contabilizados. Para verificar sus huellas usar `backfill --offline`.
   Para recuperar un XML guardado sin indexar se puede usar `update --offline`
   con el directorio privado ya creado. Faltantes sin red dejan un fallo.
3. Conservar la salida JSON de la ejecución en un lugar privado. Incluye
   transiciones por fecha, solicitudes, XML analizados y el plan restante.
   Los diagnósticos van a stderr. El código 0 indica intervalo contabilizado,
   2 indica fallos en el intervalo y 3 indica pendientes sin fallos. No repetir
   en bucle ante errores. Acotar el intervalo si una fecha bloquea el lote.
   Consultar `borme.errors` con el propietario para conocer el motivo.
4. Un calendario guardado antes de cerrar el día solicitado se renueva al
   necesitar ese día. No se revalida automáticamente lo ya contabilizado.
   Para cotejar una corrección usar un solo día, por ejemplo
   `python -m borme_search.archive backfill 09 2025-01-03 2025-01-03 --refresh-day`.
   Si falla, `refresh_day_required` exige repetir esa revalidación expresa.
   La caché antigua no resuelve el fallo. Se conservan manifiestos anteriores,
   errores, originales y versiones por huella. `notice` admite la versión
   concreta con su SHA. No se necesita una migración nueva.

Los rangos de `find` y cobertura corresponden a publicación. En `notice`,
`registrations` identifica cada párrafo desde cero, hoja, número de inscripción
(I/A) y fecha registral si es inequívoca. I/A no expresa tomo ni folio. La
inscripción puede ser del año anterior. No se infiere la fecha del acuerdo
ni se incorpora el año anterior al archivo.

### Diferencia con PLACSP

En contratación, revisar `procurement_coverage` por canal y paquete publicado.
Elegir los meses faltantes de forma explícita con el backfill de contratación
existente. El proceso de adquisición de PLACSP descarga el paquete antes de
determinar si el lote ya estaba procesado. No ofrece la misma omisión de
descargas que este plan BORME. Las fechas de adjudicación se filtran aparte
y no se deducen de la publicación. Doce paquetes procesados no garantizan
un censo de adjudicaciones. No sumar observaciones de canales solapados.
