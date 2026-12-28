# Procedimientos de investigación por MCP

[Catálogo v1](../configs/research-prompts.yaml) · selección manual · español

Son cinco prompts MCP portables. Cada uno devuelve un único mensaje de usuario
sin argumentos. El investigador aporta la pregunta en el mismo turno. El modelo
elige las llamadas. No hay ejecución automática, permisos nuevos ni motor de
skills. Las afirmaciones y las citas requieren contraste con las respuestas originales.

| Sufijo de investigacion_…_v1 | Cuándo aplicarlo | Pregunta de ejemplo con campos a sustituir |
| --- | --- | --- |
| fraccionamiento | Repetición de menores comparables | Para el órgano [esquema e ID], en [paquetes] y adjudicaciones [desde, hasta], ¿hay grupos que alcancen [euros netos] dentro de [días]? |
| concurrencia | Listas íntegras por lote | En [perfiles y meses], [órgano e ID], [tipo y fechas], ¿qué parejas comparten más lotes y cuántos cambios hay sobre transiciones comparables? |
| empresas | Cuotas por canal o cruce fiscal | ¿Qué sociedades contrataron con varios ayuntamientos con sede en [provincia] y ejecución en [NUTS] y recibieron concesiones en [intervalo]? Usa [canales, paquetes y modo BDNS]. |
| publicidad | Campañas y distribución por soporte | ¿Qué importe se publica en [catálogo y ejercicio] para [soporte] y qué base fiscal, comisión y referencias constan? |
| ejecucion | Cambios y cierre contractual | ¿Qué actos y diferencias se acreditan en [ID de publicación PSCP o ID Atom y dataset PLACSP]? ¿Existe liquidación? |

## Activación explícita

1. En una copia privada de la configuración del servidor, incorporar la lista
   raíz `prompts` del catálogo. Conservar las entradas existentes y rechazar
   nombres repetidos. El servidor solo lee el YAML indicado por `-config`.
   Mantener el `toolsets.yaml` contiguo y las restricciones de la instalación.
   Para instalaciones sin el bloque `prompts`, el siguiente ejemplo prepara
   una copia de la configuración de referencia, sin arrancar el servicio.

```sh
umask 077
python - <<'PY'
from pathlib import Path
import tempfile
import yaml
base = Path("configs/config.yaml").read_text()
if "prompts" in yaml.safe_load(base):
    raise SystemExit("Revisar la lista existente antes de combinar")
body = base.rstrip() + "\n" + Path("configs/research-prompts.yaml").read_text()
if len(yaml.safe_load(body)["prompts"]) != 5:
    raise SystemExit("Catálogo incompleto")
with tempfile.NamedTemporaryFile(mode="w", dir="configs", suffix=".yaml", delete=False) as out:
    out.write(body)
    print(out.name)
PY
```

2. El perfil `procurement-research` aporta catorce herramientas.
   `advertising-research` aporta `institutional_ads`. Elegir solo los
   procedimientos cuyas fuentes estén autorizadas y disponibles. La lista de
   prompts configurada es independiente del filtro de herramientas. Quitar un
   prompt no retira el permiso para llamar a una herramienta.
3. Verificar `initialize`, `tools/list`, `prompts/list` y después
   `prompts/get` con el nombre exacto y `arguments: {}`. Revisar el texto
   antes de usarlo. Para revertir, volver a la configuración previa y comprobar
   los catálogos. No versionar configuraciones privadas.
4. En Aristeo, la política de prompts y la autorización de herramientas del
   chat son independientes. El selector necesita `OPEN_NOTEBOOK_MCP_PROMPTS_ENABLED`
   y una lista explícita en `OPEN_NOTEBOOK_MCP_PROMPTS_ALLOWLIST`, por ejemplo
   `{"investigacion_ejecucion_v1":{}}`. Comprobar el estado, la lista y la
   vista previa en `/api/chat/prompts/status`, `/api/chat/prompts` y
   `/api/chat/prompts/preview`. Si el selector está desactivado, el usuario
   puede pegar el contenido revisado y añadir su pregunta debajo. El texto
   no habilita herramientas. Comprobar siempre la selección efectiva del chat.

## Criterios de cierre

Ejecutar `go test ./internal/prompts` sin red. El test registra los cinco
procedimientos en el servidor Go, enumera y recupera cada mensaje por JSON-RPC
y comprueba rol, tamaño, ausencia de argumentos y advertencias esenciales.

Para la prueba de chat guardar en privado la versión del prompt, modelo
configurado, pregunta, herramienta y argumentos efectivos, tiempos, errores y
respuesta. Usar conversaciones nuevas. Reproducir el ámbito en el MCP, guardar
las referencias completas y contrastar antes de publicar. Cambiar limit puede
cambiar la huella de un análisis. Contrastar con la huella del turno correspondiente.

- Separar paquetes de publicación y fechas del hecho. Distinguir cero señales
  en la muestra, fuentes no consultadas, datos parciales y fallo.
- Verificar denominadores, límites y continuación. No extrapolar la cola de
  una clasificación truncada ni añadir identificadores fuera de la evidencia corporativa.
- Comprobar cada URL contra el campo original, cifras con su unidad y base,
  versiones y fechas. No equiparar concesión, adjudicación, liquidación y pago.
- Evaluar por separado el catálogo MCP, la política del cliente y la exactitud
  del texto generado. El cierre integral requiere que los cinco procedimientos
  puedan elegirse y ejecutarse desde el cliente autorizado y que las respuestas
  superen los controles. Las pruebas de servidor por sí solas no lo acreditan.

## Contrato de las 15 herramientas de investigación

El manifiesto de cada herramienta define los campos de entrada. El servidor
publica también las restricciones de raíz en `tools/list`. Solo los dos
procedimientos empresariales de esta tabla y `institutional_ads` declaran
`additionalProperties: false`. Sus ejecutores rechazan campos extra.
Las demás herramientas conservan su política previa. El esquema publicado
describe los argumentos y la validación efectiva sigue en el servidor.
Algunos clientes conservan solo tipos básicos, obligatoriedad y descripciones.
Por eso los límites operativos también se explican en texto.

| Herramienta | Alcance y continuación |
| --- | --- |
| `procurement_coverage` | Un año expande meses y paquete anual. El resumen de procedencias incluye lotes locales y fallidos independientemente de la página. Usar `recommended_analysis_periods`. |
| `procurement_search`, `procurement_party` | Paquetes exactos. Para más versiones copiar `next_arguments` con cursor, sin cambiar filtros. El offset clásico llega a 10000. En party, [contraste local](contraste-local.md) opcional para compradores de tipo P. |
| `procurement_contract`, `procurement_evidence` | PLACSP por ID Atom. Para evidencia añadir versión SHA-256 completa. Como en cobertura, páginas de 1–50 con `next_offset` hasta 10000. En contract, local_minor admite offset hasta 100 y devuelve hasta cinco fichas. PSCP se consulta por publicación sin paginar. |
| `procurement_supplier_profile`, `procurement_concentration`, `procurement_split_detection`, `procurement_price_comparison`, `procurement_anomalies` | Paquetes publicados y ventana de adjudicación de hasta 367 días. `limit` 1–50 controla detalles, sin paginación. Conservar denominadores, exclusiones y referencia. Si falta cobertura, indicarlo incluso con ejemplos. |
| `borme_search`, `bdns_search` | Muestras por `count`. Archivo BORME provincial por publicación, hasta cinco coincidencias nominales. BDNS local por NIF A/B y fechas de concesión, hasta 366 días. Indicar modo y cobertura. |
| `procurement_company_discovery` | BDNS local cruza antes de paginar, online solo la página. De 1 a 5 candidatas, continuar con `next_cursor`. |
| `procurement_company_dossier` | De 1 a 5 ejemplos por fuente, sin paginación. Informar estados parciales y revisar etiquetas fiscales. |
| `institutional_ads` | Hasta diez filas. No acepta `limit`. Para detalles adicionales copiar `next_offset` en `offset` con los mismos filtros y comprobar la huella. Un valor nulo termina la consulta. |

En [publicidad](institutional-ads.md), para un total por filtro basta una llamada
si la captura aporta `filter_totals`. Cataluña devuelve céntimos netos por tipo
de gasto y Castilla y León euros por ejercicio y tipo de medio. Mantener estos
grupos separados. Madrid y Euskadi carecen de ese total filtrado. Una página
aislada y el campo `scope` del catálogo no acreditan el gasto filtrado.
Una página vacía puede conservar un total positivo para el filtro. Distinguir fuente indisponible, ejercicio
sin publicar y página vacía. Frente a `INVALID_ARGUMENTS`, corregir los campos
indicados antes de reintentar.

La regresión `go test ./cmd/server ./internal/prompts` contrasta los manifiestos
con la respuesta JSON-RPC y comprueba las instrucciones que sobreviven cuando
se descartan las restricciones de esquema. Las pruebas de publicidad usan
`python -m unittest discover -s tests/procurement -p test_catalan_ads.py`.
La conciliación entre páginas requiere una base de pruebas desechable.
