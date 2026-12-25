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
