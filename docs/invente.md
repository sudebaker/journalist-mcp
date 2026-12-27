# Entidades del sector público institucional

Fuente y atribución **IGAE, INVENTE**. La [documentación del buscador oficial](https://www.pap.hacienda.gob.es/invente2/pagBuscadorEntes_SPA.aspx) publica el contrato Swagger de la API. Consultar el [aviso legal](https://www.igae.pap.hacienda.gob.es/sitios/igae/es-ES/Ayuda/Paginas/AvisoLegal.aspx) y conservar al citar la atribución, URL, fecha y huella de cada respuesta.

## Operación acotada

Desde la raíz, con las dependencias de Python instaladas y un directorio privado fuera de Git. Sustituir las variables por valores reales. Usar un archivo SQLite exclusivo de INVENTE.

```sh
export PYTHONPATH=tools
python3 -m invente.ingest find name "$DENOMINACION"
python3 -m invente.ingest find nif "$NIF_INSTITUCIONAL"
python3 -m invente.ingest find dir3 "$DIR3"
python3 -m invente.ingest admit "$ARCHIVO" "$CODIGO_INVENTE"
python3 -m invente.ingest admit "$ARCHIVO" "$CODIGO_INVENTE" --refresh
```

Elegir un filtro de descubrimiento. Revisar las candidatas antes de admitir por código. El operador usa EntidadesSPI_ConFiltros con un solo filtro, sin solicitar el inventario completo. No hay paginación documentada. Rechaza respuestas de más de 25 candidatas, recuentos incoherentes, HTTP 204 y errores. La fecha del listado corresponde a la consulta. El listado no se persiste ni se usa para establecer vínculos.

La admisión lee EntidadesSPI/{código}, FormasJuridicas y CausasAlta. Máximo 64 KiB por respuesta, origen HTTPS fijo y sin redirecciones. Guarda los tres originales en orden, como lista JSON de cadenas base64 con SHA-256 por original y por captura. El checksum de la extracción y la versión del lector permiten verificar la reproducción. El archivo interno puede contener el domicilio institucional original, que no se proyecta en el MCP.

Sin refresco se reutiliza la captura válida, sin tráfico ni nueva fecha de comprobación. El refresco explícito añade una observación, conserva versiones y rechaza, entre otros, cambios de código o pérdida de identificador. Un error deja disponible la última captura aceptada. Revisar failed_checks y check_status antes de citarla. Los formatos fuera del subconjunto admitido requieren revisión. No interpretar una ficha inaccesible como baja.

## Consultar sin red

Montar el archivo en solo lectura, definir INVENTE_ARCHIVE con la ruta y añadir entity-research a MCP_TOOLSET del entorno de prueba. El catálogo oficial es opcional e independiente. public_entities acepta un único identificador publicado exacto (code, nif o dir3), o name como texto parcial sin distinguir tildes o mayúsculas. Los resultados se ordenan por código, cinco por página. Conservar filtros y usar next_offset hasta null si se necesita el resto. Evitar refrescos concurrentes entre páginas.

El corte opcional observed_by (AAAA-MM-DD UTC inclusive) selecciona la última captura aceptada por código **antes** de aplicar el filtro. Así un cambio de denominación no arrastra el nombre anterior en la foto actual. Un corte anterior al primer registro queda sin observaciones. No se reconstruye la identidad legal en una fecha histórica. registered y cause documentan el alta en SPI, que puede deberse a incorporación de una institución ya existente.

- partial indica coincidencias en la muestra. local_matches cuenta códigos locales, incluso si comparten identificador. No deducir unicidad ni validar por nombre.
- not_in_sample y empty_page distinguen ausencia en la muestra y página vacía. acquisition_failed señala fallos sin coincidencias. unavailable o integrity_error impiden interpretar el resultado.
- scope_limit evita presentar un barrido parcial de más de 500 códigos. Acotar por code. La herramienta se dirige a muestras pequeñas.
- El NIF publicado y DIR3 son claves distintas. Contrastar siempre la unidad contratante y el periodo. La API de ficha no acredita dependencia, porcentaje ni control. La [estructura de dominio](https://www.pap.hacienda.gob.es/Invente2/pagConsultaComponentes.aspx?accion=11&entorno=2) registra componentes y, en su caso, participación y voto. Hace falta evidencia propia para cada relación. No se han importado informes de variaciones ni bajas históricas.

## Validación

`python3 -m pytest -q tests/common/test_invente.py tests/tools/test_official_sources_mcp.py` reproduce la prueba sintética. En Matón se comprobó además una muestra aislada de tres fichas reales con dos candidatas de nombre parecido, búsquedas exactas por NIF y DIR3 y corte anterior a las capturas. Servidor efímero autenticado, sin activación en el piloto.
