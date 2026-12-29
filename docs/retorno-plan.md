# Journalist · Plan de retorno al objetivo de investigación

Versión 1 · 29/12/2026 · Vigente para Journalist-MCP y Journalist-Agent

Estado · [R1 cerrada como inventario](r1/cierre.md). [R2 en curso · PLACSP](r2/placsp.md). [Matriz de adquisición y conciliación de las cinco fases](r1/adquisicion.md). Ninguna ampliación autorizada por este documento.

## Qué queremos poder hacer

Partir de una pregunta sobre recursos públicos, un territorio y un periodo, sin conocer el proveedor ni el expediente. Reconstruir qué se publicó, descubrir relaciones y patrones, intentar refutarlos y entregar una conclusión reproducible o explicar por qué falta evidencia. El lector debe poder comprobar cada cifra y el periodista decidir qué se publica.

La autoridad de este plan procede de las instrucciones de Jesús y del [plan nacional de cinco fases](plan-fuentes-oficiales.md). R1–R5 son pasos de recuperación de esas fases. No añaden una sexta fase. Se conservan las ampliaciones útiles ya aprobadas. No se vuelve a una arquitectura anterior por inercia.

## Referencias que fijan el alcance

- MCP [cdac6be](https://github.com/sudebaker/journalist-mcp/tree/cdac6be). El [plan OSINT inicial](superpowers/plans/2026-08-03-osint-es-implementation-plan.md) trataba herramientas españolas y europeas. El plan nacional posterior fijó inventario, catálogo, adquisición, contraste y validación ciega. Conservar su criterio de cierre por fuente.
- Agent [b080d92](https://github.com/sudebaker/journalist-agent/tree/b080d92). El [roadmap histórico](https://github.com/sudebaker/journalist-agent/blob/b080d92/roadmap.md) describe ingesta propia. La [mesa de investigación](https://github.com/sudebaker/journalist-agent/blob/b080d92/docs/mesa-agente.md) y el [balance anterior al frontend](https://github.com/sudebaker/journalist-agent/blob/b080d92/docs/informe-mcp-antes-del-frontend.md) fijan la separación posterior. MCP obtiene, normaliza, calcula y cita. Agent investiga, conserva evidencias, contrasta y redacta.
- Dos referentes públicos de Jaime Gómez-Obregón revisados por su documentación. [Subvenciones](https://github.com/JaimeObregon/subvenciones) plantea convertir consultas lentas en datos analizables y advierte del cambio de la descarga oficial. [Publicidad vasca](https://github.com/JaimeObregon/gobiernovasco.marketing) documenta la reconstrucción de datos desde memorias originales. De ahí tomamos dos pruebas de producto, poder estudiar un conjunto sin partir de nombres y poder rehacer una cifra desde el original. No se atribuye al autor el resto del diseño. No incorporar su código, volcado ni resultados derivados.

## 1. Dónde nos apartamos y qué conservamos

| Observación comprobada | Consecuencia | Retorno |
|---|---|---|
| El registro del plan sigue en fase 3 y termina en un cruce de fase 4. Las PR MCP #83–88 y el trabajo posterior de Agent no están conciliados allí. | Hemos usado entregas de código como medida de avance sin mantener una lista única de cierres. | R1. Reconstruir el estado por requisito y prueba. |
| La [matriz inicial](matriz-fuentes-oficiales.md) contabilizaba 350 celdas, 154 pendientes y 121 rutas comunes por comprobar. El [registro 2.1](../tools/official_sources/registry.yaml) contiene 51 fichas de 10 materias, 33 muestras, 17 selectores y una rechazada. | Son unidades distintas. Dividir 51 entre 350 carece de sentido. La primera pasada territorial está hecha, su actualización queda abierta. | R1. Conservar la matriz histórica y crear una revisión trazable. |
| [Recogida histórica de Agent](https://github.com/sudebaker/journalist-agent/blob/b080d92/pkg/agent/historical.go) y ejecutables BOE/BORME, frente a operadores específicos de MCP. El [mantenimiento](mantenimiento-incremental.md) distingue auditoría, renovación y actuación. | Un bucle de fechas o una interfaz de búsqueda no demuestran descarga, derechos de conservación, continuidad ni actualización operativa. | R1–R2. Verificar qué puede reutilizarse antes de decidir si hay que adaptar algo. |
| [Histórico documental](validacion-historica.md) con ensayos dirigidos de 25 organismos y límites de continuidad. Existen [convenios](convenios-administrativos.md), [presupuestos](ejecucion-presupuestaria.md) y [publicidad](institutional-ads.md) de granularidad desigual. | Una muestra admitida no demuestra un histórico exhaustivo. Un portal caído no equivale a cero. | R2. Cerrar por distribución y periodo acreditado, manteniendo las lagunas. |
| La [mesa manual](https://github.com/sudebaker/journalist-agent/blob/b080d92/internal/desk/explore.go) autoriza 15 lecturas. El [planificador](https://github.com/sudebaker/journalist-agent/blob/b080d92/internal/desk/official.go) contempla catálogo y fuentes adicionales. | Lo implementado, lo permitido y lo disponible en una sesión pueden diferir. El límite de 15 es una decisión de permisos. | R3. Comprobar las rutas necesarias sin abrir el catálogo indiscriminadamente. |
| Hay [descubrimiento inverso](../tools/procurement/discovery.py), [grupos](../tools/procurement/company_groups.py), [licitadores](procurement-bidders.md), [contraste local](contraste-local.md) y [convenios con BDNS](contraste-bdns.md). Las últimas pruebas manuales se centraron en búsquedas y fichas individuales. | La existencia de esos módulos no prueba que un periodista descubra y contraste un hallazgo sin nombres previos. | R4. Medir el recorrido completo y el universo examinado. |
| Las fichas y la comprobación de archivos facilitan citar. En la prueba histórica 1999–2005 los canales ofrecidos empezaban en 2012 y 2018. El ejercicio de 2025 fue independiente. | Ese control demuestra usabilidad y límites, no reconstrucción judicial. Tampoco sustituye la evaluación ciega del agente. | R5. No cambiar de caso ni de periodo para declarar éxito. |

La secuencia de frontend fue autorizada. El desvío que corregimos es haber dejado que ejemplos y mejoras puntuales marcaran la siguiente prioridad sin reconciliar antes las pruebas de cierre. No consta una auditoría exhaustiva de todas las instalaciones ni una equivalencia completa con los trabajos de Gómez-Obregón.

## 2. Qué necesitamos para volver

### R1 · Inventario verificable y conciliación de las fases 1 y 2

**Siguiente trabajo permitido. Solo lectura y documentación.** Cruzar cada fila del registro con la matriz de Estado, 17 comunidades, dos ciudades autónomas y cinco estratos locales iniciales. Añadir rutas activas sin ficha, adaptadores históricos y materias sin editor confirmado. Cubrir también las prioridades aplazadas en la matriz sin iniciar su descarga.

Entregar una tabla versionada por fuente, distribución y ámbito con editor, URL oficial, materia, nivel territorial, unidad, fecha y significado, licencia y retirada, formato, límites, ruta de adquisición, responsable MCP o Agent, comando, prueba, índice, permiso por cliente, periodo comprobado, huecos, última comprobación, coste y siguiente acción. Separar las modalidades por rango, paquete anual o mensual, edición diaria, listado paginado, corte completo, documento manual, consulta puntual y desconocida. Pueden coexistir varias.

**Cierre.** Cada ficha se explica y cada celda tiene estado o pendiente motivado. Publicar denominadores por distribución y materia de cuántas permiten adquisición histórica, cuántas la han demostrado, cuántas mantienen series y cuántas son consultables. Marcar los casos no evaluables. Reconciliar el registro de las cinco fases y conservar las referencias de pruebas válidas. Identificar con cifras el primer fallo real. Si no hace falta código, no programarlo.

### R2 · Adquisición, archivo y continuidad de la fase 3

Orden de comprobación sobre lo existente, sin descargas masivas.

1. PLACSP por periodo del paquete y canal, BDNS por fecha de concesión y ámbito de impacto, BORME por publicación y provincia registral. Separar anual de mensual, inscripción de publicación y concesión de pago. Contrastar la vía histórica BOE/BORME de Agent con el índice de MCP antes de duplicarla.
2. Publicidad, convenios, presupuestos, cuentas e inventarios. Identificar si hay cortes discretos o series y qué desglose se publicó. No unir por nombre, trimestre o igualdad de importes.
3. Fiscalización, recursos y otras rutas ya inventariadas. Diferenciar URL descubierta, original admitido y serie conciliada. Respetar los fallos de descarga ya documentados, sin repetirlos sin evidencia nueva.

**Cierre por distribución.** Original permitido o localizador conservable, huella y versión, fila o página, periodo y huecos verificables. Comprobar reanudación, idempotencia, corrección, fallo y recuperación en copia aislada. Ante HTTP 200 incompleto o páginas mezcladas conservar el último corte válido, separar comprobación de aceptación, evitar bajas ficticias y registrar una alerta hasta recuperación coherente. Validar lectura MCP autenticada positiva y negativa limitada. Aplicar caducidad y minimización. Si el proveedor impide una prueba, anotar el bloqueo y qué conclusión impide. No declarar completa esa fuente.

### R3 · Dar acceso a lo ya verificado

Para cada pregunta de R4 trazar catálogo, herramienta, permisos, archivo, consulta, versión y cita en mesa manual y agente. Comparar ambos con la respuesta directa del MCP sobre el mismo corte. Distinguir acceso denegado, serie ausente, dato parcial, consulta fallida, página vacía y ausencia con cobertura acreditada. Un archivo anual nunca amplía automáticamente una pregunta mensual.

**Cierre.** El usuario puede saber qué se consultó y qué falta, abrir la referencia y guardar una prueba sin JSON ni identificadores previos. Si una capacidad existe pero falta autorización, registrar el cambio mínimo propuesto sin aplicarlo. No rediseñar pantallas ni añadir conectores para ocultar ese fallo.

### R4 · Descubrimiento y contraste de la fase 4

Fijar primero población, periodo, exclusiones y orden de selección. Reutilizar los [cinco procedimientos](research-prompts.md). Empezar por descubrir empresas con adjudicaciones de varios organismos y cruzar concesiones individuales con NIF acreditado antes de paginar. Añadir relaciones societarias solo con acto, fecha y alcance. Verificar después concentración y posible fraccionamiento, concurrencia y alternancia, publicidad y evolución contractual. Contrastar al menos un convenio, una concesión y un informe de fiscalización si hay originales compatibles. Si no, delimitar el vínculo que falta.

**Cierre.** Para cada procedimiento registrar universo elegible, examinados, excluidos por motivo, denominador y referencias reproducibles. Exigir un control positivo, un rechazo justificado y una explicación alternativa. Probar homónimos, versiones repetidas, UTE, lotes y ausencia de NIF. No atribuir el importe de la UTE a sus miembros, extrapolar vigencia ni sumar fases del gasto. Verificar desde la mesa una hipótesis, evidencia favorable y contraria o ausente, y decisión editorial humana. Ningún patrón equivale a delito.

### R5 · Evaluación ciega de la fase 5 y decisión de cierre

Recuperar primero los ensayos existentes. Si faltan controles, completar solo esos huecos. Fijar antes de ejecutar tres encargos inéditos de materias y territorios distintos, uno insuficientemente documentado. Reservar las respuestas y los originales de contraste al evaluador. Comparar el sistema anterior y el actual con el mismo corte, modelo, permisos y presupuesto. Si falta la línea base declararlo, sin inventar ahorro. Medir tiempo, llamadas repetidas, tokens, coste, búsquedas generales y aciertos de identidad, fechas, cifras y citas. No consumir servicios de pago sin autorización.

**Cierre.** Cero búsquedas generales cuando basten fuentes registradas. Toda salida web requiere laguna concreta y presupuesto. Cero afirmaciones cuantitativas sin respaldo, referencias reabribles y abstención motivada en el caso insuficiente. Registrar fallos sin sustituir el caso. Dejar un informe final con lo demostrado, lo bloqueado y lo descartado. El cierre se refiere al ámbito probado. Una excepción que impida un criterio exige decisión expresa de Jesús.

## Disciplina de ejecución

- Un único paso activo. Antes de trabajar indicar código R, desviación, prueba y condición de parada. Cada cambio debe resolver una brecha documentada. Si la prueba ya existe y es equivalente, referenciarla.
- Al acabar registrar revisión, entrada real, evidencia, resultado, lagunas, coste, estado y siguiente paso en este documento. Mantener el plan nacional enlazado y sincronizado. No pasar a la fase siguiente por haber fusionado una PR.
- Ante bloqueo, continuar solo con comprobaciones independientes del mismo paso. Si se agotan, pedir decisión. Toda propuesta nueva va a una lista de espera, con motivo, coste y efecto. Solo Jesús puede aprobar cambiar prioridad o alcance. Registrar literalmente la decisión y actualizar la versión antes de ejecutarla.
- En espera quedan CENDOJ y nuevas fuentes judiciales, cargas históricas masivas, agregados PLACSP, Kubernetes, disco de copias, producción y nuevas funciones de interfaz sin brecha demostrada. Ninguna autorización previa de despliegue se hereda de otra entrega. No perfilar personas ni publicar información privada.
- «Continúa» significa avanzar en el siguiente punto abierto de este plan. La publicación, integración, cambios de permisos y activación se autorizan por separado.

## Registro de control

| Paso | Estado | Evidencia y siguiente acción |
|---|---|---|
| Diagnóstico | Documentado | Lectura de planes, catálogo, código, documentación de pruebas y ensayos previos. Sin nueva auditoría de datos en vivo. |
| R1 | Cerrada · 29/12/2026 | [116 distribuciones por ámbito](r1/adquisicion.csv), [350 celdas](r1/matriz.csv) y [denominadores](r1/denominadores.csv). [Verificación de criterios y de las seis rutas](r1/cierre.md). |
| R2 | En curso | [PLACSP por canal y periodo](r2/placsp.md). Protección mensual verificada en aislamiento. [Aceptación anual en el mismo índice](r2/placsp.md#aceptación-explícita-de-una-rectificación-anual) verificada en aislamiento. [18 huecos de canal y año](r2/placsp-cobertura.md). [Caducidad y bajas mensuales](r2/placsp-cobertura.md#caducidad-y-retiradas-en-aislamiento) verificadas en aislamiento. [Integridad histórica mensual](r2/placsp-cobertura.md#integridad-y-recuperación-del-histórico-mensual) verificada en aislamiento. [Contraste anual](r2/placsp-cobertura.md#integridad-anual-y-justificantes-de-rectificación) completado. Pendientes auditoría conjunta anual y vigencia remota. |
| R3 | En espera | Depende de R2. |
| R4 | En espera | Depende de R3. |
| R5 | En espera | Depende de R4. |

### R1 · 29/12/2026 · revisión documental 1

Base de trabajo MCP 4f42527, plan original 62f0085 y Agent b080d92. La desviación era equiparar fichas, herramientas, descargas y cobertura. Se cruzaron 51 fichas, 62 manifiestos, ejecutables, pruebas previas y consultas acotadas. De 116 filas, 42 carecen de ficha propia, 82 admiten histórico y 62 lo han demostrado en alguna muestra. Se documentan 32 rutas incrementales y 56 consultas positivas. No se acredita continuidad completa. [Evidencia, límites y registro por fase](r1/adquisicion.md).

Coste del pase de validación de la matriz, 178 pruebas seleccionadas con cinco repeticiones de red acotadas, sin cargas masivas ni servicios de pago. Una consulta BDNS por nombre agotó el plazo. Quedan permisos efectivos sin evaluar y tres de seis rutas del lanzador sin selección histórica acreditada. Revisar estos límites y la condición de cierre antes de cambiar de paso. R2–R5 permanecen en espera.

### R1 · 29/12/2026 · revisión de cierre

Se cierra el inventario tras [contrastar los criterios originales](r1/cierre.md) con MCP c7c952d y Agent b080d92. Las 350 celdas y las 51 fichas quedan explicadas. La revisión de los seis ejecutables confirma que tres pierden la fecha solicitada. Se corrige el recuento incremental de 32 a 35 por la selección directa de metadatos CKAN. Se mantienen 82 rutas históricas, 62 con muestra y 56 con consulta positiva sobre 116. Ninguna serie acredita continuidad completa.

Coste de esta revisión adicional, cotejo documental y 27 pruebas locales superadas sin descargas históricas ni servicios de pago. Persisten los permisos efectivos sin evaluar, las licencias pendientes y el fallo de consulta BDNS por nombre. R2 queda sin iniciar. Su primer contraste será PLACSP por canal y periodo, separando paquetes anuales y mensuales.

### R2 · 29/12/2026 · PLACSP por canal y periodo

Sobre MCP c78dfc0 se contrastaron dos directorios oficiales con [72 paquetes](r2/placsp.csv) y el registro de ensayos. Adquisición acreditada en 2 de 24 anuales y 48 de 48 mensuales. Solo 25 de los 50 lotes tienen control de descarga registrado. Cuatro comprobaciones HEAD no pudieron verificar la edición actual. Sin descargas de ZIP ni cambios de servicios.

[Informe y criterios pendientes](r2/placsp.md). Coste de dos lecturas HTML, cuatro HEAD y pruebas locales con PostgreSQL desechable y MCP autenticado. Pasaron 54 pruebas y 12 subpruebas. El ensayo adicional detectó que los dos canales aceptan tanto una página omitida como una edición mezclada sin alerta. R2 permanece en PLACSP hasta proteger la referencia mensual y verificar la recuperación. No se declara continuidad anual ni mensual.

### R2 · 29/12/2026 · Protección mensual de PLACSP

Sobre af38896 se reprodujeron los cuatro fallos de pérdida y mezcla de páginas. La [comprobación transaccional y su ensayo](r2/placsp.md#protección-de-la-renovación-mensual) conservan la última referencia válida en perfiles y menores. Se verificaron rechazo, reproducción local, persistencia de las alertas y recuperación con una edición coherente.

Coste de pruebas en PostgreSQL 16 desechable y HTTP local, sin descargas oficiales ni despliegue. El ensayo pasó de código 1 a 0 y la selección ampliada superó 82 pruebas y 44 subpruebas. No se acredita exhaustividad de una primera edición ni se detectan todas las mezclas inéditas. R2 sigue en PLACSP. Siguiente punto pendiente, rectificaciones anuales y conservación del original.

### R2 · 29/12/2026 · Verificación de rectificaciones anuales de PLACSP

Sobre 53d2713 se contrastaron dos ediciones sintéticas de 2024 en perfiles y menores, con y sin control previo de descarga. En los [cuatro casos](r2/placsp.md#rectificaciones-anuales) se conservaron bytes, huella y cita MCP del original. La vía con recibo rechazó la rectificación y permitió repetir la admisión original. La descarga directa aceptó una segunda huella y bloqueó esa repetición en los cuatro casos. Sin control previo cambió también la referencia seleccionada.

Coste de dos variantes del ensayo anual con PostgreSQL 16 y MCP aislados, sin descargas oficiales. Ambas devolvieron código 1 por la discrepancia. Las 82 pruebas y 44 subpruebas de regresión pasaron. R2 sigue en PLACSP. Pendiente unificar el tratamiento anual del conflicto y verificar de nuevo la readmisión. Sin cambios de aplicación ni despliegue.

### R2 · 29/12/2026 · Admisión anual unificada de PLACSP

Sobre f737f04 se reprodujo el conflicto entre la descarga directa y la admisión con recibo. El [control anual compartido](r2/placsp.md#admisión-anual-unificada) impide que una segunda huella desplace la referencia admitida. En perfiles y menores, con y sin control previo, se verificaron conservación del ZIP, cita MCP y readmisión del mismo lote. Las dos variantes pasaron de código 1 a 0.

Coste de ensayos sintéticos en PostgreSQL 16, HTTP y MCP aislados, sin descargas oficiales ni despliegue. Pasaron 83 pruebas y 46 subpruebas. R2 sigue abierta. Siguiente punto en PLACSP, revisar cómo validar una rectificación legítima conservando su procedencia y el original. Siguen pendientes los límites de cobertura y conservación.

### R2 · 29/12/2026 · Revisión de una rectificación anual de PLACSP

Sobre d8c53ed, el [ensayo de perfiles y menores](r2/placsp.md#revisión-de-una-rectificación-anual) contrastó dos ediciones sintéticas de 2024 por canal. La candidata fue admitida en un índice de ensayo independiente. Se recuperaron los dos ZIP por huella y se readmitieron con sus recibos. Se mantuvieron la referencia y la cita MCP del original. El índice original siguió rechazando la segunda huella.

Coste de dos ejecuciones aisladas con PostgreSQL 16 y MCP local, sin descargas oficiales ni despliegue. Los informes coincidieron y pasaron 83 pruebas y 46 subpruebas. R2 sigue en PLACSP. Pendiente vincular la evidencia del editor y la decisión de aceptación a ambas versiones en el mismo índice. No se aprobó una rectificación real ni se cambió la aplicación.

### R2 · 29/12/2026 · Aceptación anual explícita en el mismo índice

Sobre a6a2f06 se implementó la [aceptación revisada de perfiles y menores](r2/placsp.md#aceptación-explícita-de-una-rectificación-anual). La decisión y la evidencia se vinculan al ZIP vigente y al revisado. Cuatro combinaciones sintéticas de 2024 acreditan recuperación tras fallo, conservación de las dos ediciones, citas MCP y repetición sin duplicados. La descarga directa no aprueba rectificaciones.

Coste de ensayos aislados en PostgreSQL 16, HTTP y MCP. Pasaron 84 pruebas y 58 subpruebas. La migración se probó dos veces con datos sintéticos del esquema anterior. Sin despliegue, descargas oficiales ni aceptación de ediciones reales. R2 sigue en PLACSP. Próximo punto, contrastar los huecos por periodo y los límites de vigencia y conservación sin cargas masivas.

### R2 · 29/12/2026 · Cobertura histórica de PLACSP

Sobre 541924c, el [contraste por canal y año](r2/placsp-cobertura.md) distingue 18 años sin lote entre ambos canales y cuatro anuales solapados con meses procesados. Los 216 meses que MCP marca como ausentes en esos 18 casos carecen de enlace mensual en los directorios. Se documentaron las condiciones de reutilización y los límites de conservación.

Coste de consulta documental, dos directorios, dos HEAD sin respuesta HTTP y 24 consultas anuales y dos negativas en MCP y PostgreSQL 16 aislados. Sin cuerpos ZIP, cambios de aplicación ni despliegue. Los 50 lotes siguen sin revalidación acreditada. R2 sigue en PLACSP. Próximo contraste en aislamiento, caducidad y retirada en ambos canales, incluidas las copias y referencias históricas.

### R2 · 29/12/2026 · Caducidad y retiradas de PLACSP

Sobre fb4c354, el [ensayo mensual de perfiles y menores](r2/placsp-cobertura.md#caducidad-y-retiradas-en-aislamiento) distinguió vencimiento, fallo de origen y baja explícita. La adjudicación retirada quedó excluida del análisis y se conservaron ambos originales y citas. La auditoría detectó la pérdida o corrupción de la copia vigente, pero dejó sin comprobar la histórica.

Coste de PostgreSQL 16, HTTP y MCP aislados. Pasaron ambos canales y 84 pruebas con 58 subpruebas de regresión. Sin descargas oficiales, cambios de aplicación, despliegue ni purga real. R2 sigue en PLACSP. Siguiente punto, comprobar la integridad y recuperación de originales históricos sujetos a conservación sin reactivar versiones retiradas.

### R2 · 29/12/2026 · Recuperación del histórico mensual de PLACSP

Sobre 1d9f64f se corrigió la [auditoría de originales históricos locales](r2/placsp-cobertura.md#integridad-y-recuperación-del-histórico-mensual). Perfiles y menores detectaron la ausencia y corrupción simuladas. Tras restaurar los ZIP se resolvieron las alertas y se reprodujeron las dos citas sin reactivar la adjudicación retirada. La declaración de supresión se probó en un trabajo separado.

Coste de ensayos aislados con PostgreSQL 16, HTTP y MCP locales. Pasaron 86 pruebas y 58 subpruebas. Sin descargas oficiales, despliegue ni cambios efectivos de retención. R2 sigue en PLACSP. Próximo contraste, integridad de los originales anuales y justificantes de rectificación.

### R2 · 29/12/2026 · Integridad anual y justificantes de PLACSP

Sobre 636eb6d, el [ensayo anual de perfiles y menores](r2/placsp-cobertura.md#integridad-anual-y-justificantes-de-rectificación) contrastó seis objetos con y sin control previo del original. En 48 fallos y recuperaciones se mantuvieron las dos citas y la rectificación vigente. La readmisión revisada dejó sin comprobar el recibo del original. El inventario mensual no admite años.

Coste de dos ensayos anuales y una regresión en bases PostgreSQL 16 desechables, HTTP y MCP locales. Pasaron 86 pruebas y 58 subpruebas. Sin descargas oficiales, cambios de aplicación ni despliegue. Siguiente punto de R2, auditar conjuntamente los originales anuales y sus justificantes y verificar la recuperación sin cambiar la edición vigente.
