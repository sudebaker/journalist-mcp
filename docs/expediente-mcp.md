# Expediente empresarial por MCP

El servidor anuncia `procurement_company_dossier` cuando se selecciona explícitamente `procurement-research` y su lista de herramientas lo incluye. El perfil tiene 14 herramientas. Con advertising-research se añade institutional_ads y el catálogo combinado tiene 15. Véanse los [procedimientos opcionales](research-prompts.md). El perfil sin red `procurement` conserva sus diez herramientas. La configuración independiente sin lista de perfiles excluye el expediente. El cliente debe descubrir y permitir el nombre. Este cambio de servidor no habilita la herramienta en el chat de Aristeo.

## Consulta de ejemplo con identidad ficticia

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {
    "name": "procurement_company_dossier",
    "arguments": {
      "identifier": "B12345678",
      "scheme": "NIF",
      "name": "SOCIEDAD DE EJEMPLO SL",
      "periods": ["2025-01"],
      "award_from": "2025-01-01",
      "award_to": "2025-12-31",
      "execution_nuts": "ES412",
      "borme_from": "2025-01-02",
      "borme_to": "2025-01-02",
      "limit": 3
    }
  }
}
```

El identificador y la denominación deben proceder de evidencia publicada. La validación de formato no acredita la titularidad del NIF. Cada canal compara exactamente el esquema publicado, NIF o CIF, y su valor. El filtro NUTS solo limita la ejecución contractual. Omitirlo permite consultas nacionales. Los paquetes de publicación y las fechas de adjudicación son dimensiones independientes. Se admiten de 1 a 12 paquetes distintos, sin mezclar el año con sus meses. El campo opcional `datasets` selecciona uno o varios de `placsp_minor`, `placsp_profiles` y `placsp_aggregated`. Por defecto se consultan los tres por separado.

BDNS consulta el identificador nacional con el mismo intervalo de adjudicación, hasta 367 días inclusivos. BORME consulta por nombre en el [archivo provincial configurado](borme-archivo.md#activación-explícita-del-mcp) o en un intervalo nacional propio de 1 a 3 días en línea. Se limita la muestra por fuente a entre 1 y 5 elementos, con 3 por defecto.

## Lectura del resultado en chat

Si se desconoce la fecha de publicación, omitir juntos `borme_from` y `borme_to`. Con archivo configurado se busca en el último año registrado de la provincia. Sin archivo el MCP conserva contratación y BDNS, marca BORME como `not_queried` y devuelve estado parcial. Un solo extremo es inválido. La CLI mantiene ambos argumentos obligatorios.

El bloque de texto y la respuesta estructurada contienen el mismo JSON. La guía opcional `reading_guide` resume los paquetes de publicación realmente disponibles por canal, las fechas de adjudicación y concesión y la ventana independiente de publicación mercantil. Un paquete anual no selecciona los doce archivos mensuales. `shown` cuenta la muestra. `eligible_observations` cuenta observaciones elegibles del canal, que pueden superar la muestra. `limit_reached` indica que se alcanzó el límite, sin afirmar que haya más registros.

Interpretar `outcome` junto con `status`. `not_found_in_scope` solo describe la parte consultada, incluso con paquetes ausentes. `not_queried` indica que no se inició la consulta, `failed` que falló y `unavailable` que faltan datos para el análisis. Repetir una llamada idéntica no incorpora archivos ausentes. Cambiar el alcance o reintentar un fallo transitorio sí puede aportar información.

Para citar una concesión, usar `consulta_registro_BDNS` con código, fecha y beneficiario publicado. `bases_reguladoras_solo_contexto` enlaza las normas. Ningún campo acredita el pago. Si falta espacio se omite la guía antes de sacrificar evidencia. Se conservan los registros originales en `sources` y las referencias de `timeline_sample`.

## Evidencia y límites

La misma respuesta JSON se ofrece en `structuredContent` y en el texto para clientes anteriores. Conservar las fuentes y argumentos junto a `timeline_sample`.

- Para contratación, conservar `analysis_reference.reference_id` y repetir `evidence_replay` con el identificador y la versión exactos para localizar el documento. No sumar canales que puedan solaparse.
- Para BDNS, distinguir `explicit_fiscal_id_in_record` de `fiscal_id_query_only`. Contrastar código, fecha y beneficiario al abrir `record_lookup_url`. Las bases reguladoras no prueban una concesión individual ni su pago.
- Para BORME, la coincidencia nominal sigue siendo candidata. Verificar boletín, sección, número de anuncio y texto antes de atribuir actos. La cronología no acredita relaciones societarias actuales ni irregularidades.

Consultar `status`, `missing_periods`, `sample_truncated`, `result_limit_reached` y `coverage_status`. Una fuente que exceda el tiempo o el presupuesto de 24 000 bytes devuelve `unavailable`, `data: null` y un código de error. Las otras mantienen sus referencias. Un expediente parcial es una respuesta MCP válida. Una muestra vacía no prueba ausencia. El JSON del expediente tiene un límite de 256 000 bytes antes de duplicarse en los dos formatos.

Se requiere un rol PostgreSQL lector en `PROCUREMENT_READ_DATABASE_URL`. Solo el subproceso contractual recibe esa conexión y ejecuta consultas de solo lectura. BDNS y la modalidad en línea de BORME llaman a fuentes públicas con destinos fijos, sin seguir redirecciones. Los parámetros de cliente no seleccionan URL, ejecutables, credenciales ni archivos locales. Los plazos por canal contractual, BDNS y BORME son 3, 5 y 9 segundos respectivamente. El presupuesto compartido es de 23 segundos y el proceso se limita a 26, por debajo de los 30 segundos de escritura HTTP. Estos límites no incluyen la espera en cola bajo carga.

## Prueba aislada

Con las dependencias de desarrollo instaladas, ejecutar desde la raíz. El ejecutable se genera fuera del directorio del piloto.

```sh
test_dir=$(mktemp -d)
go build -o "$test_dir/server" ./cmd/server
python tests/procurement/dossier_mcp_smoke.py "$test_dir/server"
```

La prueba crea un servidor temporal autenticado en loopback con datos sintéticos. Comprueba descubrimiento, rechazo de intervalo inválido y una respuesta parcial con contrato reproducible mientras BORME simula una demora de 65 segundos. No necesita servicios externos.

## Actos societarios de la sección A

Cada elemento de `timeline_sample` con tipo `corporate_publication` conserva el anuncio original y sigue siendo un candidato por nombre. Cuando procede de la sección A, incluye un bloque opcional `corporate_events`. No cambia la llamada MCP. La fecha que ordena la cronología es la de publicación.

| Campo | Interpretación |
|---|---|
| `reference.identificador`, `reference.numero_anuncio` | Documento provincial y anuncio. Ambos permiten localizar la fuente. |
| `corporate_events.publication_date` | Día del boletín. |
| `events[].act_index` | Posición desde cero en `record.metadata.actos`, con el texto original. |
| `events[].registry` | Hoja, inscripción y fecha registral si se reconocen sin ambigüedad. No implica fecha de efectos ni vigencia. |
| `events[].kind` | Cese o dimisión, nombramiento, revocación, reelección, mención de socio único, cambio de denominación o corrección. |
| `events[].role`, `events[].published_name` | Cargo y denominación o nombre tal como se mencionan. Un nombre puede designar a una persona física o jurídica. |
| `current_status`, `identity`, `extraction` | Vigencia sin verificar, menciones sin enlazar y extracción parcial. |

El alcance es la ventana de publicaciones solicitada. Una búsqueda de hasta tres días no reconstruye el historial de la hoja. Un cese y un nombramiento del mismo nombre se conservan como menciones separadas, sin resolver la identidad. Un cambio de denominación no crea un alias fiscal ni enlaza empresas. Una fe de erratas se conserva como una corrección pendiente de revisión, incluso si cita un nombramiento. Cuando se reconoce un cargo en ese texto, `role_mentioned` describe solo la mención. No se reescriben publicaciones anteriores.

La cronología omite duplicados de la misma referencia de documento y anuncio. Cada aviso conserva sus párrafos originales en la fuente. Se omiten párrafos idénticos al derivar menciones y se admiten hasta 32 por anuncio. La extracción se limita a encabezados y abreviaturas reconocidos. Una lista vacía, la falta de una fecha registral o `truncated` requieren revisar la publicación. Si el contenido derivado excede el presupuesto MCP se descartan las menciones derivadas y se mantienen los originales y sus referencias, con estado parcial.

Las pruebas usan datos ficticios siguiendo la estructura del [BORME de 3 de enero de 2025](https://www.boe.es/diario_borme/txt.php?id=BORME-A-2025-2-09) y del [BORME de 26 de febrero de 2026](https://www.boe.es/borme/dias/2026/02/26/pdfs/BORME-A-2026-39-09.pdf). El primero permite distinguir inscripción y publicación en años consecutivos. El segundo separa una rectificación y un cambio de denominación en anuncios distintos.

## Relaciones documentadas

`documented_relations.items` permite recorrer declaraciones de la muestra sin consultas adicionales. Cada elemento tiene `kind`, `subject`, `object` y `evidence`. El último es un puntero JSON dentro de la misma respuesta, por ejemplo `/timeline_sample/1`. Para citarlo fuera del expediente, conservar la referencia original del elemento señalado. Los índices pueden cambiar entre consultas.

- En contratación, el sujeto es el organismo con sus identificadores publicados de plataforma o DIR3. El objeto es el adjudicatario con el esquema y valor exactos que figuran en el contrato. Si falta un identificador admitido del organismo, el contrato permanece en la cronología sin proyectar el vínculo. El detalle se obtiene de la misma versión con `evidence_replay`.
- En BDNS, el sujeto contiene solo los niveles administrativos publicados. La autoridad sigue sin identificar fiscalmente. Ni el código de concesión ni el identificador de beneficiario identifican al concedente. El objeto recibe el identificador solicitado solo cuando figura expresamente en el beneficiario. En los demás casos se conserva la mención sin resolver. El registro no acredita pago.
- En BORME, el sujeto es la sociedad del anuncio, con hoja e inscripción cuando constan. Su vínculo con la consulta sigue siendo candidato por nombre. El objeto es una mención con forma societaria reconocida, como SL o SA, y queda sin identidad resuelta. El rol describe lo publicado, incluido un posible cese. Cada elemento conserva documento, anuncio e índices del evento y del párrafo original. Una corrección o cambio de denominación no crea vínculos adicionales. Los nombres sin forma societaria reconocida permanecen en el anuncio original.

La igualdad entre denominaciones no enlaza entidades. La lista solo representa la muestra y no establece vigencia, titularidad actual, control efectivo ni relaciones indirectas. El límite es de 40 declaraciones. Si la proyección supera el presupuesto de respuesta, se omite primero la lista derivada con `truncated` y el motivo, conservando las referencias originales.

## Grupos documentados en anuncios de fusión

En la consulta habitual añadir `"include_group": true` y especificar el
NIF de una SA o SL. Por defecto la respuesta se conserva sin esta sección.
No se añaden herramientas ni llamadas de red. El operador selecciona y
revisa anuncios de la sección C del BORME. El índice provincial de la
sección A sigue aportando coincidencias nominales independientes.

`corporate_group` consulta todas las fechas del catálogo local por NIF
exacto, con independencia de los periodos de contratación, las fechas de
concesión y los filtros de la sección A. Si se indica CIF expresamente,
`requires_nif_scheme` conserva el filtro y evita atribuirle una equivalencia.
No se busca por nombre. Los límites de publicación del catálogo no prueban
continuidad territorial ni temporal. Se devuelven hasta cinco anuncios,
los últimos por fecha y CVE, con número de coincidencias e indicador de corte.

- `direct_wholly_owned` exige una declaración expresa de titularidad directa
  de todas las participaciones, los roles de absorbente y absorbidas y los
  NIF en sus párrafos de identificación. La búsqueda funciona desde la
  titular y desde cada participada. Las demás participadas dependen de la
  titular publicada. No son filiales de la empresa consultada por ese hecho.
- `wholly_owned` recoge la titularidad de todas las participaciones cuando la
  declaración no precisa la vía. El rol `holder` conserva esa incertidumbre.
  Solo `direct_holder` permite describir una titularidad directa declarada.
- `same_sole_holder_unidentified` recoge dos sociedades que declaran el mismo
  socio único sin identificarlo. `owner` queda nulo. La absorbente no se
  convierte en matriz por el hecho de absorber a la otra.
- Cada anuncio conserva URL, CVE, fecha de publicación, SHA-256 del XML y
  posiciones de los párrafos `/documento/texto/p` desde uno. Citar tanto la
  declaración como la identificación de cada sociedad. La fuente acredita
  lo declarado en el anuncio. No establece por sí sola el registro de la
  operación, la fecha efectiva, la situación actual o el perímetro contable.
  No encadenar relaciones entre anuncios ni consolidar importes.

### Preparación por el operador

1. Desde el documento oficial de BOE abrir su enlace XML. Verificar el CVE,
   el PDF firmado, la fecha, los párrafos de titularidad, los NIF y las
   eventuales correcciones. Conservar el original fuera de Git en directorio
   privado como `<sha256>.xml`. La huella comprueba integridad. La verificación
   de origen corresponde al operador.
2. Preparar una lista JSON de hasta 40 objetos con `cve` y `sha256`. Ejecutar
   desde la raíz con un destino nuevo, preservando versiones anteriores.

```sh
umask 077
PYTHONPATH=tools python -m procurement.company_groups "$ARCHIVO_XML" "$REVISION_JSON" "$CATALOGO_NUEVO"
```

3. Revisar la proyección y montar solo el catálogo en lectura. Configurar
   `GROUP_REVIEW_FILE` con su ruta y `GROUP_REVIEW_SHA256` con la huella
   impresa. El ejecutor limita ambas variables al expediente. Para revertir
   recuperar el par anterior o quitar ambas. El cliente no elige archivos.

El lector admite catálogos v1 y v2. El compilador genera v2 y mantiene las
estructuras anteriores. Reconoce también fichas de identificación separadas
por rol con NIF en el párrafo siguiente, y pares de sociedades con razón
social completa, NIF y declaración separada de titularidad íntegra. Citar
`name_paragraph` cuando el nombre y el NIF estén en párrafos distintos.
`counterparty_nifs` y `counterparty_role` delimitan las contrapartes del NIF
consultado dentro de cada anuncio. Desde una participada solo se señala
a la titular. Las demás sociedades del anuncio se conservan como contexto.
Una absorción asimilada, una fusión inversa o una sucesión universal por sí
solas no justifican atribuir el control de la absorbida a la absorbente.
Nunca transferir contratos de una empresa a otra.

### Revisiones y anuncios sustituidos

El operador puede cotejar hasta cuatro XML distintos contra el BOE sin
escribir en el archivo ni actualizar el catálogo publicado.

```sh
PYTHONPATH=tools python -m procurement.company_groups "$ARCHIVO_XML" "$REVISION_JSON" --check-origin
```

Salida 0 si las huellas siguen iguales, 1 si alguna revisión necesita
atención. Un contenido XML distinto devuelve `review_required`. HTTP 410,
errores de transporte, páginas de rechazo y XML incompatibles devuelven
`unavailable`. Ninguno prueba retirada ni cancelación. Guardar y revisar
las versiones nuevas por separado. Un XML intacto puede tener una corrección
publicada en otro CVE. Esta comprobación no descubre anuncios posteriores.

Para excluir un anuncio sustituido, añadir a su objeto de revisión el campo
`superseded_by` con el CVE y SHA-256 del anuncio posterior. Conservar ambos XML.
Cada original debe aparecer una sola vez con la misma decisión. Este adaptador
acepta la fórmula expresa «Esta publicación deja sin efecto los anuncios de
fusión por absorción de estas sociedades publicados en el BORME número…».
Contrasta número de diario, fecha anterior, roles y conjunto de denominaciones
de la cabecera. La normalización de vocales acentuadas y formas legales en
este contraste solo sirve para comprobar la exclusión revisada por el operador.
Ante homónimos u otra ambigüedad, detener la publicación y revisar las fuentes.

El catálogo conserva ambas referencias y el párrafo en `superseded`. Las
sustituciones no transfieren NIF ni generan relaciones nuevas. El expediente
indica cuántos anuncios se excluyeron en todo el catálogo, sin atribuirlos al
NIF consultado. Si todos se excluyen devuelve `no_eligible_notices`. Las
rectificaciones fuera de la estructura admitida requieren revisión manual.
`not_configured`, `unavailable` y `not_found_in_reviewed_notices` distinguen
configuración ausente, fallo y ausencia dentro de la selección revisada.
Ninguno descarta otros vínculos ni acredita vigencia.

Para descubrir anuncios posteriores con otro CVE, utilizar el
[seguimiento de BORME C](mantenimiento-incremental.md#seguimiento-de-relaciones-societarias-en-borme-c).
Su propuesta requiere revisión antes de modificar el catálogo servido.
