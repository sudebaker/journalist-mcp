# R1 · Inventario histórico y acceso efectivo

> Corte anterior. Véase la [revisión posterior por distribución](adquisicion.md) para el estado vigente de R1.

29/12/2026 · [Auditoría general](README.md) · MCP sobre cdac6be

**Se localizaron 72 enlaces oficiales de PLACSP. La cobertura almacenada en Matón sigue sin medirse.** En la instalación local examinada no se encontraron los archivos ni los índices necesarios para ejecutar los planes de mantenimiento. Se distingue cada entorno para que la ausencia de datos en uno no se proyecte sobre otro.

## Publicación de PLACSP

| Directorio de Hacienda | Enlaces anuales | Enlaces mensuales | Total |
|---|---:|---:|---:|
| [Perfiles de contratante](https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/LicitacionesContratante.aspx) | 2012–2026 (15) | enero de 2025 a diciembre de 2026 (24) | 39 |
| [Contratos menores](https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/ContratosMenores.aspx) | 2018–2026 (9) | enero de 2025 a diciembre de 2026 (24) | 33 |

[Detalle de enlaces por canal y periodo](placsp.csv). Los dos últimos años aparecen con ambas frecuencias. No sumar sus registros. El 29 de diciembre el mes y el año siguen abiertos. La fecha corresponde al paquete de publicación o actualización. No acredita fecha de adjudicación, integridad del ZIP, número de expedientes ni ausencia de otras distribuciones. No se descargaron ZIP ni se consultó el canal agregado.

Se leyeron los dos HTML con [catalogue](../../tools/procurement/inventory.py) y se comprobó la igualdad exacta del enlace con [Dataset.package](../../tools/procurement/catalog.py). Para repetir la comparación desde la raíz con las dependencias del proyecto, el siguiente control devuelve enlaces nuevos o ausentes dentro del calendario del corte. Si el directorio falla, el control se interrumpe.

```bash
PYTHONPATH=tools python3 - <<'PY'
import csv
from procurement.catalog import DATASETS
from procurement.inventory import catalogue

with open("docs/r1/placsp.csv", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
for key in ("placsp_profiles", "placsp_minor"):
    source = DATASETS[key]
    links = catalogue(source)
    if links is None:
        raise SystemExit(f"{key} sin directorio verificable")
    periods = [p for y in range(source.earliest, 2027)
               for p in [str(y)] + [f"{y}-{m:02}" for m in range(1, 13)]]
    now = {p for p in periods if source.package(p) in links}
    before = {r["periodo_publicacion"] for r in rows if r["canal"] == key}
    print(key, "nuevos", sorted(now-before), "ausentes", sorted(before-now))
PY
```

## Inventario local y prueba MCP

En Chiqui se examinó el volumen de datos del MCP (0 archivos) y el catálogo de tablas de sus dos bases PostgreSQL no plantilla mediante sesiones de solo lectura. Solo aparecieron dos tablas de conocimiento. No había tablas de contratación, BDNS o BORME. El lector de contratación no estaba configurado y tampoco se localizaron trabajos de mantenimiento en la ruta documentada. No se ejecutó el plan contra una base ajena ni se inicializaron esquemas.

Se abrió una sesión autenticada del perfil `osint-es`, se consultó `tools/list` y se cerró la sesión. Los 19 nombres coincidieron con [el grupo declarado](../../configs/toolsets.yaml). No había página siguiente. De las 12 herramientas referidas en las fichas del catálogo solo aparecieron `bdns_search` y `borme_search`. Tampoco se anunció `official_sources`. No se invocaron búsquedas ni se ensayó la interfaz de Agent. Esta prueba solo acredita lo que el servidor ofrecía a esa sesión.

## Qué queda por medir en Matón

| Fuente | Unidad de contraste | Evidencia necesaria para registrar cobertura |
|---|---|---|
| PLACSP | Canal y periodo | Contrastar el CSV con ZIP local, huella y última validación. Separar procesado, fallo posterior y reproducción pendiente. Revisar los anuales aparte del plan mensual. |
| BDNS | Día de concesión y región de impacto | Separar última captura, páginas leídas, mezcla, parcialidad, caducidad y consulta efectiva. La [vista de lectura](../../tools/bdns/history.sql) limita la antigüedad de la captura a siete días. |
| BORME | Provincia registral, día y sección | Contrastar A y C por separado. Distinguir día sin edición, sin documento provincial, indexado, fallido y sin comprobación. |
| Fiscalización y recursos | Organismo, criterio temporal, página y edición | Contrastar [colas y continuidad](../validacion-historica.md) con originales e índices admitidos. Conservar los fallos posteriores al último éxito. |

En las cuatro filas se desconocen el intervalo realmente almacenado, los huecos y la última recuperación en Matón. Para continuar, usar [maintenance plan](../mantenimiento-incremental.md) con los trabajos existentes y la auditoría de colas en lectura. Registrar fecha, denominador y estado por ámbito, sin exportar beneficiarios ni credenciales. Contrastar después con la sesión del periodista. No hay base para declarar R1 cerrada.

## Prueba aislada del mecanismo

26 pruebas adicionales superadas con cinco subpruebas en PostgreSQL 16 desechable y el entorno temporal descrito en la auditoría general. Cubren paquetes simulados, admisión anual, inventario mensual, fallos, validadores y reproducción local. No miden los registros del piloto. Usar exclusivamente una base de pruebas vacía terminada en `_test` mediante `PROCUREMENT_TEST_DATABASE_URL`.

```bash
python -m pytest -q tests/procurement/test_{acquisition,annual,backfill,inventory,refresh}.py
```
