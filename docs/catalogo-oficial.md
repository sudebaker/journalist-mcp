# Catálogo oficial · fase 2

La herramienta `official_sources` selecciona fichas locales de la [auditoría nacional](matriz-fuentes-oficiales.md). La versión 2.1 registra 51 entradas, una de ellas descartada. Es una selección parcial. La licencia declarada por una ficha no implica autorización para publicar originales. Los datos efectivos y la vigencia de cada serie requieren una consulta independiente.

## Acceso

Agregar `official-catalog` a la selección explícita de toolsets del servidor que vaya a utilizar el catálogo. Por ejemplo, en una instancia aislada con autenticación y su propio directorio de trabajo:

```sh
MCP_TOOLSET=procurement-research,advertising-research,official-catalog ./server -config /ruta/aislada/config.yaml
```

Copiar junto a la configuración el archivo configs/toolsets.yaml de esta versión. Mantener el control de acceso del cliente. El grupo nuevo por sí solo permite consultar las fichas. Ni registra las herramientas citadas en related_tools ni amplía sus permisos. Comprobar siempre tools/list. Las configuraciones antiguas sin archivo de toolsets ni selección explícita descubren todos los manifiestos, incluido el nuevo.

El servidor Go gestiona autenticación, permisos y ejecución. El proceso Python usa el contrato de las demás herramientas documentales y PyYAML ya instalado. No abre conexiones, sigue enlaces ni recibe rutas. La copia local revisada en Git es la caché del catálogo. La actualización es explícita. No hay TTL que permita asumir vigencia.

## Preguntas y respuestas

Enviar argumentos de tools/call a official_sources. Una consulta con filtros conocidos evita pedir el vocabulario.

| Argumentos | Interpretación |
|---|---|
| `{"facets":true}` | Materias, ámbitos, medidas y periodos de referencia. Los valores son independientes, no un producto de combinaciones válidas. |
| `{"topic":"presupuestos","territory":"Navarra","period":"2026","measure":"pagos"}` | CSV de partidas de Navarra. No prueba pagos a un proveedor. |
| `{"territory":"Aragón","topic":"presupuestos","period":"2025"}` | Ruta compartida CIMCANET. La muestra del selector es de 2026. El fichero de 2025 queda por verificar. |
| `{"topic":"convenios","territory":"Cataluña","period":"1982"}` | Registro de convenios, referencia JSON de la muestra. |
| `{"topic":"convenios","territory":"Comunitat Valenciana"}` | Sin ficha utilizable en este corte. excluded_sample informa del error de columnas. |
| `{"measure":"convenios colectivos"}` | Sin coincidencia. El registro de convenios de colaboración responde a otra pregunta. |
| `{"topic":"convenios","limit":2,"offset":0}` | Hasta dos fichas, orden estable dentro de la versión. Conservar filtros y usar next_offset hasta null solo si se necesita el resto. |

Los filtros se intersectan por igualdad, ignorando mayúsculas, diacríticos y espacios redundantes. period es texto, por ejemplo 2022/23. Por defecto se devuelven cinco fichas. El máximo es diez. Las páginas no hacen consultas remotas. Si cambia catalog_version, reiniciar desde offset 0. facets ignora offset y limit.

España agrupa rutas nacionales. Estado designa la AGE. Para un territorio se incluyen sus fichas y los selectores autonómicos aplicables. No se atribuyen automáticamente series nacionales a un municipio. Entidades locales selecciona CONPREL. En la consulta territorial, verificar además España si procede una fuente transversal.

total_sources cuenta fichas candidatas después de filtrar y excluir. partial describe una página disponible de un catálogo parcial. empty_page indica desplazamiento agotado. no_catalog_match nunca prueba ausencia de actividad. excluded_count cuenta descartes y excluded_sample muestra hasta tres motivos. El resultado conserva en texto los mismos límites que en la ficha. Las rutas con periodo solicitado sin comprobar se señalan en gaps y period_unverified_count. Una muestra mensual no acredita todo un año. Los campos null se desconocen o no aplican.

## Comprobar una distribución sin descargar datos

Desde la raíz, escoger una ficha que tenga adapter. Ejemplos:

```sh
PYTHONPATH=tools python3 -m official_sources.inspect_metadata navarra.gastos.2026
PYTHONPATH=tools python3 -m official_sources.inspect_metadata cataluna.convenios
```

El operador hace una sola consulta de metadatos por identificador local. CKAN usa package_show y exige un recurso único con URL y formato revisados. Socrata consulta la vista por identificador. Se comprueban licencia y marca temporal de metadatos CKAN o de filas Socrata. Sin búsqueda libre, credenciales ambientales, paginación remota, redirecciones ni reintentos. HTTPS en orígenes permitidos, conexión 3 s, espera de lectura 5 s, control de 10 s entre bloques y 512 KiB de respuesta decodificada.

metadata_match significa coincidencia de los campos controlados. La huella corresponde al JSON recibido, no al CSV ni al contenido completo de la vista. No detecta cualquier cambio silencioso de filas o esquema. review_required indica cambio de fecha o licencia. unverified indica fallo de acceso, identidad o estructura. Ambos devuelven salida distinta de cero y conservan la ficha anterior. El operador nunca convierte una distribución rechazada en utilizable.

Para incorporar otra distribución revisar primero el editor, la licencia, una muestra, sus claves y la cobertura. Usar un id local estable, dataset y resource oficiales cuando existan o identificadores locales cuando solo haya un portal. Documentar la diferencia entre corte, firma y publicación. Revisar la lista de orígenes antes de habilitar una nueva comprobación externa. Actualizar checked y version mediante revisión del registro. Las claves de observación son localizadores propuestos, sin garantía de unicidad para importar.

## Compatibilidad y pruebas

list_sources mantiene su búsqueda de manifiestos por sufijo. datosgob_fetch y ckan_fetch buscan metadatos por texto y cohesion_fetch consulta ciclos de un conjunto europeo concreto. No se ejecutan para seleccionar una ficha. Las herramientas de contratación, BDNS, BORME y publicidad conservan sus propios controles.

```sh
python3 -m pytest -q tests/common tests/tools/test_list_sources.py tests/tools/test_official_sources_mcp.py
go test ./cmd/server ./internal/config
```

La última prueba Python compila el servidor Go, utiliza loopback con clave efímera y directorio temporal, y verifica autenticación, descubrimiento y llamadas. No requiere bases ni modelo. La [ejecución presupuestaria](ejecucion-presupuestaria.md) tiene un grupo de lectura independiente desde la fase 3.

Para el inventario institucional, `{"id":"igae.invente"}` remite a [public_entities](invente.md). La ficha nacional describe la fuente. La herramienta opcional consulta solo las entidades archivadas por el operador.

Para liquidaciones locales definitivas de 2024, `{"id":"hacienda.conprel.definitiva"}` enlaza [local_accounts](conprel.md). Los avances agregados tienen fichas distintas.

Para el registro local y las participaciones, `{"id":"hacienda.bdgel"}` remite a la vista [registry de local_accounts](bdgel.md). Seleccionar Entidades locales y comprobar las provincias revisadas.

Para fiscalización, `{"id":"estado.fiscalizacion"}` enlaza [audit_reports](fiscalizacion.md). El catálogo orienta hacia las fichas del Tribunal de Cuentas. La búsqueda local no sustituye al BOE ni al informe original.

La entrada `cyl.fiscalizacion` remite a la vista `authority: cyl` de [audit_reports](fiscalizacion.md). Cobertura documental de tres fichas y dos boletines, sin consulta por texto íntegro.

## Fiscalización y recursos por territorio

El contraste de 28/12/2026 recoge los 13 OCEX enlazados por [ASOCEX](https://asocex.es/) y las diez autoridades autonómicas del [directorio del TACRC](https://www.hacienda.gob.es/es-es/areas%20tematicas/contratacion/tacrc/paginas/otrostribunales.aspx). El Tribunal de Cuentas y el TACRC se consultan aparte. Esta relación no determina la competencia sobre un contrato concreto ni incluye todos los órganos locales.

Buscar con `{"topic":"fiscalización","territory":"Aragón"}` o `{"topic":"recursos contractuales","territory":"Cataluña"}`. En las nuevas fichas, usar `example_query` solo si la herramienta de `related_tools` está autorizada y la edición disponible. `directory` conserva la vía de descubrimiento y `url` identifica el documento o su ficha de descarga.

Los 13 OCEX y los diez órganos autonómicos del directorio tienen al menos un documento revisado por órgano. Se mantienen aparte las dos fuentes estatales. No se afirma exhaustividad por territorio, ejercicio, comprador o tribunal. En una instalación sin las ediciones correspondientes, las fichas catalogadas no acreditan disponibilidad del índice.

La verificación de los portales de Castilla-La Mancha, Galicia y Castilla y León requirió completar temporalmente la cadena TLS con certificados intermedios del emisor validados contra las raíces del sistema. Si la cadena no se valida, detener la descarga. No desactivar la comprobación TLS ni cambiar las raíces del servidor. En Baleares abrir la ficha oficial y seleccionar Informe. El enlace corresponde a la ficha y el hash al PDF.

## Contrato documental opcional v1

En `tools/call`, añade `include_documents: true` a los argumentos de la consulta habitual. Si lo omites o es falso, la salida conserva su forma anterior. Ejemplo de parámetros MCP para un archivo que contenga el informe solicitado.

```json
{"name":"audit_reports","arguments":{"number":"1607","include_documents":true}}
```

El JSON del contenido textual añade `documentary` con `schema=journalist.documents.v1`, herramienta, cobertura, límites, siguiente desplazamiento e ítems de **esa página**. El estado de la consulta rige incluso cuando no hay ítems. Las facetas carecen de documentos. Conservar la respuesta junto a la referencia. `record` es un JSON Pointer local a la respuesta original (cadena vacía para la raíz). Para citar fuera de ella usar editor, fuente, identificador, rol, enlace, versión, localizador y fechas.

| Herramienta | Unidad y precaución |
|---|---|
| official_sources | El registro distingue directorios, fichas y recursos directos. La fecha de revisión del catálogo no acredita disponibilidad actual. |
| budget_execution | Libro XLSX del corte, hoja y celdas si están cargadas. |
| local_accounts | ZIP de liquidación y huella separada del miembro en el localizador. En BDGEL cada formulario POST identifica una respuesta distinta. |
| public_entities | Respuestas de entidad y diccionarios de INVENTE por separado. Conservar el tipo de coincidencia. |
| administrative_agreements | La huella del registro JSON no verifica el convenio ni sus anexos. Cada enlace se identifica por su campo. |
| audit_reports | Informe, ficha, corrección y resolución se conservan separados cuando constan. En TCu la resolución corresponde al XML del BOE. En una ficha interactiva la huella del informe no verifica el HTML. |
| procurement_appeals | Resolución y revisiones independientes, con páginas cuando constan. Una cabecera no acredita el fallo. |

### Interpretación

- `kind` distingue original, annex, card, directory y query (POST). `role` identifica el objeto descrito. El formato corresponde al objeto. `original_unavailable_reason` señala referencia indirecta, POST, ausencia de enlace, referencia inválida o retirada. Un valor nulo no garantiza disponibilidad.
- `version` usa el SHA-256 cuando se conoce. `record_version` identifica la versión de registro o catálogo si consta. `digest.of` identifica los bytes esperados. Solo con `digest.applies_to_get=true` se puede comparar la descarga directa con esa huella. Comprobarla antes de citar. Una discrepancia requiere revisión y conservación separada de versiones. Nunca usar la huella de la ficha para validar un anexo.
- `state` distingue reference (sin huella), manifest_only (solo metadatos), snapshot (captura), last_good (comprobación fallida o revisión pendiente) y withdrawn (retirada explícita, enlace suprimido en la proyección). No deducir retirada de una ausencia o un error. No hay vigilancia nueva de retiradas. Consultar `checks`, `verification`, conflictos y fechas con su significado original.
- La proyección no hace peticiones de red ni acepta destinos del cliente. El consumidor debe aplicar permisos, lista de destinos, controles de red y redirecciones, tamaño y formato antes de cualquier descarga. `license` nula indica condiciones sin acreditar. El acceso a una cita no concede derecho de reproducción.

## Comprobación reproducible de disponibilidad

Desde la raíz, `python3 -m pytest -q tests/tools/test_document_availability.py` prueba un servidor aislado sin los permisos especializados y otro con las herramientas habilitadas pero sin los archivos. Cada instancia usa una clave aleatoria de laboratorio, exige autenticación y comprueba el esquema mediante `tools/list`. El catálogo incorporado sigue disponible. El ensayo no mide la disponibilidad del portal externo.

Para el control positivo, configura rutas privadas a índices de lectura mediante `BUDGET_ARCHIVE`, `AGREEMENTS_ARCHIVE`, `INVENTE_ARCHIVE`, `LOCAL_ACCOUNTS_ARCHIVE`, `AUDIT_REPORTS_ARCHIVE` y `APPEALS_ARCHIVE`. Ejecuta `CHECK_DOCUMENT_ARCHIVES=1 python3 -m pytest -qs tests/tools/test_document_availability.py`. No realiza adquisiciones ni imprime claves. Los controles corresponden a una muestra concreta. Si el archivo crece, revisa las expectativas negativas antes de interpretar una diferencia.

| Familia y control | Consulta local | Control negativo |
|---|---|---|
| Presupuesto de Galicia, octubre de 2026 | available | outside_reviewed_scope |
| Convenios catalanes por firma en 2025 | partial, páginas distintas | not_in_sample |
| INVENTE por código | partial | not_in_sample |
| Liquidación de Burgos, capítulo 2, 2024 | available | not_in_inventory |
| Tribunal de Cuentas, informe 1607 | partial | not_in_sample |
| TACGal, resolución 33/2025 | partial | not_in_sample |

Muestra de laboratorio sobre el contrato v1 de `927a843` y catálogo 2.1. Las seis familias rechazaron el acceso en la instancia restringida y devolvieron `unavailable` sin sus archivos. Un manifiesto puede seguir identificando los bytes esperados. El ensayo no cubre todas las publicaciones de cada familia ni acredita vigencia. Los cruces de liquidaciones y concesiones individuales se ensayan por separado con fixtures en `tests/procurement/test_local_contrast.py` y `tests/common/test_grant_chain.py`.
