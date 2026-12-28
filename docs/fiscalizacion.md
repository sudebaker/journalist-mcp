# Informes de fiscalización y resoluciones de la Comisión Mixta

El [Tribunal de Cuentas](https://www.tcu.es/es/fiscalizacion/actividad-fiscalizadora/resultados-de-las-fiscalizaciones/) publica una ficha por número de fiscalización. El operador conserva la página de resultados por número, el PDF enlazado y, si figura la resolución de la Comisión Mixta, el XML del BOE. Los originales quedan en SQLite privado. Citar siempre TCu y BOE, sin desnaturalizar ni redistribuir contenido de terceros. Consultar el [aviso legal del Tribunal](https://www.tcu.es/es/informacion-legal/aviso-legal/) y las [condiciones del BOE](https://www.boe.es/datosabiertos/).

## Ingesta

Requiere Python con las dependencias del repositorio y pdftotext de Poppler en el equipo de ingesta. Utilizar un archivo propio en un directorio privado, fuera de Git. Desde la raíz:

```sh
export PYTHONPATH=tools
python3 -m audit_reports.ingest "$ARCHIVO" 1669
python3 -m audit_reports.ingest "$ARCHIVO" 1669 --refresh
```

El primer comando reutiliza una edición verificada. El segundo vuelve a consultar la ficha por POST con numeroElemento, el XML cuando procede y el PDF. Topes por respuesta de 512.000 bytes para HTML, 1.000.000 para XML y 32 MiB para PDF. Destinos oficiales fijos sin redirecciones. No hay rastreo automático de anexos. El operador registra referencias SHA-256 por original, versión del lector, intento y última aceptación. Los cambios de identidad, pérdidas de enlace o fechas, PDF distinto, recorte de párrafos o XML contradictorio dejan la edición previa disponible con check_status failed. Una revisión coherente añade edición sin borrar la anterior. Para revisar sustituciones incompatibles utilizar una base separada.

## Consulta

Montar la base en solo lectura, definir AUDIT_REPORTS_ARCHIVE y añadir audit-research a MCP_TOOLSET. El servidor no necesita Poppler ni acceso externo. La consulta habitual de sumarios y diarios mediante boe_fetch sigue siendo independiente.

- `{"title":"cuentas consolidadas"}` encuentra fichas por título parcial. Hasta dos por página. Conservar filtros al usar next_offset como offset. Más de 250 fichas en el ámbito exige acotar por número.
- `{"number":"1669"}` muestra las fechas y referencias. El ejercicio fiscalizado se conserva en el título. No convertir la aprobación en periodo de gasto. navigation identifica encabezados candidatos entre las primeras 160 páginas físicas del PDF, hasta diez enlaces. No se extrae todo el dictamen ni se presume que un título acredite un hallazgo.
- `{"cve":"BOE-A-2026-20887","term":"inventario"}` busca en párrafos de la resolución. Hasta tres por informe, continuar con paragraph_offset según next_paragraph_offset. El localizador XPath cuenta desde uno. Contrastar el encabezado numerado que determina el destinatario. El filtro no busca en imágenes ni en el PDF del informe.
- no_link_in_card describe la captura. No permite afirmar que no haya resolución. not_in_sample, empty_page, acquisition_failed, integrity_error y unavailable distinguen límites de muestra, página y fallos. Revisar también failed_checks y la fecha de cada edición.

## Contraste realizado en Matón

| Informe y ámbito | Aprobación | Presentación | Resolución | Publicación BOE |
|---|---|---|---|---|
| [1530, sector público local 2021, p. 89](https://www.tcu.es/export/sites/portal/repositorio2/INFORME/2023/I1530.pdf#page=89) | 27/07/2023 | 30/04/2024 | 21/05/2024 | [12/08/2024](https://www.boe.es/diario_boe/txt.php?id=BOE-A-2024-16738) |
| [1669, cuentas consolidadas locales 2022 y 2023, p. 49](https://www.tcu.es/export/sites/portal/repositorio2/INFORME/2025/I1669.pdf#page=49) | 18/12/2025 | 21/05/2026 | 09/06/2026 | [07/10/2026](https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-20887) |
| [1724, mancomunidades 2025, p. 53](https://www.tcu.es/export/sites/portal/repositorio2/INFORME/2026/I1724.pdf#page=53) | 22/12/2026 | Sin dato | Sin dato | Sin enlace en ficha |

En la prueba autenticada aislada, el [XML de la resolución sobre el informe 1669](https://www.boe.es/diario_boe/xml.php?id=BOE-A-2026-20887) permitió contrastar /documento/texto/p[9] y p[22] con sus encabezados p[2] y p[11]. Son peticiones dirigidas a destinatarios distintos. No acreditan cumplimiento, sanción, responsabilidad individual ni resolución judicial firme.

Las pruebas sintéticas se ejecutan con `python3 -m pytest -q tests/common/test_audit_reports.py tests/tools/test_official_sources_mcp.py`. El adaptador solo admite el formato comprobado. No cubre órganos autonómicos, boletines provinciales ni seguimiento judicial.

## Consejo de Cuentas de Castilla y León

El parámetro opcional `authority: cyl` utiliza la misma herramienta audit_reports. Si se omite, la consulta permanece en el Tribunal de Cuentas. Los identificadores de fichas del [Consejo](https://www.consejodecuentas.es/es/informes/informes) pertenecen a un espacio distinto de los números estatales y de los acuerdos de aprobación. Las [resoluciones de la Comisión de Economía y Hacienda](https://www.consejodecuentas.es/es/informes/resoluciones-comision-economia-hacienda) se cotejan con los PDF del BOCYL enlazados por el propio Consejo.

### Consulta y evidencia

- `{"authority":"cyl","title":"contratos menores"}` busca en descripciones temáticas propias. Devuelve hasta dos referencias por página. No busca en el texto íntegro.
- `{"authority":"cyl","number":"49654"}` recupera la ficha y las referencias de aprobación y corrección del informe. Consultar el anexo de errores antes de emplear las conclusiones. No se recompone el informe rectificado.
- `{"authority":"cyl","cve":"BOCYL-D-23122025-26"}` localiza los puntos de la resolución corregida. Los números de página son físicos, desde uno. Usar el enlace del PDF y añadir `#page=N` para el punto indicado. No se admiten term ni paragraph_offset en esta vista.

year indica el ejercicio fiscalizado. report_published es la publicación en la ficha del Consejo. approval conserva la sesión declarada y el acuerdo. Si los años discrepan, date_conflict queda activo y approved es nulo. La firma electrónica y la publicación no reemplazan a la sesión. En la resolución se distinguen sesión, orden de publicación, publicación en el boletín y, si consta, el número y la fecha del boletín corregido. not_verified indica que esta selección no acredita la resolución. No determina que no exista, ni acredita ejecución, responsabilidad, sanción o firmeza.

### Admisión privada

Revisar el [aviso legal](https://www.consejodecuentas.es/es/aviso-legal/). Mantener las copias autorizadas en el entorno privado de verificación. No instalar los PDF ni sus textos en el servidor. El operador necesita pdftotext y trabaja sin red. El manifiesto tools/audit_reports/cyl.yaml enumera las fichas y PDF revisados, sus SHA-256, el ejercicio y la fecha de publicación de la ficha. Es una selección documental, no un recolector general. El enlace se revisa por expediente, título íntegro, órgano y ejercicio. El código comprueba además la huella de cada documento, el objeto del certificado frente al acuerdo, fechas y CV del boletín. Rechaza anexos ausentes, revisiones diferentes y correcciones ambiguas.

Usar una base SQLite exclusiva. Ejemplo con variables que apuntan a copias privadas revisadas:

```sh
export PYTHONPATH=tools
python3 -m audit_reports.regional "$INDICE" 49654 --report "$INFORME" --erratum "$CORRECCION"
python3 -m audit_reports.regional "$INDICE" 47256 --report "$INFORME_AYUDA" --bulletin "$BOLETIN"
```

La segunda ejecución reutiliza los metadatos. Para cotejar otra vez los mismos archivos pasar --refresh. Ante fallo, la última edición válida conserva check_status failed. Una revisión nueva exige verificar las fuentes y actualizar el manifiesto sin destruir la edición anterior. Las fechas de comprobación son locales. No hay sondeo de novedades. El lector requiere OCEX_ARCHIVE apuntando al índice de referencias en modo solo lectura con el toolset audit-research. No necesita acceso a los documentos. Las cabeceras de conclusiones y recomendaciones se localizan en las primeras 160 páginas. Los boletines admitidos tienen como máximo 50 páginas y cada PDF se limita a 32 MiB.

### Validación en Matón

| Ficha | Ejercicio | Resultado |
|---|---|---|
| 49654 | 2023 | Acuerdo 123/2025 y corrección 158/2025. Sin resolución parlamentaria verificada en esta muestra. |
| 45900 | 2021 | Sesión declarada de 2022 y acuerdo 31/2023. Aprobación sin confirmar. BOCYL-D-18032025-26, dos puntos. |
| 47256 | 2022 | Acuerdo 102/2024. BOCYL-D-23122025-26 rectifica el boletín 239 del 12/12/2025. Se localizaron doce puntos tras «Debe decir», excluyendo los cuatro sustituidos. |

Se comprobó por MCP autenticado la selección de los tres casos, el aislamiento de identificadores y la continuidad de la consulta estatal. El índice autonómico contenía cero originales. Pruebas sintéticas en tests/common/test_regional_audits.py.

## Navarra y Madrid

En el conjunto opcional `audit-research`, `audit_reports` consulta dos selecciones adicionales. Usa `{"authority":"navarra","number":"2026/08"}` o `{"authority":"madrid","number":"4676"}`. En vez de `number` se admite `title` sobre el tema revisado, por ejemplo «contratación». El cursor `next_offset` indica el próximo desplazamiento, con dos fichas por página.

- [Navarra](https://camaradecomptos.navarra.es/sites/default/files/assets/files/informes/InformeComptos2608fdo_0.pdf#page=6). Contratación municipal de 2024 en ayuntamientos de 2.001 a 3.000 habitantes. Firma y publicación el 05/06/2026. Opinión con salvedades en la página física 6 y recomendaciones en la 15. Sin fecha de aprobación acreditada.
- [Madrid](https://www.camaradecuentasmadrid.org/admin/uploads/if-sellado-contratacion-spm2023-aprobado-cjo-25092025.pdf#page=43). Sector público madrileño de 2023, aprobación del 25/09/2025 en la página 2, localizadores en 43 y 47. El 4676 identifica la noticia. No consta aquí el número de informe.

El operador conserva el PDF en almacenamiento privado y verifica cada edición contra `tools/audit_reports/ocex.yaml`. Se requiere `pdftotext`. Con un directorio privado existente y rutas absolutas, ejecutar desde la raíz en un entorno aislado.

```sh
PYTHONPATH=tools python3 -m audit_reports.reviewed ocex "$OCEX_ARCHIVE" navarra:2026/08 "$PDF_NAVARRA"
PYTHONPATH=tools python3 -m audit_reports.reviewed ocex "$OCEX_ARCHIVE" madrid:4676 "$PDF_MADRID"
```

El lector usa el mismo índice OCEX que Castilla y León con claves separadas. Devuelve páginas físicas y referencias. La publicación de un informe no acredita cumplimiento de recomendaciones ni resolución parlamentaria. Las [reglas de revisión y cobertura](recursos-contratacion.md) son comunes a las dos nuevas selecciones y los recursos.

## Informes por tema y ejercicios

Para las cuatro autoridades siguientes, usar únicamente `authority` y `title`, además del desplazamiento opcional. Ejemplo `{"authority":"aragon","title":"subvenciones"}`. Los identificadores internos de admisión no son números oficiales de informe. Las URL y SHA-256 figuran en `tools/audit_reports/ocex.yaml`.

| Clave del operador | Tema | Ejercicios | Aprobación y página física | Secciones |
|---|---|---|---|---|
| `andalucia:OE 07/2025` | Patrocinio de la empresa pública de turismo y deporte | 2022–2024 | 18/11/2026, p. 3 | Opinión con salvedades p. 10 y recomendaciones p. 18 |
| `aragon:subvenciones-2023-2024` | Subvenciones nominativas | 2023–2024 | 12/11/2026, p. 2 | Conclusiones p. 20 y recomendaciones p. 68 |
| `canarias:18/2025` | Cabildo de La Palma | 2024 | 24/09/2026, p. 2 | Conclusiones y recomendaciones p. 52 |
| `valencia:consorcios-2025-V` | Consorcios de la Generalitat, volumen V | 2025 | 12/11/2026, p. 38 | Conclusiones de secciones distintas en pp. 21 y 31 |

Ejemplo de admisión con el procedimiento anterior y clave entre comillas.

```sh
PYTHONPATH=tools python3 -m audit_reports.reviewed ocex "$OCEX_ARCHIVE" 'andalucia:OE 07/2025' "$PDF_ANDALUCIA"
```

El operador verifica el PDF revisado hasta 320 páginas para estos formatos, manteniendo el límite de 32 MiB y cuatro millones de bytes extraídos. Comprueba los anclajes revisados del periodo, aprobación y secciones. `years` conserva los ejercicios, `year` queda vacío si hay varios. Un único documento plurianual no genera varios informes. Las fechas sin verificar quedan vacías.

## Seis fuentes territoriales adicionales

Mismo procedimiento de revisión. Localizar la URL y huella en `tools/audit_reports/ocex.yaml`. Consultar con `authority` y `title`, por ejemplo `{"authority":"clm","title":"viviendas"}`. El selector busca en el tema revisado en castellano. El idioma del informe original puede ser distinto.

| Clave del operador | Ejercicios y materia | Evidencia temporal | Páginas físicas verificadas |
|---|---|---|---|
| `asturias:2026-178` | Contratación local 2024 | Sesión del 21/10/2026, p. 2 | Conclusiones 11, recomendaciones 16. PDF de informe modificado enlazado desde la ficha |
| `galicia:1602025-03` | I+D+i marítima 2023, con el alcance adicional del apartado 2.5 | Pleno del 01/12/2026, p. 1 | Ámbito 17, conclusiones 19, recomendaciones 22 |
| `clm:vivienda-2023-2024` | Vivienda protegida 2023 y 2024 | Firma 17/12/2026, p. 145. Aprobación sin confirmar | Ámbito 14, conclusiones y recomendaciones 16 |
| `cataluna:3/2026` | Subvenciones del consorcio de formación continua 2022 | Aprobación 24/02/2026, p. 114 | Conclusiones 16, recomendaciones 25 |
| `euskadi:BOPV-3372-2022` | Cuenta de Zamudio 2020 | Acuerdo 26/05/2022, publicación en el BOPV 26/07/2022, p. 1 | Opinión 3, control interno 4 |
| `balears:266/2026` | Cuentas del Instituto Mallorquín de Asuntos Sociales 2023 | Sesión del 06/07/2026 en p. 39, fecha de aprobación 09/07/2026 en la ficha | Opinión 19, aprobación 39 |

En Baleares `approval_conflict` conserva ambas fechas y `dates.approved` queda sin determinar. La fecha de la ficha es una observación manual del catálogo público al revisar el documento. Revalidar el PDF local no actualiza la ficha. Abrir la [ficha oficial](https://www.sindicaturaib.org/transparencia/informes?search=7118), seleccionar Informe y comprobar la página física indicada. No añadir un fragmento de página a la URL HTML.

La [actualización incremental](actualizacion-documental.md) permite planificar, adquirir y comprobar los PDF revisados.
