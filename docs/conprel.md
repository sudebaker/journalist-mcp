# Liquidación definitiva de entidades locales

[CONPREL del Ministerio de Hacienda](https://serviciostelematicosext.hacienda.gob.es/SGFAL/CONPREL/) publica avances agregados y datos definitivos. El adaptador cubre el gasto consolidado por capítulo económico del ejercicio 2024. Quedan fuera el avance 2025, el presupuesto 2026, ingresos, programas, remanentes y cuentas individuales de organismos dependientes.

## Reproducción del corte

Se necesita Python con las dependencias del repositorio y mdb-export (mdbtools 1.0.0 probado) solo en el equipo de ingesta. Trabajar en un directorio privado, con 1,5 GiB libres para original, temporales e índice. No ejecutar macros ni consultas almacenadas. Revisar las condiciones de reutilización antes de distribuir un original.

Desde la raíz, elegir una ruta privada existente en DIRECTORIO. El primer paso se omite si ya se dispone del ZIP.

```sh
export PYTHONPATH=tools
curl --fail --max-time 180 --max-filesize 100663296 --no-clobber \
  'https://serviciostelematicosext.hacienda.gob.es/SGFAL/CONPREL/Consulta/DescargaFichero?CCAA=&TipoDato=Liquidaciones&Ejercicio=2024&TipoPublicacion=Access' \
  -o "$DIRECTORIO/Liquidaciones2024.zip"
python3 -m local_accounts.ingest "$DIRECTORIO/local.db" 2024 "$DIRECTORIO/Liquidaciones2024.zip"
```

El manifiesto tools/local_accounts/releases.yaml fija las huellas SHA-256 del ZIP, del único miembro y de la metodología consultada. El operador verifica ZIP y miembro, los recuentos de ambas tablas y la cobertura extraída. Guarda el original y la edición en una transacción. Una segunda ejecución reutiliza la edición aceptada sin evaluar un ZIP nuevo. No es una revalidación remota. Para una revisión oficial distinta hay que verificar de nuevo la publicación, la metodología y los recuentos, actualizar el manifiesto y admitirla antes de cambiar de lector. No borrar la edición anterior. Una captura fallida no publica filas.

Añadir local-accounts a MCP_TOOLSET y apuntar LOCAL_ACCOUNTS_ARCHIVE al SQLite exclusivo montado en solo lectura. El servidor no necesita Access ni acceso al portal. official_sources remite a la ficha hacienda.conprel.definitiva. Consultas de local_accounts:

- `{"year":"2024","name":"Burgos"}` busca candidatas en el inventario principal. Para continuar usar offset igual al next_offset recibido.
- `{"year":"2024","code":"09059AA000","chapter":"2"}` selecciona la cuenta consolidada del Ayuntamiento de Burgos. Omitir chapter devuelve todos los capítulos informados.

## Interpretación y controles

[Metodología ACCESS, pp. 6–9](https://serviciostelematicosext.hacienda.gob.es/SGFAL/CONPREL/Consulta/DescargaFicheroMetodologico?idFichero=809). Conservar año, SHA, tabla, id, código BDGEL y capítulo. El id enlaza dentro del archivo y no sustituye al NIF, DIR3 o código INVENTE. La consulta selecciona las filas id=idente de tb_inventario, une por id con tb_economica_cons y usa solo tipreig G y cdcta de un dígito. No agrega importes ni infiere cero por falta de fila. Un duplicado aborta la admisión.

| Campo | Resultado en euros |
|---|---|
| imported | Crédito definitivo del ejercicio |
| importer | Obligaciones reconocidas del ejercicio |
| importel | Pagos líquidos del ejercicio corriente |
| importec | Pagos líquidos de ejercicios cerrados |

Revisar el estado de cada entidad. C permite informar la consolidación. E corresponde a administración general, sin desglose consolidado en esta selección. no_consolidated_data, chapter_not_reported y not_in_inventory separan faltantes. unavailable, not_loaded e integrity_error no admiten conclusiones económicas. Ninguna columna identifica a un proveedor.

En 2024 se verificaron 8.986 filas de inventario y 1.142.510 económicas. Hay 8.326 principales, 8.319 con capítulos y siete sin consolidación disponible. Las 46.023 filas seleccionadas no constituyen un censo de todos los gobiernos locales de España. En MCP aislado se cotejaron 248 valores de 62 capítulos con otra lectura del mismo Access. Se eligió el menor BDGEL con capítulos de cada tipo AA, AE, DD, GG, MM, RR, TT y ZZ y además el Ayuntamiento de Burgos. Esto verifica la transformación, no la contabilidad subyacente.
