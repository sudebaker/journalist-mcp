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

## Pendientes al cierre de la primera pasada (PR #78)

- Hay al menos una admisión en 20 organismos. Quedan sin admisión en esta muestra la fiscalización de Andalucía, Baleares, Castilla-La Mancha, Castilla y León y Galicia. En Baleares la discrepancia Eivissa/Ibiza requiere anclaje documental. En Galicia un código de actuación puede repetirse en distintos municipios. En Castilla y León hace falta reconciliar documentos distintos. No se deduce ausencia de actividad.
- Los 13 PDF no admitidos comprenden dos revisiones multifuente y once documentos sin contraste suficiente. Se mantienen los límites de tamaño, redirección e integridad. Las discordancias de año, título, localizador o emisor no se salvan mediante aproximación.
- Cuatro de las 19 resoluciones identificadas no tienen primer punto automático. Hay órdenes ambiguas o compuestas, como la 997/2023 del TACRC. No se reduce una decisión mixta a un resultado único. La verificación de un primer punto tampoco acredita el resto del fallo, firmeza o ejecución.
- Para certificar cobertura histórica hacen falta inventarios por periodo con paginación agotada, revisiones y rectificaciones trazadas, y contraste independiente de los totales cuando el órgano los publique. Dos cortes no son un censo.

## Segunda pasada sobre los 13 PDF pendientes

Sobre los mismos originales se recuperaron las 13 fichas restantes. Se añadieron dos informes completos del catálogo departamental de Andalucía, cuyos antiguos enlaces de ASOCEX devolvían 404. La concordancia se establece por código y contenido. Al no disponer de los bytes de los enlaces rotos, no se puede certificar que fueran versiones idénticas. Las 45 fichas de 25 organismos y los 16 primeros puntos se leyeron en un MCP aislado autenticado con contraste de SHA-256 y de página para los fallos. La muestra sirve para probar estos formatos, sin extrapolar tasas a otros años.

| Organismo | Evidencia y límite |
|---|---|
| Baleares | Informe 226/2023, ejercicio 2021. La ficha y la portada tienen denominaciones distintas. El número, el título del PDF y la fecha se corroboran en la página 41. Se exponen la discrepancia y los dos textos, sin resolver alias. |
| Castilla-La Mancha | Ejercicio 2021. El texto intercalado de portada se contrasta con pies completos en páginas 2 y 3 y el emisor en páginas interiores. |
| Castilla y León | Acuerdos 41/2026 y 32/2025. Certificado, portada e índice en páginas 1–3. El plan es de 2023 y 2024 respectivamente. Buscar por título. Sin ejercicio atribuido ni resolución parlamentaria comprobada. |
| Galicia | 1902025-01, ejercicio 2024, y 1702024-09, ejercicio sin determinar. Se cotejan páginas 1, 3 y 6. El código de actuación por sí solo no identifica un municipio. |
| Aragón | El informe de digitalización tiene título repetido y carece de ejercicio acreditado. En el tribunal, la declaración JavaScript del visor no es un segundo enlace. Acuerdo 27/2026, estimación parcial en página 21. |
| Navarra | El índice abrevia la portada. Las materias se contrastan con los objetivos y el alcance en página 4. |
| Madrid | Cuenta General, ejercicio 2022, páginas 9–10. En contratación, la lista contrastada de nuevo enlaza exactamente la resolución 450/2023 y el expediente 443/2023. El nombre del fichero solo da el segundo. |
| País Vasco | El dictamen identifica la elección de 21 de abril de 2024 en dos idiomas. Esta fecha no se usa como ejercicio ni fecha de aprobación. |
| Tribunal de Cuentas | 1607 y BOE-A-2025-16947. La ficha usa «sobre» y la portada «de». Se conserva la variante y se exige igualdad del resto del título y del número. |
| Andalucía (adicionales) | OE 21/2020, ejercicio 2020, SHA-256 prefijo 626cbf9e63. SL 16/2023, ejercicio 2021, prefijo a865e2e5d2. Se cruzan listado, portada y página 3, excluyendo resúmenes. |

### Reproducción del catálogo andaluz

Desde la raíz, usar un directorio privado nuevo y una cola por vista. La prueba utilizó capturas oficiales preservadas del listado y de los PDF con las funciones de descubrimiento y admisión. Los números de candidato dependen del orden local.

```sh
umask 077
export PYTHONPATH="$PWD/tools"
mkdir -m 700 originales
python3 -m audit_reports.discover andalucia vista.db --listing-root originales --limit 20 \
  --reference 'https://www.ccuentas.es/organismos-y-empresas-publicas?field_ejercicio_year_inf_value=2020&page=1'
# Elegir el candidato del listado y contrastar el código antes de usar --admit.
python3 -m audit_reports.discover andalucia vista.db --root originales --stage "${CANDIDATO:?}"
python3 -m audit_reports.admission andalucia vista.db originales --candidate "$CANDIDATO"
```

Para el otro listado usar [Corporaciones locales](https://www.ccuentas.es/corporaciones-locales?field_ejercicio_year_inf_value=2023). Para el tribunal madrileño, conservar el listado con `--listing-root` en la misma raíz que el PDF desde el primer descubrimiento. Si falta la captura original, usar una nueva cola y verificar URL completa y huella. No modificar la primera observación. En la prueba se reutilizó el PDF conservado tras comprobar el enlace exacto de la nueva vista.

Quedan sin ficha cinco cortes de los 50. Asturias bloqueó una redirección, Baleares devolvió otra ficha, el tribunal andaluz presentó referencias en conflicto y Valencia superó el límite de tamaño. El listado de Castilla-La Mancha de 2023 no ofreció candidata. No se suprimieron estas salvaguardas ni se sustituyeron las muestras por otros informes.

## Auditoría de continuidad 2023–2026 tras la PR 79

Corte del 28 de diciembre de 2026. Se reutilizaron las colas privadas y se limitaron las nuevas consultas a 76 vistas de catálogo (14.108.408 bytes de respuestas, sin contar la revisión de los cinco incidentes). El tope de vistas es operativo. No corresponde a un límite del editor. No se repitieron descargas fallidas.

De 19 organismos con filtro anual y cuatro años por organismo, hay 74 primeras vistas con candidatas, una vista de directorio vacía y un último control fallido. En 51 casos solo consta la vista anual sin paginación corroborada. En ocho se siguió la paginación hasta dejar de observar enlace siguiente (Tribunal de Cuentas y Navarra). En 15 queda una continuación pendiente. Estos resultados no certifican un histórico completo. Las capturas son de momentos diferentes, 2026 es provisional y las páginas pueden desplazarse.

La tabla indica páginas consecutivas observadas / apariciones de enlaces en cada corte. La misma referencia puede aparecer varias veces. El asterisco indica continuación sin revisar. El guion indica que el último chequeo de la primera página falló. El criterio ASOCEX o de listado indica el filtro del catálogo, sin atribuir al informe ese ejercicio fiscal.

| Código | Criterio | 2023 | 2024 | 2025 | 2026 |
|---|---|---:|---:|---:|---:|
| andalucia | ASOCEX | 1/34 | 1/23 | 1/31 | 1/18 |
| aragon | ASOCEX | 1/17 | 1/8 | 1/14 | 1/11 |
| asturias | ASOCEX | 1/10 | 1/11 | 1/7 | 1/9 |
| balears | ASOCEX | 1/3 | 1/38 | 1/10 | 1/11 |
| canarias | ASOCEX | 1/15 | 1/19 | 1/24 | 1/7 |
| cataluna | ASOCEX | 1/70 | 1/63 | 1/39 | 1/46 |
| cjex | Resolución | 1/20 | 1/20 | 1/20 | 1/19 |
| clm | ASOCEX | 1/0 | 1/3 | 1/9 | 1/10 |
| estado | Listado TCu | 3/48 | 3/51 | 3/56 | 3/51 |
| euskadi | Publicación | 1/17 | 1/12 | 1/14 | 1/7 |
| madrid | Listado cámara | 1/14 | 1/11 | 1/16 | 1/14 |
| navarra | Publicación | 3/24 | 3/23 | 3/21 | 2/18 |
| oarc | Resolución | 1/234 | 1/236 | 1/189 | 1/209 |
| tacp_md | Resolución | 4/40\* | 4/40\* | 4/40\* | 4/40\* |
| tacpc | Resolución | 1/198 | 1/200 | 1/197 | 1/200 |
| tarc_an | Resolución | 4/40\* | 3/30\* | 3/29\* | 3/28\* |
| tarccyl | Resolución | 4/40\* | 4/40\* | 4/40\* | — |
| tccsp | Resolución | 4/40\* | 4/40\* | 4/37\* | 4/39\* |
| valencia | ASOCEX | 1/34 | 1/55 | 1/37 | 1/38 |

Otros cinco organismos solo ofrecen paginación en el adaptador. Se observaron tres páginas en cada uno de Castilla y León (60 apariciones), Galicia (33), TACGal (60) y TACPN (60), y cinco en TACPA (291). Queda paginación en los cinco. El TACRC requiere búsqueda manual. Sus PDF directos no acreditan el inventario del buscador.

En las 149 páginas consecutivas se contabilizaron 3.930 apariciones. Se detectaron al menos 14 repeticiones dentro de un mismo organismo y año (13 en TCCSP y una en Madrid) y dos discrepancias de año en títulos del tribunal andaluz (2023 y 2025). Algunas colas antiguas solo guardaron recuentos. No se deduce un número de documentos únicos, faltantes o retirados de estas cifras. Las 45 fichas contrastadas en el ensayo anterior no constituyen una muestra aleatoria. No procede dividirlas por el número de enlaces.

Los cinco incidentes se cierran como limitaciones conocidas tras una sola comprobación. Asturias mantiene la redirección. Baleares vuelve a devolver una ficha incompatible. Valencia declara 62.930.055 bytes, fuera de los 32 MiB autorizados. En la primera vista de 2023 del tribunal andaluz se mantiene una resolución de 2024. En ASOCEX para Castilla-La Mancha 2023 el directorio devuelve cero candidatas. Esto no demuestra ausencia de informes. Por separado, para TARCCYL 2026 existe una primera página anterior con diez enlaces y una comprobación fallida posterior. No se utiliza la segunda página para salvar ese hueco.

### Reproducir sin red

Pasar únicamente las colas de descubrimiento del ensayo, no los índices de documentos. El operador abre SQLite en lectura y no descarga ficheros.

```sh
PYTHONPATH=tools python3 -m audit_reports.coverage --start 2023 --end 2026 primera.db segunda.db
```

Por cada organismo y año se conserva el último intento por página con su huella y la fecha y huella del último éxito si lo hubo. El recuento parte de la página 1 y sigue exclusivamente enlaces de continuación registrados. Se detiene ante un salto, fallo, huella repetida o límite. Las capturas locales y URL aportadas a mano no cuentan como vistas remotas. Un valor nulo en enlaces distintos indica que falta detalle. Una vista vacía confirmada solo describe el directorio consultado. El estado permanece parcial o desconocido incluso al alcanzar el final observado. Para acreditar exhaustividad haría falta conciliar un inventario oficial estable, todas sus páginas y revisiones con las ediciones admitidas.
