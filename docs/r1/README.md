# R1 · Auditoría de fuentes y capacidades de Journalist

Corte del 29/12/2026. **R1 sigue abierta.** Este anexo usa el resumen del plan de retorno facilitado por el responsable. Falta cotejar sus criterios íntegros con el commit local de Matón `62f0085`. Se han examinado [MCP cdac6be](https://github.com/sudebaker/journalist-mcp/tree/cdac6bee22cab455b8286d709383464045f951cb) y [Agent b080d92](https://github.com/sudebaker/journalist-agent/tree/b080d92a59664e085c692ac14f8e1dfb27d59887). El inventario del piloto y sus permisos efectivos siguen sin medir.

[Inventario histórico y acceso efectivo](historicos.md) · 72 enlaces PLACSP y 19 herramientas anunciadas en la sesión local.

[Pruebas de acceso en Chiqui](acceso.md) · [Procedimiento para Matón](maton.md)

## Qué se puede acreditar ahora

Se descargaron y verificaron por SHA-256 cuatro libros de ejecución de Hacienda, los de Andalucía y Aragón de septiembre y octubre de 2026. En las dos solicitudes de IGAE de noviembre y diciembre de 2025 la conexión se reinició antes de recibir datos. Se desconoce la causa. Ninguna de estas seis pruebas escribe en el archivo de Journalist.

El mayor riesgo al contar fuentes es pasar por alto adquisiciones ya desarrolladas. En [publicidad institucional](../institutional-ads.md) figuran cuatro ámbitos y solo Cataluña tiene ficha en el catálogo. Las celdas PV.Pub, CL.Pub y AY.Pub conservan la D original. Antes de plantear un conector hay que comprobar las ediciones almacenadas y su consulta desde la mesa.

## Conciliación de la matriz y el catálogo

La [matriz original](../matriz-fuentes-oficiales.md) conserva 25 ámbitos por 14 materias. El recuento reproduce 5 V, 5 D, 62 F, 121 R, 154 P, 2 B y 1 X. El [catálogo 2.1](../../tools/official_sources/registry.yaml) contiene 51 fichas de 10 materias, con 33 muestras, 17 selectores y un descarte.

| Clasificación propuesta | Celdas | Interpretación |
|---|---:|---|
| Directa | 55 | Existe una ficha del ámbito o un corte territorial explícito. Incluye selectores. |
| Solo ruta común | 104 | Hay un directorio o fuente transversal pertinente. Falta comprobar la presencia de la administración. |
| Descarte | 1 | CV.Conv conserva la incidencia de columnas desplazadas de 2018. |
| Sin ficha asociada | 190 | Queda por revisar la evidencia fuera del catálogo. |
| Total | 350 | Cada celda cuenta una vez. |

En [matriz.csv](matriz.csv) se mantiene el estado original y se separan los enlaces directos de las rutas. [fichas.csv](fichas.csv) permite recorrerlos en sentido inverso por identificador, periodo, significado de fecha, herramienta y URL. Los identificadores múltiples están separados por espacios. Esta clasificación es una propuesta de correspondencia, sin modificar los estados de las fuentes.

- Se usa el editor para asignar el ámbito. TCu y TACRC van a ES por su órgano emisor. CIMCANET se asocia a las 17 comunidades con cortes expresos. Se equiparan Murcia y Región de Murcia.
- Pres, Conv, Ctr, Ayu, Pub, Fis y Est corresponden respectivamente a presupuestos, convenios, contratación, subvenciones, publicidad, fiscalización y estadística. Soc reúne entidades y sociedades. Res incluye recursos contractuales. Un recurso no acredita cobertura de sanciones. Quedan sin materia específica Nom, Int, Gru, Urb y Bol.
- PLACSP, BDNS, BORME, INVENTE e INE se tratan como rutas nacionales candidatas. CONPREL y BDGEL son rutas para los cinco estratos locales. Una provincia de BDGEL no identifica por sí sola a su diputación. Se conserva la ruta aunque haya ficha directa, con prioridad de la directa en el recuento.

## Fechas y mecanismos

[Cortes revisados](cortes.csv) contiene los 40 registros de `reviewed_cuts`. Las 36 claves presupuestarias coinciden con [las distribuciones y huellas](../../tools/budget_execution/releases.yaml). Los cuatro restantes son dos años de convenios y dos ejercicios de un mismo informe. La fecha de una ficha no delimita por sí sola la serie.

| Fuente | Evidencia previa en el repositorio | Límite que queda por medir |
|---|---|---|
| [Ejecución](../ejecucion-presupuestaria.md) | 34 libros autonómicos y dos estatales. Totales acumulados por corte. | Quedan 30 libros sin repetir y dos intentos fallidos. Faltan meses fuera de la selección. |
| [Convenios](../convenios-administrativos.md) | Cataluña, muestras por número definitivo y años de firma 1982 y 2025 en catálogo. | Medir el universo por sección y año, con adendas y revisiones. |
| [Entidades](../invente.md) | Tres fichas INVENTE contrastadas anteriormente. | Sin serie de variaciones ni bajas acreditada. |
| [BDGEL](../bdgel.md) y [CONPREL](../conprel.md) | Registro observado en diciembre de 2026. Cruce con principales de liquidación 2024 en Burgos (672/672) y Valladolid (220/220). | El denominador procede de CONPREL. Falta vigencia histórica y resto de provincias. |
| [Fiscalización y recursos](../validacion-historica.md) | En 25 organismos, 49 candidatas, 43 PDF distintos y 30 fichas servidas en ensayo anterior. Otra revisión de 2023–2026 contó 3.930 apariciones en 149 páginas. | Las apariciones incluyen repeticiones. Faltan inventarios estables, paginación y contraste del buscador TACRC. |
| [Publicidad](../institutional-ads.md) | Euskadi 2024, Madrid municipal y Cataluña 2024–2025, Castilla y León 2014–2025. | Comprobar ediciones locales y diferencias de unidad, impuestos y soporte. |
| [PLACSP](../procurement-foundation.md) | Inventario y reproducción por paquete de publicación, canales de perfiles y menores separados. | Obtener meses, paquetes anuales, cambios de huella, versiones admitidas y fallos por canal. |
| [BDNS](../bdns-history.md) | Consulta diaria paginada por fecha de concesión. Auditoría por región de impacto. | Medir días parciales, caducados y ausentes. |
| [BORME](../borme-archivo.md) | Calendario por provincia registral y día, archivo y reanudación. | Conciliar A y C por separado, distinguiendo días sin edición y huecos. |

Para las demás fichas se conserva la limitación publicada en el CSV. No se repitieron sus descargas. Los topes por trabajo del [operador incremental](../mantenimiento-incremental.md), 366 días para BORME o BDNS y 24 meses para PLACSP, no indican cuántos días o meses están almacenados.

## De la fuente a la mesa

[Capacidades](capacidades.csv) reúne los 62 manifiestos de tools, sus grupos en [toolsets](../../configs/toolsets.yaml), las referencias del catálogo y los archivos Go de internal/desk que contienen el nombre literal entre comillas dobles, excluidas pruebas. Hay 46 nombres en grupos, 12 referidos por fichas y 22 con coincidencia en la mesa. Los conjuntos se solapan. El orquestador integrado journalist_investigate se configura en Go y queda fuera de los 62.

Los 12 nombres referidos por fichas aparecen en el código de la mesa. [Explore](https://github.com/sudebaker/journalist-agent/blob/b080d92/internal/desk/explore.go) limita lectores y consulta tools/list. La [ruta oficial](https://github.com/sudebaker/journalist-agent/blob/b080d92/internal/desk/official.go) comprueba catálogo y herramienta. Una mención literal puede ser una validación de respuesta. Su ausencia tampoco excluye invocación dinámica. Falta verificar con el perfil del periodista qué aparece, qué admite llamada, qué devuelve evidencia y qué queda visible en la interfaz.

## Reproducción y siguiente comprobación

Se ejecutaron 205 pruebas seleccionadas, todas superadas con PostgreSQL 16 desechable y datos de prueba. Se usó Python 3.14 con psycopg2-binary 2.9.11 en un entorno temporal, frente a la versión 2.9.10 fijada en el proyecto. El comando requiere una base exclusiva de pruebas con nombre terminado en _test, indicada en PROCUREMENT_TEST_DATABASE_URL. Nunca usar el piloto.

```bash
python -m pytest -q -rs tests/common/test_{official_sources,listing_coverage,agreements,audit_reports,bdgel,budget_execution,document_admission,grant_chain,historical_contrast,incremental_reports,invente,local_accounts,portal_admission,regional_audits}.py tests/procurement/test_{local_contrast,bdns_coverage,bdns_history,borme_archive,borme_section_a_index,catalan_ads,cyl_ads,institutional_ads,maintenance,maintenance_schedule,municipal_ads}.py
```

Para repetir las comprobaciones de descarga, seleccionar en cortes.csv las seis filas ensayadas. Hacer una petición HTTPS por URL, sin seguir redirecciones, con máximo de 12 segundos y 5 MiB. Comparar SHA-256 solo al completar el fichero. La coincidencia acredita los bytes recibidos. Quedan por comprobar el archivo local y la respuesta al periodista.

**Pendiente de R1 en Matón.** Con el plan íntegro y acceso de lectura al inventario de Matón, contrastar primero los paquetes PLACSP, los días BDNS y BORME y las ediciones documentales. Para cada ámbito registrar intervalo solicitado, universo oficial conocido o desconocido, originales descargados, ediciones admitidas, datos consultables, última comprobación, huecos, incidencias y recuperación observada. Usar el modo plan del operador para los trabajos existentes y la lectura de colas para documentos. Sin aplicar renovaciones. Contrastar después con permisos y resultados de la mesa. No se declara cerrada R1 ni se inicia R2.
