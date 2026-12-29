# R2 · PLACSP por canal y periodo de publicación

29/12/2026 · [Plan de retorno](../retorno-plan.md) · MCP c78dfc0 · [72 paquetes y sus evidencias](placsp.csv) · [Consulta de contraste](placsp.sql)

**Adquisición histórica acreditada para 50 paquetes. Continuidad pendiente en los dos canales.** El sistema admite paquetes anuales y mensuales. En una renovación mensual acepta un ZIP válido que omite una página o mezcla versiones y lo toma como nueva referencia sin alerta. El fallo se reprodujo con entradas sintéticas. No hay evidencia de que los originales del editor hayan sufrido esas anomalías.

## Qué se pudo adquirir

Se repitió la [lectura de los directorios de Hacienda](../r1/historicos.md#publicación-de-placsp). Los 39 enlaces de [perfiles](https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/LicitacionesContratante.aspx) y los 33 de [menores](https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/ContratosMenores.aspx) coincidieron exactamente con [R1](../r1/placsp.csv) y con las URL generadas por el [catálogo](../../tools/procurement/catalog.py). Se excluyeron plataformas agregadas.

| Canal | Paquetes publicados | Procesados en ensayo | Observaciones de esos lotes | Con control registrado |
|---|---|---:|---:|---:|
| Perfiles 643 | Anuales 2012–2026 | 1/15, año 2024 | 650.795 | 0/1 |
| Menores 1143 | Anuales 2018–2026 | 1/9, año 2024 | 554.028 | 1/1 |
| Perfiles 643 | Mensuales 2025 | 12/12 | 699.638 | 0/12 |
| Menores 1143 | Mensuales 2025 | 12/12 | 569.698 | 0/12 |
| Perfiles 643 | Mensuales 2026 | 12/12 | 724.875 | 12/12 |
| Menores 1143 | Mensuales 2026 | 12/12 | 564.641 | 12/12 |

El periodo corresponde al paquete de publicación o actualización. Las observaciones pueden incluir versiones de un expediente. No representan adjudicaciones únicas. Diciembre de 2026 y el año 2026 seguían abiertos. Los 22 anuales sin adquisición acreditada son 2012–2023 en perfiles, 2018–2023 en menores y 2025–2026 en ambos. Los cuatro últimos se solapan con meses ya procesados. No sumarlos ni inferir la equivalencia del anual con la unión de los meses. Para 2024 solo se acredita la vía anual.

## Trazabilidad y límites

Se contrastó el [registro de ensayos](placsp.sql) en lectura con el calendario por canal, periodo y URL exacta. Para repetirlo, ejecutar el SQL con un lector autorizado mediante `psql -X -q --csv -v ON_ERROR_STOP=1 -f docs/r2/placsp.sql`. Conservar cada versión y distinguir los lotes oficiales procesados de los fallidos. En este corte hay una única versión procesada por paquete acreditado.

- El CSV conserva el SHA-256 y tamaño del ZIP, versión de análisis 3, lote, recuento y una referencia por lote con miembro Atom, ordinal desde 1 y huella de contenido de la observación. Es la primera por nombre de miembro y posición. Se verificaron 50 localizadores y las huellas consignadas en el ensayo, sin volver a calcular los hashes sobre los originales ni recontar todas las filas.
- La admisión indica cuándo se registró el lote. El último control procede de `package_check`. Los 25 controles apuntan al lote correspondiente y son descargas iniciales. Ninguno acredita revalidación posterior. En los otros 25 la fecha de control queda vacía. En los 22 sin lote se dejan vacíos también los campos de adquisición. No se asigna un cero a los datos desconocidos.
- En perfiles 2024, el [ensayo previo](../r1/adquisicion.md#comprobaciones-que-cambian-la-decisión) superó el límite ordinario de expansión y se admitió mediante recibo como lote 54. [La admisión anual](../../tools/procurement/annual.py) verifica el recibo y la huella sin generar un control remoto. Menores 2024, lote 53, sí tiene una descarga registrada.
- Las cuatro solicitudes HEAD a 2024 y enero de 2025, una por frecuencia y canal, terminaron con conexión reiniciada. No se pudo cotejar tamaño o fecha actual del editor. No se descargaron cuerpos ZIP ni se renovó la vigencia de ningún paquete.
- Se preservan localizadores y metadatos técnicos sin nombres de personas, expedientes, credenciales ni rutas privadas. La licencia, retirada y plazo de conservación de originales siguen por verificar. Las copias temporales de prueba se descartaron. No se amplió la retención del archivo.

## Comportamiento ante cambios

Se usaron PostgreSQL 16 desechable y un servidor HTTP local con dos páginas Atom sintéticas. El [ensayo reproducible](../../tests/procurement/placsp_continuity_smoke.py) ejecuta cada caso en ambos canales.

| Prueba | Resultado en perfiles y menores |
|---|---|
| Anual 2024 con recibo, repetición y recibo de otro ZIP para el mismo año | La repetición reutiliza el lote. El conflicto se rechaza y conserva el original. Falta acreditar cómo admitir una rectificación anual legítima. |
| Mensual de enero de 2025, HTTP 200 con ZIP truncado | Se conserva la huella anterior, aparece refresh_failed y se resuelve al recibir la edición corregida con ambas páginas. |
| HTTP 200 con ZIP íntegro que solo contiene la primera página | Procesado, cambia la referencia sin alerta. El lote anterior permanece registrado. No hay señal explícita de baja. |
| Tras restaurar ambas páginas, se mezcla una página anterior con otra corregida | Procesado, cambia la referencia sin alerta incluso con igual número de páginas. Comparar solo cantidades sería insuficiente. |

El [lector de ZIP](../../tools/procurement/archive.py) valida estructura y analiza los miembros presentes. La [ingesta](../../tools/procurement/storage.py) registra la validación junto con el lote. La [selección de referencia](../../tools/procurement/refresh.py) usa el último control satisfactorio. El [operador](../../tools/maintenance.py) observa el cambio de huella sin distinguir la pérdida o regresión de una página. No se demostró borrado físico de registros.

Con las dependencias del proyecto y `PROCUREMENT_TEST_DATABASE_URL` apuntando a una base desechable vacía terminada en `_test`, ejecutar cada comando en una base nueva.

```bash
PYTHONPATH=tools python -m pytest -q -rs --tb=short tests/procurement/test_{acquisition,annual,backfill,refresh,inventory,postgres,query,maintenance,maintenance_schedule,session_headers,temporal}.py
PYTHONPATH=tools python tests/procurement/placsp_continuity_smoke.py
```

La primera selección superó 54 pruebas y 12 subpruebas, incluidas repetición local, bloqueo, respuesta 304, reintento tras interrupción y cambio de versión. El ensayo adicional devuelve código 1 por los cuatro casos de pérdida o mezcla silenciosa. No se declara superado.

## Lectura MCP aislada

Se copiaron únicamente los metadatos de los 50 lotes a otra base temporal y se concedió al lector de prueba solo lectura de procurement.batch. Con el [servidor MCP de prueba](../../tests/procurement/dossier_mcp_smoke.py) y el grupo procurement-research se comprobó el rechazo sin credencial (401). Con credencial temporal se consultó [procurement_coverage](../../tools/procurement_coverage/tool.yaml) con limit 1 por canal.

- Para 2024 recomienda el anual. Para 2025 y 2026 recomienda los doce meses de cada año, incluso al mostrar una sola fila. Se cotejó la huella de la primera fila de cada respuesta positiva.
- Enero de 2024 devuelve cero lotes mensuales pese al anual disponible. Enero de 2025 y diciembre de 2026 devuelven un lote cada uno. Se mantuvo coverage_status en unknown.
- Las dos solicitudes que combinaron 2025 y 2025-01 se rechazaron con INVALID_ARGUMENTS. La prueba cubre la consulta de metadatos. No acredita lectura de expedientes ni permisos individuales del periodista.

**Siguiente comprobación de R2.** Separar la detección de una edición de su aceptación mensual, conservar la referencia anterior y mantener la alerta ante pérdida o mezcla hasta recuperación coherente. Repetir el ensayo anterior. Quedan abiertos el tratamiento de rectificaciones anuales, la vigencia de los originales y los huecos identificados. No iniciar cargas masivas.
