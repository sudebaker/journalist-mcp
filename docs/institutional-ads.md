# Publicidad institucional · primer adaptador

[Memoria del Gobierno Vasco de 2024](https://www.euskadi.eus/contenidos/noticia/xiileg_planes_departamentales/es_def/2024-MEMORIA-TOTAL-PUBLI-GV-2024.pdf).
La introducción de la página 2 separa dos semestres por reorganización departamental.
Las fichas conservan el periodo literal, sin convertirlo en fecha de pago o imputar
a un año completo una campaña que cruza diciembre y enero. La fuente es una
memoria de ejecución publicada. No se ha validado una exportación estructurada
equivalente. No redistribuir el PDF sin revisar condiciones de reutilización.

## Operación privada

Con las dependencias fijadas en deployments/requirements.txt y PostgreSQL 16,
desde la raíz del repositorio. Inyectar ADS_WRITE_DSN solo en el operador.
Usar directorio privado fuera de Git y ejecutar la lectura de PDF con límites
de memoria y CPU, sin privilegios ni acceso a otros secretos.

```sh
export PYTHONPATH=tools
python -m institutional_ads.ingest init
python -m institutional_ads.ingest import --archive "$ARCHIVE" --catalog euskadi-2024
```

Repetir verifica el SHA-256 local y reutiliza la extracción de la misma versión.
Para comprobar cambios añadir --refresh, que vuelve a transferir el único PDF.
El catálogo de operador fija la URL HTTPS, sin redirecciones, con presupuesto
de 32 MiB y 500 páginas. El directorio conserva originales por huella.
latest.json identifica la última adquisición, aunque falle la extracción.
PostgreSQL publica la revisión en una transacción al terminar el análisis.
Ante un fallo se conserva la publicada. Para cambiar la semántica de extracción
incrementar VERSION y actualizar layout. Para otro diseño añadir un adaptador
con sus propias pruebas antes de habilitar la entrada de catálogo.

Para varias instancias usar un único operador, el mismo servidor PostgreSQL
y cuentas lectoras independientes sin pertenencia a roles de escritura.

```sql
GRANT USAGE ON SCHEMA ads TO ads_reader;
GRANT SELECT ON ads.published TO ads_reader;
```

Inyectar únicamente ADS_READ_DSN al servicio con MCP_TOOLSET=advertising-research.
El servidor no necesita el directorio de originales. No se cambia el catálogo
procurement-research. No hay ingesta ni URL arbitraria desde MCP.

## Consulta y comprobación

Llamar a institutional_ads con {"catalog":"euskadi-2024","campaign":"WHAT THE BASQUE"}.
La búsqueda literal ignora mayúsculas, devuelve 10 fichas y next_offset.
Para ver el desglose usar {"catalog":"euskadi-2024","card_id":"6:4"}.
Comprobar la misma huella del informe entre llamadas. El ID es página PDF y
línea de Nombre en la extracción layout de pypdf 5.9.0, sin líneas en blanco.
Cada tabla y fila indica página y línea. La referencia enlaza la página inicial.
No se infieren identidad fiscal, propiedad editorial, ni relaciones por nombres.

El original contrastado tiene SHA-256
`30bf65a65c2e997b9598c3168935bb701fde071732c4a66dcf2f92b7ccf4c96c`.
237 páginas, 171 encabezados CAMPAÑA, 135 fichas con nombre y periodo de una
línea e inversión legible. 92 desgloses cuadran aritméticamente. Se excluyen
formatos distintos, anuncios, colaboraciones y fichas ambiguas. Las fichas
unreconciled conservan la inversión sin exponer partidas dudosas. Un resultado
vacío no demuestra ausencia. No calcular un gasto anual sumando esta muestra.

En la primera tabla de la página 6 se verificaron visualmente los costes de
Etb1 (10.791,00 EUR), Etb2 (41.475,20 EUR) y eitb.eus (6.024,71 EUR).
La inversión declarada es 58.290,91 EUR. El denominador de televisión es
52.266,20 EUR. La mayor cuota asciende a 79,35 % y el HHI a 6.723,29
(suma de cuadrados de cuotas por etiqueta exacta, escala 0–10.000).
Los importes JSON son céntimos enteros. Ningún subtotal se suma a sus partidas.
Se separan medios de empresas de creatividad, producción o planificación.
Estos costes no demuestran transferencias al soporte ni comisiones de agencia.
No consta base homogénea de IVA o bruto/neto. No se compara entre categorías,
campañas o ejercicios. La conciliación no equivale a revisión visual integral.

## Ayuntamiento de Madrid · campañas nacionales

Fuente y atribución del extracto y los cálculos propios según [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
El Ayuntamiento de Madrid publica [inversión en publicidad institucional](https://datos.madrid.es/dataset/300024-0-publicidad-institucional)
y una [guía de estructura](https://datos.madrid.es/dataset/300024-0-publicidad-institucional/resource/300024-28-publicidad-institucional/download/estructura_conjunto-datos-publicidad-institucional-version-dic-26.pdf).
El catálogo fija los dos XLSX de ámbito nacional. Se excluyen las campañas internacionales.
El ámbito describe la difusión, no la administración financiadora.

Con el mismo esquema, archivo privado y cuentas de operación y lectura anteriores,
ejecutar desde la raíz tras inicializar una vez.

```sh
export PYTHONPATH=tools
python -m institutional_ads.ingest import --archive "$ARCHIVE" --catalog madrid-national-2024
python -m institutional_ads.ingest import --archive "$ARCHIVE" --catalog madrid-national-2025
```

Sin --refresh se verifica la copia local, sin comprobar cambios en origen.
Con --refresh se adquiere otra vez el libro seleccionado. Se conservan originales
por SHA-256 y extracciones por catálogo, huella y versión. El MCP consulta la
revisión publicada. Antes de continuar una página comprobar la misma huella.
El adaptador unit-quarter-v1 admite tres tablas identificadas por sus cabeceras,
independientemente del orden o título. Rechaza ejercicios incompatibles, fórmulas,
subtotales explícitos y columnas imprevistas. Máximo 256 entradas ZIP, 48 MiB
declarados descomprimidos y 10.000 filas por hoja. Revisar otros diseños antes
de registrarlos. Ningún cambio de esquema ni de permisos.

Ejemplos de argumentos de institutional_ads, una vista por consulta.

```json
{"catalog":"madrid-national-2025","kind":"unit"}
```
```json
{"catalog":"madrid-national-2025","kind":"campaign","quarter":1}
```
```json
{"catalog":"madrid-national-2025","medium":"RADIO","support":"C 100 MADRID","quarter":1}
```
```json
{"catalog":"madrid-national-2025","card_id":"3:3"}
```

El ID usa posición física de hoja y fila desde 1. La referencia incluye URL,
título de hoja y fila. En 2025 la hoja UNIDAD_MEDIO_SOPORTE_€_SEMESTRE
contiene la columna TRIMESTRE con valores de 1 a 4. Se usa esa columna.
La fila 3 corresponde a Obras y Equipamientos, primer trimestre, radio,
C 100 MADRID, 1.391,04 EUR sin IVA y 1.683,1584 EUR con IVA. En su grupo
hay 21 etiquetas, 59.834,02 EUR sin IVA, cuota de esa etiqueta del 2,32 %
y HHI de 1.377,07. La cuota corresponde a la etiqueta completa y puede
repetirse en varias filas. No sumar cuotas repetidas.

Las vistas por unidad anual, campaña trimestral y soporte trimestral son
alternativas. La tercera carece de clave de campaña. Se rechaza cruzar
sus filtros, incluso si solo hay una campaña en el trimestre. La unidad
promotora, el medio y el soporte son conceptos diferentes. No se acredita
agencia, adjudicatario, propiedad, comisión, bruto/neto comercial ni pago.
No comparar directamente con los costes de la memoria vasca.

### Conciliación reproducible

| Ejercicio | Unidades | Filas campaña | Filas soporte | Ejecución sin IVA (EUR) | Con IVA (EUR) | Sin conciliar | Grupos sensibles (filas) |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2024 | 17 | 183 | 1.774 | 8.882.028,14 | 10.747.254,05 | 0 | 2 (102) |
| 2025 | 15 | 212 | 1.908 | 8.614.105,15 | 10.423.067,23 | 0 | 1 (104) |

- 2024 SHA-256 `6c5b6117b597908110cab35544eed2e0918c840bce5863136bae915d4ba2cf50`
- 2025 SHA-256 `c4edff3b989bed574a9f05291b4cd4c2cb379061335f6172a2609f4d2bfc7cb7`

Los totales anuales usan únicamente la hoja por unidad. Se suman los valores
decimales antes de redondear, con y sin IVA por separado. Para comparar al
céntimo se redondea primero al microeuro y luego al céntimo, ambos a mitad
hacia arriba. rounding_sensitive marca las filas de grupos que discreparían
sin el primer redondeo. El campo con sufijo _eur conserva el decimal leído.
No reconstruir totales sumando los campos individuales _cents.

Se comprueban las tres vistas por unidad anual y las dos de detalle por
unidad y trimestre observado. Las diferencias permanecen como unreconciled.
Solo se calcula distribución sin IVA con base positiva al céntimo y ambos
controles superados, por etiqueta exacta de soporte dentro de un mismo libro,
unidad, trimestre y medio. Se conservan filas idénticas en posiciones distintas.
La conciliación comprueba sumas, sin garantizar cobertura de toda la actividad
municipal ni exactitud de cada asignación individual.

## Generalitat de Catalunya · ejecución 2024 y 2025

Fuente de los datos y de los campos, [Generalitat de Catalunya, 8d5a-6vsk](https://analisi.transparenciacatalunya.cat/d/8d5a-6vsk).
Consultar el [diccionario oficial](https://analisi.transparenciacatalunya.cat/api/views/8d5a-6vsk.json)
y las [condiciones de reutilización](https://web.gencat.cat/ca/avis-legal).
Extracción y cálculos propios. Citar la Generalitat, el conjunto, la fecha de
actualización del origen (modified cuando esté disponible) y la de captura.
La publicación de estas transformaciones no supone aval institucional.

Con el operador privado anterior y el mismo esquema PostgreSQL, ejecutar

```sh
export PYTHONPATH=tools
python -m institutional_ads.ingest import --archive "$ARCHIVE" --catalog catalunya-2024
python -m institutional_ads.ingest import --archive "$ARCHIVE" --catalog catalunya-2025
```

Cada adquisición pide un ejercicio de ejecución ordenado por ID Socrata.
Máximo 32 MiB y 40.000 filas, con una fila adicional de detección de exceso.
El original .rows.json y su manifiesto .json se guardan por SHA-256. El
adaptador socrata-net-v1 verifica año, ID único, campos e importes firmados.
Antes de publicar una extracción nueva se consultan en origen el recuento y
la suma por tipo de gasto. control_url y control_rows conservan esa referencia.
Una discrepancia, un límite o un fallo de control bloquean la nueva publicación.
Las dos consultas no son una transacción en origen. El control agregado no
certifica individualmente las inserciones ni detecta cambios compensados.

Una repetición de la versión publicada usa el archivo verificado sin red.
Para actualizar usar --refresh. Si cambia la huella se conserva otra versión.
Con una base vacía, aun disponiendo del JSON, hace falta conectividad para
validar los agregados. El lector MCP no descarga datos ni requiere permisos nuevos.

### Consulta autenticada con institutional_ads

```json
{"catalog":"catalunya-2025","campaign_exact":"CALOR ESTIU","awardee":"CARAT","support":"SER","expense":"media"}
```

campaign_exact exige el nombre publicado y campaign busca un fragmento.
Elegir solo uno. unit identifica el órgano promotor, awardee el adjudicatario,
medium el tipo de medio y support el soporte. Salvo campaign, los filtros son
literales y exactos. El nombre puede repetirse en varias unidades. Comprobar
la unidad antes de atribuir un total a un órgano. expense distingue media
y creative. La creatividad carece de soporte en estas capturas.

filter_totals devuelve el recuento y net_cents de todo el filtro por tipo de
gasto antes de paginar. scope describe el ejercicio, incluso al consultar
una sola fila. No acumular totales entre páginas. Para seguir usar next_offset
como offset y verificar que se conserva la huella. Para recuperar una fila
enviar solo catalog y su id como card_id. La referencia de origen usa :id,
que puede cambiar al sustituirse el conjunto. Conservar también SHA-256 y
posición row desde 1. No deduplicar por importe ni por nombres.

El neto excluye comisión de agencia e IVA. Se conservan vat_raw y
agency_commission_raw tal como se publican, sin interpretar escalas ni
calcular un bruto. El dato de IVA aparece como 0.0021. No acredita pago
al soporte, propiedad, identidad fiscal ni función de agencia por sí solo.
Se mantienen los signos originales. Evitar HHI o cuotas sobre series
negativas y comparaciones con importes municipales de distinta base.

### Control de la captura revisada

| Ejercicio | Filas medios | Neto medios EUR | Filas creatividad | Neto creatividad EUR | Filas negativas |
|---|---:|---:|---:|---:|---:|
| 2024 | 9.601 | 48.485.358,37 | 163 | 3.295.417,38 | 0 |
| 2025 | 30.644 | 52.600.787,41 | 180 | 4.190.586,31 | 2.539 |

En los cuatro grupos coincidieron el recuento y la suma con el cálculo del
portal. Los datos se limitan a lo publicado para esos ejercicios. En la
consulta de ejemplo se observaron 120 filas por 44.341,99 EUR netos en
2025 y una por 3.744,50 EUR en 2024. Las filas con distinto ID conservan
importes idénticos cuando así lo indica la fuente.

- 2024 SHA-256 `1ed988327d02a8a2af5882389cbfcc7c9c2ac96f1795f2caad4b1d0cc26098f7`
- 2025 SHA-256 `3f13fb39402cd666199cdf787f47c61bab05cf1993dcc6bee7da60cc25f0cca0`

## Junta de Castilla y León · serie anual por consejería, medio y tipo

Fuente de la extracción y los cálculos propios, [Junta de Castilla y León,
Publicidad institucional](https://analisis.datosabiertos.jcyl.es/explore/dataset/publicidad-institucional/),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.es_ES).
El [enlace de la Junta](https://datosabiertos.jcyl.es/web/jcyl/risp/es/sector-publico/publicidad-institucional/1284889668439.csv)
redirige al portal de análisis. El operador usa directamente el destino HTTPS
autorizado y obtiene un único CSV para todos los ejercicios. Con la misma base
de publicidad y el operador privado de las secciones anteriores, ejecutar

```sh
export PYTHONPATH=tools
python -m institutional_ads.ingest import --archive "$ARCHIVE" --catalog castilla-y-leon
```

La repetición de la versión publicada verifica y reutiliza el archivo sin red.
Para actualizar usar --refresh. Se conservan el CSV original por SHA-256 y su
manifiesto. Antes de publicar una nueva extracción se contrastan recuentos e
importes por año y tipo con una segunda consulta al portal (control_url).
Se suman decimales sin redondear las filas. El campo oficial es double y se
tolera hasta 0,000001 EUR de diferencia en el agregado por representación
binaria. Se rechazan cambios de formato, filas multilínea, controles incompletos
o discrepantes, más de 40.000 filas o más de 100 grupos. Un fallo preserva la
versión publicada. La conciliación es agregada y no valida cada asignación.

### Consultas mediante institutional_ads

```json
{"catalog":"castilla-y-leon","published_label":"Diario de Burgos","medium":"Prensa","year":2025}
```
```json
{"catalog":"castilla-y-leon","label_contains":"Burgos","year":2025}
```
```json
{"catalog":"castilla-y-leon","card_id":"csv-4745"}
```

unit filtra Consejería, medium filtra Tipo y published_label filtra Medio,
todos por valor exacto. label_contains busca un fragmento literal sin distinguir
mayúsculas. Omitir year para consultar la serie. Comprobar la huella entre páginas.
filter_totals incluye todas las filas seleccionadas por año y tipo, antes de
paginar. No acumular páginas. year_not_published indica un ejercicio ausente
de la captura. La posición física cuenta la cabecera como fila 1. Para reproducir
la referencia conservar el archivo y la huella, pues el orden puede cambiar.

La distribución usa el importe de cada etiqueta exacta dentro de su año,
consejería y tipo, antes del filtro de texto. El HHI suma cuadrados de cuotas
en escala 0–10.000. Cada etiqueta tiene una cuota aunque aparezca en varias
filas. Si algún total por etiqueta es negativo o la base es cero se omite la
distribución. Agencia figura como categoría propia. No se presupone que una
agencia sea adjudicataria ni se suma con otros tipos para inferir gasto final.
El CSV no precisa IVA, comisiones, campaña, pago, NIF, propiedad o provincia.
Encontrar Burgos en la etiqueta no identifica un territorio. Para cruzar con
contratación, subvenciones o BORME hace falta acreditar por separado la
sociedad y el periodo de vinculación con la cabecera. No se enlaza por nombre.

### Captura contrastada

SHA-256 `eca91dafbdee7a91e892ec6b1a60236f619e963735772b9458026b2a205c548d`.
El CSV contiene 5.244 filas de 2014 a 2025. Conciliaron los 65 grupos presentes.
La etiqueta Diario de Burgos de tipo Prensa tiene diez filas en cada uno de
los dos últimos ejercicios. En 2024 suman 840.423,83 EUR y en 2025 suman
888.863,1116 EUR. La fila 4.745 de Cultura, Turismo y Deporte de 2025 publica
55.070,6816 EUR y representa el 6,65 % de 827.990,2162 EUR de esa consejería
en Prensa. Se mantienen los cuatro decimales originales cuando constan.

## Del anuncio al expediente de una sociedad

El cliente sigue usando institutional_ads. Cada adaptador identifica su
granularidad, periodo, dimensiones y base del importe en capabilities.
Los resultados originales conservan sus referencias y sus filtros propios.

| Fuente | Unidad de revisión | Qué permite documentar |
|---|---|---|
| Gobierno Vasco | Ficha con periodo literal | Solo consulta. Fechas ambiguas y tablas anidadas requieren revisión aparte |
| Madrid | Soporte trimestral | Operador o editor durante el trimestre. Nunca se enlaza con la hoja de campañas |
| Generalitat | Fila anual | Contratista en awardee y operador o editor en support se revisan independientemente |
| Castilla y León | Consejería, etiqueta, tipo y año | Operador o editor de una etiqueta, o agencia si el tipo publicado es Agencia |

La referencia común es catálogo, versión de adaptador, SHA-256 del original,
ID de fila, campo y etiqueta literal. No hay diccionario global de marcas.
Una fila revisada no habilita el resto de filas del mismo contrato o año.
La comprobación temporal exige todo el año o trimestre de la fila. El año
de la memoria vasca no sustituye a las fechas de su ficha.

### Revisión privada del operador

La vinculación requiere una revisión documental humana previa. Comprobar en
la publicación oficial la razón social y su NIF, el objeto, órgano, lote,
rol y vigencia. Registrar solo la relación demostrada. Para vincular un
soporte hace falta prueba específica del operador o editor, aunque conste
quién contrató la publicidad. Si falta esa prueba, dejar el campo sin revisar.
Un cambio de operador dentro del periodo impide atribuir la fila completa.
El servidor valida estructura, dominio oficial permitido, NIF español de SA/SL
y alcance. No visita la URL ni certifica automáticamente el contenido de la cita.
La confianza procede del operador que revisa la fuente y controla el fichero.

Ejemplo ficticio de estructura, sin valor probatorio. Reemplazar todos los datos
por los de la revisión independiente, fuera de Git. Cada campo de la revisión
puede aparecer en la respuesta MCP. No incluir secretos ni datos personales.

```json
[{
  "catalog":"catalunya-2025", "adapter":"socrata-net-v1",
  "sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "card_id":"row-fixture", "field":"awardee", "label":"Ficticia",
  "role":"contractor", "nif":"B12345674", "legal_name":"FICTICIA SL",
  "valid_from":"2025-01-01", "valid_to":"2025-12-31", "reviewed_on":"2025-12-31",
  "url":"https://www.boe.es/ejemplo-ficticio", "locator":"Anexo ficticio, lote 1",
  "scope":"Ejemplo de organismo, campaña, producto y soporte"
}]
```

Los roles permitidos son contractor para awardee, operator o publisher para
support, y esos dos últimos o agency para published_label según el tipo.
La lista de dominios está en institutional_ads/identity.py. Las referencias
múltiples activas para un mismo campo se dejan en revisión. No combinar
periodos parciales. Al cambiar el documento, el adaptador o el ID hay que
volver a contrastar la evidencia. Retirar entradas revocadas y sustituir el
fichero atómicamente. Se relee en cada consulta. Mantener el histórico de
revisiones en el archivo privado del operador.

Para activar, usar MCP_TOOLSET=procurement-research,advertising-research,
ADS_READ_DSN del lector de ads.published y ADS_REVIEW_FILE con ruta absoluta
al JSON privado, montado en solo lectura, de titularidad del usuario del
servicio o root, sin escritura de grupo o terceros. Máximo 500 entradas y
512 KiB. Sin el fichero se mantiene la consulta ordinaria y no se habilita
el lector de publicidad en el expediente. El ejecutor filtra las credenciales
de escritura. No hay cambios de esquema ni nuevas herramientas. Para desactivar
el cruce retirar ADS_REVIEW_FILE de la configuración del proceso.

### Consulta

En institutional_ads revisar review_status y corporate_review.links por campo.
Solo documented permite seguir el vínculo. unknown indica falta de prueba.
needs_review cubre ambigüedad, rol incompatible o cobertura temporal insuficiente.
outside_period no acredita vigencia en el periodo consultado. Si el archivo
no está configurado o no se puede leer, no interpretar el resultado como ausencia.

Para una fila documentada pasar a procurement_company_dossier los valores de
evidence. Usar nif en identifier, legal_name en name y catalog, card_id y sha256
en ads_catalog, ads_card_id y ads_sha256. Conservar el esquema fiscal publicado
en contratación y elegir explícitamente paquetes y fechas de análisis. Ejemplo
sintético para un operador con la fuente BDNS local habilitada

```json
{"identifier":"B12345674","name":"FICTICIA SL","periods":["2025-01"],
 "award_from":"2025-01-01","award_to":"2025-12-31","bdns_mode":"local",
 "ads_catalog":"catalunya-2025","ads_card_id":"row-fixture",
 "ads_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
```

El expediente vuelve a consultar una sola fila publicada dentro del presupuesto
total de 23 segundos, con un máximo de 3 segundos para publicidad. Exige el
mismo original, NIF y razón social literal y que la ventana contenga el periodo
completo de la fila. Los paquetes de contratación se seleccionan aparte. El
bloque advertising no entra en la cronología de adjudicaciones y concesiones.
Cuando linked es falso no se atribuye importe. El expediente sigue disponible
como parcial ante conflicto, cambio de captura, falta de cobertura o error.
El nombre en BORME sigue siendo candidato. No sumar flujos, inferir cobros,
titularidad, relaciones personales o irregularidades.

### Cómo comparar los totales de dos consultas

En la respuesta textual y en `structuredContent`, `catalog` identifica el
catálogo y `applied_filters` recoge los filtros efectivos con sus nombres
públicos. Incluye la vista `kind` implícita de Madrid cuando procede.
`offset` solo elige la página, y los parámetros de calendario solo comparan
fechas. La captura se identifica por `source.sha256`.

`filter_totals_scope.status=all_matching_rows_before_pagination` indica que
cada grupo de `filter_totals` abarca todas las coincidencias en la captura,
incluso en una página vacía. `group_by`, `amount_field`, `currency` y `basis`
detallan agrupación, unidad y base fiscal. En Cataluña, salvo consulta por
ID de fila, `unfiltered_dimensions` enumera las dimensiones sin filtro
explícito. Un total por campaña puede incluir más soportes y agencias que
el de una selección de esa misma campaña. Para responder, usa el grupo y
los filtros pedidos. Contrasta también la versión antes de comparar cifras.

Madrid y Euskadi indican `not_supported`. Si falta la captura o el ejercicio
se indica `unavailable` o `year_not_published`. En estos casos se omite
`filter_totals`. Ni `scope` (catálogo) ni `results` (detalle de página)
sustituyen el total filtrado.
