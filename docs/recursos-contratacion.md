# Recursos administrativos de contratación

La herramienta opcional `procurement_appeals` del conjunto `procurement-appeals` lee `APPEALS_ARCHIVE` en modo de solo lectura. Selecciona `tribunal` y una única referencia exacta entre `resolution`, `appeal` y `folder`. Admite `lot` como texto y `offset` con dos resultados por página. Conserva ceros y signos del expediente. Comprueba órgano comprador, lote y versión antes de vincular con PLACSP.

| Consulta | Contraste con el PDF oficial |
|---|---|
| `{"tribunal":"tacrc","resolution":"630/2025"}` | [Recurso 333/2025](https://www.hacienda.gob.es/TACRC/Resoluciones/A%C3%B1o%202025/Recurso%200333-2025%20%28Res%20630%29%2024-04-2025.pdf#page=8), pp. 8–9. Estimación sobre pliegos de ADIF con retroacción. Expediente sin corroborar. |
| `{"tribunal":"tacp_md","appeal":"249/2025"}` | [274/2025](https://www.comunidad.madrid/info/tacp/resolucion/2742025), p. 9. Estimación y retroacción para subsanación en el expediente 272/2025. |
| `{"tribunal":"tarc_an","folder":"CONTR 2025 0000317127","lot":"14"}` | [533/2025](https://www.juntadeandalucia.es/sites/default/files/2025-09/Resoluci%C3%B3n_533_2025_Recurso_466_2025_1.pdf#page=10), p. 10. Desestimación del recurso 466/2025. El lote 3 queda fuera de esta referencia. |
| `{"tribunal":"tarc_an","resolution":"544/2025"}` | [Recurso 425/2025](https://www.juntadeandalucia.es/sites/default/files/2025-10/Resoluci%C3%B3n_544_2025_Recurso_425_2025.pdf#page=15), p. 15. Desestimación principal e inadmisión subsidiaria. |

El adaptador contrasta la cabecera y la parte dispositiva. La fecha corresponde a la resolución. Los efectos descritos en los fundamentos proceden de una revisión documental con anclajes comprobados en su página. El levantamiento de la suspensión se informa aparte. La vía administrativa puede haber terminado sin que consten actuaciones judiciales posteriores, ejecución o nueva adjudicación.

## Admisión y cobertura

Descargar manualmente el PDF de la URL revisada en `tools/procurement_appeals/references.yaml`. Conservarlo en privado y habilitar únicamente lectura del índice para el servidor. El operador necesita `pdftotext` y permiso de escritura en un directorio privado separado.

```sh
PYTHONPATH=tools python3 -m audit_reports.reviewed appeals "$APPEALS_ARCHIVE" tarc_an:544/2025 "$PDF_RESOLUCION"
```

La primera admisión comprueba SHA-256 y estructura. Repetir reutiliza la edición. Añadir `--refresh` reproduce la extracción local, sin consultar posibles cambios en origen. Una revisión nueva exige revisar el manifiesto y conservar el PDF previo. El índice guarda referencias, localizadores y metadatos estructurados. Un fallo de reproducción mantiene la edición aceptada con `accepted_at`, `checked_at` y `check_status` separados.

Siempre se trabaja con una muestra parcial. `not_in_sample` indica que el selector no figura en ella. `not_loaded` señala una referencia pendiente y `acquisition_failed` una comprobación fallida sin edición válida. `unavailable` e `integrity_error` impiden concluir ausencia. Revisar `missing_editions` incluso con resultados. Una página vacía no agota el universo oficial. No hay rastreo automático, seguimiento judicial ni inferencia de irregularidad.

## Resoluciones en gallego, catalán y castellano

Las siguientes claves usan el mismo operador de admisión y los PDF de `tools/procurement_appeals/references.yaml`. La revisión contrasta cabecera, tribunal, fecha, parte dispositiva y pie de recursos. `operative_pages` localiza el primer punto incluso si cruza una página. `notice_page` identifica el pie de recursos.

| Clave | Consulta | Alcance verificado |
|---|---|---|
| `tacgal:33/2025` | `{"tribunal":"tacgal","folder":"AVS 05101 24/44","lot":"1"}` | Ferrol, recurso 26/2025. Desestimación y levantamiento de suspensión p. 11, pie p. 12. |
| `tccsp:338/2025` | `{"tribunal":"tccsp","appeal":"N-2025-0395"}` | Desestimación del recurso contra el desistimiento, pp. 14–15. Expediente 2503OB03. Sin lote acreditado. |
| `tacpn:135/2026` | `{"tribunal":"tacpn","appeal":"121/2026","lot":"1"}` | Tudela, p. 34. Estimación parcial con anulación, retroacción e inadmisión de algunas alegaciones. |

En Navarra `appeal_kind=review_file` distingue el expediente del tribunal del expediente contractual, aquí desconocido. Las menciones de otros lotes en los antecedentes no amplían el fallo. La ausencia de mención de lote en Cataluña se devuelve como `unverified`. El estado administrativo no permite concluir que se ejecutó el fallo o que no hubo impugnación judicial.

## Otros cinco formatos de resolución

Usar la URL y huella de `tools/procurement_appeals/references.yaml` y la misma admisión local. El lector valida las referencias de la cabecera y el primer punto dispositivo de cada edición. Cuando no puede acotar un lote devuelve `unverified`. La suspensión solo se marca si se documenta el levantamiento. El resultado administrativo no informa por sí mismo de actuaciones judiciales o ejecución posteriores.

| Clave | Selector adicional exacto | Documento y alcance |
|---|---|---|
| `tacpa:135/2026` | `appeal=140/2026` | Limpieza del Servicio Aragonés de Salud. Estimación parcial sobre pliegos p. 27, pie p. 28. No distribuir el resultado entre los ocho lotes |
| `tarccyl:249/2026` | `folder=ABR/SUMIN/2026000042` | Red de calor de Aranda de Duero. Terminación por pérdida de objeto p. 4, distinta de desestimación |
| `tacpc:382/2026` | `appeal=277-2026` | Tenerife, expediente AG.26.26.4640. Desestimación p. 22. El visor usa 382/2026 y el PDF 382-2026 |
| `oarc:001/2025` | `appeal=EB 2024/193` | Instalación fotovoltaica en Tabakalera. Desestimación p. 14, pie p. 15. Conservar ceros de la resolución y año del recurso |
| `cjex:103/2025` | `folder=111/25` y `lot=3` | Depuración en Badajoz. Desestimación p. 20. Sin número de recurso independiente acreditado |

Ejemplo de admisión y consulta de la resolución de Extremadura.

```sh
PYTHONPATH=tools python3 -m audit_reports.reviewed appeals "$APPEALS_ARCHIVE" cjex:103/2025 "$PDF_EXTREMADURA"
```

```json
{"tribunal":"cjex","folder":"111/25","lot":"3"}
```

La [actualización incremental](actualizacion-documental.md) permite planificar, adquirir y comprobar los PDF revisados.
