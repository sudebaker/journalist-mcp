# R2 · Huecos, vigencia y conservación de PLACSP

29/12/2026 · Base 541924c · [Ensayos](placsp.md) · [Balance por canal y año](placsp-cobertura.csv) · [Evidencia por paquete](placsp.csv)

**Hay 18 combinaciones de canal y año sin adquisición acreditada.** Hacienda enumera un ZIP anual para cada una. Se desconoce su contenido efectivo. Los otros cuatro anuales sin lote se solapan con meses procesados.

| Canal | Años sin lote | 2024 | 2025 | 2026 abierto |
|---|---|---|---|---|
| [Perfiles 643](https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/LicitacionesContratante.aspx), excluidos menores | 2012–2023 (12) | Anual 54 | 12 mensuales | 12 mensuales |
| [Menores 1143](https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/ContratosMenores.aspx) | 2018–2023 (6) | Anual 53 | 12 mensuales | 12 mensuales |

Antes del inicio de cada serie no se cuentan huecos. Para 2024 solo figura el anual. En 2025 y 2026 se cuentan los meses una sola vez, sin dar por demostrada su equivalencia con el anual. La descripción de Hacienda menciona los meses del año en curso, pero ambos directorios aún enlazaban también los de 2025. No se presupone que esa ventana vaya a mantenerse.

## Cómo se contrastó

1. Leer ambos directorios con [catalogue](../../tools/procurement/inventory.py) y filtrar los ZIP del prefijo de cada canal. Coincidieron los 39 y 33 enlaces de [R1](../r1/placsp.csv) con las URL del [catálogo](../../tools/procurement/catalog.py) y las de R2. Cruzar por canal, periodo, frecuencia y URL. Agrupar por canal y año, contar meses distintos y separar el lote anual. De 72 enlaces, 50 tienen lote y huella. Los campos vacíos del balance indican ausencia de evidencia.
2. Consultar solo las cabeceras de los primeros anuales, perfiles 2012 y menores 2018. En ambos casos la conexión se reinició antes de la respuesta HTTP. Sin fecha, tamaño ni confirmación de disponibilidad. No se repitieron los intentos fallidos de 2024 y enero de 2025. Ningún cuerpo ZIP solicitado.
3. En PostgreSQL 16 desechable, aplicar el esquema y cargar exclusivamente los dos canales y los 50 metadatos de lote como oficiales procesados, sin originales ni filas de expedientes. Consultar por MCP autenticado con lector limitado a los lotes. Para cada fila del balance llamar a `procurement_coverage` con `dataset=canal`, `period=año` como texto y `limit=1`. Comparar el resumen completo con los periodos del CSV y la huella de la primera fila cuando exista. En ambos canales se rechazó mezclar 2025 con enero de 2025 en la misma consulta.

Las 24 consultas anuales devolvieron `coverage_status=unknown`. En 2024 se seleccionó un anual por canal y en 2025 y 2026 los doce meses de cada canal. En los 18 casos con `archive_import_status=none`, la [consulta](../../tools/procurement/query.py) propone los doce meses por defecto. La columna `meses_ausentes_mcp` cuenta esos elementos de `recommended_missing_periods`. **Ninguno de los 216 meses figura en los directorios.** No usar esa lista como cola de descarga. Para esos años la referencia comprobable es el enlace anual.

## Qué vigencia se puede afirmar

Hacienda publica diariamente cambios del día anterior. El periodo corresponde a publicaciones o actualizaciones, y un expediente puede reaparecer. Los órganos se incorporaron progresivamente a la plataforma. Una serie de paquetes sin huecos tampoco demostraría que cada organismo está cubierto desde el primer año. En menores, el [artículo 63.4 de la LCSP](https://www.boe.es/buscar/act.php?id=BOE-A-2017-12902#a63) prevé publicación al menos trimestral y exceptúa los de valor estimado inferior a 5.000 euros pagados por anticipo de caja fija o sistema similar. La frecuencia diaria del canal no implica publicación inmediata de cada contrato.

- Hay 25 lotes sin control registrado, perfiles 2024 y los 24 mensuales de 2025. La admisión por recibo permite reproducir una versión, sin comprobar el servidor.
- Menores 2024 y los 24 meses de 2026 tienen un control inicial de descarga por lote. El balance muestra el máximo por canal y año. Ambos diciembres se comprobaron el 25/12. Siguen abiertos, al igual que los anuales de 2026. No se acredita que incluyan los cambios hasta el 28/12 ni que falten cambios concretos.
- Ninguno de los 50 lotes acredita una revalidación posterior. El [mantenimiento mensual](../../tools/maintenance.py) distingue control desconocido, renovación vencida y fallo. El umbral configurable `max_age_hours` marca cuándo revisar. No fija la duración de la publicación ni la de la copia. Sin política aplicada y sin verificar el archivo no se asigna un estado operativo de caducidad.

## Qué puede conservarse y con qué límites

Las distribuciones ZIP de [perfiles](https://datos.gob.es/es/catalogo/e05250001-licitaciones-publicadas-en-los-perfiles-del-contratante-ubicados-en-la-plataforma-de-contratacion-del-sector-publico-excluyendo-los-contratos-menores) y [menores](https://datos.gob.es/es/catalogo/e05250001-contratos-menores-publicados-en-los-perfiles-del-contratante-ubicados-en-la-plataforma-de-contratacion-del-sector-publico-desde-el-1-de-enero-de-2018) remiten al [aviso legal de Hacienda](https://www.hacienda.gob.es/es-ES/Paginas/Avisolegal.aspx). Permite reproducir y transformar los documentos sujetos a sus condiciones. Al reutilizarlos hay que citar al Ministerio de Hacienda, indicar la última actualización cuando conste, mantener los metadatos de fecha y condiciones, respetar el sentido de los datos y evitar sugerir respaldo ministerial. El control local no sustituye la fecha del editor.

El [artículo 63.1 de la LCSP](https://www.boe.es/buscar/act.php?id=BOE-A-2017-12902#a63) establece al menos cinco años de acceso público a la información del perfil y contempla solicitudes sobre expedientes anteriores. Hacienda no garantiza la continuidad del formato o contenido. Ese mínimo no garantiza recuperar un ZIP idéntico ni determina cuánto tiempo debe guardarlo Journalist.

Para el contraste se mantienen los localizadores, huellas, versiones, fechas y referencias de fila ya documentados. El [lector Atom](../../tools/procurement/parser.py) distingue retiradas explícitas. La ausencia de un enlace no prueba una retirada. Si se autoriza conservar originales y rectificaciones, restringir el acceso y distinguir la edición histórica de la vigente. Aplicar [minimización y limitación del plazo de conservación](https://www.aepd.es/derechos-y-deberes/cumple-tus-deberes/principios) cuando haya datos personales.

**Situación antes del ensayo.** Faltaba comprobar en aislamiento la caducidad, la retirada y el tratamiento de las copias y referencias tras una baja en ambos canales. No se ha fijado un plazo de conservación de originales ni ampliado la retención. La disponibilidad de los anuales pendientes y la vigencia remota requieren nueva evidencia antes de repetir los controles fallidos.

## Caducidad y retiradas en aislamiento

29/12/2026 · Base fb4c354 · [Ensayo inicial](https://github.com/sudebaker/journalist-mcp/blob/1d9f64f/tests/procurement/placsp_withdrawal_smoke.py)

**Antes de la corrección, la auditoría mensual comprobaba solo el ZIP de referencia.** En los dos canales se pudo apartar o corromper la copia histórica sin que se abriera una alerta. MCP siguió devolviendo su localizador. Una cita acredita la procedencia registrada, pero para reproducirla hay que comprobar también los bytes conservados.

Se usó enero de 2025 sintético, con una adjudicación computable por canal. Las 24 horas son un umbral de prueba de renovación. Se simuló la hora de auditoría respecto al primer control, sin alterar el reloj de PostgreSQL. El vencimiento no borró datos ni fijó un plazo de conservación.

| Prueba | Perfiles 643 | Menores 1143 |
|---|---|---|
| Un microsegundo antes del límite y en el límite | Sin aviso, luego `refresh_due` | Igual |
| Relectura local y posterior HTTP 304 | La relectura mantuvo el aviso. El 304 renovó el control y resolvió el aviso | Igual |
| HTTP 404, sustitución por otro identificador y retirada anterior a la publicación | Se mantuvieron el lote y la adjudicación con `refresh_failed` | Igual |
| Retirada Atom posterior para el mismo identificador | Se admitió la baja y se resolvió el fallo. De una adjudicación a cero en el análisis | Igual |
| Reaparición del original tras la baja | Rechazo. La relectura mantuvo la baja y la alerta hasta revalidar la edición con la retirada | Igual |
| ZIP vigente apartado o alterado sin cambiar el tamaño | `archive_missing` o `archive_corrupt`. Relectura bloqueada | Igual |
| ZIP histórico apartado o alterado sin cambiar el tamaño | Sin aviso | Igual |

El [análisis de concentración](../../tools/procurement/analytics.py) contabilizó una exclusión por `withdrawn_latest_source`. La consulta MCP de contrato devolvió primero la retirada y después el contrato previo. Se recuperaron ambas citas por versión, con resultado vacío al buscar en febrero. Al apartar o alterar cada ZIP, la consulta de evidencia siguió devolviendo la misma referencia. Tras restaurarlos se verificaron los bytes, SHA-256, miembro Atom, ordinal e identidad de cada versión, sin reactivar la adjudicación.

### Reproducción

Usar una base PostgreSQL 16 desechable vacía terminada en `_test`, con el [esquema](../../tools/procurement/schema.sql) inicializado. Definir `PROCUREMENT_TEST_DATABASE_URL` para el escritor y `PROCUREMENT_READ_DATABASE_URL` para un lector de la misma base, con uso del esquema y lectura de `batch`, `occurrence` y `record_version`. Activar el entorno Python del proyecto también para el servidor. Desde la raíz, sin desactivar las aserciones, ejecutar

```sh
go build -o /tmp/jm-r2-server ./cmd/server
PYTHONPATH=tools python tests/procurement/placsp_withdrawal_smoke.py /tmp/jm-r2-server
```

El ensayo terminó con código 0 en ambos canales. HTTP y MCP se limitaron a la máquina local. El servidor rechazó la petición sin autenticar. En otra base pasaron 84 pruebas y 58 subpruebas de regresión. Las copias sintéticas se descartaron al terminar.

**Pendiente tras el primer ensayo.** Verificar la integridad de los originales históricos que se deban conservar y distinguir su ausencia o corrupción de una supresión autorizada. Mantener la referencia y el estado de la retirada durante el fallo y comprobar la recuperación. Este ensayo mensual no prueba la caducidad de anuales, una baja entre periodos distintos ni una política de purga de datos personales. No hubo descargas oficiales ni cambios de retención.

## Integridad y recuperación del histórico mensual

29/12/2026 · Base 1d9f64f · [Ensayo actualizado](../../tests/procurement/placsp_withdrawal_smoke.py) · [Operación y conservación](../mantenimiento-incremental.md)

La [auditoría](../../tools/maintenance.py) distingue las incidencias del histórico local y las del vigente. El [inventario](../../tools/procurement/inventory.py) comprueba tamaño y SHA-256 de los ZIP oficiales procesados del canal, URL y mes, una vez por huella. El operador puede declarar una supresión documentada para un histórico concreto. La prueba usó una declaración sintética independiente. No se validan autorizaciones externas ni se ejecutan purgas.

| Ensayo en enero de 2025 sintético | Perfiles 643 | Menores 1143 |
|---|---|---|
| Apartar el ZIP histórico y repetir la auditoría y la relectura local | Un aviso activo de ausencia, sin reapertura | Igual |
| Alterar un byte sin cambiar el tamaño | Se detectó la corrupción | Igual |
| Declarar la supresión del histórico ausente y después presentar la copia alterada | Ausencia declarada, después discrepancia y corrupción | Igual |
| Restaurar la copia intacta sin volver a ingerirla | Aviso resuelto, misma referencia vigente y mismo control remoto | Igual |
| Repetir el fallo y la recuperación con el vigente | Avisos propios y relectura bloqueada durante el fallo | Igual |

En ambos canales se mantuvieron la retirada y la exclusión analítica durante los fallos. Tras cada restauración se reprodujeron ambos ZIP y sus citas MCP por huella, miembro y ordinal. No hubo solicitudes al origen durante la recuperación. Una cita por sí sola sigue sin acreditar la disponibilidad de los bytes.

Para repetirlo, seguir la [preparación anterior](#reproducción) con el ensayo actualizado. Pasaron ambos canales y, en otra base desechable, 86 pruebas y 58 subpruebas. Se comprobó también que una incidencia histórica aislada no inicia una renovación y que no bloquea la revisión de vigencia que corresponda.

**R2 sigue abierta.** El alcance es mensual y local. Queda por contrastar la integridad de las ediciones anuales y sus justificantes de rectificación. Tampoco se ha probado la vigencia remota de originales reales.

## Integridad anual y justificantes de rectificación

29/12/2026 · Base 636eb6d · [Ensayo anual](../../tests/procurement/placsp_annual_smoke.py) · [Reproducción con dos bases aisladas](placsp.md#reproducción-del-contraste-anual)

**En perfiles y menores, repetir la rectificación con revisión dejó sin comprobar el recibo de adquisición del original.** El ensayo pudo detectar la falta o corrupción de cualquiera de los seis objetos cotejando los bytes con las huellas de las citas MCP. Esta comprobación completa pertenece al ensayo. El [inventario operativo](../../tools/procurement/inventory.py) rechazó el periodo anual 2024 en ambos canales porque solo admite meses.

Se partió de dos ediciones de 2024 ya admitidas en el mismo índice sintético mediante recibos y una decisión explícita de rectificación. Se retiraron los archivos de entrada y se usó únicamente el archivo privado por huella. Para cada objeto se simuló primero la ausencia y después la alteración de un byte sin cambiar el tamaño. Se restauró la copia intacta tras cada fallo. Se repitió el procedimiento con y sin control previo del lote original.

La tabla indica si cada vía de [readmisión](../../tools/procurement/annual.py) rechazó el intento tanto por ausencia como por corrupción. «Continúa» significa que devolvió el lote existente con estado `already_processed`, sin aceptar una nueva edición.

| Objeto afectado | Original con recibo | Rectificación solo con recibo | Rectificación con revisión |
|---|---|---|---|
| ZIP original | Rechaza | Continúa | Rechaza |
| Recibo original | Rechaza | Continúa | Continúa |
| ZIP rectificado | Continúa | Rechaza | Rechaza |
| Recibo de la rectificación | Continúa | Rechaza | Rechaza |
| Decisión de aceptación | Continúa | Continúa | Rechaza |
| Evidencia del editor | Continúa | Continúa | Rechaza |

Los resultados coincidieron en las cuatro combinaciones de canal y control previo. Se verificaron 48 fallos y 48 restauraciones. Durante cada fallo, MCP devolvió las mismas dos citas y el índice mantuvo la rectificación vigente. Tras restaurar cada objeto volvieron a coincidir las seis huellas y se pudieron repetir el original y la rectificación revisada. Se conservaron los identificadores de los dos lotes sin duplicados, reversiones ni nuevos controles remotos.

Para repetirlo, ejecutar las dos variantes del ensayo anual enlazadas arriba. Ambas terminaron con código 0. En otra base pasaron 86 pruebas y 58 subpruebas de regresión. Solo se utilizaron PostgreSQL 16, HTTP y MCP locales. No se descargaron ZIP oficiales ni se comprobó la autenticidad de documentos reales. El alcance se limita a ediciones con recibos y una rectificación por año y canal.

**R2 sigue abierta.** Falta una auditoría anual que compruebe conjuntamente los originales y justificantes vinculados, identifique el objeto afectado y confirme su recuperación sin alterar la vigencia. Debe distinguir un justificante exigible perdido de un lote antiguo que nunca registró esa huella.
