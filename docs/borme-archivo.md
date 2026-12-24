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

`find` proporciona la fecha, CVE, número, versión SHA y enlaces públicos. `notice` valida las huellas de XML y sumario, contrasta el enlace y recupera solo el anuncio exacto. Mantener el número de párrafo al citar los actos. El acceso al disco queda en la CLI. El MCP y el chat siguen usando sus rutas anteriores. Para integrarlos hace falta una identidad de lectura del archivo, una selección explícita de provincia y periodo, y trasladar la cobertura y referencias al texto MCP sin ampliar automáticamente una consulta provincial a nacional.
