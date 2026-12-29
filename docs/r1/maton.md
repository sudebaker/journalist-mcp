# R1 · Comprobaciones pendientes en Matón

Objetivo del primer pase: medir lo que quedó registrado por canal, mes y provincia, incluso si se desconoce dónde están los trabajos programados. Después se comprueban los archivos, las alertas y el acceso del periodista. [Resultados de Chiqui](acceso.md).

## 1. Recuperar la auditoría sin perder el plan local

En el worktree de Matón, comprobar que la rama es `docs/retorno-plan`, que contiene `62f0085` y que no hay cambios locales. La rama remota de Chiqui parte de `cdac6be`. Para probar la auditoría se puede usar un worktree temporal y dejar intacta la rama local.

```bash
cd ~/Proyectos/worktrees/jm-plan-retorno
git status -sb
git show --stat 62f0085
git fetch origin docs/retorno-plan
git log --oneline --left-right HEAD...origin/docs/retorno-plan
umask 077
R1=$(mktemp -d "$HOME/journalist-r1.XXXXXXXX")
git worktree add --detach "$R1/revision" origin/docs/retorno-plan
cd "$R1/revision"
git rev-parse HEAD > "$R1/revision.txt"
```

Antes de cerrar R1, leer `docs/retorno-plan.md` del worktree original y contrastar cada criterio. Para reunir ambos historiales, desde la rama local limpia revisar el diff e integrar mediante `git merge origin/docs/retorno-plan`. Si hay conflictos, resolverlos conservando el plan y sus referencias. Comprobar que `git merge-base --is-ancestor 62f0085 HEAD` tiene éxito y revisar el resultado antes de publicar. No hace falta integrar para ejecutar los pasos siguientes.

## 2. Medir registros sin descargar datos

Activar el entorno Python del proyecto con sus dependencias. Usar cuentas de lectura ya autorizadas para cada origen. Definir en la sesión privada `PROCUREMENT_READ_DATABASE_URL`, `BDNS_READ_DSN` y `BORME_READ_DSN`. No pegar secretos en argumentos, Git ni informes. Si falta un lector, los demás siguen funcionando.

```bash
python3 -B docs/r1/maton.py --db placsp --db bdns --db borme > "$R1/inventario.json"
```

El [procedimiento](maton.py) usa consultas SELECT en transacciones de solo lectura con límite de 15 segundos por consulta. Cada fuente tiene su propio instante de lectura. Solo escribe la salida estándar que se redirige al directorio privado.

- **PLACSP**. Comparar por canal y periodo con [los 72 enlaces observados](placsp.csv). Separar los lotes oficiales de los locales y sus estados. Puede haber varias versiones de un mismo paquete. Una huella registrada no verifica el archivo actual. No sumar anuales y mensuales.
- **BDNS**. Se agrupa la última captura de cada día de concesión por mes y estado, incluso fuera de la ventana visible. Los días caducados son un subconjunto. Revisar ámbito regional, mezcla y páginas con el plan del trabajo. Un día con páginas leídas no acredita exhaustividad.
- **BORME A**. Separar provincia, versión del analizador y estado. Comparar con el calendario solicitado. Los días sin edición y sin documento provincial tienen significado distinto. Las fechas extremas no garantizan continuidad.

## 3. Contrastar archivos y trabajos existentes

Conservar la pareja de JSON y directorio de estado de cada trabajo. Las variables del ejemplo deben apuntar a rutas reales de Matón. Se puede omitir cualquier pareja inexistente o añadir más argumentos `--job`. Para las colas utilizar bases de descubrimiento SQLite, no índices de originales. Pasar todas las colas del mismo ensayo juntas.

```bash
python3 -B docs/r1/maton.py \
  --job "$PERFILES_JSON" "$PERFILES_ESTADO" \
  --job "$MENORES_JSON" "$MENORES_ESTADO" \
  --job "$BDNS_JSON" "$BDNS_ESTADO" \
  --job "$BORME_A_JSON" "$BORME_A_ESTADO" \
  --job "$BORME_C_JSON" "$BORME_C_ESTADO" \
  --queue "$COLA_FISCALIZACION" --queue "$COLA_RECURSOS" > "$R1/planes.json"
```

Cada pareja se numera por orden de entrada. El procedimiento invoca únicamente [maintenance plan](../mantenimiento-incremental.md) con el lector correspondiente. No se aplica ninguna renovación. El plan de PLACSP puede leer ZIP completos para verificar huellas. Cubre hasta 24 meses por trabajo. Las distribuciones anuales quedan pendientes de contraste con sus recibos y archivos. BDNS y BORME A admiten hasta 366 días por trabajo. BORME C usa el estado existente del seguimiento nacional de fusiones y absorciones, apartado 003, hasta 31 días. Se omiten identificadores y propuestas de relaciones. Las [colas](../validacion-historica.md) cubren vistas de 2023–2026 y paginación sin año. Los enlaces no cuentan documentos admitidos.

**Interpretación de ambos comandos**. Código 0 indica que las comprobaciones solicitadas se ejecutaron sin alertas de plan. Código 1 indica alertas. Código 2 indica una comprobación no disponible o argumentos incorrectos. Conservar también los resultados parciales. `MissingReader` indica variable ausente o vacía. `unavailable` exige revisar el permiso, el esquema, el estado o el entorno. Una lista vacía con `ok` solo expresa que la consulta no devolvió filas. Nada de ello cierra R1 automáticamente.

## 4. Probar documentos e interfaz

Preparar los seis índices de lectura seleccionados para [la prueba documental](../../tests/tools/test_document_availability.py). Se necesitan Go, pytest y las dependencias del repositorio. Los controles positivos esperan estos datos concretos.

| Variable | Muestra de control |
|---|---|
| BUDGET_ARCHIVE | Galicia, octubre de 2026 |
| AGREEMENTS_ARCHIVE | Al menos dos resultados de 2025 para paginar |
| INVENTE_ARCHIVE | INV00002993 |
| LOCAL_ACCOUNTS_ARCHIVE | 09059AA000, ejercicio 2024, capítulo 2 |
| AUDIT_REPORTS_ARCHIVE | Informe 1607 |
| APPEALS_ARCHIVE | TACGal 33/2025 |

```bash
CHECK_DOCUMENT_ARCHIVES=1 python3 -m pytest -q -s --tb=short \
  tests/tools/test_document_availability.py > "$R1/documentos.txt" 2>&1
```

Revisar los controles positivos, fuera de muestra, archivo ausente y permiso denegado. Si cambió una muestra, contrastar la edición antes de diagnosticar un fallo. El servidor de la prueba es temporal y autenticado. Para comprobar el acceso efectivo, repetir en una sesión autorizada del periodista con los permisos habituales. Registrar por herramienta si se anuncia, se puede invocar, qué cobertura devuelve y si la cita se ve y se puede seguir en la mesa. Anotar por separado una consulta sin datos y un rechazo de permiso. No ampliar permisos para hacer pasar la prueba.

## 5. Devolver evidencia

Conservar los JSON y registros brutos fuera del repositorio. Para cada ámbito trasladar solo revisión, fecha, unidad, periodo solicitado, denominador conocido o desconocido, recuentos separados, fecha del último éxito, huecos, fallos y recuperación respaldada por evidencia. Dejar expresamente pendientes los datos que no se hayan medido. No publicar rutas privadas, credenciales, nombres de beneficiarios ni identificadores personales.
