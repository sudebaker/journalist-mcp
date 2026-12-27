# Convenios administrativos y encomiendas · Cataluña

Origen de los datos: Generalitat de Catalunya, Direcció General de Relacions Institucionals i amb el Parlament. [Registro exh2-diuf](https://analisi.transparenciacatalunya.cat/d/exh2-diuf), [diccionario](https://analisi.transparenciacatalunya.cat/api/views/exh2-diuf.json) y [condiciones de reutilización](https://web.gencat.cat/ca/avis-legal). Consulta de validación del 27/12/2026. Citar la fuente y source_updated de cada fila, conservar el sentido de los campos y sus metadatos. La publicación se declara diaria. El archivo local solo se actualiza por orden del operador.

## Alcance

La selección es institucional y por número definitivo previamente revisado. Se admiten secciones 5, 9, 11 y 12. La sección 9 mezcla convenios y encomiendas. La 12 incluye títulos de encargo a medio propio. Conservar la denominación publicada y revisar el PDF antes de calificar jurídicamente el instrumento. Un relacionado o un anexo no acredita por sí solo prórroga, sustitución o cambio de importe. El ejercicio del número puede diferir del año de firma.

Antes de admitir cada número comprobar que título, firmantes y enlaces son institucionales y no tienen datos personales innecesarios. No hay anonimización automática. Quedan fuera las secciones privadas, el perfilado de personas y el emparejamiento fiscal. Se omiten el objeto libre, otros firmantes y las cláusulas de texto libre. Los códigos AOC se conservan como campo publicado, sin asignarlos a nombres por posición. Ningún enlace recibido se visita automáticamente.

## Admisión y consulta

Desde la raíz, con las dependencias del repositorio y un directorio restringido nuevo:

```sh
export PYTHONPATH="$PWD/tools"
umask 077
dir=$(mktemp -d)
export AGREEMENTS_ARCHIVE="$dir/registro.db"
python3 -m administrative_agreements.ingest "$AGREEMENTS_ARCHIVE" 2025/12/0001
```

Cada ejecución reutiliza una edición íntegra si la hay. Para revisar el original añadir `--refresh`. Una petición HTTPS fija a Socrata por número, sin redirecciones, con un máximo de dos filas para detectar ambigüedad y 64 KiB. Se exige exactamente una fila. No se combinan páginas. Los originales son las respuestas JSON exactas de la proyección, con SHA-256, identificador y versión Socrata. Los PDF se referencian y no se archivan en este módulo.

El archivo SQLite independiente reutiliza las tablas de originales, ediciones y comprobaciones de ejecución presupuestaria. Cada revisión se incorpora en una transacción. No eliminar la edición anterior por error, resultado vacío, identidad distinta, revisión contradictoria o pérdida de desglose o documentos. Revisar estos casos manualmente. El original de una revisión fallida no se incorpora al índice. Conservar el acceso privado al archivo y suspender su exposición ante una retirada confirmada hasta revisar la conservación aplicable. La conciliación usa decimales. sum_minus_total compara las tres aportaciones previstas con el total publicado. null significa desglose insuficiente. No interpretar un cero declarado como ausencia de contraprestaciones o ejecución.

Habilitar explícitamente el grupo `agreement-research` en la instancia aislada y montar el archivo de lectura en AGREEMENTS_ARCHIVE. El cliente no controla la ubicación ni inicia descargas. La herramienta `administrative_agreements` acepta:

- `{"year":2025,"section":"12","limit":3}` para consultar la muestra por fecha de firma. Paginación por fecha y número. Mantener el mismo archivo durante el recorrido, sin actualizaciones concurrentes entre páginas.
- `{"number":"2025/12/0001"}` para recuperar la ficha con URL de reproducción, documentos y hash. La reproducción remota puede reflejar una versión posterior.

local_matches solo cuenta inscripciones admitidas. partial es el alcance normal. empty_page no equivale a not_in_sample. acquisition_failed, integrity_error y unavailable indican fallos distintos. last_good advierte de una comprobación fallida posterior. Las fechas de firma, final previsto, actualización remota, admisión y chequeo son independientes. No inferir vigencia actual ni sumar adendas y convenios. Las aportaciones previstas no son pagos.

## Comprobación reproducible

El ensayo local incluyó cinco números de 2025 de las secciones 5, 9 y 12, elegidos para cubrir convenio, encomienda, encargo a medio propio, adenda y un anexo. Fuentes públicas de contraste:

- [2025/12/0001](https://documents.dadesobertes.gencat.cat/convenis/docs/2025/2025_12_0001/2025_12_0001_0.pdf). Comparar el total de la p. 4 con el máximo con IVA de la p. 6. Difieren en un céntimo. La comprobación del PDF fue manual, no se programó una excepción en el adaptador.
- [2025/5/0003](https://documents.dadesobertes.gencat.cat/convenis/docs/2025/2025_5_0003/2025_5_0003_0.pdf#page=7) y [2025/5/0015](https://documents.dadesobertes.gencat.cat/convenis/docs/2025/2025_5_0015/2025_5_0015_0.pdf#page=3). Conservar las relaciones como referencias sin acumular las partidas.
- 2025/12/0002 y 2025/9/0001 verifican que el título importa incluso en una misma sección. No se presupone que una búsqueda por título cubra todas las inscripciones.

Pruebas offline en tests/common/test_agreements.py y tests/tools/test_official_sources_mcp.py. Sin carga histórica, sincronización programada, correspondencia automática con BOE o cruce con expedientes de contratación.
