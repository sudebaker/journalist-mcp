# Ejecución contractual en procurement_contract

Admisión offline de publicaciones seleccionadas. El operador comprueba la procedencia,
la fase, la moneda y el ámbito antes de fijar el manifiesto. La huella garantiza
integridad desde esa revisión. No autentica por sí sola un fichero aportado.
Ni el servidor ni el cliente descargan documentos durante la consulta.

## PSCP (Cataluña)

1. Consultar el [catálogo de ejecución](https://analisi.transparenciacatalunya.cat/Economia/Contractaci-p-blica-a-Catalunya-publicacions-de-la/8idu-wkjv/about_data).
   Guardar el JSON de filas de `https://analisi.transparenciacatalunya.cat/resource/8idu-wkjv.json`
   filtrando por `codi_organ` y `codi_expedient` exactos. Conservar los campos
   codi_organ, codi_expedient, numero_lot, tipus_actuacio_execucio, data,
   import_sense_iva y url_json. Descargar la publicación enlazada en url_json
   desde contractaciopublica.cat. Revisar que el identificador coincida con
   publicacioExpedientId y conservar la selección y fecha de consulta en privado.
2. Opcionalmente consultar el [catálogo general](https://analisi.transparenciacatalunya.cat/resource/ybgg-dgi6.json)
   con los mismos filtros. Guardar codi_organ, codi_expedient, numero_lot y
   url_json_adjudicacio. Seguir su enlace a la adjudicación original y verificar
   que es la versión inicial sin rectificaciones. El importe de la fila de
   ejecución del catálogo general nunca se usa como base.
3. En un directorio privado fuera de Git, preparar una revisión. Ejemplo con
   adjudicación independiente y después publicaciones sin adjudicación revisada.

```sh
umask 077
export PYTHONPATH=/ruta/journalist-mcp/tools
pin=$(python -m procurement.pscp originales primera.json filas.json ejecucion.json \
  --links enlaces.json --award adjudicacion.json --reviewed-eur)
python -m procurement.pscp originales segunda.json otras-filas.json otra.json \
  --base primera.json --base-sha256 "$pin"
```

Usar --reviewed-eur únicamente si la unidad EUR se ha contrastado para todo el
grupo. Si falta esa comprobación, la moneda queda desconocida y se inhibe la
diferencia. Los importes se tratan como decimales con signo. La base sin IVA del
evento requiere coincidencia única con el catálogo por enlace, órgano, expediente,
lote, tipo, importe y, cuando consta, día. catalogue_index y los punteros JSON
comienzan en cero. Los originales se conservan por SHA-256 con acceso restringido.
Pueden incluir contactos. Mantenerlos fuera del servidor de consultas y aplicar
el plazo de conservación y las retiradas que correspondan.

Límites por compilación de 20 publicaciones o una con adjudicación, 2 MB por
entrada, 1000 filas de catálogo, 60 kB por publicación proyectada y 100 revisiones
en 1 MiB. Las nuevas salidas requieren nombres libres. Para una retirada generar
un manifiesto sin el documento y cambiar el pin. No se elige la versión vigente.

Configurar PSCP_REVIEW_FILE con la ruta absoluta del manifiesto de lectura y
PSCP_REVIEW_SHA256 con la huella impresa. Llamada MCP con identificador de publicación
en texto (ejemplo ficticio).

```json
{"dataset":"pscp_execution","source_id":"12345"}
```

Si hay varias huellas, seleccionar execution_sha256. Dos revisiones incompatibles
de la misma huella bloquean la consulta. not_configured, unavailable, not_in_snapshot
y partial distinguen configuración, integridad, ausencia en la selección y lectura
parcial. El identificador de publicación no es el de expediente. No cruzar ambos
sistemas por coincidencia de números.

### Cómo interpretar los importes

- Las fechas de actuación, resolución de prórroga, inicio, fin, recepción y
  liquidación usan los campos originales en Europe/Madrid. La fecha de publicación
  se conserva aparte. El operador necesita la base horaria IANA.
- Se conserva el subtipo de modificación cuando se publica. Las otras actuaciones
  conservan su etiqueta. No se infieren cesiones, certificaciones ni resoluciones
  a partir del texto. preuFinal es el precio final publicado en extincions.
  dataLiquidacio fecha la liquidación. Ninguno acredita un pago.
- Solo hay delta para una extinción única comparable con una adjudicación
  independiente de la misma identidad oficial de expediente, comprador, lote y fecha.
  Se exige adjudicatario único, importes positivos, base fiscal compatible, concordancia
  con el campo de ejecución y cronología coherente. Un cero o una base ausente
  bloquean el cálculo. Si hay una única modificación objetiva adicional comparable,
  se muestra también delta menos incremento publicado. Una discrepancia queda sin
  atribuir. No sumar actuaciones ni interpretar la diferencia como irregularidad.
- Una adjudicación sin desglose de IVA, una formalización por sí sola y los
  documentos PDF adjuntos quedan fuera de la comparación de esta versión.

## PLACSP

Partir de una observación oficial ya procesada, su versión y el ZIP conservado.
Usar el [mismo anclaje documental](procurement-bidders.md) con dataset, period,
archive_sha256 y reviews. Cada revisión requiere member, ordinal (desde uno),
source_id, folder_id y version_sha256. Ejecutar
`python -m procurement.execution original.zip seleccion.json salida.json`
con el mismo PYTHONPATH. Fijar EXECUTION_REVIEW_FILE y EXECUTION_REVIEW_SHA256.
Usar el dataset y source_id Atom ordinarios en procurement_contract con
`include_execution: true`. La conexión lectora coteja cada aparición con un lote
oficial procesado y la misma versión del parser. No requiere reimportar.

Solo se proyectan nodos ContractModification directos, por posición dentro de la
versión, incluso con ID repetido. Pueden recoger prórrogas. Se conservan duración,
importe de modificación y total contractual con su propia moneda y base fiscal.
ContractExtension en los pliegos no demuestra ejercicio de la opción. No se
extraen lotes de prosa ni se usa la actualización Atom como fecha del evento.
No hay cálculo de delta PLACSP. La ausencia de nodos observados o de una revisión
no prueba que el contrato no se haya modificado.

Montar solo manifiestos revisados en lectura, propiedad del usuario de servicio o
root y sin escritura de grupo u otros. Ambos pares de variables se reservan a
procurement_contract. Para desactivar retirar las variables y restaurar la revisión
anterior. No se añaden servicios ni migraciones.
