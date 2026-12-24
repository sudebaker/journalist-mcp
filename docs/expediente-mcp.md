# Expediente empresarial por MCP

El servidor anuncia `procurement_company_dossier` cuando se selecciona explícitamente `procurement-research` y su lista de herramientas lo incluye. El perfil actualizado tiene 13 herramientas. El perfil sin red `procurement` conserva sus diez herramientas. La configuración independiente sin lista de perfiles excluye el expediente. El cliente debe descubrir y permitir el nombre. Este cambio de servidor no habilita la herramienta en el chat de Aristeo.

## Consulta de ejemplo con identidad ficticia

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {
    "name": "procurement_company_dossier",
    "arguments": {
      "identifier": "B12345678",
      "scheme": "NIF",
      "name": "SOCIEDAD DE EJEMPLO SL",
      "periods": ["2025-01"],
      "award_from": "2025-01-01",
      "award_to": "2025-12-31",
      "execution_nuts": "ES412",
      "borme_from": "2025-01-02",
      "borme_to": "2025-01-02",
      "limit": 3
    }
  }
}
```

El identificador y la denominación deben proceder de evidencia publicada. La validación de formato no acredita la titularidad del NIF. Cada canal compara exactamente el esquema publicado, NIF o CIF, y su valor. El filtro NUTS solo limita la ejecución contractual. Omitirlo permite consultas nacionales. Los paquetes de publicación y las fechas de adjudicación son dimensiones independientes. Se admiten de 1 a 12 paquetes distintos, sin mezclar el año con sus meses. El campo opcional `datasets` selecciona uno o varios de `placsp_minor`, `placsp_profiles` y `placsp_aggregated`. Por defecto se consultan los tres por separado.

BDNS consulta el identificador nacional con el mismo intervalo de adjudicación, hasta 367 días inclusivos. BORME consulta por nombre en un intervalo nacional propio de 1 a 3 días. Se limita la muestra por fuente a entre 1 y 5 elementos, con 3 por defecto.

## Evidencia y límites

La misma respuesta JSON se ofrece en `structuredContent` y en el texto para clientes anteriores. Conservar las fuentes y argumentos junto a `timeline_sample`.

- Para contratación, conservar `analysis_reference.reference_id` y repetir `evidence_replay` con el identificador y la versión exactos para localizar el documento. No sumar canales que puedan solaparse.
- Para BDNS, distinguir `explicit_fiscal_id_in_record` de `fiscal_id_query_only`. Contrastar código, fecha y beneficiario al abrir `record_lookup_url`. Las bases reguladoras no prueban una concesión individual ni su pago.
- Para BORME, la coincidencia nominal sigue siendo candidata. Verificar boletín, sección, número de anuncio y texto antes de atribuir actos. La cronología no acredita relaciones societarias actuales ni irregularidades.

Consultar `status`, `missing_periods`, `sample_truncated`, `result_limit_reached` y `coverage_status`. Una fuente que exceda el tiempo o el presupuesto de 24 000 bytes devuelve `unavailable`, `data: null` y un código de error. Las otras mantienen sus referencias. Un expediente parcial es una respuesta MCP válida. Una muestra vacía no prueba ausencia. El JSON del expediente tiene un límite de 256 000 bytes antes de duplicarse en los dos formatos.

Se requiere un rol PostgreSQL lector en `PROCUREMENT_READ_DATABASE_URL`. Solo el subproceso contractual recibe esa conexión y ejecuta consultas de solo lectura. Los otros dos llaman a fuentes públicas con destinos fijos, sin seguir redirecciones. Los parámetros de cliente no seleccionan URL, ejecutables, credenciales ni archivos locales. Los plazos por canal contractual, BDNS y BORME son 3, 5 y 9 segundos respectivamente. El presupuesto compartido es de 23 segundos y el proceso se limita a 26, por debajo de los 30 segundos de escritura HTTP. Estos límites no incluyen la espera en cola bajo carga.

## Prueba aislada

Con las dependencias de desarrollo instaladas, ejecutar desde la raíz. El ejecutable se genera fuera del directorio del piloto.

```sh
test_dir=$(mktemp -d)
go build -o "$test_dir/server" ./cmd/server
python tests/procurement/dossier_mcp_smoke.py "$test_dir/server"
```

La prueba crea un servidor temporal autenticado en loopback con datos sintéticos. Comprueba descubrimiento, rechazo de intervalo inválido y una respuesta parcial con contrato reproducible mientras BORME simula una demora de 65 segundos. No necesita servicios externos.
