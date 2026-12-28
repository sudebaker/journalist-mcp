# Contraste del comprador y la liquidación local

¿Qué entidad fiscal aparece en la adjudicación y qué declaró esa entidad en su liquidación? La respuesta reúne tres observaciones distintas y no permite identificar la partida de un contrato ni un pago al adjudicatario.

## Consulta

Usar `procurement_party` con los datos del comprador publicados por PLACSP. Ejemplo de forma con identificador ficticio, sin expectativa de resultados.

```json
{"dataset":"placsp_minor","period":"2024","scheme":"NIF","identifier":"P1234567D","role":"buyer","accounts_province":"09","accounts_year":"2024","accounts_chapter":"2","limit":3}
```

Activación explícita en el servidor con los grupos `procurement-research,local-accounts`, conexión lectora de contratación y los archivos verificados [BDGEL](bdgel.md) y [CONPREL](conprel.md) montados en lectura. Sin los tres parámetros adicionales la consulta original sigue igual. Con ellos se exige procedencia oficial, NIF de tipo P con control válido, provincia del registro 09 o 47, ejercicio 2024 y un capítulo 1–9 en texto. No se convierte CIF en NIF ni se busca por parecido. Copiar `next_arguments` sin cambios para otra página.

## Cómo verificar una afirmación

1. En `local_contrast.evidence`, seguir el puntero desde la raíz de la respuesta. Citar dataset, paquete, `rows[i].source_id`, `version_sha256`, URL, expediente y posición del resultado, con su lote si consta. La adjudicación requiere fecha en el ejercicio y adjudicatario publicado. No confundir fecha del paquete con fecha de adjudicación. Las páginas no son una captura transaccional conjunta.
2. En `registry`, comprobar CIF publicado, código y denominación, provincia, fecha de observación y `inventory_index` de base cero. Reproducir con el método, formulario, tabla y huella de `reference`. Un CIF repetido en el ámbito, una última comprobación fallida o fechas incompatibles impiden pasar a la liquidación. Una fecha desconocida no acredita vigencia. El código provincial del registro no demuestra dónde se ejecutó el contrato.
3. En `accounts`, citar edición, huellas, tabla, id, código, ejercicio y capítulo. Solo se ofrecen importes que devuelve la consulta de liquidación consolidada. Distinguir crédito definitivo, obligaciones, pagos líquidos del corriente y pagos de ejercicios cerrados. No sumarlos, dividir importes ni calcular qué porcentaje corresponde al contrato. La elección de capítulo es del investigador.
4. `same_label` y `same_registry_label` son comparaciones literales. Una concejalía y un ayuntamiento pueden compartir NIF con etiquetas distintas. No se atribuye la liquidación a la concejalía. El resultado nunca implica una irregularidad.

## Denominadores y límites

`page_versions` cuenta filas de la página y `source_ids` referencias distintas en ella. `result_counts.examined` cuenta resultados dentro de versiones con comprador inequívoco. Se distinguen versiones excluidas, falta de ganador o fecha, otros ejercicios y conflictos de fechas. Hasta veinte punteros por página, con `truncated` si hay más. Cada versión mantiene los lotes y las referencias del original. No sumar versiones, canales o páginas como adjudicaciones únicas.

`linked_context` identifica el contexto contable. `linked_without_chapter` conserva la relación sin datos consolidados o sin ese capítulo. `registry_only` deja la segunda unión sin probar. `unresolved_registry`, `ambiguous_registry`, `date_conflict`, `identifier_conflict` y `no_eligible_observation` indican por qué falta evidencia. Consultar el estado de cada fuente, incluido `not_queried`. Ausencia de cobertura y fallo no son cero.

En el ensayo aislado de 2024 se verificaron tres versiones del comprador, una coincidencia fiscal en el registro y una liquidación por código. Al cambiar únicamente la provincia, las tres versiones permanecieron y la segunda consulta contable no se ejecutó. Hay pruebas sintéticas para conflictos y homónimos en `tests/procurement/test_local_contrast.py`.

## Otras fuentes

Los cruces empresariales con concesiones ya disponibles en el expediente y el descubrimiento usan NIF de sociedades, no el NIF municipal como si fuese el beneficiario. El código AOC de un firmante de convenio tampoco es un código BDGEL. Un informe de fiscalización encontrado por título queda como candidato documental. Para vincular cualquiera de ellos se necesita una clave oficial común y el periodo correspondiente. Esta consulta no establece esos enlaces.
