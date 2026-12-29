# Buscar adjudicatarias por denominación

En procurement_search usa winner_name y un único paquete de publicación. Ejemplo sintético con una muestra de cinco versiones.

```json
{"dataset":"placsp_minor","period":"2025-03","winner_name":"Árbol Verde","limit":5}
```

El filtro compara palabras completas consecutivas en la misma ganadora, tolerando mayúsculas, puntuación, acentos de vocales y sufijos habituales SA/SL. Conserva la ñ. Exige tres letras o cifras útiles. Funciona con title, folder_id y execution_nuts en conjunción. No se combina con modifications_only.

La proyección incluye matched_winners en lugar del detalle económico. Cada coincidencia conserva la denominación publicada, un único identificador NIF o CIF de formato SA/SL, comprobación del dígito, lote si consta e índices de resultado y de ganadora desde uno. Quedan fuera las menciones sin ese identificador, otras formas jurídicas y participantes que no aparecen como ganadores. Un control correcto no demuestra identidad. Las coincidencias no permiten atribuir el importe íntegro del expediente a cada una.

Continuar mediante next_arguments. Revisar la versión por source_id y version_sha256 en procurement_contract y su procedencia en procurement_evidence. Las observaciones pueden estar corregidas o retiradas. La lectura usa la base existente y su límite de tiempo. Un fallo o una página sin coincidencias no acredita ausencia de adjudicaciones.
