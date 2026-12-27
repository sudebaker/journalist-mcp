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
