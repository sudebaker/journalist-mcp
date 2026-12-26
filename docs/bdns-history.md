# Histórico acotado de concesiones BDNS

Origen de los datos: Intervención General de la Administración del Estado (IGAE).
[Consulta pública](https://www.infosubvenciones.es/bdnstrans/GE/es/concesiones/consulta),
[API oficial](https://www.infosubvenciones.es/bdnstrans/GE/es/doc),
[aviso legal](https://www.infosubvenciones.es/bdnstrans/GE/es/avisolegal),
[RD 130/2019, artículo 7](https://www.boe.es/buscar/act.php?id=BOE-A-2019-4671#a7).
La IGAE no patrocina este tratamiento. Revisar las condiciones antes de activar.
El portal admite exportación y API paginada. No se presupone un ZIP nacional
ni un cursor de cambios. La consulta por día usa JSON de concesiones/busqueda
con fechaDesde y fechaHasta iguales en formato DD/MM/AAAA. La fecha selecciona
concesiones, sin acotar provincia ni fecha de publicación.

## Instalación y operación

Reutilizar PostgreSQL 16 y el entorno Python 3.12 del proyecto con requests,
psycopg2 y datos horarios. Usar una base aislada para ensayos. El propietario
aplica la migración explícita. Inyectar BDNS_WRITE_DSN solo en el operador.

```sh
export PYTHONPATH=tools
python -m bdns.history init
python -m bdns.history sync --day YYYY-MM-DD --pages 1
python -m bdns.history sync --day YYYY-MM-DD --pages 1 --refresh
python -m bdns.history withdraw --code CODIGO
python -m bdns.history purge
```

Un único escritor central, bloqueo transaccional y publicación atómica por día.
Cada llamada admite 1–3 páginas de 100 filas, hasta 2 MB por página, sin
redirecciones ni reintentos automáticos. Pausa de un segundo entre páginas.
Una captura válida reutiliza su alcance hasta siete días. Para ampliar la
muestra se vuelve a leer desde la página cero, pues el orden puede cambiar.
Actualizar solo días seleccionados. Las correcciones de otros días quedan
sin comprobar. Sin cron, ingesta desde MCP ni recolección nacional automática.

La unidad de identidad es codConcesion. Se conserva el ID de fila aparte.
Una repetición exacta reutiliza la revisión. Cambios en los campos proyectados
generan otra huella. Una corrección de NIF o día elimina de la proyección
anterior el vínculo obsoleto. Una ausencia en una nueva muestra oculta y purga
el detalle ausente, sin inferir una revocación. Un error de transporte o
paginación publica estado failed sin servir el día como un cero. Los estados
partial y pages_read describen filas recorridas respecto al total anunciado.
Los desplazamientos concurrentes del portal impiden garantizar un censo.

Journalist-MCP realiza la minimización antes de persistir. Se excluyen nombres,
texto libre de convocatorias, idPersona y beneficiarios sin un único NIF A/B
de control válido al inicio del campo. No se guarda el JSON mixto ni se intenta
reidentificar personas físicas. Se guarda una proyección de los campos originales
de sociedades, importe decimal en euros, órgano y referencias de convocatoria.
La huella de la respuesta original y su tamaño, aviso, Last-Modified si existe,
fecha de consulta y página permiten contrastar una reproducción. Una proyección
no permite reconstruir el original. El hash de versión corresponde solo a los
campos seleccionados. No se presume fecha de publicación a partir de fechaAlta.
Una concesión no prueba un pago. Las bases reguladoras no son su resolución.

## Lectura y retiradas

Configurar un rol sin privilegios de escritura ni pertenencia al rol propietario.
Conceder únicamente acceso a las vistas. No instalar estas variables en servicios
existentes sin revisión. Varias instancias pueden compartir la misma conexión
lógica de lectura mediante secretos gestionados por instancia.

```sql
GRANT USAGE ON SCHEMA bdns TO grants_reader;
GRANT SELECT ON bdns.latest, bdns.public_grants TO grants_reader;
```

BDNS_READ_DSN solo se entrega a bdns_search y a las dos herramientas de empresa.
Para bdns_search usar mode=local, target_type=nif,
target con el NIF exacto, date_from y date_to ISO explícitas (hasta 366 días)
y count de 1 a 50. Sin acceso remoto alternativo. Por defecto sigue online.
Para el cruce de operador
usar la vista bdns.public_grants por nif exacto y día, comparando únicamente
identificadores fiscales validados de PLACSP. No sumar canales ni inferir
irregularidad. Una comprobación reproducible de la muestra puede agrupar así:

```sql
SELECT day, id AS snapshot, nif, count(DISTINCT code)
FROM bdns.public_grants
WHERE day BETWEEN $1 AND $2
GROUP BY day, id, nif;
```

Las vistas excluyen ejercicios fuera del año de concesión más cuatro años
naturales y ocultan las concesiones tras siete días sin captura válida. No
hay aviso automático de retirada. Ante una retirada ejecutar withdraw de
inmediato. Elimina revisiones y conserva solo una huella de bloqueo para no
reincorporar el código. Ejecutar purge al mantener el índice y al cambio
de año para eliminación de filas en PostgreSQL. Definir también caducidad
de copias y aplicar las supresiones antes de habilitar una restauración.
Las huellas y metadatos de páginas no bastan para conocer retiradas externas.
No activar en producción sin responsable de revisión, purga y restauración.

## Expediente y descubrimiento transversal

En procurement_company_dossier y procurement_company_discovery, bdns_mode
admite local u online. Si se omite, se usa local con BDNS_READ_DSN configurado
y online en instalaciones sin índice. local nunca activa la API remota, aunque
falle la lectura, falten días o el NIF esté fuera del subconjunto A/B. Para
consultar expresamente la fuente remota usar online. La consulta individual
bdns_search mantiene su propio parámetro mode y el comportamiento anterior.

El expediente aplica award_from y award_to a la fecha de concesión. Revisar
reading_guide.cobertura para bdns_search y la referencia de cada evento. El
descubrimiento aplica date_from y date_to. En local cruza hasta 10 000 NIF
candidatos de PLACSP en una transacción de lectura repetible antes de paginar.
candidate_count cuenta las candidatas seleccionadas. En bdns_scope consultar
checked_companies, matched_companies y matched_grants. Son totales observados
en las capturas visibles, incluidos días mixtos (mixed_scope_days). La región
de impacto de la ayuda es independiente del NUTS de ejecución. Si falla el
cruce o excede presupuesto se omiten los totales, sin inferir ceros.

Primero se muestran las coincidencias, después el resto. Dentro de cada grupo
se mantiene el orden por número de ayuntamientos y NIF. remaining_matches
cuenta las coincidencias que quedan tras la página. next_cursor puede continuar
hacia otras candidatas. Se muestran hasta cinco concesiones por empresa, sin
recortar el recuento global. Reiniciar la selección si cambia la captura o
la versión del cursor. Online solo se consulta la página solicitada.

La cobertura incluye los primeros diez días con captura, el recuento por
estado, los días ausentes y la huella de todos los días inspeccionados.
En descubrimiento figura en bdns_scope. Los días caducados y fallidos no
acreditan ausencia. Sin días consultados se devuelve not_queried. Con una
muestra parcial vacía se devuelve inconclusive. Una coincidencia fiscal exacta
puede coexistir con cobertura parcial. Nunca sumar ayudas y adjudicaciones.

### Muestra diaria por región de impacto

Consultar el [catálogo de regiones](https://www.infosubvenciones.es/bdnstrans/api/regiones?vpd=GE)
y comprobar el ID numérico antes de ejecutar. El parámetro regiones de la
[API](https://www.infosubvenciones.es/bdnstrans/estaticos/doc/snpsap-api.json)
selecciona impacto. No acredita domicilio del beneficiario, sede del órgano
ni coincidencia con el lugar de ejecución de un contrato. La respuesta no
certifica individualmente la ubicación. El operador confía en el ID indicado,
no valida que siga vigente en el catálogo.

    python -m bdns.history sync --day YYYY-MM-DD --impact-region ID --pages 3

Un solo ámbito por día. La opción es incompatible con una captura previa
de otro ámbito para ese día, incluso con --refresh. Mantener el mismo ID al
actualizar. No alternar con versiones antiguas del operador que desconocen el
filtro. No combinar muestras como un censo. El estado general permanece
partial incluso al leer todas las páginas del filtro. En manifest y days,
impact_region_id identifica la selección y filter_pages_read indica si se
recorrió el total anunciado en ese filtro en el momento de captura. Revisar
también caducidad y fallos. Las capturas anteriores carecen de estos campos.
Los lectores anteriores muestran cobertura parcial sin explicar el filtro.
Los límites de páginas y vigencia, retiradas y purga siguen siendo los mismos.

## Auditoría local de capturas

Desde la raíz, con `BDNS_READ_DSN` del lector y el ID numérico oficial de la
región de impacto en `REGION_ID`, comprobar un intervalo de fechas de concesión.

```sh
PYTHONPATH=tools python -m bdns.coverage --start 2025-01-01 --end 2025-12-31 \
  --impact-region "$REGION_ID" --warning-hours 24
```

Para capturas sin filtro regional, sustituir `--impact-region "$REGION_ID"`
por `--unfiltered`. Se admiten hasta 366 días, dentro del año corriente y
los cuatro anteriores, hasta hoy. La consulta solo lee metadatos de
`bdns.latest` en una transacción de lectura. No consulta beneficiarios ni
la API, no revalida capturas y no instala tareas. La fecha `checked_at`
corresponde al reloj de PostgreSQL.

* Salida 0. Todas las páginas del ámbito solicitado constan leídas y sin
  avisos dentro del horizonte (1 a 168 horas, por defecto 24). Una región
  de impacto no acredita domicilio, cobertura nacional ni un censo.
* Salida 1. Revisar `alerts` por intervalos antes de actuar. Cada día cuenta
  una vez. `leaving_window` tiene prioridad cuando el cambio de año en Madrid
  va a retirar el día del histórico. Revisar `scope_conflict` antes de
  sincronizar y conservar el filtro original. Distinguir huecos, fallos,
  caducidad a siete días, ámbitos mixtos y lecturas parciales. Para
  `expiring`, revisar el mantenimiento y revalidar solo fechas autorizadas.
* Salida 2. Argumentos inválidos o comprobación indisponible. No interpretar
  como ausencia de concesiones.

En modo local, `bdns_search`, el expediente y el cruce inverso comparten
`capture_health`. Los recuentos cubren todo el intervalo aunque se muestren
diez capturas. MCP indica hasta tres intervalos por motivo y cuántos omite.
El operador devuelve todos y comprueba además el ámbito solicitado y el
cambio de año. En el expediente, `BDNS_fecha_concesion` indica las fechas
consultadas y `BDNS_concesion_nacional` queda a null en local. Una concesión
no acredita un pago.
