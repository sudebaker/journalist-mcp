# Comparación con hitos electorales oficiales

Opcional en procurement_contract, procurement_company_dossier e institutional_ads.
Opera sobre los hechos de la respuesta ya seleccionada. No solicita más páginas
ni incorpora datos personales, candidaturas, partidos o recuentos de votos.

## Uso

Añadir los cuatro argumentos a una consulta válida. Ejemplo ficticio de opciones
para adjudicaciones frente a la jornada electoral autonómica.

```json
{
  "calendar_process": "BOE-A-2026-1260",
  "calendar_basis": "award",
  "calendar_anchor": "held_vote",
  "calendar_days": 14
}
```

| Consulta | Fechas administrativas |
| --- | --- |
| procurement_contract, PLACSP | award por resultado y versión. modification devuelve una exclusión porque el índice CODICE no acredita el día del acto. Nunca se usa la actualización Atom. |
| procurement_contract, pscp_execution | award de adjudicación original contrastada, publication de la publicación PSCP en Europe/Madrid, modification, extension_decision, extension_start, extension_end, receipt, settlement por lote y campo publicado. |
| procurement_company_dossier | award, grant con referencia de concesión e identidad fiscal explícita, registry_publication como mención nominal. Se mantiene el ámbito de cada fuente. |
| institutional_ads | advertising_start o advertising_end de un periodo literal con día exacto ISO o DD/MM/AAAA. Se admiten intervalos con guion o raya separados por espacios. Un año, trimestre o mes no determina un día. |

Elegir como hito decree, publication (BOE de convocatoria), effective, campaign_start,
campaign_end, scheduled_vote, held_vote, results_resolution o results_publication.
No sustituir la votación realizada por la programada cuando falte confirmación.
Las fechas de resultados se refieren al documento citado y pueden ser específicas
de una entrega. No indican la fecha de escrutinio ni la de notificación individual.

calendar_comparison conserva las referencias y la huella de la versión del
calendario. signed_days resta el hito a la fecha administrativa en días civiles.
La ventana es inclusiva entre cero y 366 días a cada lado. Un margen negativo
indica cuántos días exceden el límite. Se muestran también los hechos fuera
de ventana, hasta 20 fechas en el orden de la respuesta. Consultar omitted,
la paginación, las versiones y la cobertura de la fuente. Las rutas empiezan en la
raíz de la misma respuesta. Un hecho repetido en dos versiones no acredita dos actos
independientes. La comparación no agrega importes.

## Selección documental

- BOE-A-2026-1260. Cortes de Castilla y León. Decreto 1/2026, artículos 1 y 3
  y disposición final. La entrada en vigor se coteja con el BOCYL. La publicación
  de resultados del 29 de abril y las dos correcciones de junio tienen referencias
  distintas.
- BOE-A-2023-8458. Solo la elección municipal del artículo 1.1 a) y b).
  La referencia de resultados es la entrega de Burgos, Cáceres y Cádiz.
- BOE-A-2023-8493. Elección de alcaldes pedáneos de Castilla y León.
  La misma jornada de mayo no unifica actos ni acredita votación en cada entidad.
- BOE-A-2023-20503/09050002. Solo Valpuesta, municipio de Berberana. La fila del
  anexo y el BOE-A-2024-3264, página 20192, documentan convocatoria y falta de
  candidaturas. Las referencias del BOP de Burgos son contexto de la zona de
  Villarcayo, no la prueba de la excepción. held_vote queda sin confirmar.

[Infoelectoral](https://infoelectoral.interior.gob.es/es/elecciones-celebradas/procesos-electorales/)
sirve para localizar procesos. Las fuentes concretas están en
[official_calendar.json](../tools/procurement/official_calendar.json). La selección
se revisa manualmente y se versiona con el código. Para ampliarla, verificar el
texto de convocatoria, el diario de entrada en vigor, las excepciones territoriales
y los documentos posteriores. Actualizar los tres esquemas y las pruebas.
No hay cálculo de próximas convocatorias.

La selección de un calendario no comprueba jurisdicción. La provincia registral,
el lugar de ejecución de un contrato, la sede del comprador y la región de impacto
de una subvención pueden diferir. La distancia entre fechas no aporta por sí sola
evidencia de causalidad, irregularidad, afiliación ni aplicabilidad jurídica.
