# Validación histórica de fiscalización y recursos

Ensayo aislado en Matón a partir de `b99f6f4`. Las cifras miden compatibilidad con los documentos seleccionados. No miden la proporción del histórico publicado, ni la exhaustividad del buscador.

## Selección y reproducción

Se fijaron dos cortes por cada uno de los 25 organismos antes de evaluar sus documentos. Se usaron colas vacías independientes por corte, la primera candidata documental de cada vista en orden de alta, sin sustituir las fallidas, y archivos privados por SHA-256. Se emplearon los operadores de [descubrimiento y admisión](estado-admision-documental.md), con revisión del primer punto dispositivo cuando procedía. Se repitió la admisión sobre los mismos originales en índices aislados. El TCu conserva el resultado del contraste inicial con ficha oficial. Los prefijos SHA-256 permiten distinguir las capturas del ensayo si cambia la ordenación. Para validar un original se requiere la huella completa.

- En 19 organismos se aplicaron los filtros de 2023 y 2024. El año puede ser de listado, publicación o resolución. No sustituye al ejercicio fiscalizado.
- En cinco solo se probaron las páginas 2 y 3. Aparecieron resoluciones de 2026. Estos diez cortes no validan los años 2023 y 2024.
- En el TACRC se contrastaron dos referencias directas de Hacienda, una por año. La prueba no acredita paginación ni descubrimiento automático del buscador protegido.

De las 48 vistas, 47 aportaron candidata. Con los dos enlaces directos hubo 49 candidatas y se conservaron 43 PDF distintos (97.080.176 bytes). El resto incluye seis bloqueos previos a la admisión y una vista vacía. La base admitió 13 documentos y permitió contrastar siete primeros puntos. Tras adaptar las plantillas se recuperaron los 13 y otros 17. El servidor MCP aislado y autenticado devolvió las 30 fichas con la huella de su original mediante consultas en `audit_reports` y `procurement_appeals`. Se verificaron 15 primeros puntos por sentido, huella y página física. No se distribuyen los archivos en el repositorio.

## Resultado por organismo

Los informes admitidos por portada solo acreditan identificación y ejercicio. En recursos se indica el primer punto contrastado o la limitación. El signo + señala una admisión adicional. Los códigos entre paréntesis son prefijos de la huella del PDF.

| Organismo | Criterio | Primer corte | Segundo corte |
|---|---|---|---|
| andalucia | ASOCEX | Respuesta no íntegra | Respuesta no íntegra |
| aragon | ASOCEX | + Portada, ejercicio 2022 (a71cab6257) | Portada o localizador incompatible (a916b99b41) |
| asturias | ASOCEX | Redirección no admitida | Portada, ejercicio 2023 (0e2c1e0cc8) |
| balears | ASOCEX | Ficha y portada discrepan (cc1087ee67) | Ficha incompatible |
| canarias | ASOCEX | + Portada, ejercicio 2016 (cee5083b60) | + Portada, ejercicio 2022 (cfd1d47e56) |
| cataluna | ASOCEX | Portada, ejercicio 2019 (3cd31fb348) | + Portada, ejercicio 2022 (1f3e0377c0) |
| cjex | Resolución | 79/2023, estima p. 14 (9479181db1) | + 92/2024, desestima p. 16 (2ca6953475) |
| clm | ASOCEX | Vista sin candidatas | Emisor sin contrastar (daf0ae1e39) |
| cyl | Páginas 2 y 3 | Contraste multifuente pendiente (546fd3c3ed) | Contraste multifuente pendiente (ebfe6233d5) |
| estado | Listado TCu | Informe 1555 (6e00f3a7e0) | Portada incompatible (258d467d32) |
| euskadi | Publicación | + Portada, ejercicio 2021 (3349f04515) | Portada o localizador incompatible (16099b9ac0) |
| galicia | Páginas 2 y 3 | Portada o localizador incompatible (2997880a0e) | Portada o localizador incompatible (bed4545496) |
| madrid | Listado de la Cámara | Portada o localizador incompatible (723d25cd80) | + Portada, ejercicio 2023 (9ffe305dbb) |
| navarra | Publicación | Cabecera distinta (3e92716f44) | + Portada, ejercicio 2023 (8837e8f9dc) |
| oarc | Resolución | 001/2023, inadmite p. 3 (d910b3bf11) | 001/2024, procedimiento concluso p. 3 (da1a35e495) |
| tacgal | Páginas 2 y 3 | 216/2026, inadmite p. 4 (acd2ffcf4a) | 188/2026, desestima p. 9 (c9dca76f7d) |
| tacp_md | Resolución | URL sin referencia contrastable (92544732d5) | + 488/2024, inadmite p. 6 (1fbff656bb) |
| tacpa | Páginas 2 y 3 | 88/2026, estima p. 30 (2625bc8e49) | Listado ambiguo (f50eef24ca) |
| tacpc | Resolución | + 336/2023, solo cabecera (167a71be54) | + 278/2024, solo cabecera (b086acd955) |
| tacpn | Páginas 2 y 3 | + 113/2026, solo cabecera (e7877e36d2) | 93/2026, desestima p. 39 (7f677b38c2) |
| tacrc | PDF directo | [997/2023](https://www.hacienda.gob.es/tacrc/resoluciones/a%C3%B1o%202023/recurso%200888-2023%20%28res%20997%29%2027-07-2023.pdf), solo cabecera (5231b016fb) | [1307/2024](https://www.hacienda.gob.es/tacrc/resoluciones/a%C3%B1o%202024/recurso%200853-2024%20%28res%201307%29%2024-10-2024.pdf), estima p. 13 (6bbcc1485e) |
| tarc_an | Resolución | Conflicto de referencias | + 670/2024, desestima p. 13 (480daeb9e7) |
| tarccyl | Resolución | + 174/2023, desestima p. 8 (0644f7dc61) | + 185/2024, desestima p. 13 (5a400a67d7) |
| tccsp | Resolución | + 671/2023, estima p. 15 (a1e1ab42a7) | 485/2024, estima p. 18 (c9c12d5c43) |
| valencia | ASOCEX | Tamaño excesivo | + Portada, ejercicio 2023 (e88931d534) |

## Qué queda por contrastar

- Hay al menos una admisión en 20 organismos. Quedan sin admisión en esta muestra la fiscalización de Andalucía, Baleares, Castilla-La Mancha, Castilla y León y Galicia. En Baleares la discrepancia Eivissa/Ibiza requiere anclaje documental. En Galicia un código de actuación puede repetirse en distintos municipios. En Castilla y León hace falta reconciliar documentos distintos. No se deduce ausencia de actividad.
- Los 13 PDF no admitidos comprenden dos revisiones multifuente y once documentos sin contraste suficiente. Se mantienen los límites de tamaño, redirección e integridad. Las discordancias de año, título, localizador o emisor no se salvan mediante aproximación.
- Cuatro de las 19 resoluciones identificadas no tienen primer punto automático. Hay órdenes ambiguas o compuestas, como la 997/2023 del TACRC. No se reduce una decisión mixta a un resultado único. La verificación de un primer punto tampoco acredita el resto del fallo, firmeza o ejecución.
- Para certificar cobertura histórica hacen falta inventarios por periodo con paginación agotada, revisiones y rectificaciones trazadas, y contraste independiente de los totales cuando el órgano los publique. Dos cortes no son un censo.
