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
La revisión XML verifica la relación expresa de **presentados** en una única
`cac:TenderResult/cbc:Description` del XML. Se excluyen listas basadas solo en
nombres, puntuaciones parciales, anuncios que solo dan la cifra y PDF sin vínculo oficial.
Para documentos PDF vinculados consultar la sección de admisión documental.

## Descubrir actas antes de admitirlas

El operador `procurement.minutes` trabaja con un ZIP Atom conservado y una
selección de hasta doce observaciones del mismo paquete. Reutiliza el formato
de revisión indicado abajo. Solo requiere `dataset`, `period`, `archive_sha256`
y `reviews`. En cada elemento de `reviews` incluir `member`, `ordinal`,
`source_id`, `version_sha256`, `folder_id`, `result_index` y `lot_id`.
Obtener las referencias de la observación y de su ocurrencia en el archivo,
sin sustituir una versión por otra con igual número de expediente. Verificar
previamente la procedencia oficial del paquete. Una huella aislada acredita
integridad, no procedencia.

Con las dependencias de deployments instaladas, desde la raíz del proyecto
y fuera de un servicio MCP, usar rutas privadas fuera del repositorio.

```sh
umask 077
export PYTHONPATH=tools
mkdir -m 700 "$CASO/pdf"
python -m procurement.minutes "$ZIP" "$CASO/seleccion.json" "$CASO/pdf" "$CASO/plan.json"
# Solo si la fuente permite adquisición automática. Omitir ante rechazo.
python -m procurement.minutes "$ZIP" "$CASO/seleccion.json" "$CASO/pdf" "$CASO/revision.json" --fetch 2
```

Para perfiles anuales aplicar también `--annual-preflight`. La revisión
de los anclajes se completa antes de acceder a la red. Una versión, resultado
o lote incompatible invalida la selección. Se enumeran referencias CODICE
compatibles con el compilador PDF. El código 1 de documentos generales se
clasifica provisionalmente como `opening` y ACTA_ADJ como `award`. Verificar
la fase en el original. `other_or_unsupported` incluye otras publicaciones.
Una URL repetida dentro de la observación queda como `ambiguous`.
`no_supported_reference` no descarta otras actas publicadas.

Cada pasada procesa hasta doce pares distintos de versión y URL. Continuar
con `--offset` igual a `next_offset` y la misma selección, siempre con un
archivo de salida nuevo. El recuento por referencia puede repetir documentos
entre lotes. Se permiten hasta cuatro solicitudes secuenciales por pasada,
dos segundos entre solicitudes, 18 segundos y 6 MB por solicitud, sin redirecciones.
Ante rechazo del portal detener la adquisición y revisar el acceso oficial.
Los fallos, documentos fuera de presupuesto y referencias pendientes no
equivalen a cero participantes.

Las descargas quedan en el directorio privado como `<sha256>.pdf` junto a
un recibo por versión y URL. Se comprueba el hash al reutilizarlo. La repetición
local no certifica que el origen siga igual. Para PDF ya conservados, incluir
en la selección un objeto opcional `pins` de URL exacta a SHA-256 y proporcionar
los archivos por huella. El operador debe acreditar esa correspondencia.
No publicar los originales, recibos ni informes. Limitar acceso y conservación
según las condiciones de la fuente.

`review_required` señala páginas para cotejo. Los desplazamientos de
`offsets` parten de cero en el texto normalizado por el mismo lector PDF.
Solo se extraen candidatos fiscales A/B/U que pasan los controles existentes.
La coincidencia del número de identificadores del **documento entero** con
`ReceivedTenderQuantity` de un resultado es orientativa. Puede haber otros
lotes, terceros o identificadores ocultos. Ni las cabeceras ni la presencia
literal del expediente acreditan por sí solas el alcance. No se aplica OCR.
Para admitir evidencia, revisar el PDF y utilizar `procurement.bidder_pdf`
con la URL, fase, huella y citas verificadas. Este informe carece de estados
de admisión y no se debe cargar como registro de licitadores.

### Descarga asistida y lectura de decisiones

Si el portal deniega acceso automático, detener las peticiones. El 26/12/2026
la ficha y enlaces de PLACSP devolvieron HTML de rechazo con HTTP 200 y
[robots.txt](https://contrataciondelestado.es/robots.txt) excluía el rastreo.
No usar `--fetch` en estas condiciones. El modo asistido no requiere red
en el operador, sesiones ni claves.

```sh
mkdir -m 700 "$CASO/entrada"
python -m procurement.minutes "$ZIP" "$CASO/seleccion.json" "$CASO/pdf" "$CASO/pendientes.json" --links "$CASO/enlaces.html"
# Abrir el índice privado. Si el portal permite el acceso, guardar cada PDF
# en entrada con el nombre indicado en el índice. Verificar fase y expediente.
python -m procurement.minutes "$ZIP" "$CASO/seleccion.json" "$CASO/pdf" "$CASO/lectura.json" --inbox "$CASO/entrada"
```

El HTML no ejecuta scripts ni solicita recursos al abrirlo. Solo incluye
referencias compatibles pendientes de la página elegida. El nombre asignado
depende de versión y URL. La bandeja rechaza enlaces simbólicos, HTML,
excesos de tamaño y discrepancias con las huellas suministradas o recibos.
Los PDF aportados quedan por SHA-256 con origen `operator_unverified` en el
informe. Renombrar un archivo no acredita procedencia. No se genera recibo
de descarga. Conservar la bandeja para repetir la operación sin red.
Un informe nuevo no sustituye al anterior.

`participation_candidates` propone filas de un listado explícito de
presentados en una página, con identificador empresarial validable y
denominación con forma jurídica. `skipped_rows` cuenta omisiones detectadas
en el tramo legible, no mide las páginas o formatos sin interpretar.
`no_unique_roster` indica que no se pudo aislar un único listado.
El extractor conserva página, desplazamiento, longitud y SHA-256 de la cita
en el texto normalizado. Las decisiones se distinguen por su evidencia.

- `same_row` exige una marca de admisión o exclusión en la propia fila.
- `local_name_only` exige una resolución explícita y una denominación
  coincidente tras normalizar espacios, puntos, comas y mayúsculas.
- `ranked_local_name_only` exige una tabla de proposiciones admitidas
  con número de orden y valor en la misma página. No se propaga la cabecera
  a la siguiente página. Las dos últimas vías son nominales y solo se usan
  dentro del PDF sin menciones de lote. No acreditan identidad fiscal.
- `assessment` puede indicar admisión, exclusión, contradicción, ambigüedad
  o estado desconocido. La falta de exclusión no acredita admisión.

Los resultados son candidatos de documento, nunca hechos asignados al lote
seleccionado. No se resuelven alias, porcentajes de UTE ni expedientes por
similitud. El formato de salida no alimenta directamente las métricas.
Verificar denominación, decisión firme, ámbito y versión antes de la revisión
documental. Para los casos dudosos conservar el estado desconocido.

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

## Admisión de actas y decretos PDF

Solo para el operador. Se usa el mismo MCP y el mismo argumento include_bidders.
El servidor lee el fichero de evidencias compilado y fijado por SHA-256. No abre
PDF, no recibe rutas o documentos del cliente y no realiza descargas.

Partir del JSON de revisión anterior con los mismos campos de anclaje al ZIP,
miembro, ordinal, expediente y versión exacta. Para PDF se exige un único
adjudicatario NIF/CIF entre los presentados del resultado revisado. Si el
expediente carece de lotes, debe haber un único resultado y lot_id nulo.
Este ejemplo ficticio sustituye los campos complete y bidders y añade pdf.

```json
{
  "complete": true,
  "pdf": {
    "phase": "award",
    "url": "https://contrataciondelestado.es/FileSystem/servlet/GetDocumentByIdServlet?DocumentIdParam=test",
    "sha256": "<64 hexadecimales del PDF original>",
    "submitted_count": 2,
    "scope_reference": {"page": 1, "quote": "Obra ficticia EXP-1"},
    "count_reference": {"page": 1, "quote": "Dos ofertas"},
    "sections": [{"page": 1, "quote": "Dos ofertas. Empresa A12345674 y Union U12345674."}]
  },
  "bidders": [
    {"nif": "A12345674", "state": "submitted"},
    {"nif": "U12345674", "state": "excluded",
     "state_reference": {"page": 2, "quote": "Excluir a la Union por desistimiento."}}
  ]
}
```

1. Comprobar el enlace exacto en el XML. Para award usar
   AdditionalPublicationDocumentReference con tipo ACTA_ADJ. Para opening se
   acepta GeneralDocumentDocumentReference de tipo 1 solo si el operador
   confirma que es un acta de apertura con la relación íntegra. Una convocatoria
   o aviso de apertura resulta insuficiente.
2. Obtener el PDF de la URL pública indicada y conservarlo fuera del repositorio
   en un directorio privado como `<sha256>.pdf`. Verificar manualmente el
   origen y comparar objeto, expediente y adjudicación cuando conste. La
   huella fija los bytes revisados. El compilador no certifica el origen de
   una copia aportada por terceros ni verifica firmas electrónicas.
3. Revisar visualmente todas las páginas relevantes. Transcribir el recuento
   de presentados y las secciones completas en páginas consecutivas, una
   cita por página. Usar páginas físicas desde 1 y texto de pypdf normalizado
   con `" ".join(page.extract_text().split())`. Se cotejan citas literales
   únicas, NIF completos y cantidad con el XML. La interpretación de números
   escritos en letras y la atribución de cada decisión al licitador son
   responsabilidad del revisor. Para estados distintos de submitted se
   exige una cita específica de la decisión. Si queda pendiente una
   subsanación, solo consta la presentación. No atribuir una exclusión
   posterior al acta inicial. Abstenerse si faltan identificadores, hay
   personas físicas, discrepan las cifras o la extracción es ambigua.
4. Compilar sin red con Python 3.11+ y la versión de pypdf de deployments.
   Usar un entorno aislado sin privilegios. El proceso de extracción limita
   CPU, memoria, salida y tiempo en Linux. Rechaza enlaces simbólicos al
   PDF, cifrado, ficheros de más de 6 MB, más de 30 páginas y textos de más
   de 32000 caracteres por página. Hasta 12 revisiones por ejecución.
   Sin OCR. Se mantienen los límites del ZIP del compilador XML.

```sh
PYTHONPATH=tools python -m procurement.bidder_pdf paquete.zip revision.json pdfs salida.json
# Para ampliar otro fichero ya validado, emplear una salida nueva
PYTHONPATH=tools python -m procurement.bidder_pdf otro.zip otra.json pdfs nueva.json   --base salida.json --base-sha256 "$HUELLA_ANTERIOR"
```

Revisar el resultado antes de activar la nueva huella. Si falla una revisión
se rechaza el lote. Para revertir, restaurar la ruta y la huella anteriores.
Nunca sobrescribir el original. No publicar los JSON privados.

En sample, review.pdf conserva URL, huella, fase, extractor y referencias
de objeto, recuento y secciones. Cada NIF tiene página y desplazamiento
desde cero. Las citas de decisión incluyen longitud y huellas de cita
y página. El servidor no necesita el texto original. Si coinciden todos
los NIF y estados en un mismo resultado con varias evidencias, se conserva
corroborating_reviews y se cuenta una vez. Cualquier discrepancia entre
fases o identificadores deja el resultado en conflicting_reviews hasta
revisión, sin elegir una fase automáticamente.

### Actas con varios lotes

Revisar cada lote por separado. El mismo PDF puede documentar varios
resultados. Anclar cada revisión a su propio `result_index` y `lot_id`
literal del XML. La posición del resultado no indica el número del lote.
Cada resultado debe corresponder a un lote declarado inequívocamente y
el lote seleccionado debe tener un solo resultado. Una revisión no cubre
automáticamente los demás lotes.

Para este formato se exige una sección completa en una página física, con
encabezado explícito `Lote 10:` o `Lot 10:` seguido de espacio. Usar el ID
literal de 1 a 40 letras ASCII, dígitos, guiones o guiones bajos. No equiparar
1, 01 y 10. Ejemplo ficticio de campos de la revisión del segundo resultado,
manteniendo los demás anclajes y referencias del ejemplo anterior.

```json
{
  "lot_id": "10",
  "result_index": 2,
  "pdf": {
    "sections": [{"page": 3, "quote": "Lote 10: Dos ofertas. Empresa A12345674 y Union U12345674 excluida."}],
    "count_reference": {"page": 3, "quote": "Lote 10: Dos ofertas"}
  },
  "bidders": [
    {"nif": "A12345674", "state": "submitted"},
    {"nif": "U12345674", "state": "excluded",
     "state_reference": {"page": 3, "quote": "Union U12345674 excluida"}}
  ]
}
```

La cita del recuento debe estar en esa sección. Cada decisión citada debe
incluir el NIF afectado dentro de la sección. Verificar visualmente el
significado del encabezado, el recuento, las decisiones y la integridad de
la lista. Abstenerse ante cuadros comunes, referencias cruzadas, listas
entre páginas o identificaciones dudosas. El compilador conserva en
`pdf.lot_reference` la etiqueta, página, posición, longitud y huellas.
El texto de la lista queda fuera del resultado. La validación positiva de listas fiscales completas por lote
utiliza documentos sintéticos. La evidencia documental parcial tiene un criterio distinto.

## Participación documentada sin identificación fiscal completa

Cuando faltan NIF o la lista es parcial, el operador puede documentar hechos
individuales de sociedades o UTE en lotes explícitos o en expedientes sin lotes con un único resultado. Esta vía es opcional.
Conserva los mismos controles del ZIP, versión Atom, expediente, resultado,
lote, enlace oficial y huella PDF. La revisión de lista íntegra sigue
exigiendo sus propios recuentos, NIF y decisiones.

Usar la misma CLI y los campos de identificación de la revisión por lote.
Para perfiles anuales (periodo de cuatro dígitos), añadir
`--annual-preflight` para verificar todos los miembros y CRC con los límites
anuales antes de leer el Atom elegido. No cambia los límites mensuales.
En la revisión, omitir `bidders` y los campos PDF de recuento y secciones.
Conservar en `pdf` solo `url`, `sha256`, `phase` y `scope_reference`.
Este fragmento ficticio ilustra los campos adicionales de la revisión.

```json
{
  "kind": "documented_participation",
  "complete": false,
  "mentions": [{
    "label": "Ejemplo SL",
    "entity_kind": "company",
    "state": "ranked",
    "reference": {"page": 2, "quote": "Lote 1. Clasificación de ofertas. 2. Ejemplo SL"}
  }]
}
```

El revisor confirma visualmente la denominación íntegra, su carácter
empresarial, el lote, la fase y el sentido de cada decisión. Usar `company`
o `ute` para la unión completa, nunca sus miembros por separado. El formato
conservador admite formas societarias reconocibles y UTE con rótulo explícito.
Omitir personas físicas, identificadores, rótulos ambiguos y menciones sin
contexto suficiente. Usar `listed` para una oferta listada, `ranked` para
clasificación, `admitted`, `excluded` o `withdrawn` solo con decisión expresa.
No inferir admisión final ni adjudicación de la posición. Cada cita debe
ser única en su página e incluir la denominación literal una vez y el lote cuando exista.
Abstenerse ante encabezados conjuntos o tablas partidas sin contexto local.
El programa comprueba localización y anclaje. La interpretación es humana.
Mantener originales y revisión en privado. La salida compilada conserva
rótulos, estados, páginas, posiciones y huellas, sin transcribir los párrafos.

### Expediente sin división en lotes

Usar `lot_id: null` y `result_index: 1` solo cuando el XML tenga un único
resultado y ninguna declaración o referencia de lote, ni siquiera vacía.
Revisar el documento completo para descartar otros expedientes y comprobar
el objeto. La vía conservadora rechaza menciones explícitas de lotes en
cualquier página y exige que las menciones estén en la página de la cita
de ámbito. Esa cita identifica el expediente por su código completo o
incluye `project_excerpt`, un fragmento literal de la cita que coincide con
el nombre del proyecto del XML sin distinguir mayúsculas (mínimo cinco
palabras y 24 caracteres). Elegir un fragmento distintivo, nunca una fórmula
genérica. Ejemplo ficticio de `pdf.scope_reference` en la revisión privada.

```json
{"page":1,"quote":"Objeto publicado: Reforma del patio del colegio municipal",
 "project_excerpt":"Reforma del patio del colegio municipal"}
```

El fichero compilado indica `pdf.scope: single_result` y conserva las huellas
y posiciones sin copiar las citas. Una lista parcial no resuelve discrepancias
entre el recuento publicado y el XML. Mantenerlas explícitas en el informe.

Con `include_bidders=true`, leer `bidder_competition.documented_participation`
cuando exista. `lots` cuenta lotes explícitos y `single_results` expedientes sin
lotes con menciones seleccionadas. La muestra conjunta `sample` se
limita por `limit` y `received_tenders` procede del XML. La ausencia del bloque
no determina si hubo ofertas. No unir rótulos entre lotes o documentos,
ni equiparar menciones con ofertas. `exclusions.documented_only` cuenta resultados
con solo esta evidencia. Si también hay lista fiscal, se evalúa por separado.
Una mención nunca completa una lista, cambia el ganador o aporta una pareja,
transición o cuota. Sin listas válidas, `bidder_competition.metric` queda en
`null` aunque haya participación documentada.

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

- `distinct_buyer_folders` en la métrica y en cada pareja cuenta las claves
  distintas de órgano (`ID_PLATAFORMA`) y expediente dentro de los lotes
  observados. Si falta un identificador inequívoco en ese conjunto vale
  `null`. Dos lotes compartidos del mismo expediente no son dos expedientes
  independientes. Las cuotas y transiciones conservan el denominador por lote.
- En cada pareja, `cross_folder.comparable_transitions` cuenta el subconjunto
  de transiciones entre lotes consecutivos con dos claves de órgano y expediente
  identificadas y distintas. `cross_folder.winner_changes` cuenta cambios de
  ganador sobre ese denominador y vale `null` si es cero. No se saltan lotes
  intermedios ni se reduce cada expediente a un único ganador. Dos lotes del
  mismo expediente en fechas distintas pueden sumar una transición por lote,
  nunca una entre expedientes.

## Lectura auxiliar con Transcriptor v2

Cuando falte la capa de texto o haya una discrepancia que revisar, el operador
puede pedir una segunda lectura de **un PDF ya archivado**. El descubrimiento y
la admisión ordinarios siguen siendo locales. Este paso no recupera enlaces
bloqueados, HTML de rechazo, NIF ocultos ni actas sin publicar.

Usar únicamente un servidor de confianza autorizado para recibir el documento
completo, incluida cualquier información personal que pueda contener. Acordar
retención y acceso antes de enviar el original. Configurar `OCR_API` en el
entorno del operador, mediante HTTPS o HTTP en loopback. La URL no admite
credenciales, consultas ni redirecciones. No se usa un proxy del entorno.
El servidor MCP y el chat no reciben esta opción. Los motores, modelos y
clasificador pertenecen a [Transcriptor](https://github.com/sudebaker/transcriptor/blob/85e8a31e1bf6e776d2efe6c9a3e7f35994b9f4b7/docs/API.md).

Desde la raíz, con el informe JSON de `procurement.minutes`, el directorio
de PDF originales y una caché privada separada por proveedor y política de motor:

```sh
umask 077
export PYTHONPATH=tools
mkdir -m 700 "$CACHE_OCR"
python -m procurement.minutes_ocr "$INFORME" "$PDF_DIR" "$CACHE_OCR" \
    --folder "$EXPEDIENTE" --sha256 "$SHA_PDF" --submit
python -m procurement.minutes_ocr "$INFORME" "$PDF_DIR" "$CACHE_OCR" \
    --folder "$EXPEDIENTE" --sha256 "$SHA_PDF" --wait 60 > "$REVISION"
```

* Exigir una sola referencia para la combinación de expediente y huella. Si
  existen varios lotes o versiones, preparar primero un informe de selección
  inequívoca. Comprobar la procedencia contra el ZIP y la versión de PLACSP.
* Solo `--submit` permite subir un archivo nuevo. El recibo local evita repetir
  el POST. Si se pierde la respuesta, `check_submission` exige reconciliar con la
  cola por SHA-256 antes de recuperar el recibo o iniciar otra captura. Un envío
  caducado o fallido requiere decisión del operador. No se purgan trabajos del
  servidor desde aquí. `--wait` limita el sondeo a 0–600 segundos más el tiempo
  de la petición en curso. Sin espera, repetir la segunda orden más tarde.
* Mantener protegidos el informe, la caché y el original. Se conserva el paquete
  tar.gz por huella del PDF y se devuelve también su SHA-256. Se puede volver a
  procesar sin `OCR_API`. El paquete contiene texto completo, posibles datos
  personales y diagnósticos. Aplicar su política de retirada también a la copia
  local. No incluirlo en Git. Para una versión nueva conservar la anterior solo
  si está permitido y utilizar un directorio de caché nuevo.
* El adaptador coteja el SHA-256 del PDF con el recibo y el estado del trabajo,
  comprueba el identificador, nombre, páginas del PDF, manifiesto, certificado
  y hash del Markdown. Transcriptor añade un salto LF después de calcular
  `sha256_md`. Límites de 8 MB de paquete y 16 MB descomprimidos. No se extraen
  rutas del tar. El certificado mide completitud técnica, sin garantía de
  fidelidad de cifras ni de asignación de columnas.
* Salida 0 para revisión, 3 para trabajo pendiente o sin lectura certificada
  y 2 para errores de configuración, transporte o integridad. Las páginas
  fallidas o truncadas impiden proponer una lista a partir del resto.
  `only_native`, `only_ocr` y `decision_disagreements` comparan conjuntos
  de identificadores y pares identificador-estado. Los indicadores de
  clasificación exigen cabecera de admitidos y coincidencia nominal inequívoca
  dentro del documento. Los desplazamientos de `ocr` se cuentan por página
  tras normalizar espacios, conservando el marcado de tabla. Cotejar con el
  original. `admitted=false` se refiere al ingreso de evidencia en el índice.
  No trasladar posiciones OCR al texto nativo ni incorporar automáticamente
  estas pistas a métricas entre contratos.

### Admisión automática por contraste documental

El modo anterior sigue siendo auxiliar. La opción explícita `--admit-to`
genera un archivo nuevo compatible con `BIDDER_REVIEW_FILE`. No lo publica,
no actualiza la base ni sustituye revisiones humanas. Usar directorios privados
y mantener la política de retirada de los PDF también para caché y derivados.

```sh
umask 077
export PYTHONPATH=tools
python -m procurement.minutes_ocr "$INFORME" "$PDF_DIR" "$CACHE_OCR" \
    --batch --archive "$ZIP" --admit-to "$LISTA_NUEVA" --submit --wait 120
```

* El informe de `procurement.minutes` selecciona hasta 12 observaciones de un
  único ZIP, sin repetir identificador de fuente. Cada ejecución permite como
  máximo cuatro envíos nuevos. El presupuesto de espera se comparte entre
  trabajos y excluye la duración adicional de las operaciones en curso.
  Para un solo PDF, sustituir `--batch` por `--folder "$EXPEDIENTE" --sha256 "$SHA_PDF"`.
* Exigir el recibo de descarga del operador. Si se conservan originales ya
  revisados, añadir `--prior-review "$REVISION_PREVIA"` con el **manifiesto
  de entrada** de `procurement.bidder_pdf` de confianza, que vincula archivo,
  versión, miembro, posición, resultado, fase, URL y huella. No generarlo desde
  la bandeja de entrada. Nunca se importan de él estados ni listas. Sin recibo
  ni esa comprobación independiente se requiere revisión.
* Solo se automatiza el tipo ACTA_ADJ con una referencia inequívoca, un único
  resultado sin lotes, un único listado de presentados en una página, recuento
  expreso (1–32 en cifras o hasta veinte en letras) e identificadores fiscales
  corporativos válidos. El expediente literal o el título completo suficientemente
  largo debe preceder a la lista. XML, PDF nativo y OCR certificado deben
  concordar en lo que publican. Se comprueban orden, página, nombres normalizados,
  identificadores, estados en la misma fila, cantidad y presencia del ganador.
  Las citas y posiciones provienen de la capa nativa. Escaneos sin texto,
  aperturas, listas partidas, omisiones, ambigüedades y conflictos pasan a revisión.
* `compiled` significa que se generó una lista. `submitted` significa presentado.
  Solo se asigna admisión o exclusión si la decisión aparece en la misma fila
  que el NIF en ambas lecturas. Una clasificación nominal omitida por una
  lectura se contabiliza en `pdf.corroboration.name_hint_differences` y no se
  atribuye. Las decisiones opuestas bloquean la lista. Se conservan las huellas
  del paquete y Markdown en `pdf.corroboration`.
* Salida 0 cuando todo se compiló, 3 si queda revisión o trabajo pendiente
  y 2 ante errores de integridad, transporte o configuración. Con salida 3 el
  lote puede contener listas válidas. Comprobar `compiled`, `pending`, motivos
  y huella antes de utilizarlo. Si ninguna lista es apta no se crea archivo.
  Repetir con destino nuevo. Los recibos evitan reenvíos y la caché permite
  reproducir las entregas completas sin `OCR_API` ni `--submit`. No sumar
  versiones del mismo resultado ni reemplazar una revisión más detallada.

El lector MCP no invoca Transcriptor. Sin servicio siguen disponibles las
listas previamente generadas y la revisión manual de PDF. Si falta `OCR_API`
o está vacía, el operador reutiliza entregas verificables. Una solicitud de
envío nuevo o un trabajo sin entrega queda pendiente con `ocr_not_configured`.
Sin petición de envío ni recibo se mantiene `not_submitted`. Ante un error
de transporte en lote se indica `transport_error_check_receipt` y se continúa
sin red para los demás documentos (`ocr_unavailable` si necesitan servicio).
Reconciliar todo envío incierto antes de reintentar. Ninguno de estos estados
acredita ausencia de licitadores.
