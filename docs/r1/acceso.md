# R1 · Acceso desde el catálogo hasta la mesa

> Corte anterior. Véase la [revisión posterior por distribución](adquisicion.md) para el estado vigente de R1.

Ensayo del 29/12/2026 en Chiqui. MCP sobre 98907a4 y [Agent b080d92](https://github.com/sudebaker/journalist-agent/tree/b080d92). [Continuar en Matón](maton.md).

**La sesión local con el perfil osint-es no puede iniciar la ruta oficial de la mesa.** Entre las [19 herramientas anunciadas](historicos.md) falta official_sources, que [Agent comprueba antes de consultar](https://github.com/sudebaker/journalist-agent/blob/b080d92/internal/desk/official.go). La sesión de Matón podría tener otra configuración. Verificar su listado antes de proponer cambios.

| Capa | Resultado en Chiqui | Límite |
|---|---|---|
| MCP en bucle local | 7 pruebas superadas. Con perfil restringido se rechazan las seis consultas documentales. Con permisos y archivos ausentes las seis devuelven unavailable. | Queda pendiente el ensayo conjunto sobre seis archivos reales. |
| Mesa de Agent | 27 pruebas Go superadas sobre selección de fuente, permiso, paginación, localizadores, continuidad y límites de la consulta. | Ensayos de la lógica del servidor con respuestas controladas. |
| Interfaz | 41 pruebas Vitest en 10 archivos. Se comprueban avisos de cobertura, citas, consultas rechazadas, fallos documentales y selección de paquetes. | Renderizado y lógica de componentes, sin sesión interactiva del periodista. |
| Recogida en Matón | 2 pruebas de regresión superadas. Ensayo adicional con PostgreSQL 16 desechable y lector limitado a SELECT, cinco planes y una cola sintética. | Sin originales del piloto. Se comprobó conservación de archivos y resultados independientes ante un lector ausente. |

El MCP aislado también comprobó catálogo CSV y JSON, descarte temático, paginación y consultas sintéticas de convenios, INVENTE, cuentas locales y fiscalización. En el ensayo restringido el catálogo estaba autorizado. Es un caso distinto de la sesión local osint-es. Las pruebas se ejecutaron por separado y no demuestran que la interfaz real pueda consultar los índices de Matón.

## Reproducción

En Journalist-MCP, con el entorno temporal de [la auditoría](README.md) y sin CHECK_DOCUMENT_ARCHIVES, la única omisión prevista es test_local_documents.

```bash
python3 -m pytest -q -rs tests/tools/test_r1_maton.py tests/tools/test_official_sources_mcp.py tests/tools/test_document_availability.py
```

En la raíz de la copia de Journalist-Agent. Se usó Go 1.27.5, Node 20.20.2 y Vitest 2.1.9. npm 12 avisó de que esa versión de Node queda fuera de su intervalo admitido. Los diez archivos de pruebas terminaron correctamente.

```bash
go test -count=1 -v ./internal/desk -run '^Test(Official|EntityEvidence|MissingReport|WebAfterOfficial|ReservationFailure|Document|LocalAccount|YearAndRegistry|BudgetLocator|Regional|DirectoryEvidence|SeparateYear|InteractiveCard|IssuerChain)'
cd frontend-react
npm ci --no-audit --no-fund --ignore-scripts
npm test -- src/explore src/pages/TaskSources.test.tsx src/pages/WebResearch.test.tsx --maxWorkers=2 --minWorkers=1
```
