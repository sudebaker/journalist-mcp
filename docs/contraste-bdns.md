# Convenios, convocatorias y fiscalización

El identificador común aquí es el código de convocatoria BDNS. Dos documentos
que lo citan comparten una referencia. Esto por sí solo no demuestra que
se haya fiscalizado el convenio, ni identifica una concesión o un pago.
Una coincidencia de nombre, año, programa o cantidad carece de valor como clave.

## Operación

Usar un archivo privado por herramienta. Desde el directorio tools, consultar
primero por número con administrative_agreements o audit_reports. Leer
bdns_references (hasta diez códigos distintos, muestra ordenada) y comprobar
el título o la columna en el original. Para incorporar una ficha pública
revisada al archivo correspondiente ejecutar

    python3 -m common.bdns_contrast ARCHIVO CODIGO

Solo para fichas institucionales revisadas. El operador conserva la respuesta
JSON original en el archivo existente, su SHA-256 y el historial de comprobaciones.
Límite de 256 KiB, origen fijo y sin redirecciones. La consulta MCP solo expone
código, descripción, órgano, recepción y trazabilidad. Repetir reutiliza la
captura. Usar --refresh para revalidar. Un fallo preserva la anterior como
last_good hasta recuperar la fuente. Las dos herramientas mantienen archivos
independientes. Al comparar capturas revisar fechas y hashes.

Consultar con number y bdns_call como texto, sin filtros adicionales.
Cada contraste examina un documento y una ficha. matches cuenta localizadores
(hasta cinco visibles), jamás ayudas. documented_reference requiere cita
y ficha verificada en la captura. unverified_reference conserva la cita.
no_explicit_reference se limita al campo procesado. not_indexed indica
que falta procesarlo. Revisar también el estado del documento de partida.

## Límites y revisión

En Cataluña se lee el título registral, sin interpretar anexos. En el Tribunal
de Cuentas se examinan las primeras 160 páginas físicas del PDF con texto,
solo tablas con CÓDIGO y BDNS en cabecera partida de primera columna, hasta
60 líneas por bloque. Las líneas corresponden a pdftotext -layout. No se
extrapola a otros diseños, OCEX, a la resolución parlamentaria ni a toda la
actividad del órgano. Las capturas tcu-1 se pueden reprocesar con
python3 -m audit_reports.ingest ARCHIVO NUMERO sin refresco y sin red.

Cuando difiera la publicación, el operador debe comprobar el CVE y la
fecha en el original del BOE. Solo entonces puede añadir al comando
--reviewed-publication AAAA-MM-DD con la fecha exacta del BOE.
publication_conflict conserva las dos. dates.published sigue siendo el dato
de la ficha. Las contradicciones en la fecha de decisión bloquean la admisión.
La fecha de recepción BDNS tampoco sustituye a la firma ni al ejercicio.

## Concesión individual acreditada por acuerdo municipal

El primer adaptador admite prórrogas de convenios municipales con una
entidad institucional. Requiere revisión humana del objeto, firmantes,
vigencia, adjuntos, acuerdo de la Junta de Gobierno Local y contexto de los
cuadros. No resuelve homónimos mediante nombres ni valida firmas electrónicas.
Ante dudas de identidad, correcciones o documentos en conflicto, no admitir.

1. Archivar el informe TCu y la convocatoria como se indica arriba. Consultar
   audit_reports con number y bdns_call. Comprobar la huella del informe y
   la de la ficha. Abrir únicamente los adjuntos institucionales oficiales.
2. Preparar un JSON privado. Usar institutional_review igual a true,
   report_sha256, call_sha256, institution (denominación institucional común
   a ambos documentos), agreement_year (entero), decision_date (AAAA-MM-DD),
   folder (expediente) y dos objetos agreement y decision. Cada objeto contiene
   id (entero del adjunto de la ficha) y sha256 del PDF revisado. No introducir
   identificadores de personas ni nombres de firmantes.
3. Ejecutar desde tools el comando siguiente con el archivo de fiscalización.

       python3 -m audit_reports.grant_chain ARCHIVO NUMERO_TCU CODIGO_BDNS REVISION.json

4. Repetir la consulta MCP. bdns_contrast.individual distingue not_reviewed,
   reviewed_documentary_chain, review_required e integrity_error.
   El operador solo solicita dos PDF del servidor BDNS (máximo 5 MB cada uno)
   y guarda referencias, huellas y campos institucionales. Se descartan los
   PDF de trabajo. Repetir la misma revisión reutiliza el resultado. Cambios
   de edición o fallos de fuente requieren comprobar de nuevo la evidencia.

El formato exige portada del convenio con órgano y entidad, acuerdo de una
página con expediente, fecha, prórroga y aportación municipal en euros,
y dos cuadros en páginas sucesivas con un solo beneficiario institucional,
primero listado y después examinado. Deben concordar órgano, año, código y
cantidad con el contexto del informe. Se rechazan borradores detectados y
formatos incompatibles. Una revisión sin admitir no permite inferir ausencia.
El importe corresponde al ejercicio de la prórroga. El acuerdo individual es
la fuente de la decisión. codConcesion queda nulo sin asiento individual
verificado. No acredita pago, vigencia actual ni la legalidad del acuerdo.
