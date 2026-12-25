# Composición documentada de UTE en contratación

[Artículo 69 de la LCSP](https://www.boe.es/buscar/act.php?id=BOE-A-2017-12902#a69)
y [Orden EHA/451/2008](https://www.boe.es/buscar/act.php?id=BOE-A-2008-3580).
La clave U identifica fiscalmente a uniones temporales de empresas. La oferta
puede incluir un compromiso de constitución y porcentajes. La formalización,
los cambios de composición y la vigencia requieren evidencia de cada hecho.

## Consulta

En procurement_contract añadir include_ute al identificador Atom exacto.
El ejemplo usa valores ficticios.

```json
{"dataset":"placsp_profiles","source_id":"fixture:1","period":"2025-01","include_ute":true}
```

Cada versión conserva results y añade ute. Los índices result_index y
winner_index empiezan por 1. El indicador fiscal exige un único ID publicado
con esquema NIF o CIF, prefijo U y control numérico válido. Es una señal,
sin validación censal. OTROS conserva su esquema y queda fuera del indicador.
Sin identificador, la mención solo se admite con revisión documental.
Una lista vacía no descarta una unión. No se separan nombres concatenados.

En items, unknown significa composición desconocida. reviewed_mentions indica
menciones revisadas en esa versión y lote. conflicting_reviews y ambiguous_scope
impiden presentar una composición unificada. Se mantienen oferta, adjudicación,
formalización y modificación como fases distintas. La fecha de adjudicación y
Contract/IssueDate se citan por separado. Ninguna sustituye a una fecha de
cambio ni acredita la vigencia. Las versiones posteriores no heredan miembros.

La participación se conserva literalmente. null indica que no consta. La suma
de porcentajes conocidos puede ser unknown, incomplete, conflict o arithmetic_match.
El último estado solo comprueba la aritmética. No hay porcentajes supuestos,
reparto de importes, atribución de pagos ni nuevas adjudicaciones a miembros en
las analíticas. No sumar versiones, lotes o canales solapados. El NIF opcional
de un miembro exige una mención literal y control de SA/SL. Sin NIF la empresa
es solo una mención nominal y no habilita un cruce fiscal.

## Admisión privada de una cita oficial

Obtener expediente, versión y resultado con procurement_contract. Consultar
procurement_evidence con dataset, source_id y version_sha256 completos. Localizar
la aparición oficial del ZIP conservado. El ordinal cuenta entradas y retiradas
desde 1. Abrir la descripción directa cac:TenderResult/cbc:Description del
resultado y revisar el alcance. No usar porcentajes de baja, solvencia ni
participaciones de otras ofertas. Registrar solo sociedades y evitar fragmentos
con personas o datos de contacto. Si la composición solo consta en un PDF o
una escritura, dejarla pendiente. Este adaptador no descarga anexos.

El operador comprueba el significado de la cita y la fase. El programa verifica
su literalidad, huellas, localización y estructura. No certifica por sí solo
la interpretación humana. Ejemplo ficticio de entrada para sustituir con los
campos exactos del archivo. Una revisión por resultado y versión.

```json
{
  "dataset":"placsp_profiles","period":"2025-01",
  "archive_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "reviews":[{
    "member":"one.atom","ordinal":1,"source_id":"fixture:1",
    "version_sha256":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    "folder_id":"EXP-1","result_index":1,"lot_id":"1","union_name":"Unión ficticia",
    "phase":"award","composition_quote":"Unión ficticia formada por Alfa SL (30%) y Beta SL (70%)",
    "members":[
      {"name":"Alfa SL","quote":"Alfa SL (30%)","percentage":"30%","nif":null,"role":null},
      {"name":"Beta SL","quote":"Beta SL (70%)","percentage":"70%","nif":null,"role":null}
    ]
  }]
}
```

phase admite offer, award, formalization o modification solo cuando el texto
acredita la fase correspondiente al adjudicatario publicado. Si no hay lotes
usar lot_id null. Con lotes publicados la identificación debe ser inequívoca.
Se rechazan resultados con varios ganadores o varios proyectos. Cada quote
debe ser único y no solaparse con otro. Los desplazamientos start y end
son índices Unicode desde cero dentro de composition_quote, con fin exclusivo.
description_offset localiza esa cita en el texto XML decodificado.

```sh
umask 077
PYTHONPATH=tools python -m procurement.ute "$ZIP" "$REVISION" "$SALIDA_NUEVA"
```

Ejecutar con Python 3.11 o posterior. Sin red ni modificación de PostgreSQL.
Se aplican los límites ZIP ordinarios, hasta 100 revisiones por paquete,
20 miembros por cita y 1 MiB por fichero de revisión. No sobrescribe salidas.
Conservar revisiones anteriores fuera de Git. Para esta primera versión se
activa un fichero por proceso. Montarlo en solo lectura con UTE_REVIEW_FILE
y fijar UTE_REVIEW_SHA256 a la huella que imprime el comando. Solo el proceso
de procurement_contract recibe estas variables. Sin configuración se mantienen
los indicadores fiscales. Con un fichero inaccesible o alterado el estado es
unavailable. Para retirar la revisión quitar ambas variables.

La consulta vuelve a contrastar en la misma transacción de lectura la versión
del parser y del registro, el ZIP, miembro, ordinal y periodo con un lote
official procesado. Una copia local_unverified por sí sola no acredita
procedencia. El límite de 500 apariciones devuelve occurrence_limit si se
supera. El registro conserva la URL de origen y la versión. La revisión
no modifica el parser, los índices de empresas ni las cifras de contratación.
