# Concurrencia documentada en PLACSP

Añadir `include_bidders: true` a `procurement_concentration` con los filtros habituales.
Ejemplo de consulta sobre una muestra, sin suponer que haya actas disponibles.

```json
{"dataset":"placsp_profiles","period":"2025-01","execution_nuts":"ES412",
 "award_from":"2024-11-01","award_to":"2025-01-31","include_bidders":true,"limit":10}
```

El periodo selecciona paquetes publicados y las fechas filtran adjudicaciones.
`ReceivedTenderQuantity` cuenta ofertas. `WinningParty` identifica al adjudicatario.
Ninguno prueba quién más concurrió. Véase la [documentación técnica PLACSP](https://contrataciondelestado.es/b2b/DGPE_PLACE_WS_OC_DocumentoTecnico.v3.16.pdf).
Primera fuente admitida: relación expresa de **presentados** en una única
`cac:TenderResult/cbc:Description` del XML. Se excluyen listas basadas solo en
nombres, puntuaciones parciales, anuncios que solo dan la cifra, y PDF externos.

## Operación sin red

Revisar manualmente el ZIP oficial archivado y preparar un JSON privado como en
[la revisión de UTE](procurement-ute.md), con dataset, period, archive_sha256 y
reviews. Por revisión indicar member, ordinal (desde 1, incluidas retiradas),
source_id, version_sha256, folder_id, result_index desde 1 y lot_id (null solo
en expediente sin lotes y con un único resultado). Sustituir los campos de
composición por este fragmento ficticio.

```json
{"complete":true,"bidders":[
 {"nif":"A12345674","quote":"NIF A12345674","state":"submitted"},
 {"nif":"U12345674","quote":"NIF U12345674","state":"excluded"}]}
```

El operador comprueba significado, esquema fiscal español, fase, lote y exhaustividad.
Marcar complete solo si el texto enumera todas las proposiciones de ese lote
y cada una corresponde a una entidad identificada. Una cifra coincidente por
sí sola nunca basta. Usar submitted si solo consta presentación. Registrar
admitted, excluded o withdrawn únicamente cuando esté documentado en ese
resultado. Si falta alguien o hay dudas usar complete=false o abstenerse.
Solo A/B/U con control numérico. Cada UTE conserva su propio NIF.
No introducir datos de personas. Cada quote debe ser literal, única y breve.
El compilador coteja identificadores, posición y anclaje, sin interpretar la
semántica de la frase. La salida solo conserva posiciones de caracteres desde
cero en el texto XML decodificado y huella de la descripción, sin copiarla.

```sh
PYTHONPATH=tools python -m procurement.bidders paquete.zip revision.json listas.json
```

Fijar BIDDER_REVIEW_FILE a la ruta absoluta de la salida de solo lectura y
BIDDER_REVIEW_SHA256 a la huella impresa por el compilador, fuera de Git.
Solo procurement_concentration recibe esas variables. Un fichero por instancia,
un ZIP por compilación, hasta 100 revisiones, 32 licitadores por lista, 1 MiB.
Restringir el ámbito si se supera el presupuesto de respuesta de 128000 bytes.
El operador de confianza debe conservar cada original y versión anterior.

## Lectura de bidder_competition

- La métrica principal sigue siendo concentración de importes. La sección opcional
  toma sus adjudicaciones elegibles (incluido importe neto EUR y ganador único),
  limita a versiones oficiales observadas en los paquetes pedidos y exige
  coincidencia del ZIP, versión, fuente, resultado y lote. Las versiones empatadas,
  listas discrepantes, NIF repetidos, cantidades incompatibles y ganadores sin
  NIF/CIF coincidente quedan fuera. Una lista inválida puede invalidar el fichero.
- eligible_before_review es el denominador previo. sample contiene las referencias
  seleccionadas, con una sola observación por órgano de plataforma, expediente y
  lote. Los duplicados ambiguos se descartan. Sin lista contrastada metric es null.
  Consultar review_status, exclusions, missing_periods y coverage. No extrapolar.
- metric.lots es el denominador final. wins_by_nif cuenta lotes ganados y
  hhi_10000 es 10000 veces la suma de los cuadrados de esas cuotas por número
  de lotes. Con un solo lote el HHI siempre es máximo y carece de valor comparativo.
- joint_lots cuenta presentaciones comunes, incluso retiradas o excluidas.
  sample_indices apunta desde cero a sample. limit recorta las parejas tras
  calcularlas, ordenadas por frecuencia y luego NIF. Para cada pareja se ordenan
  solo sus lotes comunes por fecha de adjudicación. Fechas empatadas o un tercer
  ganador interrumpen la secuencia. winner_changes cuenta cambios entre los dos
  sobre comparable_transitions transiciones observables, o null si no las hay.
  Pueden faltar lotes intermedios. No acredita coordinación ni irregularidades.
