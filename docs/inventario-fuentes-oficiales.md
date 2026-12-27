# Inventario nacional de fuentes oficiales · primera pasada

27/12/2026 · base a5b9fab · [Plan y criterios de aceptación](plan-fuentes-oficiales.md)

Sonda de lectura desde Matón. Para cada entrada se leyó hasta 95 000 bytes por petición inicial, siguiendo redirecciones. Portal significa título pertinente comprobado. HTTP 200 solo confirma respuesta. Metadatos indica un resultado de catálogo inspeccionado. Cabecera añade lectura de los primeros 500 bytes de una distribución CSV. Los estados de error describen esta ruta en esta fecha. Todos los periodos sin verificar quedan como desconocidos. Las prioridades pendientes son hipótesis de trabajo.

| Administración o entrada | Comprobación | Alcance o siguiente verificación |
|---|---|---|
| [Estado](https://datos.gob.es/es/catalogo) | HTTP 502 | Federación de catálogos. Verificar por separado la API de datos.gob.es y el editor original. |
| [Andalucía](https://www.juntadeandalucia.es/datosabiertos/portal/) | Portal | Contratos menores y ejecución. Contrastar con PLACSP. |
| [Aragón](https://opendata.aragon.es/) | Portal | Subvenciones y convenios. Contrastar con BDNS. |
| [Asturias](https://transparencia.asturias.es/) | Portal | Transparencia. Localizar exportación de contratos y encargos. |
| [Baleares](https://catalegdades.caib.es/) | Portal | Catálogo redirigido. Comprobar editor y acceso público estable. |
| [Canarias](https://datos.canarias.es/catalogos/general/) | Cabecera | Presupuesto 2023. No equiparar importe a pago. |
| [Cantabria](https://transparencia.cantabria.es/contratacion-publica) | Portal | Contratación pública. Revisar ejecución y modificados. |
| [Castilla y León](https://datosabiertos.jcyl.es/) | Portal | Publicidad ya adaptada. Revisar convenios y liquidaciones. |
| [Castilla La Mancha](https://datosabiertos.castillalamancha.es/catalogo-de-datos) | Portal | Estadística educativa enlazada. Revisar ejecución presupuestaria y convenios. |
| [Cataluña](https://analisi.transparenciacatalunya.cat/) | HTTP 200 | Comprobar catálogo dinámico. Reutilizar ejecución y publicidad ya documentadas. |
| [Comunitat Valenciana](https://dadesobertes.gva.es/es/) | Cabecera | Convenios 2018. Verificar años disponibles y revisiones. |
| [Extremadura](https://www.juntaex.es/transparencia/convenios-de-colaboracion/buscador-de-convenios) | Portal | Buscador de convenios. Confirmar exportación y referencia individual. |
| [Galicia](https://abertos.xunta.gal/) | Portal | Verificar contratos y cuentas por entidad. |
| [Madrid](https://datos.comunidad.madrid/catalogo/) | Metadatos | Comunidad. Descartar convenios colectivos para consultas de colaboración. El adaptador publicitario es municipal. |
| [Murcia](https://datosabiertos.regiondemurcia.es/) | Portal | Separar editores regionales y locales. |
| [Navarra](https://datosabiertos.navarra.es/es/) | Cabecera | Gastos 2026. Confirmar corte temporal y jerarquía de partidas. |
| [Euskadi](https://opendata.euskadi.eus/) | Portal | Publicidad ya adaptada. Separar Gobierno, diputaciones forales y municipios. |
| [La Rioja](https://www.larioja.org/dato-abierto/es) | HTTP 403 | Revisar catálogo federado y acceso documentado. Sin eludir restricciones. |
| [Ceuta](https://www.ceuta.es/ceuta/transparencia) | Portal | Transparencia. Comprobar contratación y convenios de la ciudad. |
| [Melilla](https://sede.melilla.es/melillaPortal/transparencia/se_contenedor2.jsp?codMenu=306&codMenuPN=21&codResi=1&language=es&layout=se_contenedor2.jsp&seccion=se_seccion_menus.jsp) | Portal | Contratos, subvenciones y convenios. Validar granularidad. |
| [IGAE](https://www.igae.pap.hacienda.gob.es/) | Portal | Cuentas y ejecución. Identificar serie comparable por subsector. |
| [Tribunal](https://www.tcu.es/) | Portal | Fiscalización. Separar periodo auditado y aprobación del informe. |
| [INE](https://www.ine.es/dyngs/DAB/index.htm?cid=1099) | Portal | Documentación API JSON. Validar tablas, unidades y rupturas de series. |
| [Rendicion](https://www.rendiciondecuentas.es/) | Error de redirección | Cuentas locales. Validar ruta oficial antes de automatizar. |
| [Convenios](https://transparencia.gob.es/) | Portal | Transparencia estatal. Comprobar acceso a convenios y encargos. |

## Muestras reproducibles

En cada enlace de búsqueda se pidió una ficha. El orden del buscador puede variar. Conservar el identificador de conjunto y el recurso exacto. Los identificadores de licencia son los declarados en la ficha y falta revisar sus condiciones antes de archivar o redistribuir.

- [Navarra](https://datosabiertos.navarra.es/api/3/action/package_search?q=presupuestos&rows=1) · presupuestos-generales-de-navarra · CC-BY-4.0 · [CSV 2026](https://datosabiertos.navarra.es/dataset/fa298df9-0300-4ab4-8389-8a699cace2be/resource/2854dc94-aa45-4ba9-91e8-95d9f27a83b1/download/g_gastos2026.csv). La cabecera distingue partida, crédito inicial y definitivo, obligaciones reconocidas netas, porcentaje y pagos. Sin prueba de beneficiario individual.
- [Canarias](https://datos.canarias.es/catalogos/general/api/3/action/package_search?q=presupuestos&rows=1) · presupuestos-de-la-comunidad-autonoma-de-canarias-2023 · gobcan-aviso-legal · [CSV consolidado](https://datos.canarias.es/catalogos/general/dataset/ae28e421-2891-4f3f-9665-ac8a8aae745d/resource/76864bde-14a2-40f6-9932-9d2b2e530fd8/download/presupuesto-2023-consolidado.csv). Sección, programa, capítulo, subconcepto, proyecto, isla e importe. La cabecera carece de campo de pagos.
- [Generalitat Valenciana](https://dadesobertes.gva.es/api/3/action/package_search?q=convenios&rows=1) · gob-convenios-2018 · cc-by · [CSV 2018](https://dadesobertes.gva.es/dataset/112e16c3-38cb-4709-b6e4-9db924f7ec02/resource/70bd7608-5812-4229-af77-574632ffea35/download/convenios-subscritos-por-la-gva_2018.csv). Ejercicio, código de convenio, tipo de entidad, órgano, indicador de actividad, descripción y fecha de firma. Revisar clave compuesta y correcciones.
- [Comunidad de Madrid](https://datos.comunidad.madrid/catalogo/api/3/action/package_search?q=convenios&rows=1) · convenios_colectivos_por_actividad. Control negativo de pertinencia temática. Una búsqueda por palabras no acredita que el recurso responda a la pregunta.
- [Ficha educativa de Castilla-La Mancha](https://datosabiertos.castillalamancha.es/conjunto-datos/estadistica-educativa-de-las-ensenanzas-no-universitarias-en-castilla-la-mancha) y [curso 2022/23](https://educacion.castillalamancha.es/educacion/estadistica-educativa/estadistica-20222023). Control previo de catálogo que enlaza a otra web oficial. Separar centro y alumnado, documento con imágenes y tabla legible.

No se validaron filas completas, periodicidad, vigencia de las series ni exhaustividad nacional en esta pasada. No se cargaron datos. Próxima entrega de fase 1: completar la matriz temática del plan, empezando por las cuentas estatales y las tres distribuciones anteriores.
