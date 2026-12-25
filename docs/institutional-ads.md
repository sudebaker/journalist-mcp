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
