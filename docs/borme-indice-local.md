# Localizar fechas de publicación de actos inscritos

Para almacenamiento persistente con procedencia oficial, usar el [archivo PostgreSQL y XML](borme-archivo.md). Este prototipo queda limitado a archivos locales no verificados.

El [buscador de anuncios](https://www.boe.es/buscar/anborme.php) delimita su fondo a la sección II desde 2001. Permite título, intervalo de publicación y [paginación con 50 documentos por defecto](https://www.boe.es/buscar/ayudas/anborme_ayuda.php). No extrapolar esos resultados a los actos inscritos de la sección I.

La [ayuda del BORME](https://www.boe.es/diario_borme/ayuda.php) explica la organización provincial y la autenticidad del PDF firmado desde 2009. El [diario](https://www.boe.es/diario_borme/) permite acceder por fecha y CVE. El [catálogo público](https://www.boe.es/datosabiertos/api/api.php) documenta para BORME el sumario diario por fecha YYYYMMDD. No se ha identificado una API pública de búsqueda por empresa, intervalo o página para los documentos BORME-A. El sumario enlaza documentos provinciales que pueden contener muchos anuncios. Una provincia de registro tampoco determina el lugar de ejecución contractual.

## Prototipo de operador sin red

Desde la raíz, con un XML de actos inscritos previamente obtenido y un directorio privado fuera del repositorio, ejecutar por cada documento

```sh
PYTHONPATH=tools python3 -m borme_search.section_a_index "$INDICE" add "$XML"
PYTHONPATH=tools python3 -m borme_search.section_a_index "$INDICE" find "Fábrica Ficticia SL" 09 2025-01-01 2025-01-31
```

Cada alta lee hasta 8 MiB y crea exclusivamente un fichero de hasta 1 MiB por fecha y provincia. Conservar el XML original aparte. El índice guarda la huella del XML, CVE, fecha, cabeceras y números de anuncio. Excluye los párrafos de actos. Las cabeceras pueden contener datos personales. Restringir el acceso y no reutilizarlas como índice de personas. La misma entrada es idempotente. Otra versión o un segundo boletín para el mismo día y provincia requiere revisión manual en un directorio separado.

La consulta abre como máximo 31 ficheros de una provincia y devuelve hasta cinco candidatos en orden de fecha y de aparición. Exige igualdad de la denominación normalizada por el parser de BORME, sin buscar subcadenas, administradores ni alias. Las formas sociales o tildes pueden producir coincidencias entre empresas distintas. Conservarlas separadas. Si aparece `truncated`, acotar el intervalo. No hay paginación dentro de un día.

`indexed` enumera archivos legibles. `missing` incluye días sin archivo, incluso días sin edición. `failed` indica errores de lectura o formato detectados. Un resultado vacío solo describe las cabeceras consultadas. Si ningún día es legible se devuelve `unavailable`. No se certifican integridad del corpus, vigencia ni identidad. El origen permanece `local_unverified` aunque exista URL del BOE.

## Contraste en el expediente

Revisar el CVE y número de anuncio en el original. Si procede, usar la fecha de publicación como ambos extremos BORME de [procurement_company_dossier](expediente-mcp.md) y mantener los demás filtros. La consulta nacional en vivo sigue limitada a 1–3 días y puede truncarse, fallar o devolver otras menciones. Contrastar CVE y anuncio antes de citar. Una coincidencia local nunca se inyecta como evidencia oficial.

La utilidad no se registra como herramienta ni se ejecuta durante el chat. Antes de conectar el índice habría que acordar provincias, fechas, custodia de originales, retención y control de versiones, y comprobar cobertura contra los sumarios diarios. No hay descarga programada ni servicio nuevo.
