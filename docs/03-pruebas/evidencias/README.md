# Evidencias de prueba

Cada subcarpeta guarda un tipo de evidencia, con la fecha de ejecución (`AAAA-MM-DD`) al inicio del
nombre del archivo. Los scripts que las producen están en `scripts/pruebas/`; ninguna evidencia se
escribe a mano.

| Carpeta | Contenido | Se produce con |
|---|---|---|
| `casos-de-prueba/` | Un JSON por caso CP01 a CP12 (cada petición y su respuesta), el consolidado de Excel del CP09 y el resumen | `python scripts/pruebas/ejecutar_casos.py --fecha AAAA-MM-DD` |
| `regresion/` | Un JSON por punto R01 a R16 del juego de regresión (`PLAN_DE_TRABAJO.md` §6.5) y el resumen | `python scripts/pruebas/ejecutar_regresion.py --fecha AAAA-MM-DD --proyecto lmlimpio` |
| `casos-por-criterio/` | Criterio de aceptación contra la prueba automatizada que lo verifica, y los criterios de interfaz que se ejecutan a mano | `python scripts/pruebas/mapear_pruebas.py <junit.xml>` |
| `suites-automatizadas/` | Salida de pytest (texto y JUnit), de Karma y de Newman | `pytest`, `npm run test:ci` en el frontend, `newman run` |
| `verificaciones-tecnicas/` | Calidad estática, migraciones, esquema OpenAPI, rutas con permisos y trazabilidad estricta | Comandos de `validacion_tecnica_comandos.txt` y `scripts/pruebas/inventario_rutas.py` |
| `defectos/` | Salidas y capturas que sustentan cada defecto de `../registro_defectos.md` | Manual, a partir del defecto |
| `capturas-interfaz/` | Capturas de los pasos que solo se ejecutan en la interfaz | Manual |
| `F0` a `F7`, `validacion_integral/` | Evidencia de las puertas de supervisión por fase y de la validación integral | Ver `../bitacora_puertas.md` |

## Reproducir en otro equipo

1. Levantar el backend con Docker Compose y una base recién migrada con `cargar_datos_prueba`.
2. Ejecutar los scripts de la tabla desde la raíz del repositorio. Las credenciales se leen del
   entorno de Postman con las cuentas de prueba; no se escriben en ninguna evidencia.
3. Comparar con las evidencias de esta carpeta: los resultados deben coincidir salvo los marcados en
   `../registro_defectos.md`.

El JSON `regresion/…_R16.json` conserva las rutas absolutas del equipo donde se corrió el respaldo y la
restauración; es un dato de la ejecución original, no una ruta del repositorio.
