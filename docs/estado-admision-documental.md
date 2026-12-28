# Admisión documental · evaluación del 28/12/2026

Base integrada en #75, ddf8015. Evaluación de la ampliación en archivos independientes, sin despliegue. Los denominadores son adaptadores del plan y casos de prueba elegidos por formato. No miden el porcentaje del histórico disponible.

## Comprobaciones

- 188 pruebas de la suite común y de catálogo/MCP seleccionada. Servidor temporal con autenticación. Veinte documentos consultados por MCP y veinte reutilizados en un segundo pase local con acceso HTTP y extracción PDF bloqueados. En Cataluña se comprobó la URL canónica con el PDF real y se reprodujeron esos mismos bytes al preparar la cola.
- Siete portadas adicionales en Galicia, Navarra, Asturias, Aragón, Canarias, Euskadi y Castilla-La Mancha. Las cuatro anteriores de #75 elevan a once los organismos del adaptador OCEX con al menos una plantilla automática. La duodécima, Baleares, tiene contraste local de prefijo de título, referencia y ejercicio para el informe 266/2026. La ficha renderizada y la página 39 difieren en la fecha de aprobación. Castilla y León tiene su propio circuito de certificados y boletines. El Tribunal de Cuentas usa ficha e informe, con contraste BOE cuando corresponde.
- Diez resoluciones de los diez órganos autonómicos de recursos del catálogo. La comprobación identifica el primer punto y la página física. Todos los ejemplos son documentos oficiales. No se atribuye al licitador una resolución judicial ni al contrato un resultado de ejecución.

| Órgano | Referencia | Página | Primer punto |
|---|---|---:|---|
| Aragón | 133/2026 | 25 | Desestima |
| Galicia | 240/2026 | 17 | Desestima |
| Madrid | 645/2026 | 14 | Desestima |
| Andalucía | 106/2026 | 14 | Desestima |
| Castilla y León | 249/2025 | 12 | Desestima |
| Navarra | 134/2026 | 26 | Desestima |
| Cataluña | 508/2025 | 13 | Inadmite |
| Canarias | 366/2025 | 4 | Inadmite |
| Extremadura | 106/2025 | 16 | Estima |
| Euskadi | 001/2024 | 3 | Declara concluso el procedimiento |

Las rectificaciones andaluzas 6/2026 (p. 7), 8/2026 y 9/2026 (p. 4) deniegan aclaraciones relativas a las resoluciones 349, 375 y 377 de 2026 respectivamente. Los originales no estaban en el índice del ensayo. La prueba acredita las decisiones de aclaración, sin reconstruir el fallo anterior. La estimación parcial y la orden positiva de rectificar un error material solo se comprobaron con ejemplos sintéticos.

## Qué impide cerrar la fase 3

1. **Acceso y continuidad.** En Baleares el HTML inicial carga una aplicación. El PDF se obtiene mediante un botón. En el TACRC falta validar la asociación del resultado renderizado con el original. Mantener revisión humana mientras falte un mecanismo oficial reproducible. Una ficha o una página histórica descubierta no acredita todos los años ni la continuidad de la serie.
2. **Heterogeneidad.** Un formato comprobado por órgano deja fuera cambios de plantilla, otros idiomas, escaneos, listados ambiguos, fallos compuestos y anexos. No hay un denominador de todos los documentos expuestos que permita medir sensibilidad. Medir por órgano, año y formato sobre una muestra prefijada, con negativos y errores contabilizados.
3. **Rectificaciones.** Falta reconciliar una corrección positiva real con el original y con el párrafo efectivamente afectado. Separar modificaciones de un informe, de la resolución parlamentaria que lo trata y de actos de contratación. Los boletines heterogéneos no se procesan de forma general. Una petición denegada no genera una nueva versión del fallo.
4. **Operación.** Las incorporaciones son explícitas, por lotes. La prueba de reutilización no acredita frescura. Faltan ensayos de actualización, recuperación y cambios de versión por fuente y una política de retención para las capturas antes de automatizar la explotación. Conservar la última versión válida ante revisiones incoherentes.
5. **Otras materias.** La matriz priorizada incluye cortes presupuestarios, convenios catalanes, fichas INVENTE y registros locales CONPREL y BDGEL. Persisten límites de periodos, detalle local y evolución histórica de identidades. No hay evidencia de un censo estatal multisectorial. Revisar cada fuente según los criterios del [plan](plan-fuentes-oficiales.md).

## Cierre posterior

La fase 4 exige un cruce reproducible entre fuentes por identidad y periodo con un ejemplo de enlace rechazado, discordancias y denominadores. La fase 5 exige tres encargos ciegos de Journalist-Agent, incluido uno sin información suficiente, midiendo fuentes oficiales, citas, coste y latencia. Estas pruebas no se han realizado para este nuevo catálogo. La integración de código y el despliegue se autorizan por separado.

## Actualización posterior a #76 · Baleares y TACRC

La [adquisición acotada](actualizacion-documental.md#adquisición-balear-y-estatal-desde-una-referencia) amplía la verificación anterior. Los 12 órganos del adaptador OCEX y los 11 tribunales del catálogo tienen ahora al menos una plantilla de admisión comprobada. Es una cuenta de adaptadores, no de cobertura territorial, anual ni de expedientes.

| Referencia oficial | Lectura contrastada por MCP | Preparación |
|---|---|---|
| [Baleares 254/2025](https://www.sindicaturaib.org/transparencia/informes?search=6371) | Pollença, ejercicio 2023, p. 1 | CLI en directo, selector catalán |
| [Baleares 255/2025](https://www.sindicaturaib.org/transparencia/informes?search=6375) | Andratx, ejercicio 2023, p. 1 | Descarga en navegador temporal y reproducción local |
| [Baleares 256/2025](https://www.sindicaturaib.org/transparencia/informes?search=6385) | Estabilización, periodo 2022–2024, p. 1 | Reproducción de la ficha y PDF oficiales obtenidos en el ensayo |
| [TACRC 1082/2025](https://www.hacienda.gob.es/tacrc/resoluciones/a%C3%B1o%202025/recurso%200928-2025%20%28res%201082%29%2017-07-2025.pdf#page=9) | 928/2025, 17/07/2025, estima, p. 9 | CLI en directo |
| [TACRC 1032/2025](https://www.hacienda.gob.es/tacrc/resoluciones/a%C3%B1o%202025/recurso%200666-2025%20%28res%201032%29%2010-07-2025.pdf#page=19) | 666/2025, 10/07/2025, estima, p. 19 | Descarga oficial y reproducción local |
| [TACRC 177/2025](https://www.hacienda.gob.es/TACRC/Resoluciones/A%C3%B1o%202025/Recurso%201660-2024%20MU%20102-2024%20%28Res%20177%29%2007-02-2025.pdf#page=32) | 1660/2024, 07/02/2025, estima parcialmente, p. 32 | Descarga oficial y reproducción local |

En segunda pasada se reutilizaron los seis originales sin abrir el navegador, descargar ni extraer texto. Se probaron también filtros sin coincidencia en la muestra. Quedan pendientes la obtención de resultados del buscador estatal tras la verificación interactiva, contrastar variantes de otras épocas, la conciliación de fechas contradictorias, las revisiones por cambio de contenido y los criterios generales de cierre de fase. Los enlaces estatales proceden de una búsqueda web puntual restringida a originales de Hacienda. No se ha comprobado una página real de resultados del buscador estatal.

Véase la [validación histórica de los 25 organismos](validacion-historica.md) con los criterios de selección, resultados por fuente y límites.
