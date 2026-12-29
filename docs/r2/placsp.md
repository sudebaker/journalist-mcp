# R2 · PLACSP por canal y periodo de publicación

29/12/2026 · [Plan de retorno](../retorno-plan.md) · MCP c78dfc0 · [72 paquetes y sus evidencias](placsp.csv) · [Consulta de contraste](placsp.sql)

**Adquisición histórica acreditada para 50 paquetes. Protección de la renovación mensual verificada en ambos canales en pruebas aisladas.** La [corrección de R2](#protección-de-la-renovación-mensual) conserva la última referencia válida ante pérdidas de observaciones y reaparición de versiones superadas. La [admisión anual unificada](#admisión-anual-unificada) conserva el original y permite volver a admitirlo en ambos canales. La [revisión de una rectificación](#revisión-de-una-rectificación-anual) permite ensayar la candidata por separado. Sigue pendiente acreditar la continuidad real por periodo. Los fallos del ensayo inicial se reprodujeron con datos sintéticos, sin atribuirlos al editor.

## Qué se pudo adquirir

Se repitió la [lectura de los directorios de Hacienda](../r1/historicos.md#publicación-de-placsp). Los 39 enlaces de [perfiles](https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/LicitacionesContratante.aspx) y los 33 de [menores](https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/ContratosMenores.aspx) coincidieron exactamente con [R1](../r1/placsp.csv) y con las URL generadas por el [catálogo](../../tools/procurement/catalog.py). Se excluyeron plataformas agregadas.

| Canal | Paquetes publicados | Procesados en ensayo | Observaciones de esos lotes | Con control registrado |
|---|---|---:|---:|---:|
| Perfiles 643 | Anuales 2012–2026 | 1/15, año 2024 | 650.795 | 0/1 |
| Menores 1143 | Anuales 2018–2026 | 1/9, año 2024 | 554.028 | 1/1 |
| Perfiles 643 | Mensuales 2025 | 12/12 | 699.638 | 0/12 |
| Menores 1143 | Mensuales 2025 | 12/12 | 569.698 | 0/12 |
| Perfiles 643 | Mensuales 2026 | 12/12 | 724.875 | 12/12 |
| Menores 1143 | Mensuales 2026 | 12/12 | 564.641 | 12/12 |

El periodo corresponde al paquete de publicación o actualización. Las observaciones pueden incluir versiones de un expediente. No representan adjudicaciones únicas. Diciembre de 2026 y el año 2026 seguían abiertos. Los 22 anuales sin adquisición acreditada son 2012–2023 en perfiles, 2018–2023 en menores y 2025–2026 en ambos. Los cuatro últimos se solapan con meses ya procesados. No sumarlos ni inferir la equivalencia del anual con la unión de los meses. Para 2024 solo se acredita la vía anual.

## Trazabilidad y límites

Se contrastó el [registro de ensayos](placsp.sql) en lectura con el calendario por canal, periodo y URL exacta. Para repetirlo, ejecutar el SQL con un lector autorizado mediante `psql -X -q --csv -v ON_ERROR_STOP=1 -f docs/r2/placsp.sql`. Conservar cada versión y distinguir los lotes oficiales procesados de los fallidos. En este corte hay una única versión procesada por paquete acreditado.

- El CSV conserva el SHA-256 y tamaño del ZIP, versión de análisis 3, lote, recuento y una referencia por lote con miembro Atom, ordinal desde 1 y huella de contenido de la observación. Es la primera por nombre de miembro y posición. Se verificaron 50 localizadores y las huellas consignadas en el ensayo, sin volver a calcular los hashes sobre los originales ni recontar todas las filas.
- La admisión indica cuándo se registró el lote. El último control procede de `package_check`. Los 25 controles apuntan al lote correspondiente y son descargas iniciales. Ninguno acredita revalidación posterior. En los otros 25 la fecha de control queda vacía. En los 22 sin lote se dejan vacíos también los campos de adquisición. No se asigna un cero a los datos desconocidos.
- En perfiles 2024, el [ensayo previo](../r1/adquisicion.md#comprobaciones-que-cambian-la-decisión) superó el límite ordinario de expansión y se admitió mediante recibo como lote 54. [La admisión anual](../../tools/procurement/annual.py) verifica el recibo y la huella sin generar un control remoto. Menores 2024, lote 53, sí tiene una descarga registrada.
- Las cuatro solicitudes HEAD a 2024 y enero de 2025, una por frecuencia y canal, terminaron con conexión reiniciada. No se pudo cotejar tamaño o fecha actual del editor. No se descargaron cuerpos ZIP ni se renovó la vigencia de ningún paquete.
- Se preservan localizadores y metadatos técnicos sin nombres de personas, expedientes, credenciales ni rutas privadas. La licencia, retirada y plazo de conservación de originales siguen por verificar. Las copias temporales de prueba se descartaron. No se amplió la retención del archivo.

## Ensayo inicial antes de la corrección

Se usaron PostgreSQL 16 desechable y un servidor HTTP local con dos páginas Atom sintéticas. El [ensayo inicial en af38896](https://github.com/sudebaker/journalist-mcp/blob/af38896/tests/procurement/placsp_continuity_smoke.py) ejecutó cada caso en ambos canales.

| Prueba | Resultado en perfiles y menores |
|---|---|
| Anual 2024 con recibo, repetición y recibo de otro ZIP para el mismo año | La repetición reutiliza el lote. El conflicto se rechaza y conserva el original. Falta acreditar cómo admitir una rectificación anual legítima. |
| Mensual de enero de 2025, HTTP 200 con ZIP truncado | Se conserva la huella anterior, aparece refresh_failed y se resuelve al recibir la edición corregida con ambas páginas. |
| HTTP 200 con ZIP íntegro que solo contiene la primera página | Procesado, cambia la referencia sin alerta. El lote anterior permanece registrado. No hay señal explícita de baja. |
| Tras restaurar ambas páginas, se mezcla una página anterior con otra corregida | Procesado, cambia la referencia sin alerta incluso con igual número de páginas. Comparar solo cantidades sería insuficiente. |

El [lector de ZIP](../../tools/procurement/archive.py) valida estructura y analiza los miembros presentes. La [ingesta](../../tools/procurement/storage.py) registra la validación junto con el lote. La [selección de referencia](../../tools/procurement/refresh.py) usa el último control satisfactorio. El [operador](../../tools/maintenance.py) observa el cambio de huella sin distinguir la pérdida o regresión de una página. No se demostró borrado físico de registros.

Con las dependencias del proyecto y `PROCUREMENT_TEST_DATABASE_URL` apuntando a una base desechable vacía terminada en `_test`, ejecutar cada comando en una base nueva.

```bash
PYTHONPATH=tools python -m pytest -q -rs --tb=short tests/procurement/test_{acquisition,annual,backfill,refresh,inventory,postgres,query,maintenance,maintenance_schedule,session_headers,temporal}.py
PYTHONPATH=tools python tests/procurement/placsp_continuity_smoke.py
```

En af38896 la primera selección superó 54 pruebas y 12 subpruebas. El ensayo adicional devolvió código 1 por los cuatro casos de pérdida o mezcla silenciosa.

## Lectura MCP aislada

Se copiaron únicamente los metadatos de los 50 lotes a otra base temporal y se concedió al lector de prueba solo lectura de procurement.batch. Con el [servidor MCP de prueba](../../tests/procurement/dossier_mcp_smoke.py) y el grupo procurement-research se comprobó el rechazo sin credencial (401). Con credencial temporal se consultó [procurement_coverage](../../tools/procurement_coverage/tool.yaml) con limit 1 por canal.

- Para 2024 recomienda el anual. Para 2025 y 2026 recomienda los doce meses de cada año, incluso al mostrar una sola fila. Se cotejó la huella de la primera fila de cada respuesta positiva.
- Enero de 2024 devuelve cero lotes mensuales pese al anual disponible. Enero de 2025 y diciembre de 2026 devuelven un lote cada uno. Se mantuvo coverage_status en unknown.
- Las dos solicitudes que combinaron 2025 y 2025-01 se rechazaron con INVALID_ARGUMENTS. La prueba cubre la consulta de metadatos. No acredita lectura de expedientes ni permisos individuales del periodista.

## Protección de la renovación mensual

29/12/2026 · Revisión sobre af38896 · Perfiles 643 y menores 1143

La [ingesta oficial mensual](../../tools/procurement/storage.py) compara el lote candidato con la última referencia procesada del mismo canal, periodo y URL antes de confirmar la transacción. La comprobación se aplica incluso si el ZIP recibido ya se procesó en el pasado. Una huella idéntica a la vigente permite reutilizar el análisis. El [control de continuidad](../../tools/procurement/refresh.py) usa identificador Atom y huella de contenido, independientemente de las páginas y su orden.

- `PACKAGE_INCOMPLETE` indica una renovación vacía o la pérdida de una versión sin sustitución admisible. Tras descontar las versiones idénticas se emparejan las restantes por identificador, de más reciente a más antigua. La sustitución exige fechas comparables y no puede retroceder. Una baja Atom explícita con fecha válida puede sustituir la publicación. Un identificador nuevo no compensa la desaparición de otro.
- `PACKAGE_REVERTED` indica que reaparece una versión ya superada de ese mismo paquete. La comprobación alcanza correcciones con igual fecha y distingue los lotes oficiales aceptados de los intentos fallidos. Una reversión legítima a contenido antiguo requiere revisión.
- El [operador mensual](../../tools/procurement/backfill.py) registra el intento fallido. El ZIP candidato puede quedar archivado por huella. Sus nuevas filas no se publican y se mantienen el lote, SHA-256, ETag y fecha de control de la última edición válida. La reproducción local no actualiza la comprobación remota ni resuelve la alerta.

### Verificación posterior

En dos bases PostgreSQL 16 desechables independientes, con HTTP local y sin contactar con PLACSP, ejecutar los siguientes comandos desde la raíz con `PROCUREMENT_TEST_DATABASE_URL` apuntando en cada caso a una base nueva terminada en `_test`.

```bash
PYTHONPATH=tools python tests/procurement/placsp_continuity_smoke.py
PYTHONPATH=tools python -m pytest -q -rs --tb=short tests/procurement/test_{acquisition,annual,backfill,refresh,inventory,postgres,query,maintenance,maintenance_schedule,session_headers,temporal,pagination,analytics,download_diagnostics}.py
```

El [ensayo actualizado](../../tests/procurement/placsp_continuity_smoke.py) terminó con código 0 en ambos canales. La selección ampliada superó 82 pruebas y 44 subpruebas, incluido el mismo ensayo mensual. No sumar los dos recuentos.

| Caso por canal | Resultado observado |
|---|---|
| Primera respuesta vacía, ZIP truncado y posterior corrección | Sin referencia inicial vacía. Se mantiene la edición anterior ante truncamiento y se admite la corrección coherente. |
| Página omitida, sustitución por otro identificador, fecha anterior, ZIP antiguo completo y página antigua mezclada | Rechazo consecutivo sin cambiar la referencia ni publicar filas de lotes fallidos. Una sola apertura de refresh_failed. |
| Reproducción sin red y posterior edición completa reordenada con un alta | La reproducción usa la referencia anterior y mantiene la alerta. La renovación completa actualiza la referencia y resuelve la alerta. La revalidación 304 no duplica el aviso. |
| Baja Atom explícita posterior | Admitida con el resto de la edición en una sola página. |
| [Mantenimiento con renovación activa](../../tests/procurement/test_refresh.py) | Dos intentos incompletos mantienen refresh_failed y update_failed sin duplicar avisos. Ambas incidencias se resuelven cuando se recibe la edición coherente. |

**Límite.** El control protege las observaciones conocidas. Sin inventario independiente del editor no detecta filas nunca observadas ni toda mezcla de versiones inéditas. Tampoco acredita que una primera edición no vacía sea exhaustiva. No se revalidaron archivos reales ni se modificó la vía anual.

## Rectificaciones anuales

29/12/2026 · Diagnóstico previo sobre 53d2713 · Perfiles 643 y menores 1143

**El original se conservó en los cuatro casos. La readmisión del original falló en los cuatro después de la descarga directa de la rectificación.** La [prueba inicial de rectificaciones](https://github.com/sudebaker/journalist-mcp/blob/f737f04/tests/procurement/placsp_annual_smoke.py) distingue conservación del ZIP, consulta de la evidencia, selección de referencia y repetición de la admisión.

Se usó un paquete sintético de 2024 por canal con una sola fila Atom. La segunda edición conservó el identificador, miembro y ordinal. Cambiaron la fecha de actualización, el importe de 100,10 a 110,00, la huella y el ETag. Ambas ediciones superaron la comprobación de recibo y la validación del ZIP. Se retiró la copia de entrada del primer ZIP tras archivarlo. El ensayo guardó aparte el recibo original y su huella, necesarios para volver a admitirlo.

### Resultado por vía

1. **[Admisión con recibo](../../tools/procurement/annual.py).** Dos intentos con la segunda edición devolvieron `conflicting annual history`. El archivo de originales no recibió el segundo ZIP. La referencia permaneció intacta y la segunda versión no apareció en MCP. La readmisión desde el ZIP archivado y el recibo devolvió `already_processed` con el mismo lote.
2. **[Descarga directa](../../tools/procurement/__main__.py) con `ingest --download`.** Un servidor HTTP local entregó el mismo segundo ZIP. La orden terminó con código 0 y agregó otro lote oficial. La [ingesta común](../../tools/procurement/storage.py) aplica la protección de continuidad a los meses y aquí no ejecuta la comprobación anual de conflictos. Ambas versiones resultaron consultables por huella. No se añadió un control remoto en `package_check`.
3. **Repetición tras la descarga directa.** Al existir dos huellas oficiales procesadas para un mismo canal y año, la comprobación anual encontró una huella distinta de la original y rechazó la readmisión del primer ZIP. Se pudo seguir leyendo y citando el original.

La [selección de referencia](../../tools/procurement/refresh.py) prioriza el último control satisfactorio. Si no hay ninguno, utiliza el lote procesado más reciente. Se ensayaron los dos estados en ambos canales. En el [registro histórico de 2024](placsp.csv) perfiles figura sin control y menores con descarga registrada.

| Canal | Control previo simulado del original | Referencia tras descarga directa | ZIP y cita originales | Readmisión del original |
|---|---|---|---|---|
| Perfiles | Ninguno | Rectificación | Intactos | Conflicto |
| Perfiles | Descarga | Original | Intactos | Conflicto |
| Menores | Ninguno | Rectificación | Intactos | Conflicto |
| Menores | Descarga | Original | Intactos | Conflicto |

Se compararon los bytes y el SHA-256 del archivo, la huella del recibo y la respuesta completa de [procurement_evidence](../../tools/procurement_evidence/tool.yaml) para la versión original, incluido `first.atom` en la posición 1. El [servidor MCP aislado](../../tests/procurement/dossier_mcp_smoke.py) rechazó la petición sin credencial con HTTP 401. Con credencial temporal y límite de una fila, enero de 2024 no devolvió la evidencia anual. No se consultaron expedientes reales ni se atribuye al editor una rectificación concreta.

### Reproducción del contraste anual

Compilar el servidor con `go build -o /tmp/jm-r2-server ./cmd/server`. Ejecutar cada variante en una base PostgreSQL 16 desechable distinta, vacía, con nombre terminado en `_test` y el [esquema de contratación](../../tools/procurement/schema.sql) inicializado. Definir `PROCUREMENT_TEST_DATABASE_URL` con el escritor de prueba y `PROCUREMENT_READ_DATABASE_URL` con un lector de la misma base con uso del esquema y lectura de `procurement.batch` y `procurement.occurrence`. Usar el entorno Python del proyecto también en el PATH del servidor.

```bash
PYTHONPATH=tools python tests/procurement/placsp_annual_smoke.py /tmp/jm-r2-server
# Cambiar ambas conexiones a la segunda base de prueba.
PYTHONPATH=tools python tests/procurement/placsp_annual_smoke.py /tmp/jm-r2-server --prior-check
```

Antes de la corrección, ambas variantes devolvieron código 1 por la discrepancia entre vías. El ensayo de continuidad anterior y la selección de 82 pruebas con 44 subpruebas siguieron pasando. Los ensayos se limitaron a PostgreSQL y HTTP locales. Se descartaron las bases y los originales sintéticos. No se repitieron descargas oficiales ni se modificaron los 50 lotes documentados.

## Admisión anual unificada

29/12/2026 · Corrección sobre f737f04 · Perfiles 643 y menores 1143

La [admisión con recibo](../../tools/procurement/annual.py) y la [descarga directa](../../tools/procurement/__main__.py) aplican el [mismo control](../../tools/procurement/storage.py) a los ZIP oficiales anuales. Tras calcular la huella, ambas adquieren el mismo bloqueo por canal y año antes de almacenar el original. La transacción vuelve a comprobar el historial antes de insertar filas.

- Si ya hay una edición oficial procesada, una nueva huella devuelve `ANNUAL_CONFLICT` antes de archivar o publicar la candidata. El operador recibe el error aunque el servidor haya entregado un ZIP válido con HTTP 200. No se infiere que la rectificación sea falsa. Su aceptación requiere revisión.
- La misma huella y versión de análisis reutilizan el lote con `already_processed`. Se mantienen la selección de referencia y los controles remotos anteriores. La vía con recibo sigue exigiendo el registro de adquisición y su huella de confianza.
- Si una instalación ya presenta dos huellas oficiales procesadas, se permite repetir un lote exacto existente sin crear una edición ni elegir entre ellas. Se bloquean nuevas huellas. No se eliminan versiones históricas ni se resuelve automáticamente cuál debe prevalecer.
- Una operación concurrente sobre el mismo canal y año recibe `PACKAGE_BUSY`. Los paquetes mensuales conservan su propio procedimiento.

### Verificación de la corrección

Repetir las [dos variantes del contraste anual](#reproducción-del-contraste-anual) con el [ensayo actualizado](../../tests/procurement/placsp_annual_smoke.py). El código de salida esperado del ensayo es 0. La orden individual que intenta admitir la rectificación debe devolver 1 con el código de conflicto.

Ambas variantes terminaron con código 0. En las cuatro combinaciones de canal y control previo se rechazó la segunda huella por las dos vías y se mantuvo un único lote procesado. Tras retirar la copia de entrada se readmitió el ZIP archivado con su recibo y se obtuvo el identificador de lote original. Los bytes del ZIP, las huellas, la fecha de control y la cita de MCP autenticada se conservaron. La rectificación no se archivó ni apareció en la consulta. Enero de 2024 siguió sin devolver la evidencia anual.

La [prueba con descarga directa inicial](../../tests/procurement/test_refresh.py) verificó también la concurrencia y la reutilización del lote exacto en un historial con dos huellas. Pasaron 83 pruebas y 46 subpruebas de la selección de regresión indicada en la sección mensual. El ensayo de continuidad mensual también pasó en ambos canales.

**Alcance pendiente.** Se comprobó el rechazo seguro de una segunda huella en aislamiento. No se aprobó ninguna rectificación real. Siguen abiertos la revisión de rectificaciones legítimas, los huecos por periodo y las condiciones de conservación. No se amplía la cobertura histórica declarada.

## Revisión de una rectificación anual

29/12/2026 · MCP d8c53ed · Perfiles 643 y menores 1143

**Se puede admitir y citar la candidata en un índice de ensayo independiente. En el índice que contiene el original sigue sin existir una operación para aprobar su sustitución.** El [recibo](../../tools/procurement/annual.py) vincula los bytes con una adquisición de confianza. Por sí solo no demuestra que el editor haya rectificado un dato ni qué versión debe prevalecer. El [control de historial](../../tools/procurement/storage.py) devuelve `ANNUAL_CONFLICT` ante una huella nueva aunque el recibo sea válido.

### Procedimiento verificado en aislamiento

1. Fijar la referencia admitida por canal, año, URL, ZIP, recibo y versión de análisis. Recuperar la cita del registro original por identificador Atom y huella de contenido. Mantener el índice original sin cambios.
2. Verificar por separado el recibo de la candidata, su huella de confianza, tamaño, URL del mismo canal y periodo, estructura ZIP y contenido Atom. Conservar ambos recibos fuera del archivo de ZIP y los dos originales bajo sus respectivas huellas.
3. Contrastar el cambio con el motivo de la rectificación. En el [ensayo](../../tests/procurement/placsp_annual_review_smoke.py) se simuló la corrección del importe de adjudicación del lote 1 de 100,10 a 110,00 EUR sin impuestos. Se comprobó la actualización del 21 al 22 de diciembre de 2024 y la igualdad del resto de los campos normalizados. Solo había una fila por edición. Para una edición real queda por comprobar el conjunto de altas, cambios y posibles omisiones frente a la evidencia del editor.
4. Admitir la candidata únicamente en una base desechable de revisión mediante el operador anual existente. Es la primera edición de ese índice. No se altera la clave de canal, el año ni el historial original. La prueba no cambia el lector que sirve la edición admitida.
5. Con un lector MCP autenticado por índice, localizar cada versión en su índice y confirmar que no aparece en el otro. Retirar las copias de entrada del ensayo y repetir la admisión desde los ZIP archivados y sus recibos. Verificar que cada repetición recupera su lote y que la referencia y la cita originales permanecen idénticas.

| Resultado de 2024 sintético | Perfiles | Menores |
|---|---|---|
| Segunda huella en el índice original | Rechazada | Rechazada |
| Recibo cruzado o huella de confianza incorrecta | Rechazados | Rechazados |
| Admisión de la candidata en revisión | Procesada | Procesada |
| Consulta MCP positiva y negativa por versión | Verificada | Verificada |
| Readmisión de ambos ZIP desde el archivo | Mismos lotes | Mismos lotes |
| Sustitución de la referencia original | Ninguna | Ninguna |

El [informe sintético](placsp-rectificacion-sintetica.json) conserva juntas las dos procedencias por canal, con las huellas de ZIP, recibo y fila, fechas de adquisición y actualización, URL de catálogo, versión del analizador, miembro y ordinal. Las URL corresponden al catálogo y los bytes son de prueba. No se contactó con PLACSP. El informe no acredita una rectificación real ni aumenta el recuento de paquetes adquiridos.

### Reproducción de la revisión

Usar dos bases PostgreSQL 16 vacías con nombres distintos terminados en `_test`, inicializadas con el [esquema de contratación](../../tools/procurement/schema.sql). Para la primera usar `PROCUREMENT_TEST_DATABASE_URL` y `PROCUREMENT_READ_DATABASE_URL`. Para la segunda usar `REVIEW_TEST_DATABASE_URL` y `REVIEW_READ_DATABASE_URL`. Los lectores de prueba solo necesitan uso del esquema y lectura de `procurement.batch` y `procurement.occurrence`. Ejecutar desde la raíz con las dependencias del proyecto en el entorno y un archivo de salida nuevo.

```bash
go build -o /tmp/jm-r2-server ./cmd/server
PYTHONPATH=tools python tests/procurement/placsp_annual_review_smoke.py /tmp/jm-r2-server --report /tmp/placsp-revision.json
cmp docs/r2/placsp-rectificacion-sintetica.json /tmp/placsp-revision.json
```

Dos ejecuciones con bases nuevas produjeron informes idénticos byte a byte en el mismo entorno. Pasó también el contraste anual con control previo y la selección de 83 pruebas y 46 subpruebas. Se descartaron las bases y los ZIP sintéticos.

**Carencia pendiente de R2.** Antes de aceptar una rectificación real en el mismo índice hace falta poder vincular la evidencia del editor y la decisión revisada con las dos huellas, comprobar que el original sigue siendo la referencia al aceptar y mantener ambas versiones citables. Ninguna de las vías actuales registra esa decisión. La prueba aislada no autoriza sustituir la base ni cambiar permisos.
