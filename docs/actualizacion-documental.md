# Adquisición incremental de fiscalización y recursos

Operador local en Linux. Requiere las dependencias Python del proyecto y `pdftotext`. Usar almacenamiento privado fuera de Git, con un único escritor por índice y almacén. Mantener el directorio de originales y la cola fuera de los montajes del MCP. El servidor solo necesita la copia de lectura de los índices correspondientes. No se instala un servicio ni se programa la ejecución.

## Inventario y carga

Desde la raíz, con `BASE` apuntando a un directorio de operador privado. Los nombres de archivo del ejemplo son independientes de los pilotos.

```sh
export PYTHONPATH="$PWD/tools"
umask 077
mkdir -p "$BASE/pdf"
python3 -m audit_reports.sync plan ocex "$BASE/oc.db" "$BASE/pdf"
python3 -m audit_reports.sync plan cyl "$BASE/oc.db" "$BASE/pdf"
python3 -m audit_reports.sync plan appeals "$BASE/ap.db" "$BASE/pdf"
python3 -m audit_reports.sync fill ocex "$BASE/oc.db" "$BASE/pdf" euskadi:BOPV-3372-2022
python3 -m audit_reports.sync fill appeals "$BASE/ap.db" "$BASE/pdf" oarc:001/2025 tacpc:381/2026
python3 -m audit_reports.sync refresh appeals "$BASE/ap.db" "$BASE/pdf" oarc:001/2025
```

- `plan` abre el índice existente en lectura, verifica las huellas locales e indica qué falta. Sin claves recorre el manifiesto elegido. Sin red ni creación del índice.
- `fill` admite entre una y tres claves explícitas. Solo recupera originales ausentes. Si cambia el extractor, vuelve a procesar los bytes verificados. Una edición ya aceptada se reutiliza sin volver a extraer. En Castilla y León se requiere el conjunto completo de informe, corrección o boletín previsto por la ficha. Un fallo no publica media edición.
- `refresh` vuelve a comprobar las URL de los PDF. Solo envía un ETag fuerte si existe copia comprobada y acepta 304 con el mismo validador. En otro caso una respuesta 200 requiere leer y comparar la huella. No se acepta un 304 ambiguo. En Baleares la ficha HTML requiere descarga manual. Guardar el original revisado como `<sha256>.pdf` en el directorio privado y ejecutar `fill`. Ningún modo revalida automáticamente una ficha HTML ni los metadatos de su portal.
- Los PDF quedan por SHA-256, sin sobrescritura. Una huella nueva produce `review_required`. Contrastar contenido, identidad, vigencia, páginas y posibles correcciones antes de actualizar la referencia y repetir `fill`. Conservar el original previo. La edición mostrada depende del manifiesto instalado. Una versión anterior del manifiesto permite consultar su edición mientras se conserve el índice. La tabla `source_checks` audita intentos remotos y resultados por revisión. Los fallos no se interpretan como retiradas.
- `source_checked_at` y `source_status` describen el último intento remoto para esa revisión. `verified` exige comprobar todos los componentes, `partial` indica una combinación con copias locales. `accepted_at` y `check_status` se refieren a la admisión local. Sin datos remotos no asumir frescura. `bytes` contabiliza cuerpos completos recibidos, no el tráfico de fallos interrumpidos.
- Limitar las ejecuciones por origen. Una sola sesión, mínimo un segundo entre inicios de peticiones, sin reintentos, redirecciones ni URL libres. Hasta 32 MiB por PDF, 2 MiB por listado. Se mantienen los límites de extracción específicos. Un original local corrupto requiere revisión y restauración previa. No desactivar TLS.
- Para ejecución periódica, el operador externo debe comprobar el código de salida, guardar los resultados y detenerse ante errores. No lanzar un bucle de refresco. La vía estatal del Tribunal de Cuentas mantiene su [operador específico](fiscalizacion.md).

## Descubrimiento

```sh
python3 -m audit_reports.discover asturias "$BASE/queue.db" --limit 5
python3 -m audit_reports.discover tacpc "$BASE/queue.db" --limit 5
python3 -m audit_reports.discover tacpc "$BASE/queue.db" --stage "$CANDIDATE" --root "$BASE/pdf"
```

El primer adaptador observa las fichas visibles de la portada de la Sindicatura de Asturias. El segundo observa los PDF enlazados en la vista inicial del tribunal de Canarias. Cada ejecución de descubrimiento lee una página. `links` son URL únicas de esa respuesta, `new` son URL antes no vistas y sin referencia revisada, `pending` cuenta candidatas acumuladas que siguen fuera del manifiesto. La tabla `sightings` permite consultar la cola completa. Guardar la huella del listado no demuestra que éste sea completo. Incluso con igual número de enlaces pueden cambiar los resultados. No se infieren bajas ni se mezclan páginas para declarar cobertura.

Para un PDF de Canarias, tomar el número local `candidate` de la muestra. `--stage` recupera solo esa URL previamente observada, valida el formato básico y conserva la huella en la cola privada. No publica la descarga, no ejecuta el extractor ni confirma el sentido del fallo. Una segunda ejecución reutiliza el original. En Asturias revisar la ficha y distinguir informe, anexo y nota de prensa. Tras el contraste editorial añadir una referencia al manifiesto correspondiente con anclajes y pruebas. Solo entonces ejecutar `fill`.

## Comprobación aislada

Se verificaron los originales del BOPV 3372/2022 y OARC 001/2025. En ambos la segunda carga reutilizó los originales con cero peticiones. No se observó un ETag fuerte. El 304 se comprobó con datos simulados. Las dos lecturas del visor canario ofrecieron 200 enlaces cada una, la segunda con dos URL adicionales respecto a la primera. No representan 400 resoluciones distintas. Una candidata contrastada, [381/2026](https://www.gobiernodecanarias.org/cmsgob1/export/sites/hacienda/contratacion/tacp/TACP_2026/RES-381-2026-REMC-289-2026.pdf#page=18), pasó al manifiesto tras la revisión de las páginas 3, 18 y 19. El recurso especial contra la prórroga extraordinaria del lote 1 fue inadmitido. Se indica la vía ordinaria de reposición y no consta aquí el resultado de esa vía.

## Descubrimiento territorial

Cada consulta observa una vista parcial. Para preparar una sola novedad por orden sin seleccionar identificadores a mano, primero descubrir y después ejecutar el segundo comando. El tercero permite revisar la cola sin red y continuar con `--after N` tras un identificador local.

```sh
python3 -m audit_reports.discover navarra "$BASE/queue.db"
python3 -m audit_reports.discover navarra "$BASE/queue.db" --stage-next --root "$BASE/pdf"
python3 -m audit_reports.discover navarra "$BASE/queue.db" --pending --limit 10
python3 -m audit_reports.discover balears "$BASE/queue.db" --snapshot "$BASE/listado-publico.html"
```

| Modo | Claves del operador |
| --- | --- |
| Listado con enlaces de descarga o identificadores oficiales | estado, navarra, madrid, galicia, euskadi, canarias, aragon, andalucia, valencia, tacpc, tacpa, tacgal, tacp_md, tarc_an, tccsp, tarccyl, tacpn |
| Listado y ficha con adjunto único compatible | cyl, oarc, asturias (apartado Informe definitivo) |
| Listado automático y selección documental manual | cataluna, clm (salvo PDF directo) |
| HTML renderizado aportado por el operador | balears (con opción de navegador), cjex, tacrc |

Las capturas deben ser de resultados públicos sin datos de sesión. Se registra su huella y origen local. Una captura no acredita qué filtros aplicó el portal. Para el TACRC se ha probado la forma de enlace de un documento revisado, queda pendiente comprobar el resultado renderizado de su buscador. En Andalucía y Comunitat Valenciana se consulta el directorio ASOCEX y se restringen los documentos a los respectivos editores oficiales. OARC y TARCCYL permiten seleccionar ejercicio y conservan la vista inicial de 2026 por defecto. El inventario del Tribunal de Cuentas se contrasta por separado con su índice de admisión por número. No interpretar su cola como informes inéditos.

Máximo 2 MiB por listado o ficha, 500 enlaces únicos (1.000 en la vista histórica de Euskadi) y un PDF de hasta 32 MiB por preparación, sin seguir redirecciones ni ejecutar JavaScript. La descarga de TACGal admite también un único PDF en un formulario multipart cerrado y conserva ambas huellas. Se mantiene la comprobación TLS del sistema. Si falta una cadena de confianza válida, resolverla en el entorno del operador antes de repetir.

`pending` incluye originales preparados pendientes de revisión. `--stage-next` salta los preparados. Ante un fallo, revisar la ficha o continuar explícitamente con `--after N` sin borrar el candidato. `no_unstaged_candidate` solo se refiere a esa cola y posición. La segunda preparación del mismo identificador comprueba el PDF local y evita consultar el portal. No revalida la ficha ni la actualidad del documento. Los cambios bajo la misma URL requieren contraste independiente. Distintas URL pueden ser traducciones o ediciones de un mismo acto. Verificar identidad, correcciones, fechas y contenido antes de admitirlas.

## Histórico de resoluciones

En OARC y TARCCYL se admite un ejercicio de resolución entre 2023 y 2026 por consulta. El filtro afecta también a la cola y la preparación. Sin año explícito, el descubrimiento conserva la entrada de 2026 y las operaciones locales ven la cola acumulada de todos los años.

```sh
python3 -m audit_reports.discover oarc "$BASE/queue.db" --year 2024
python3 -m audit_reports.discover oarc "$BASE/queue.db" --year 2024 --stage-next --root "$BASE/pdf"
python3 -m audit_reports.discover tarccyl "$BASE/queue.db" --year 2025 --page 1
```

Para TARCCYL usar el valor de `next_page` como siguiente `--page` dentro del mismo ejercicio. Solo se indica cuando hay enlace publicado. Cada orden lee una página y comprueba el marcador de posición. Un valor nulo no garantiza exhaustividad. Los resultados pueden moverse entre consultas. En OARC se valida el ejercicio de las fichas y la coherencia con número y fecha cuando constan. Para preparar el adjunto se conserva el enlace de origen y se consulta directamente la ruta canónica del mismo portal e identificador. No se siguen redirecciones arbitrarias.

`scan_views` registra URL, ejercicio, página y continuación por intento. Se une con `scans` por `source,checked`. Las consultas anteriores a esta ampliación carecen de esos metadatos. Un fallo conserva la cola y no acredita retiradas.

### Comprobación acotada

El listado de OARC devolvió 234, 236 y 189 referencias para 2023, 2024 y 2025, respectivamente. Se comprobó el [PDF 1/2024](https://www.contratacion.euskadi.eus/webkpe00-kpeoarc/es/contenidos/resolucion_oarc/1_2024/es_def/adjuntos/Resolucion1_2024.pdf) y su reutilización local. Del [archivo de Castilla y León](https://www.cccyl.es/es/tribunal-administrativo-recursos-contractuales-castilla-leo/resoluciones) se comprobaron las primeras páginas de esos tres años y la segunda de 2025, diez enlaces por página. Son referencias descubiertas. La validación no incorporó esas series al índice de lectura.

El [buscador del TACRC](https://www.hacienda.gob.es/es-ES/Areas%20Tematicas/Contratacion/TACRC/Paginas/BuscadordeResoluciones.aspx) exige verificación interactiva. Tras completarla en el navegador, guardar únicamente el HTML público de resultados con sus enlaces, sin formularios de sesión, y usar `tacrc --snapshot` tras indicar la cola. Se reconocen rutas relativas y enlaces con espacios y caracteres acentuados. Se contrastó la huella del original 630/2025 del manifiesto. Pendiente comprobar una captura real posterior al control interactivo. El formulario inicial o una captura sin enlaces reconocibles se registran como fallo.

## Ampliación territorial del histórico

Los filtros se aplican al descubrimiento de candidatos. Los documentos requieren revisión antes de estar disponibles en el MCP.

| Organismo | Clave | Alcance del filtro |
| --- | --- | --- |
| Cámara de Comptos de Navarra | navarra | Año de publicación del informe, independiente del ejercicio fiscalizado |
| Tribunal de contratación de Madrid | tacp_md | Año de resolución |
| Tribunal de contratación de Andalucía | tarc_an | Intervalo de fechas de resolución |
| Tribunal de contratación de Cataluña | tccsp | Intervalo anual del buscador de resoluciones |
| Consejo de Cuentas de Castilla y León y Consello de Contas de Galicia | cyl, galicia | Página histórica, sin atribución de año |
| Tribunales de contratación de Galicia y Navarra | tacgal, tacpn | Página histórica, sin atribución de año |

```sh
python3 -m audit_reports.discover navarra "$BASE/queue.db" --year 2024 --page 2
python3 -m audit_reports.discover tarc_an "$BASE/queue.db" --year 2023
python3 -m audit_reports.discover tarc_an "$BASE/queue.db" --year 2023 --pending
python3 -m audit_reports.discover tacgal "$BASE/queue.db" --page 46
```

Para estos ocho portales las páginas van de 1 a 200, una petición por orden. La posición puede variar entre revisiones. Seguir `next_page` cuando esté disponible. La ausencia de continuación o de enlaces reconocibles no permite certificar el final del archivo. Sin año se mantiene la vista ordinaria del portal. En los cuatro filtros anuales (2023–2026), `view_links` registra URL y consulta por filtro, incluso si ya existía la candidata. El campo `new` cuenta altas en la cola del organismo. La opción `--pending --year` devuelve las candidatas vistas en ese año, incluso tras un fallo posterior. Comparar con el estado del último intento en `scans` y `scan_views`.

En Andalucía, si el año de la numeración del título difiere del filtro, `title_year_conflict` muestra el año discordante y `--stage-next` pide revisión. Los directorios de carga no acreditan el año de resolución. En la muestra real el portal devolvió 12/2024 al filtrar 2023 y 33/2026 al filtrar 2025. No reasignar sin consultar el original.

Las demás fuentes HTML admiten `--snapshot` con los mismos patrones de enlace del portal, sin año automático ni procedencia remota acreditada. Guardar solo la lista pública de resultados y excluir cookies, sesiones y campos privados. En las fuentes con formularios POST, protección interactiva, filtros JavaScript o directorios sin serie contrastada, esta opción conserva el trabajo de selección del operador. No automatiza el formulario. OARC y TARCCYL conservan su circuito específico.

### Alcance de la comprobación

Se procesaron 22 vistas públicas en una cola de pruebas. Para cada uno de los cuatro filtros se comprobó la primera página de 2023, 2024 y 2025 y la segunda de 2024 (160 enlaces). Se verificó la segunda página de ambos órganos de cuentas, las páginas 3 y 46 de TACGal y 2 y 20 del tribunal navarro (110 enlaces sin filtro anual). Uno ya figuraba en el manifiesto. El conjunto de 269 candidatas no constituye una cifra de resoluciones únicas, una cobertura anual completa ni una carga en el índice de consulta.

## Archivos de fiscalización y recursos

Las opciones siguientes amplían los modos iniciales de la tabla de descubrimiento. El operador selecciona la vista y registra candidatas en la cola privada. El año admite 2023–2026. Consultar `year_basis` antes de interpretar el filtro.

| Claves | Selección y alcance |
| --- | --- |
| cataluna, valencia, andalucia, canarias, balears, asturias, aragon, clm | `--year` en el [directorio ASOCEX](https://asocex.es/informes/), con organismo y año seleccionados. Solo enlaces compatibles del editor oficial |
| madrid | `--year` en la agrupación de originales de la Cámara de Cuentas |
| euskadi | `--year` en el panel de publicación del TVCP, columna de informe |
| estado | `--year` del listado del Tribunal de Cuentas y `--page` desde 1. Se comprueba la página devuelta |
| tacpc | `--year` de resolución, primera vista del formulario canario |
| cjex | `--year` de resolución, primera vista del formulario extremeño sin restringir el sentido del fallo |
| tacpa | `--page` del listado aragonés en bloques de 100 registros. Solo acuerdos completos con enlace reconocido |
| tacrc | Captura pública tras verificación humana o enlace oficial exacto de un PDF |

```sh
python3 -m audit_reports.discover clm "$BASE/queue.db" --year 2024
python3 -m audit_reports.discover estado "$BASE/queue.db" --year 2025 --page 2
python3 -m audit_reports.discover tacpa "$BASE/queue.db" --page 4
python3 -m audit_reports.discover cjex "$BASE/queue.db" --year 2025
python3 -m audit_reports.discover cjex "$BASE/queue.db" --year 2025 --stage-next --root "$BASE/pdf"
```

CJEx hace dos solicitudes por búsqueda, una para abrir el formulario público y otra para consultar. Verifica el destino, la acción y los filtros. Descarta la sesión al terminar. No escribir en registros ni en la cola la URL de acción con parámetros de sesión. El Tribunal de Cuentas y el tribunal canario utilizan consultas POST de lectura con campos prefijados. Los límites de tamaño y las restricciones de red se mantienen. Sin año explícito, Balears y CJEx conservan la opción de captura local.

El año de catálogo no determina el ejercicio fiscalizado, la fecha de aprobación ni el año de carga del fichero. `directory_reports` cuenta informes según ASOCEX. `links` cuenta URL reconocidas, que pueden ser traducciones, volúmenes o fichas. Ni el valor mayor ni el menor mide por sí solo cobertura. Los acortadores y enlaces externos quedan fuera. Cuando el directorio confirma explícitamente cero informes y no hay enlaces compatibles, `empty_directory_view` conserva la cobertura parcial y la cola previa. Un selector inesperado o una vista con informes pero sin enlaces reconocibles produce fallo.

### Validación en laboratorio

Con vistas de 2025, dos páginas del Tribunal de Cuentas y bloques 4 y 5 del tribunal aragonés se observaron 576 candidatas pendientes en una cola aislada tras descartar referencias ya revisadas. Las páginas pueden cambiar. La [resolución R106/2025 de Extremadura](https://www.juntaex.es/documents/77055/33562668/R106-2025.pdf/df0f67d8-38c2-1b91-f7b3-06f5c36850aa?version=1.0&t=1768978305268&download=true) se preparó en 393.088 bytes y se reutilizó sin nueva transferencia. El directorio para Castilla-La Mancha en 2023 devolvió una vista vacía. Ninguno de estos ensayos certifica una serie completa ni incorpora automáticamente documentos al MCP.

## Revisión automática y admisión al índice

El operador `audit_reports.admission` trabaja con la cola privada de `discover` y los PDF ya preparados mediante `--stage` o `--stage-next`. No lo invoca el servidor. Usar una cola gestionada por el operador y un índice por familia, fuera de Git y en directorios privados. La verificación depende de la integridad de la cola local. No importar bases de terceros.

```sh
umask 077
export PYTHONPATH="$PWD/tools"
python3 -m audit_reports.admission cjex "$BASE/queue.db" "$BASE/pdf" --limit 5
python3 -m audit_reports.admission cjex "$BASE/queue.db" "$BASE/pdf" --limit 5 --admit "$BASE/appeals.db"
python3 -m audit_reports.admission estado "$BASE/queue.db" "$BASE/pdf" --admit "$BASE/audits.db" --official-card
```

Sin `--admit` se revisan archivos locales, sin red ni escritura del índice. Una candidatura por defecto, diez como máximo. Tras 60 segundos deja de iniciar documentos nuevos. Termina el documento en curso con los límites de cada operación. La unidad transaccional es un documento. `next_after` permite continuar con `--after` en la misma cola. Recorrer desde el inicio para procesar documentos preparados más tarde con identificadores anteriores. Las capturas locales, formatos sin adaptador y conflictos de versión requieren revisión. Los fallos no eliminan la última edición aceptada. Conservar el JSON de cada ejecución para contrastar candidatas pendientes.

### Resoluciones

En `APPEALS_ARCHIVE`, `cjex`, `oarc`, `tacpc`, `tacp_md`, `tarc_an`, `tarccyl` y `tacpn` admiten una ficha bibliográfica cuando la huella coincide con el original, el enlace oficial identifica la resolución y la primera página confirma órgano, número único y fecha. Para OARC se exige correspondencia entre ficha y adjunto. En Canarias se comprueba también la referencia REMC. Si la cabecera solo da día y mes, `date_basis` explicita el uso del año del número de resolución. El límite es de 80 páginas con texto extraíble en portada.

Consultar `procurement_appeals` por tribunal y `resolution` sin lote. Una ficha `header_only` cita la página física 1, con URL, huella y versión. No acredita fallo, contratante, lote, expediente ni vigencia. Se excluye de búsquedas por recurso, expediente o lote. Los registros del manifiesto editorial prevalecen y sus claves quedan reservadas. Otra huella con la misma identidad queda en revisión. El índice solo contiene metadatos de cabecera, sin copiar el texto del PDF.

### Tribunal de Cuentas

En `AUDIT_REPORTS_ARCHIVE`, la primera admisión de `estado` requiere `--official-card`. Se contrasta el número con la ficha oficial, su enlace con el PDF preparado y la portada con el título. Cuando corresponde, se valida el XML del BOE mediante el adaptador existente. El PDF se reutiliza sin descargarlo. Una repetición sin permiso de red puede reutilizar la edición comprobada. Consultar `audit_reports` por `number`. No mezclar estos dos índices ni montarlos con permisos de escritura en el MCP.

### Alcance verificado

Prueba autenticada en un servidor temporal con las cabeceras CJEx 106/2025, OARC 001/2024 y Canarias 366/2025, y el informe 1669 del Tribunal de Cuentas vinculado a BOE-A-2026-20887. No se modificaron los manifiestos ni los índices del piloto. La interpretación jurídica sigue requiriendo revisión.

### Portadas autonómicas y cabeceras regionales

Con originales preparados y permisos privados, revisar primero y después admitir en índices independientes. El MCP recibe los índices en modo de solo lectura.

```sh
python3 -m audit_reports.admission cataluna "$BASE/queue.db" "$BASE/pdf"
python3 -m audit_reports.admission cataluna "$BASE/queue.db" "$BASE/pdf" --admit "$BASE/ocex.db"
python3 -m audit_reports.admission tacpn "$BASE/queue.db" "$BASE/pdf" --admit "$BASE/appeals.db"
```

En `OCEX_ARCHIVE`, consultar `audit_reports` por `authority` y `title`. Las fichas `cover_only` distinguen el ejercicio explícito de la referencia del informe. Se comprueba el emisor en las primeras ocho páginas físicas o la sede de verificación en Madrid. Se guarda el localizador de portada y la página de comprobación del emisor. Sin conclusiones, fechas de aprobación, secciones ni comprobación de integridad del contenido de todas las páginas. El índice puede combinar estas fichas con ediciones revisadas. Consultar la marca de cada fila.

| Adaptador | Contraste mínimo con el localizador oficial | Ejemplo comprobado por MCP aislado |
|---|---|---|
| cataluna | Número y año en nombre de archivo y portada | Informe 19/2025, ejercicio 2023 |
| andalucia | Código del informe definitivo | JA 01/2025, ejercicio 2024 |
| madrid | Ejercicio en archivo y portada con sede de verificación | Remuneraciones de la Complutense, 2021 |
| valencia | Volumen y ejercicio de cuenta general | Volumen IV, ejercicio 2024 |

Para Madrid y Valencia la clave se deriva del título normalizado y ejercicio. Una reedición con igual clave o URL y distinta huella exige revisión. Una referencia bibliográfica no acredita la continuidad de la serie ni impide variantes editoriales de título.

En recursos se verificaron Madrid 645/2026 y Andalucía 106/2026 con su recurso, Castilla y León 249/2025 con doble cabecera concordante y Navarra 134/2026 con expediente de revisión. La rectificación andaluza 6/2026 de la resolución 349/2026 queda en revisión. Los enlaces opacos sin referencia independiente, redirecciones rechazadas, portadas ambiguas y formatos distintos siguen fuera de la admisión automática. La ausencia de una ficha no acredita ausencia de un acto.

### Contraste de identificadores opacos y parte dispositiva

Para TACPA y TACGal guardar desde el primer descubrimiento la vista pública exacta en el directorio privado de originales. No montar ese directorio en el servidor de consulta. Aplicar las condiciones de reutilización y conservación del editor. El archivo de vista puede contener texto de terceros. En el índice solo se incorporan metadatos seleccionados.

```sh
umask 077
python3 -m audit_reports.discover tacgal "$BASE/queue.db" --listing-root "$BASE/pdf"
python3 -m audit_reports.discover tacgal "$BASE/queue.db" --stage-next --root "$BASE/pdf"
python3 -m audit_reports.admission tacgal "$BASE/queue.db" "$BASE/pdf" --review-orders
python3 -m audit_reports.admission tacgal "$BASE/queue.db" "$BASE/pdf" --review-orders --admit "$BASE/appeals.db"
```

La clave opaca se vincula a una única fila o bloque del listado original por su huella. Se comprueban número, recurso y fecha frente a la cabecera. Para el fallo también se comprueba la clasificación de la ficha. Si falta la vista de la primera observación, una posterior con otra huella no basta. Mantener la cola, iniciar otra por separado con la vista guardada y contrastar el nuevo candidato. No cambiar el hash antiguo.

En las fuentes compatibles, añadir `--review-orders` al comando de admisión permite revisar también cabeceras ya admitidas. La cabecera y el primer punto se guardan en la misma transacción cuando son nuevos. La ausencia de una segunda sección reconocible, el desacuerdo con la ficha y los verbos incompatibles exigen revisión. Se puede admitir solo la cabecera sin ese parámetro. El registro editorial mantiene prioridad. Para TCCSP se emplea exclusivamente la ruta canónica del mismo dominio con prefijo /web/. Se conserva el enlace del listado y se sigue rechazando cualquier redirección.

Consultar `procurement_appeals` con `tribunal` y `resolution` del original, sin lote, en la primera página. `document_reviews` contiene hasta diez contrastes independientes con huella, página física y cita. `reviews_truncated` marca el recorte. El verbo del primer punto no determina las demás pretensiones. Los campos `outcome` y `local_matches` originales conservan su semántica. En una corrección andaluza se comprueba la referencia a la resolución afectada y el recurso. `original_not_loaded` permite citar la decisión separada aunque falte el original. `reference_matched` exige además recurso coincidente y orden temporal compatible. Con `conflict`, revisar ambos documentos sin consolidarlos. No se aplica ningún cambio al texto de la resolución.

### Portadas complementarias

Usar el mismo procedimiento de admisión OCEX con `galicia`, `canarias`, `clm`, `navarra`, `asturias`, `euskadi` o `aragon`. Se admiten solo las plantillas contrastadas. En Aragón consultar `periods` por materia, pues una misma portada contiene dos intervalos y una cabecera residual. En Asturias solo se interpreta la configuración estática del visor de Informe definitivo. No se ejecutan scripts. En Baleares se puede comprobar sin red el enlace de una captura pública y la portada del PDF descargado por separado.

```sh
python3 -m audit_reports.rendered "$URL_FICHA" "$BASE/listado.html" "$BASE/informe.pdf"
```

Este último control no escribe en el índice. Un prefijo de título coincidente no prueba la descarga ni resuelve las fechas de aprobación. Ver [evaluación y pendientes](estado-admision-documental.md).

### Adquisición balear y estatal desde una referencia

El operador trabaja con una ficha de la Sindicatura o un enlace de descarga oficial de Hacienda. El MCP consulta índices locales en modo de solo lectura. El navegador solo se usa en la preparación balear con permiso explícito. No se instala ningún servicio.

```sh
umask 077
mkdir -p "$BASE/pdf"
chmod 700 "$BASE/pdf"
python3 -m audit_reports.discover balears "$BASE/queue.db" --reference "$URL_FICHA"
python3 -m audit_reports.discover balears "$BASE/queue.db" --stage "$ID_FICHA" --root "$BASE/pdf" --browser
python3 -m audit_reports.admission balears "$BASE/queue.db" "$BASE/pdf" --candidate "$ID_FICHA" --admit "$BASE/ocex.db"

python3 -m audit_reports.discover tacrc "$BASE/queue.db" --reference "$URL_PDF"
python3 -m audit_reports.discover tacrc "$BASE/queue.db" --stage "$ID_PDF" --root "$BASE/pdf"
python3 -m audit_reports.admission tacrc "$BASE/queue.db" "$BASE/pdf" --candidate "$ID_PDF" --review-orders --admit "$BASE/appeals.db"
```

Usar como ID el entero positivo `reference_candidate` de la primera orden de cada grupo. Si es nulo, comprobar el manifiesto editorial. Continuar solo si la preparación devuelve `review_required` con ese ID. Con `--candidate`, si la referencia pedida no está preparada, la orden falla sin seleccionar la siguiente. Sin `--admit` se valida sin escribir. Para colas de varios elementos, `--stage-next` procesa una sola descarga por ejecución. Se mantienen los topes de diez revisiones por lote y 32 MiB por PDF. Si el mismo enlace ya está preparado se verifica la copia local. Una nueva consulta remota de la misma URL requiere otra cola y comparación de versiones.

**Baleares.** Admite también fichas localizadas por ASOCEX con `--year`. Se necesitan Chromium y ChromeDriver compatibles en el equipo del operador. Usar un entorno aislado con permisos mínimos y salida de red controlada. El navegador carga recursos propios de la página y el control local de tamaño no es una cuota de tráfico del navegador. Se exige una única ficha visible, una acción Informe y correspondencia de URL y campos antes y después de la descarga. Para la versión exclusivamente catalana se cambia de idioma mediante el selector del portal y se exige el mismo número. Se conservan el PDF y un comprobante privado `.card` que vincula su SHA-256 con los campos seleccionados. Se descarta el perfil temporal. La consulta `audit_reports` usa `authority=balears` y `title` en la lengua del original. Citar ficha y página física. `card_approval` no acredita la fecha de sesión. El procedimiento anterior `rendered` se mantiene para contrastar archivos aportados fuera del flujo.

**TACRC.** El buscador interactivo requiere la intervención del operador. Se puede aportar una captura pública de los resultados con `--snapshot` o indicar directamente la URL publicada. No guardar datos de sesión. El origen de descubrimiento figura como `local_snapshot` u `operator_reference`. La huella de la referencia no equivale a la de un listado completo. La adquisición del PDF exige HTTPS en el dominio y ruta admitidos, sin redirecciones. Se cotejan número y año de recurso, referencia territorial numérica cuando consta en el nombre del archivo, resolución, órgano y fecha. No se asigna territorio por abreviatura. `procurement_appeals` admite `tribunal=tacrc` y `resolution` sin lote. La revisión del primer punto tiene alcance documental y no implica estimación de todas las pretensiones.
