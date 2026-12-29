# Cierre de R1 · Inventario y conciliación

29/12/2026 · [Plan de retorno](../retorno-plan.md) original 62f0085 · [MCP c7c952d](https://github.com/sudebaker/journalist-mcp/tree/c7c952d) · [Agent b080d92](https://github.com/sudebaker/journalist-agent/tree/b080d92)

**R1 cumple los criterios de cierre del inventario.** Se puede identificar qué admite cada ruta, qué prueba existe y dónde falta evidencia. De 82 rutas con mecanismo histórico, 20 carecen de muestra acreditada. Ninguna de las 116 acredita una serie mantenida de extremo a extremo. R2 queda sin iniciar.

## Comprobación del plan de retorno

| Criterio de R1 | Comprobación y resultado |
|---|---|
| Explicar cada ficha | Los 51 identificadores del [registro](../../tools/official_sources/registry.yaml) coinciden con los de [fichas](fichas.csv) y los referenciados en [adquisición](adquisicion.csv). Explican 74 filas. Otras 42 quedan identificadas sin ficha, incluidas nueve con muestra histórica. |
| Conservar el ámbito y motivar cada pendiente | Se cotejaron las 350 claves y estados con la [matriz nacional](../matriz-fuentes-oficiales.md). Estado, 17 comunidades, dos ciudades autónomas y cinco estratos locales por 14 materias. En la [revisión](matriz.csv) hay 52 celdas con muestra directa, 12 por comprobar, 147 con pista, 138 sin editor específico y una descartada. Todas tienen estado y acción. Se conservan también las materias con cero distribuciones. |
| Incluir capacidades fuera del catálogo | Se cotejaron nombres y rutas de los [62 manifiestos](capacidades.csv). Hay 29 lectores de fuentes o índices, dos herramientas de descubrimiento, ocho de análisis y 23 transversales. Se verificaron en ambos sentidos los vínculos entre lectores y distribuciones y entre distribuciones y celdas directas o candidatas. |
| Versionar evidencia, acceso y límites | Las 116 claves son únicas y los 39 campos de cada fila están informados, incluidos límites explícitos y valores desconocidos. Las modalidades pueden coexistir. Los lectores de cada fila se cruzaron con los [grupos configurados](../../configs/toolsets.yaml) y los [perfiles observados](acceso.md) de 19 y 15 herramientas. Ninguno anunció official_sources. El permiso individual queda NE en 116 filas. En 82 falta verificar la licencia. |
| Publicar denominadores y distinguir no evaluables | Se recalcularon los seis indicadores de [denominadores.csv](denominadores.csv) desde las filas, para cada materia, catálogos transversales y total. Las definiciones y muestras están en [adquisición](adquisicion.md). |
| Conciliar las cinco fases y conservar pruebas | El [registro por fase](adquisicion.md#registro-de-las-cinco-fases) enlaza las entregas y sus límites. Se conserva el resultado anterior de 177 pruebas superadas de 178. La consulta BDNS por nombre agotó el plazo y sigue pendiente. |
| Localizar el primer fallo y parar | El lanzador pierde el periodo en tres de seis rutas antes de consultar al editor. Se detalla abajo. No se modificaron aplicaciones, permisos ni servicios. |

| Indicador sobre 116 distribuciones | Sí | No | No evaluable |
|---|---:|---:|---:|
| Admite histórico | 82 | 14 | 20 |
| Histórico demostrado | 62 | 15 | 39 |
| Incremental | 35 | 11 | 70 |
| Recuperación | 29 | 0 | 87 |
| Serie mantenida | 0 | 14 | 102 |
| Consulta probada | 56 | 0 | 60 |

Las 20 rutas con mecanismo sin muestra se obtienen filtrando `historico=S` y `demostrado=NE`. Son distintas de las 20 con `historico=NE`. De las 56 consultas positivas, 51 también tienen histórico demostrado. El resto corresponde a observaciones actuales.

## Contraste con las fases 1 y 2 del plan nacional

**Fase 1.** El [inventario por ámbito](../inventario-fuentes-oficiales.md) y la [matriz con muestras y prioridades](../matriz-fuentes-oficiales.md#pruebas-sobre-originales) documentan rutas, límites y orden por información adicional, verificabilidad, cobertura y coste. Se conservan dos materias y tecnologías contrastadas en origen, gastos de Navarra en CSV y convenios de Cataluña en Socrata JSON con recuperación por número 1982/2/001. La muestra valenciana descartada sigue fuera de los positivos.

El alcance local es una muestra. La ficha de [BDGEL](../bdgel.md) ofrece una pista para cinco estratos. Solo Burgos coincide territorialmente con uno de ellos y conserva dos candidatas en BU.Soc. Los dos cortes de Valladolid quedan fuera de esos estratos. Para empresas públicas, consorcios y fundaciones sigue pendiente confirmar cada órgano editor y su publicación propia. [INVENTE](../invente.md) permite orientar la identificación. No se acredita un censo exhaustivo.

**Fase 2.** La [prueba MCP aislada](../../tests/tools/test_official_sources_mcp.py#L96-L131) seleccionó pagos de Navarra en 2026 como CSV y convenios de Cataluña en 1982 como JSON. Descartó convenios colectivos, comprobó paginación y mantuvo las 15 herramientas anteriores al añadir el catálogo. La inclusión opcional de documentación conservó la respuesta original. Esta prueba acredita el contrato del catálogo. La autorización de la mesa sigue pendiente.

Se ejecutaron 27 pruebas locales con resultado positivo. Hay solapamiento con la selección anterior, por lo que ambos recuentos se mantienen separados. No se repitieron descargas históricas ni consultas externas de BDNS.

```bash
env -u CHECK_DOCUMENT_ARCHIVES python -m pytest -q -rs --tb=short \
  tests/tools/test_official_sources_mcp.py \
  tests/tools/test_document_availability.py::test_restricted \
  tests/tools/test_document_availability.py::test_missing \
  tests/common/test_official_sources.py tests/tools/test_list_sources.py
```

## Dónde se pierde el periodo en Agent

Se siguió el código de las [seis rutas](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/historical-backfill/main.go#L135-L170) desde la [solicitud diaria o mensual](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/historical-backfill/main.go#L363-L430) hasta los [argumentos de Docker](https://github.com/sudebaker/journalist-agent/blob/b080d92/pkg/launcher/docker_launcher.go#L215-L357) y su lectura. La tabla ilustra la traducción para el 14/02/2025 y el mes correspondiente mediante inspección estática. No se lanzaron contenedores. El lanzador también serializa AGENT_PARAMETERS, sin lector de esa variable en los ejecutables revisados.

| Ejecutable | Argumento temporal resultante | Alcance |
|---|---|---|
| [BOE](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/boe-agent/main.go#L454-L473) | `-date 2025-02-14` | Día solicitado |
| [BORME](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/borme-agent/main.go#L339-L352) | `-date 2025-02-14` | Día solicitado |
| [Contratación](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/contratacion-agent/main.go#L345-L349) | `-year 2025 -month 2` | Paquete mensual |
| [PSCP](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/pscp-agent/main.go#L344-L349) | Ninguno | Lee el feed actual |
| [datos.gob.es](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/datosgob-agent/main.go#L232-L236) | Ninguno | Búsqueda en catálogo actual |
| [CKAN](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/ckan-agent/main.go#L220-L227) | Ninguno | Catálogo actual de Madrid por defecto |

Además, en las seis rutas el [contador de procesados](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/historical-backfill/main.go#L252-L350) avanza al aceptar el lanzamiento. [Docker devuelve el estado en ejecución](https://github.com/sudebaker/journalist-agent/blob/b080d92/pkg/launcher/docker_launcher.go#L92-L97). Ese contador no verifica finalización, persistencia ni correspondencia de la edición.

**Correcciones de la matriz.** En ejecución directa, [CKAN](https://github.com/sudebaker/journalist-agent/blob/b080d92/cmd/ckan-agent/main.go#L123-L126) admite `-delta-since` para Barcelona, Euskadi y Madrid. El [cliente](https://github.com/sudebaker/journalist-agent/blob/b080d92/pkg/ckan/client.go#L325-L354) filtra metadatos actuales posteriores al instante indicado, con límite de resultados y omisión de fechas ilegibles. Esto eleva de 32 a 35 las rutas con mecanismo incremental. No recupera versiones anteriores ni prueba el funcionamiento de los tres portales. También se corrigió la entrada de fiscalización andaluza para reproducir el [listado departamental por URL](../validacion-historica.md#reproducción-del-catálogo-andaluz).

El siguiente punto del [plan](../retorno-plan.md) es R2, PLACSP por canal y periodo del paquete. Se mantienen separados los paquetes anuales y mensuales y se conserva la evidencia previa.
