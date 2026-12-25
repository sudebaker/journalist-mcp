# Registros complementarios de contratos menores

El operador selecciona fichas completas de sociedades A/B con dígito de control válido.
La primera implementación reconoce el formato de fichas trimestrales de la
[Diputación de Burgos](https://transparencia.burgos.es/sites/default/files/file/transparencia/contratos_menores_-_diputacion_de_burgos_-_1_2026.pdf#page=1).
El registro aporta detalle de adjudicaciones con IVA incluso cuando el fichero
local de PLACSP carece de una correspondencia acreditada.

## Admisión fuera del MCP

1. Revisar el enlace en la web oficial, la entidad emisora, el periodo, el original
   descargado por HTTPS y su SHA-256. El operador acredita procedencia y revisa
   visualmente el PDF. La huella comprueba integridad, no autoría.
2. Numerar desde 1 las fichas por aparición de “Entidad” en cada página física.
   Seleccionar solo sociedades, sin datos de contacto. Usar un archivo privado
   propio (0700), fuera de Git, con permisos de conservación del original.
3. Ejecutar desde la raíz con las dependencias fijadas de PDF.

```sh
umask 077
PYTHONPATH=tools python -m procurement.local_register "$PDF" "$URL_SIN_FRAGMENTO" "$SHA256_REVISADO" "$ARCHIVO" 1:1 1:2
```

La orden conserva original y proyección por huella. La misma selección con
las mismas versiones es idempotente. Guardar cada nueva revisión por separado.
Fijar solo la proyección comprobada mediante REGISTER_REVIEW_FILE
(`$ARCHIVO/$review_sha256`) y REGISTER_REVIEW_SHA256 en el entorno del servidor.
Montar únicamente ese fichero de solo lectura. Para revertir, recuperar el par
anterior o quitar ambos valores. El MCP no recibe rutas, no lee PDF ni descarga.
La proyección guarda identificadores fiscales por rol, huella del objeto, página,
ordinal, periodo, versión del extractor y del adaptador. Se omiten nombres y texto libre.
El lector PDF acota bytes, páginas, memoria y tiempo. No hay OCR ni unión de fichas
partidas entre páginas. Una selección repetida del mismo documento, página y ordinal
invalida la admisión. Se mantienen fichas distintas con importes iguales.

## Consulta

En procurement_contract usar dataset local_minor y source_id igual al NIF
corporativo publicado. Solo se muestran las fichas seleccionadas en la revisión
activa, hasta cinco por página. Continuar con next_offset. Sin revisión válida
selected_cards es nulo. Un cero solo describe la selección.
Para contrastar un candidato añadir compare_dataset y compare_source_id
(identificador Atom exacto). period o periods limitan los paquetes de publicación
de PLACSP, no las fechas de adjudicación del registro. No se mezclan lotes
local_unverified. La comparación examina la primera página de hasta 20 versiones
y hasta 20 resultados/proyectos, con índices desde cero. partial indica recorte,
unavailable indica consulta fallida. Para profundizar usar procurement_contract
sobre el Atom y procurement_evidence con la versión exacta.

by_card sigue el orden de rows. Compara identificadores fiscales NIF/CIF por
valor literal y rol, fecha y solo importes de adjudicación en euros con IVA
explícito. La igualdad de valores no prueba identidad de expediente ni lote.
El formato carece de esas dos claves. No hay unión automática, cálculo de IVA,
suma entre fuentes, versiones o subtotales ni inferencia de pago.
Para otro formato revisar origen y emisor y añadir un adaptador con su propia
versión y validación de campos, conservando la semántica de la proyección.
No autorizar un dominio nuevo solo por parecido de etiquetas.
