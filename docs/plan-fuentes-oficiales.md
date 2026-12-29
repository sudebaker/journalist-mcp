# Fuentes oficiales de España · plan de investigación

**Seguimiento vigente** · [Plan de retorno y criterios de cierre](retorno-plan.md). La fase que figura en la cabecera inferior corresponde al corte original. Consultar [R2 en curso](r2/placsp.md), el [cierre de R1](r1/cierre.md) y la [conciliación de las cinco fases en R1](r1/adquisicion.md#registro-de-las-cinco-fases).

Versión 1 · 27/12/2026 · Fase 3 · en curso · [Inventario y pruebas](inventario-fuentes-oficiales.md)

Objetivo: responder preguntas sobre el uso de recursos públicos en España con evidencia primaria reproducible, incluso cuando la respuesta sea parcial. El MCP descubre, consulta, calcula y conserva la procedencia. Journalist-Agent decide qué pregunta falta por resolver y redacta con citas. Los casos de prueba nunca se convierten en reglas del producto.

## Orden de trabajo

Avanzar en orden. Al cerrar cada fase registrar fecha, revisión, comprobaciones, fallos y pendientes en este documento. Exigir evidencia para marcar cada salida como completa. Si surge un bloqueo local, documentarlo y completar las entradas independientes de la misma fase. Cualquier cambio de prioridad o alcance se registra con motivo y aprobación.

### 1. Auditar antes de programar

- Inventariar Estado, 17 comunidades y dos ciudades autónomas. Para el nivel local identificar primero registros compartidos y una muestra estratificada de ayuntamientos, diputaciones ordinarias y forales, cabildos y consejos insulares. Identificar también empresas públicas, consorcios y fundaciones por su propio órgano editor. Registrar qué universo queda fuera.
- Crear una matriz por administración y materia. Primer bloque de gasto: presupuestos y ejecución, convenios y encargos, contratación y modificaciones, ayudas y fondos europeos, publicidad, cuentas y fiscalización. Segundo bloque: sociedades, nombramientos, intereses publicados, grupos de interés, urbanismo y patrimonio, sanciones y resoluciones, estadísticas sectoriales y boletines. Comprobar antes si hay fuente común estatal o europea.
- Por entrada distinguir pendiente, buscada sin localizar, acceso bloqueado, metadatos, muestra validada o integrada y probada. Registrar consultas, fuente primaria, alcance, condiciones, formatos, duplicación y valor añadido. Un portal accesible no acredita una serie consultable.
- Cierre: matriz sin celdas mudas, rutas y limitaciones explícitas para cada ámbito, muestras contrastadas de al menos dos materias y dos tecnologías, lista priorizada por información adicional, verificabilidad, cobertura y coste. No crear conectores antes de cerrar esta fase.

### 2. Catálogo y acceso común

- Revisar tools/list_sources/main.py (descubre manifiestos por sufijo), tools/datosgob, tools/ckan, tools/cohesion y herramientas sectoriales. Mantener contratos anteriores y separar capacidades autorizadas de fuentes registradas. Resolver consultas por materia, territorio, periodo y medida sin cargar el catálogo entero en contexto.
- Ficha versionada por editor, conjunto y distribución. Incluir identificadores estables, ámbito territorial y administrativo, unidad de observación, fechas con significado, granularidad, moneda, impuestos, claves, licencia, restricciones, URL de origen, calendario, cobertura comprobada, fecha de consulta, versión aceptada y motivo de faltantes.
- Reutilizar Go para infraestructura común y Python donde ayude a interpretar datos. Adaptadores según hallazgos de fase 1, con límites de red, dominios permitidos, paginación y caché. Los formatos documentales se procesan solo cuando la fuente lo requiere.
- Cierre: prueba MCP aislada de descubrimiento y selección en dos territorios y dos formatos, descarte de coincidencia temática errónea y compatibilidad con clientes existentes.

### 3. Incorporar datos que añadan evidencia

- Implementar en el orden resultante de la auditoría. Empezar por muestras acotadas y ampliar solo con coste, licencia y alcance conocidos. Reutilizar el archivo e índice existentes y [mantenimiento incremental](mantenimiento-incremental.md).
- Conservar originales permitidos, huellas, versiones, localizador exacto, transformaciones y correcciones. Ante páginas mezcladas o respuesta incompleta, conservar la última versión válida, marcar frescura incierta y evitar retiradas ficticias. Respetar caducidad y minimización.
- Cierre por fuente: contraste de filas con original, reproducción sin descarga redundante, corrección, fallo y recuperación, prueba MCP autenticada de dato válido y ausencia con cobertura limitada.

### 4. Contrastar entre fuentes

- Separar organismo, territorio de ejecución, domicilio y registro. Vincular por identificador acreditado y periodo, dejando las homonimias como candidatas. Respetar lotes, versiones, consolidación, fases del gasto y unidades. Evitar dobles conteos y atribuciones históricas injustificadas.
- Cierre: consulta reproducible multifuente con citas por afirmación, denominadores, discordancias, relación acreditada y caso rechazado. No inferir corrupción, afiliación ni culpabilidad.

### 5. Integrar la planificación de Journalist-Agent

- Consultar primero el catálogo y las herramientas especializadas. Resolver filtros, cálculos, tablas y paginación por código. Enviar al modelo únicamente evidencia pertinente y límites. Antes de buscar en web registrar la laguna concreta y el presupuesto. Priorizar el editor original y detener la búsqueda cuando se resuelva o se agote el límite.
- Cierre: tres encargos ciegos de materias y territorios distintos, uno con información insuficiente. Auditar citas, cobertura, llamadas, tokens, tiempos y coste frente a la línea base. Exigir cero búsquedas generales si bastan las fuentes registradas, ninguna afirmación cuantitativa sin respaldo y pendientes visibles.

## Límites operativos

Sin publicación, despliegue, cambios de piloto, cargas masivas ni reactivación de agregados aplazados por este plan. Kubernetes y disco de copias quedan fuera. Sin perfiles personales. Separar siempre datos públicos disponibles, datos efectivamente indexados y resultados obtenidos. La cobertura universal no es un criterio de cierre.

## Registro de avance

27/12/2026 · revisión del inventario 4aced67 sobre a5b9fab. Cerrada la primera auditoría de fase 1 según sus criterios de inventario. Ver [matriz, resultados, límites y prioridades](matriz-fuentes-oficiales.md). Quedan fuentes específicas pendientes y comprobaciones de acceso. La fase 2 aún no ha comenzado.

27/12/2026 · Fase 2 validada localmente sobre 9cfb0ee. [Catálogo y procedimientos](catalogo-oficial.md). MCP autenticado aislado con 15 herramientas anteriores y official_sources, consultas CSV y JSON, descarte temático y paginación. Verificación externa de metadatos CKAN y Socrata separada del MCP. Sin despliegue. La fase 3 queda pendiente.

27/12/2026 · Fases 1 y 2 integradas en master mediante #61 (c20cafe). Fase 3 en curso. [Primer bloque de ejecución presupuestaria](ejecucion-presupuestaria.md) validado localmente con dos cortes por ámbito. Pendientes la ampliación de distribuciones, la admisión de partidas regionales compatibles y el resto de prioridades de la matriz. No se ha iniciado la fase 4.

27/12/2026 · Primer bloque de fase 3 integrado en master (#62, a54f478). Ampliación autonómica en rama independiente, validada en aislamiento para las 17 comunidades en septiembre y octubre de 2026. Cobertura mensual parcial. Siguiente prioridad de la matriz: convenios administrativos, comenzando por el registro catalán. Sin activación en el piloto.

27/12/2026 · Ampliación presupuestaria integrada en #63 (a8d382a). Fase 3 en curso. [Convenios y encomiendas de Cataluña](convenios-administrativos.md) en rama aislada. Cinco inscripciones reales por identificador, contraste documental y consulta autenticada. Sin censo ni despliegue. Próxima prioridad de la matriz tras revisión: INVENTE.

27/12/2026 · Convenios integrados en #64 (7eb6edb). [INVENTE](invente.md) en rama aislada. Fichas individuales de la IGAE y observaciones locales fechadas. Pendientes la estructura de dominio y las variaciones oficiales históricas. Siguiente fuente de la matriz tras revisión, CONPREL y registros locales.

27/12/2026 · INVENTE local 22ea3d2. [CONPREL](conprel.md) en rama dependiente, sin despliegue. Liquidación definitiva 2024 por capítulo, ocho tipos de entidad y comprobación autenticada. Sin detalle municipal acreditado en los avances agregados ni enlace automático con otras claves institucionales. Pendientes los registros complementarios locales.

27/12/2026 · CONPREL local 6226c79. [BDGEL](bdgel.md) añade al mismo MCP el registro de dos provincias y el informe de empresas públicas. Capturas revisadas, recuperación y contraste autenticado de código y perímetros. Pendiente ampliar provincias y verificar series históricas. Siguiente prioridad de la matriz, fiscalización, boletines y resoluciones. Sin despliegue.

27/12/2026 · [Fiscalización](fiscalizacion.md) en rama aislada sobre adef183. Tres informes del TCu con páginas de conclusiones verificadas, dos resoluciones parlamentarias enlazadas y contrastadas con el XML del BOE y una ficha sin enlace. Admisión, versiones, fallo, recuperación y lectura MCP autenticada. Sin despliegue. Pendientes OCEX, boletines territoriales y resoluciones administrativas y judiciales con su estado procesal. Esta muestra parlamentaria no cierra esas fuentes.

27/12/2026 · [Fiscalización autonómica](fiscalizacion.md) sobre a852880. Primer OCEX, Consejo de Cuentas de Castilla y León. Tres fichas, una corrección de informe, dos publicaciones del BOCYL incluida una rectificación. Índice privado de referencias y localizadores verificado por MCP. Permanecen abiertos los demás OCEX y los adaptadores administrativos y judiciales. Sin despliegue.

Integrados en #65 (2f2686f) INVENTE, CONPREL, BDGEL, Tribunal de Cuentas y Consejo de Cuentas de Castilla y León. Ampliación local con [Navarra y Madrid](fiscalizacion.md) y [recursos administrativos](recursos-contratacion.md) del TACRC, Madrid y Andalucía. Validación autenticada aislada sobre dos informes y cuatro resoluciones. Pendientes los demás órganos, series completas, boletines y seguimiento judicial. Sin despliegue.

28/12/2026 · #66 integrada en d463f65. [Catálogo territorial](catalogo-oficial.md) ampliado localmente con cuatro informes y tres resoluciones reproducidas en MCP aislado. Pendientes de admisión documental seis OCEX y cinco autoridades autonómicas de recursos que solo tienen ficha de directorio. Continúan pendientes las series completas y el seguimiento judicial. Sin despliegue.

28/12/2026 · #67 integrada en d656843. Las once fichas restantes se han contrastado con originales en entorno aislado. [Seis OCEX](fiscalizacion.md) y [cinco órganos de recursos](recursos-contratacion.md) pasan de directorio a muestra en la rama local, sin ampliar el número de fichas ni desplegar. Pendientes las series históricas, revisión de cambios y seguimiento judicial. El conflicto de aprobación de Baleares queda abierto.

28/12/2026 · #68 integrada en 1ea78d3. Nueva rama local de [adquisición incremental](actualizacion-documental.md) para originales revisados, detección inicial en Asturias y Canarias y cola pendiente de revisión. Sin despliegue. Pendiente extender el descubrimiento al resto de portales y validar sus series históricas sin presuponer cobertura.

Tras #69 (861cc67), el [operador territorial](actualizacion-documental.md#descubrimiento-territorial) separa listado, preparación y admisión. Pendientes las series históricas, los buscadores que aún requieren captura y la selección de adjuntos ambiguos. La disponibilidad de enlaces no acredita cobertura de resoluciones.

Tras #70 (d6cf3e1), primera ampliación acotada de [histórico de recursos](actualizacion-documental.md#histórico-de-resoluciones) en Euskadi y Castilla y León. Las referencias siguen en revisión. El buscador estatal requiere verificación humana.

Tras #71 (2409e98), [ampliación territorial del histórico](actualizacion-documental.md#ampliación-territorial-del-histórico) con cuatro filtros de año y cuatro listados paginados adicionales. Pendientes las series automáticas del Tribunal de Cuentas, Asturias, Madrid (Cámara), Cataluña (Sindicatura), Castilla-La Mancha, Euskadi (TVCP), Canarias (ambos), Aragón (ambos), Andalucía (Cámara), Comunitat Valenciana, Balears, CJEx y TACRC. La captura local facilita la preparación sin declarar cobertura histórica.

Tras #72 (d95871e), [archivos de fiscalización y recursos](actualizacion-documental.md#archivos-de-fiscalización-y-recursos) para catorce organismos más. El descubrimiento histórico abarca 24 de 25 organismos con alcance parcial. TACRC mantiene verificación humana. Quedan la validación del resultado renderizado de ese buscador, la continuidad de las series y el contraste de los documentos antes de la admisión.

Tras #73 (a89b539), primera [admisión automática](actualizacion-documental.md#revisión-automática-y-admisión-al-índice) desde originales preparados. Tribunal de Cuentas mediante su ficha oficial y tres formatos de cabecera de resolución. Quedan los informes autonómicos, otros formatos y la revisión de fallos y excepciones.

Tras #74 (5ba4236), [admisión de portadas y cabeceras regionales](actualizacion-documental.md#portadas-autonómicas-y-cabeceras-regionales) para cuatro formatos OCEX y cuatro de recursos adicionales. Pendientes las demás plantillas, la asociación verificable de fichas con identificadores opacos y el contraste de rectificaciones y fallos.

28/12/2026 · #75 integrada (ddf8015). [Contraste de documentos y pendientes](estado-admision-documental.md) en rama separada. Siete portadas automáticas adicionales, control local balear, dos listados con identificadores opacos y primer punto dispositivo de diez órganos autonómicos. Tres aclaraciones denegadas, sin original en la muestra. Fase 3 abierta.

28/12/2026 · #76 integrada (491907e). [Baleares y TACRC](estado-admision-documental.md#actualización-posterior-a-76--baleares-y-tacrc) en rama separada. Seis PDF oficiales comprobados mediante MCP aislado y reutilizados sin red. Pendiente el resultado interactivo del buscador del TACRC. Fase 3 abierta.

Véase la [validación histórica de los 25 organismos](validacion-historica.md) con los criterios de selección, resultados por fuente y límites.

La [auditoría de continuidad 2023–2026](validacion-historica.md#auditoría-de-continuidad-20232026-tras-la-pr-79) deja las limitaciones de descarga registradas. El siguiente bloque es el contraste entre fuentes de la fase 4.

Fase 4. [Contraste del comprador PLACSP con BDGEL y CONPREL](contraste-local.md). Identidad fiscal y contexto de la liquidación separados de la atribución de gasto.

El [contraste documental de convocatorias BDNS](contraste-bdns.md) de fase 4 cubre títulos de convenios y tablas del Tribunal de Cuentas con código explícito.

29/12/2026 · R1. [Inventario histórico por distribución y ámbito](r1/adquisicion.md). Se concilian las 51 fichas, las capacidades sin ficha y las entregas #83–88 con las pruebas de Agent. Revisión de cierre pendiente.

29/12/2026 · [Cierre de R1](r1/cierre.md) sobre MCP c7c952d y Agent b080d92. Verificados los criterios de inventario y acceso aislado de las fases 1 y 2 con 27 pruebas locales superadas. Tres de seis rutas de Agent pierden la fecha. Ninguna serie acredita continuidad completa. Las fases 3 a 5 mantienen sus pendientes. R2 sin iniciar.

29/12/2026 · R2, fase nacional 3. [PLACSP por canal y periodo](r2/placsp.md) acredita 50 paquetes sobre 72 enlaces, con 22 anuales pendientes de contraste. La prueba aislada detecta aceptación silenciosa de ediciones mensuales incompletas o mezcladas en ambos canales. Pendiente proteger la última referencia válida.

29/12/2026 · R2, fase nacional 3. [Protección mensual de PLACSP](r2/placsp.md#protección-de-la-renovación-mensual) verificada en perfiles y menores con PostgreSQL aislado. Los cuatro casos de pérdida o mezcla conservan la referencia y la alerta hasta la recuperación. Siguen pendientes las rectificaciones anuales y la continuidad real por periodo.

29/12/2026 · R2, fase nacional 3. [Rectificaciones anuales de PLACSP](r2/placsp.md#rectificaciones-anuales) sobre 53d2713. El ZIP y la cita originales se conservaron en los cuatro casos aislados. En ambos canales la descarga directa admitió una segunda versión y la vía con recibo dejó de admitir la primera. Pendiente resolver la discrepancia antes de cerrar esta distribución.

29/12/2026 · R2, fase nacional 3. [Admisión anual unificada de PLACSP](r2/placsp.md#admisión-anual-unificada) sobre f737f04. En los cuatro casos aislados ambas vías rechazaron la segunda huella y se readmitió el lote original sin alterar su cita MCP. Pendiente la revisión de rectificaciones legítimas y de los límites de cobertura y conservación.

29/12/2026 · R2, fase nacional 3. [Revisión anual de PLACSP](r2/placsp.md#revisión-de-una-rectificación-anual) sobre d8c53ed. En perfiles y menores se verificaron la admisión aislada de la candidata sintética y la reproducción de las dos ediciones conservando la procedencia. Falta registrar la aprobación de una rectificación en el mismo índice sin perder la cita original.

29/12/2026 · R2, fase nacional 3. [Aceptación anual explícita de PLACSP](r2/placsp.md#aceptación-explícita-de-una-rectificación-anual) sobre a6a2f06. En perfiles y menores se conservaron y citaron las dos ediciones sintéticas en el mismo índice. Pasaron los cuatro escenarios con y sin control previo. Pendientes cobertura, vigencia y conservación de originales reales.

29/12/2026 · R2, fase nacional 3. [Huecos y condiciones de PLACSP](r2/placsp-cobertura.md) sobre 541924c. De 22 anuales sin lote, 18 carecen también de adquisición mensual acreditada y cuatro se solapan con meses procesados. Verificados los 72 enlaces de directorio y el resumen MCP por canal y año. Pendientes vigencia remota, caducidad y retirada. Sin descargas de ZIP.

29/12/2026 · R2, fase nacional 3. [Caducidad y retiradas mensuales de PLACSP](r2/placsp-cobertura.md#caducidad-y-retiradas-en-aislamiento) sobre fb4c354. En ambos canales sintéticos, la baja excluyó la adjudicación del análisis y mantuvo la trazabilidad. La auditoría detectó la falta o corrupción del ZIP vigente, pero la referencia histórica siguió disponible sin comprobar su copia. Pendiente integridad del histórico conservable.

29/12/2026 · R2, fase nacional 3. [Integridad y recuperación mensual de PLACSP](r2/placsp-cobertura.md#integridad-y-recuperación-del-histórico-mensual) sobre 1d9f64f. En ambos canales se detectaron los históricos ausentes o corruptos y se verificó la restauración local sin reactivar adjudicaciones retiradas. Pendiente el contraste anual y sus justificantes.

29/12/2026 · R2, fase nacional 3. [Integridad anual de PLACSP](r2/placsp-cobertura.md#integridad-anual-y-justificantes-de-rectificación) sobre 636eb6d. En ambos canales se restauraron seis objetos por rectificación sintética sin cambiar la edición vigente. La readmisión revisada omite el recibo original. Pendiente comprobar toda la cadena en la auditoría anual.
