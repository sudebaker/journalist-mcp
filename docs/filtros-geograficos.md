# Geografía de contratación en procurement_search

Consulta un único paquete de publicación mensual o anual. El periodo identifica el archivo, no la fecha de adjudicación. Ejemplo de consulta por lugar de ejecución en una localidad de Burgos

```json
{"dataset":"placsp_profiles","period":"2026-03","geo_role":"execution","geo_area":"09","geo_city":"Burgos","limit":5}
```

Para toda la provincia omite geo_city. Para Castilla y León usa geo_area ES41 sin localidad. Se admiten códigos de provincia INE de dos cifras y regiones españolas NUTS 2 según [Eurostat, NUTS 2024](https://gisco-services.ec.europa.eu/distribution/v2/nuts/csv/NUTS_AT_2024.csv). Las provincias insulares incluyen los códigos NUTS 3 de sus islas.

- execution contrasta el código NUTS publicado en el proyecto o el lote. Una ubicación general del proyecto no prueba la ejecución en cada lote.
- buyer usa el prefijo del código postal de cinco cifras de la dirección española del comprador. No determina dónde se prestó el servicio.
- geo_city requiere provincia y contrasta la localidad completa en la misma ubicación. No acredita un código municipal. Una localidad omitida o escrita de otra forma puede quedar fuera.

Se puede combinar con título o denominación de adjudicataria. Si solo coincide la ubicación de un lote se exige correspondencia de lote para la adjudicataria. No combinar con execution_nuts ni modifications_only. Revisar matched_locations y continuar con next_arguments. Una versión puede tener varias ubicaciones. Evitar sumar versiones o extrapolar ausencias cuando faltan datos.
