# Registro local y participaciones

Origen de los datos, Ministerio de Hacienda, SGFAL. [BDGEL](https://serviciostelematicosext.hacienda.gob.es/sgcief/InventarioBDGEL/Home/ConsultaBDGEL), acceso anónimo, Utilidades, Consultas más frecuentes. Se usaron «Base de Datos General de Entidades Locales (vigentes y disueltas)» y «Empresas Públicas (> 50%)». Conservar fuente, fecha, huellas y metadatos de acuerdo con el [aviso legal](https://www.hacienda.gob.es/es-es/paginas/avisolegal.aspx). Verificar condiciones específicas antes de redistribuir. Los originales quedan fuera de Git.

## Uso

Con el toolset local-accounts, montar en solo lectura el SQLite BDGEL_ARCHIVE. LOCAL_ACCOUNTS_ARCHIVE permite el contraste independiente con [CONPREL](conprel.md). Sin esta segunda base la consulta registral funciona y el contraste indica unavailable. Sin view se mantiene el contrato de liquidaciones.

- `{"view":"registry","province":"09","name":"Burgos"}` busca candidatas. Se devuelven hasta tres por página, ordenadas por código. Continuar con offset igual a next_offset.
- `{"view":"registry","province":"47","code":"47186AP008"}` muestra los componentes publicados de una sociedad. También puede filtrarse por cif exacto publicado, sin asumir validación fiscal ni unicidad.

La clave BDGEL concatena provincia, corporación, dos códigos de tipo y secuencial conservando ceros. El selector interno ProvinciaId de la web NO es el código provincial. El formulario envía Ambito=2 y mantiene el valor por defecto de ComunidadId, oculto en este modo. Se valida la provincia de las filas. Los componentes sin correspondencia institucional, incluidas categorías privadas, no generan relaciones inversas. Un porcentaje del componente puede ser inferior al umbral del informe. No se reparten contratos, pagos ni presupuestos.

Para citar, usar references con URL, método, formulario, tabla y SHA-256. inventory_index y companies_index son posiciones desde cero en los arrays originales. observed es la captura de referencia según la fecha HTTP, no una fecha de actualización declarada por Hacienda. Los valores 01/01/1900 y 01/01/9999 quedan en raw_dates y no se usan como fechas acreditadas. La relación registrada no acredita vigencia en 2024. El contraste con CONPREL comprueba únicamente el código principal del ejercicio y conserva ambas denominaciones. No se asume sucesión, identidad fiscal ni consolidación por nombre.

## Operador

En un directorio privado, usar una base específica, separada de CONPREL. Cada alta requiere una provincia explícita.

```sh
export PYTHONPATH=tools
python3 -m local_accounts.registry_ingest "$ARCHIVO" 09
python3 -m local_accounts.registry_ingest "$ARCHIVO" 47
python3 -m local_accounts.registry_ingest "$ARCHIVO" 09 --refresh
```

Con originales preservados, añadir `--files inventario.json empresas.json`. El operador verifica la versión ya admitida y la reutiliza sin red salvo refresco. El refresco solo acepta el par de huellas revisado en tools/local_accounts/bdgel.yaml. Cada respuesta tiene un límite de cuatro millones de bytes. Un cambio de bytes, recuento o identidad exige revisar las dos publicaciones antes de actualizar el manifiesto. El portal no ofrece aquí una versión transaccional común. Las huellas fijan el par observado, sin garantizar simultaneidad en origen. Preparar la nueva edición antes de cambiar de lector. Conservar archivo y manifiesto anteriores para reproducir versiones. Un fallo preserva la edición previa y marca last_good o acquisition_failed si nunca se aceptó una. checked_at registra el intento de admisión, que puede ser local.

## Validación de diciembre de 2026

| Provincia | Filas de inventario | Filas de componentes | Códigos principales de CONPREL 2024 presentes | Denominaciones distintas |
|---|---:|---:|---:|---:|
| Burgos | 1.102 | 6 | 672 de 672 | 5 |
| Valladolid | 290 | 14 | 220 de 220 | 0 |

El denominador incluye solo las principales que constan en CONPREL 2024 para estas provincias. La prueba autenticada aislada verificó los dos sentidos de las participaciones, cuatro componentes contra el JSON, CIF, paginación, discrepancia nominal y código ausente. No abarca empresas participadas inferiores al umbral como universo independiente, registros de otras provincias ni el histórico de cambios.
