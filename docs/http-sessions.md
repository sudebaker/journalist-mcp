# Identificación HTTP de las adquisiciones

El catálogo cerrado de seis valores de User-Agent está en `tools/common/user_agent.py`. Se reutilizan los perfiles que ya tenía el scraper. La selección es interna. No existe parámetro MCP, opción de operador ni variable de entorno para escoger un perfil.

Cada proceso baraja el catálogo al arrancar. Las nuevas sesiones del cliente común y del archivo BORME recorren esa secuencia. La sesión mantiene el valor durante páginas, redirecciones permitidas y reintentos. Un proceso independiente puede coincidir con el anterior. No hay estado compartido en disco ni asociación con el usuario o con la conversación.

Los operadores que realizan descargas sueltas en una ejecución usan un perfil por proceso. Por ejemplo, las actas PDF heredan ese valor del operador aunque su descarga se aísle en un subproceso. Una consulta que solo lee PostgreSQL o archivos locales no contacta con la fuente.

No se rota al recibir errores ni se cambian las restricciones de acceso, los plazos, los límites de frecuencia o la validación de redirecciones. Las consultas que antes omitían la caché por cabeceras explícitas conservan esa decisión. El cliente común continúa descartando respuestas con Vary para la caché compartida.

La cabecera no garantiza anonimato ni cambia la IP. Un navegador o servicio externo controla sus propias peticiones. El transporte MCP, la autenticación y los clientes internos independientes como Transcriptor quedan fuera de esta política.
