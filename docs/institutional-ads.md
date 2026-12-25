# Publicidad institucional · primer adaptador

[Memoria del Gobierno Vasco de 2024](https://www.euskadi.eus/contenidos/noticia/xiileg_planes_departamentales/es_def/2024-MEMORIA-TOTAL-PUBLI-GV-2024.pdf).
La introducción de la página 2 separa dos semestres por reorganización departamental.
Las fichas conservan el periodo literal, sin convertirlo en fecha de pago o imputar
a un año completo una campaña que cruza diciembre y enero. La fuente es una
memoria de ejecución publicada. No se ha validado una exportación estructurada
equivalente. No redistribuir el PDF sin revisar condiciones de reutilización.

## Operación privada

Con las dependencias fijadas en deployments/requirements.txt y PostgreSQL 16,
desde la raíz del repositorio. Inyectar ADS_WRITE_DSN solo en el operador.
Usar directorio privado fuera de Git y ejecutar la lectura de PDF con límites
de memoria y CPU, sin privilegios ni acceso a otros secretos.

```sh
export PYTHONPATH=tools
python -m institutional_ads.ingest init
python -m institutional_ads.ingest import --archive "$ARCHIVE" --catalog euskadi-2024
```

Repetir verifica el SHA-256 local y reutiliza la extracción de la misma versión.
Para comprobar cambios añadir --refresh, que vuelve a transferir el único PDF.
El catálogo de operador fija la URL HTTPS, sin redirecciones, con presupuesto
de 32 MiB y 500 páginas. El directorio conserva originales por huella.
latest.json identifica la última adquisición, aunque falle la extracción.
PostgreSQL publica la revisión en una transacción al terminar el análisis.
Ante un fallo se conserva la publicada. Para cambiar la semántica de extracción
incrementar VERSION y actualizar layout. Para otro diseño añadir un adaptador
con sus propias pruebas antes de habilitar la entrada de catálogo.

Para varias instancias usar un único operador, el mismo servidor PostgreSQL
y cuentas lectoras independientes sin pertenencia a roles de escritura.

```sql
GRANT USAGE ON SCHEMA ads TO ads_reader;
GRANT SELECT ON ads.published TO ads_reader;
```

Inyectar únicamente ADS_READ_DSN al servicio con MCP_TOOLSET=advertising-research.
El servidor no necesita el directorio de originales. No se cambia el catálogo
procurement-research. No hay ingesta ni URL arbitraria desde MCP.

## Consulta y comprobación

Llamar a institutional_ads con {"catalog":"euskadi-2024","campaign":"WHAT THE BASQUE"}.
La búsqueda literal ignora mayúsculas, devuelve 10 fichas y next_offset.
Para ver el desglose usar {"catalog":"euskadi-2024","card_id":"6:4"}.
Comprobar la misma huella del informe entre llamadas. El ID es página PDF y
línea de Nombre en la extracción layout de pypdf 5.9.0, sin líneas en blanco.
Cada tabla y fila indica página y línea. La referencia enlaza la página inicial.
No se infieren identidad fiscal, propiedad editorial, ni relaciones por nombres.

El original contrastado tiene SHA-256
`30bf65a65c2e997b9598c3168935bb701fde071732c4a66dcf2f92b7ccf4c96c`.
237 páginas, 171 encabezados CAMPAÑA, 135 fichas con nombre y periodo de una
línea e inversión legible. 92 desgloses cuadran aritméticamente. Se excluyen
formatos distintos, anuncios, colaboraciones y fichas ambiguas. Las fichas
unreconciled conservan la inversión sin exponer partidas dudosas. Un resultado
vacío no demuestra ausencia. No calcular un gasto anual sumando esta muestra.

En la primera tabla de la página 6 se verificaron visualmente los costes de
Etb1 (10.791,00 EUR), Etb2 (41.475,20 EUR) y eitb.eus (6.024,71 EUR).
La inversión declarada es 58.290,91 EUR. El denominador de televisión es
52.266,20 EUR. La mayor cuota asciende a 79,35 % y el HHI a 6.723,29
(suma de cuadrados de cuotas por etiqueta exacta, escala 0–10.000).
Los importes JSON son céntimos enteros. Ningún subtotal se suma a sus partidas.
Se separan medios de empresas de creatividad, producción o planificación.
Estos costes no demuestran transferencias al soporte ni comisiones de agencia.
No consta base homogénea de IVA o bruto/neto. No se compara entre categorías,
campañas o ejercicios. La conciliación no equivale a revisión visual integral.

## Ayuntamiento de Madrid · campañas nacionales

Fuente y atribución del extracto y los cálculos propios según [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
El Ayuntamiento de Madrid publica [inversión en publicidad institucional](https://datos.madrid.es/dataset/300024-0-publicidad-institucional)
y una [guía de estructura](https://datos.madrid.es/dataset/300024-0-publicidad-institucional/resource/300024-28-publicidad-institucional/download/estructura_conjunto-datos-publicidad-institucional-version-dic-26.pdf).
El catálogo fija los dos XLSX de ámbito nacional. Se excluyen las campañas internacionales.
El ámbito describe la difusión, no la administración financiadora.

Con el mismo esquema, archivo privado y cuentas de operación y lectura anteriores,
ejecutar desde la raíz tras inicializar una vez.

```sh
export PYTHONPATH=tools
python -m institutional_ads.ingest import --archive "$ARCHIVE" --catalog madrid-national-2024
python -m institutional_ads.ingest import --archive "$ARCHIVE" --catalog madrid-national-2025
```

Sin --refresh se verifica la copia local, sin comprobar cambios en origen.
Con --refresh se adquiere otra vez el libro seleccionado. Se conservan originales
por SHA-256 y extracciones por catálogo, huella y versión. El MCP consulta la
revisión publicada. Antes de continuar una página comprobar la misma huella.
El adaptador unit-quarter-v1 admite tres tablas identificadas por sus cabeceras,
independientemente del orden o título. Rechaza ejercicios incompatibles, fórmulas,
subtotales explícitos y columnas imprevistas. Máximo 256 entradas ZIP, 48 MiB
declarados descomprimidos y 10.000 filas por hoja. Revisar otros diseños antes
de registrarlos. Ningún cambio de esquema ni de permisos.

Ejemplos de argumentos de institutional_ads, una vista por consulta.

```json
{"catalog":"madrid-national-2025","kind":"unit"}
```
```json
{"catalog":"madrid-national-2025","kind":"campaign","quarter":1}
```
```json
{"catalog":"madrid-national-2025","medium":"RADIO","support":"C 100 MADRID","quarter":1}
```
```json
{"catalog":"madrid-national-2025","card_id":"3:3"}
```

El ID usa posición física de hoja y fila desde 1. La referencia incluye URL,
título de hoja y fila. En 2025 la hoja UNIDAD_MEDIO_SOPORTE_€_SEMESTRE
contiene la columna TRIMESTRE con valores de 1 a 4. Se usa esa columna.
La fila 3 corresponde a Obras y Equipamientos, primer trimestre, radio,
C 100 MADRID, 1.391,04 EUR sin IVA y 1.683,1584 EUR con IVA. En su grupo
hay 21 etiquetas, 59.834,02 EUR sin IVA, cuota de esa etiqueta del 2,32 %
y HHI de 1.377,07. La cuota corresponde a la etiqueta completa y puede
repetirse en varias filas. No sumar cuotas repetidas.

Las vistas por unidad anual, campaña trimestral y soporte trimestral son
alternativas. La tercera carece de clave de campaña. Se rechaza cruzar
sus filtros, incluso si solo hay una campaña en el trimestre. La unidad
promotora, el medio y el soporte son conceptos diferentes. No se acredita
agencia, adjudicatario, propiedad, comisión, bruto/neto comercial ni pago.
No comparar directamente con los costes de la memoria vasca.

### Conciliación reproducible

| Ejercicio | Unidades | Filas campaña | Filas soporte | Ejecución sin IVA (EUR) | Con IVA (EUR) | Sin conciliar | Grupos sensibles (filas) |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2024 | 17 | 183 | 1.774 | 8.882.028,14 | 10.747.254,05 | 0 | 2 (102) |
| 2025 | 15 | 212 | 1.908 | 8.614.105,15 | 10.423.067,23 | 0 | 1 (104) |

- 2024 SHA-256 `6c5b6117b597908110cab35544eed2e0918c840bce5863136bae915d4ba2cf50`
- 2025 SHA-256 `c4edff3b989bed574a9f05291b4cd4c2cb379061335f6172a2609f4d2bfc7cb7`

Los totales anuales usan únicamente la hoja por unidad. Se suman los valores
decimales antes de redondear, con y sin IVA por separado. Para comparar al
céntimo se redondea primero al microeuro y luego al céntimo, ambos a mitad
hacia arriba. rounding_sensitive marca las filas de grupos que discreparían
sin el primer redondeo. El campo con sufijo _eur conserva el decimal leído.
No reconstruir totales sumando los campos individuales _cents.

Se comprueban las tres vistas por unidad anual y las dos de detalle por
unidad y trimestre observado. Las diferencias permanecen como unreconciled.
Solo se calcula distribución sin IVA con base positiva al céntimo y ambos
controles superados, por etiqueta exacta de soporte dentro de un mismo libro,
unidad, trimestre y medio. Se conservan filas idénticas en posiciones distintas.
La conciliación comprueba sumas, sin garantizar cobertura de toda la actividad
municipal ni exactitud de cada asignación individual.
