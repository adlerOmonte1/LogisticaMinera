# Registro de defectos

**Documento:** artefacto de PLAN-01 §11, con el formato de §7.2 y la severidad de §7.1
**Estado:** Vigente · actualizado el 03/12/2026
**Evidencia:** `docs/03-pruebas/evidencias/`

Cada defecto tiene evidencia: el commit que lo corrige o lo contiene, la salida de una prueba o una
ejecución registrada en `docs/03-pruebas/evidencias/`. DEF-001 a DEF-010 se registraron durante la
construcción del backend (`docs/03-pruebas/evidencias/validacion_integral/informe.md` §4);
DEF-011 a DEF-014 salieron de las corridas del 26 y 27/11/2026 y DEF-015 de la repetición de las
pruebas del frontend el 03/12/2026. Ningún defecto toca las marcas de tiempo, el código único ni la separación entre el valor
reconocido y el confirmado, de modo que ninguno es crítico por definición.

## Tabla general

| ID | Módulo | Historia | Descripción | Severidad | Estado | Commit |
|---|---|---|---|---|---|---|
| DEF-001 | M02 | — | La migración 0003 de catálogo se aplicaba antes de la tabla de ingresos a la que apunta | Alta | Cerrado | `9e5c600` |
| DEF-002 | Transversal | — | Las URL de Postman sin barra final daban error 500 por `APPEND_SLASH` | Media | Cerrado | `f338b6a` |
| DEF-003 | Transversal | — | `reporte_trazabilidad.py` contaba pruebas de los entornos virtuales | Baja | Cerrado | `f338b6a` |
| DEF-004 | M01 | HU-M01-01 | La sesión expirada no se detectaba porque SimpleJWT devolvía el mensaje traducido | Alta | Cerrado | `04b2537` |
| DEF-005 | M01 | HU-M01-01 | La prueba de Postman del bloqueo fallaba por enviar los intentos en paralelo | Media | Cerrado | `c1240c6` |
| DEF-006 | Transversal | — | En el contenedor, pytest tomaba `config.settings.development` en lugar de la configuración de pruebas | Media | Cerrado | `3653a66` |
| DEF-007 | Transversal | — | `validar_docs.py` fallaba en el CI por enlaces a `.DS_Store` en el índice | Media | Cerrado | `3845675` |
| DEF-008 | Transversal | — | La rama `feature/M03-ingresos` conserva commits del alcance anterior | Baja | Abierto | — |
| DEF-009 | M06, M07, M08 | — | Trece vistas sin respuesta declarada producían errores en el esquema OpenAPI | Baja | Cerrado | `1cefc08`, `11aaa8e` |
| DEF-010 | M03, M07 | — | Dos pruebas abrían la imagen del ticket sin cerrarla (`ResourceWarning`) | Baja | Cerrado | `3653a66` |
| DEF-011 | M04 | HU-M04-01 | La primera lectura del ticket tras arrancar el backend tarda más de 10 s | Media | Abierto | — |
| DEF-012 | M01 | — | El procedimiento de Postman para repetir los datos desde cero falla tras `flush` | Baja | Abierto | — |
| DEF-013 | M09 | HU-M09-03 | La auditoría no encuentra los eventos de un lote por su código | Media | Abierto | — |
| DEF-014 | M04 | HU-M04-01 | La petición de Postman del ticket legible pasa aunque el ticket no se lea | Baja | Abierto | — |
| DEF-015 | M07 | HU-M07-03 | La prueba del resumen del calendario da por hecho un mes de 30 días y falla en los meses de 31 | Baja | Abierto | — |

## Fichas

### DEF-001 — Orden de la migración del catálogo

| Campo | Valor |
|---|---|
| Historia y criterio | Ninguna: instalación de la base de datos |
| Módulo | M02 |
| Entorno y versión | Desarrollo, 24/10/2026, rama `chore/F0-preparacion-backend` |
| Precondición | Base de datos vacía |
| Pasos | 1. `python manage.py migrate` sobre una base nueva |
| Resultado esperado | Las migraciones se aplican sin error en una instalación desde cero |
| Resultado obtenido | La migración `catalogo 0003` se aplicaba antes que `ingresos 0001` y fallaba la clave foránea |
| Severidad | Alta: impedía instalar el sistema y no había forma manual de sortearlo |
| Causa | Faltaba la dependencia explícita entre las dos migraciones |
| Corrección | Dependencia `("ingresos", "0001_initial")` en `backend/apps/catalogo/migrations/0003_producto_a_tipo_mineral.py`, commit `9e5c600` |
| Prueba añadida | Instalación desde cero en el CI (`makemigrations --check` y `migrate` sobre PostgreSQL 16) |
| Estado | Cerrado |
| Fecha de detección | 24/10/2026 |
| Fecha de verificación | 26/11/2026: 46 migraciones aplicadas sobre base vacía; repetido el 03/12/2026: 46 aplicadas y 0 pendientes (`docs/03-pruebas/evidencias/verificaciones-tecnicas/2026-12-03_migraciones_aplicadas.txt`) |
| Evidencia | `docs/03-pruebas/evidencias/suites-automatizadas/2026-11-26_suite_pytest_entorno_limpio.txt` |

### DEF-004 — Sesión expirada no detectada

| Campo | Valor |
|---|---|
| Historia y criterio | HU-M01-01 / CA06 |
| Módulo | M01 |
| Entorno y versión | Desarrollo, 25/10/2026, rama `feature/M01-autenticacion` |
| Precondición | Usuario con sesión iniciada y token de acceso vencido |
| Pasos | 1. Iniciar sesión. 2. Dejar vencer el token. 3. Pedir cualquier operación |
| Resultado esperado | "Dado que la sesión supera el tiempo de inactividad configurado, cuando el usuario realiza una acción, entonces el sistema la cierra y muestra "Su sesión ha expirado. Ingrese nuevamente"." |
| Resultado obtenido | La respuesta no se reconocía como sesión expirada: SimpleJWT entregaba su mensaje traducido y la comparación literal no coincidía |
| Severidad | Alta: el criterio no se cumplía y el usuario no tenía forma de saber que debía ingresar de nuevo |
| Causa | Comparación con el texto en inglés del mensaje de SimpleJWT |
| Corrección | Se compara la raíz «expir» del mensaje (`backend/apps/accounts/autenticacion.py:40`), commit `04b2537` |
| Prueba añadida | `test_hu_m01_01_ca06_sesion_expirada` (`backend/apps/accounts/tests/test_autenticacion.py:69`) |
| Estado | Cerrado |
| Fecha de detección | 25/10/2026 |
| Fecha de verificación | 26/11/2026: la prueba pasa en la suite de 562 pruebas |
| Evidencia | `docs/03-pruebas/evidencias/suites-automatizadas/2026-11-26_suite_pytest_junit.xml` |

### DEF-011 — Primera lectura del ticket por encima del tiempo de espera

| Campo | Valor |
|---|---|
| Historia y criterio | HU-M04-01 / RNF-M04-01 y RNF-M04-02 |
| Módulo | M04 |
| Entorno y versión | Desarrollo, Docker Compose, commit `4ea05a1`, motor `trocr-ticket` v1-35598224867a |
| Precondición | Backend recién iniciado; `RECONOCEDOR_ACTIVO=trocr` |
| Pasos | 1. Iniciar el backend. 2. Enviar la primera imagen a `POST /api/v1/ingresos/borradores/`. 3. Enviar una segunda imagen |
| Resultado esperado | RNF-M04-01: "El reconocimiento de un ticket devuelve resultado en menos de 5 segundos con una imagen de hasta 5 MB". RNF-M04-02: "Si el motor no responde en 10 segundos, el sistema cancela la espera y ofrece el registro manual" |
| Resultado obtenido | La primera petición tardó 11 567 ms en la corrida de Newman del 26/11/2026 y 9 510 ms en una repetición manual; la segunda, entre 106 y 118 ms |
| Severidad | Media: el registro termina y la persona puede seguir a mano, pero el primer usuario del día espera más de lo que fijan los RNF |
| Causa | `obtener_reconocedor()` (`backend/apps/reconocimiento/motores/__init__.py`) carga el modelo en la primera petición, fuera del plazo de `RECONOCIMIENTO_TIEMPO_ESPERA_S`, que solo cubre la lectura (`backend/apps/reconocimiento/services/__init__.py:40`) |
| Corrección | Propuesta, sin aplicar: precargar el motor al iniciar el proceso, en un hilo, para que la primera petición no espere la carga. Ver el diff de abajo |
| Prueba añadida | Propuesta: `test_rnf_m04_01_el_motor_se_precarga_al_iniciar`, con un motor doble que registra la llamada |
| Estado | Abierto |
| Fecha de detección | 26/11/2026 |
| Fecha de verificación | — |
| Evidencia | `docs/03-pruebas/evidencias/suites-automatizadas/2026-11-26_newman_F0_F7.json` (sección `fallos`) |

```diff
--- a/backend/apps/reconocimiento/apps.py
+++ b/backend/apps/reconocimiento/apps.py
@@
     def ready(self):
         from apps.reconocimiento import checks  # noqa: F401, PLC0415 — registra las verificaciones
+        from django.conf import settings  # noqa: PLC0415
+
+        if getattr(settings, "RECONOCIMIENTO_PRECARGAR", False):
+            import threading  # noqa: PLC0415
+
+            from apps.reconocimiento.motores import obtener_reconocedor  # noqa: PLC0415
+
+            threading.Thread(target=obtener_reconocedor, daemon=True, name="precarga-motor").start()
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@
 RECONOCIMIENTO_TIEMPO_ESPERA_S = env.int("RECONOCIMIENTO_TIEMPO_ESPERA_S", default=10)
+RECONOCIMIENTO_PRECARGAR = env.bool("RECONOCIMIENTO_PRECARGAR", default=True)
--- a/backend/config/settings/test.py
+++ b/backend/config/settings/test.py
@@
 RECONOCEDOR_ACTIVO = "determinista"
+RECONOCIMIENTO_PRECARGAR = False
```

### DEF-012 — Repetición de los datos de prueba tras `flush`

| Campo | Valor |
|---|---|
| Historia y criterio | Ninguna: preparación del entorno de pruebas (`postman/README.md`) |
| Módulo | M01 |
| Entorno y versión | Desarrollo, Docker Compose, commit `4ea05a1` |
| Precondición | Base migrada con datos |
| Pasos | 1. `docker compose exec backend python manage.py flush --no-input`. 2. `docker compose exec backend python manage.py cargar_datos_prueba` |
| Resultado esperado | El procedimiento de `postman/README.md` deja la base lista para repetir la colección desde cero |
| Resultado obtenido | `cargar_datos_prueba` termina con `Rol.DoesNotExist`; la tabla `rol` queda con 0 filas |
| Severidad | Baja: afecta solo al entorno de pruebas y se sortea borrando el volumen y migrando de nuevo |
| Causa | Los roles los crea la migración de datos `accounts/0002_roles_iniciales`; `flush` los borra y la carga los busca con `Rol.objects.get` |
| Corrección | Propuesta, sin aplicar: crear los tres roles con `get_or_create` al inicio de la carga |
| Prueba añadida | Propuesta: `test_cargar_datos_prueba_recrea_los_roles_tras_flush` |
| Estado | Abierto |
| Fecha de detección | 26/11/2026 |
| Fecha de verificación | — |
| Evidencia | `docs/03-pruebas/evidencias/defectos/2026-11-26_flush_y_carga_datos_prueba_falla.txt` |

```diff
--- a/backend/apps/accounts/management/commands/cargar_datos_prueba.py
+++ b/backend/apps/accounts/management/commands/cargar_datos_prueba.py
@@
         with transaction.atomic():
+            for nombre in ("ADMINISTRADOR", "ADMINISTRATIVO", "SUPERVISOR"):
+                Rol.objects.get_or_create(nombre=nombre)  # flush borra los de la migración 0002
             for username, nombres, apellidos, rol in USUARIOS_PRUEBA:
```

### DEF-013 — Búsqueda de la auditoría por el código del lote

| Campo | Valor |
|---|---|
| Historia y criterio | HU-M09-03 / CA02 |
| Módulo | M09 |
| Entorno y versión | Desarrollo, Docker Compose, commit `4ea05a1` |
| Precondición | Lote LOT-2026-00001 abierto, con ingresos asignados, recorrido completo y cerrado (7 eventos) |
| Pasos | 1. Como Administrador, `GET /api/v1/auditoria/?texto=LOT-2026-00001` |
| Resultado esperado | "Dado que el administrador combina filtros de usuario, acción y referencia, cuando los aplica, entonces el sistema muestra solo los eventos que cumplen todos ellos." |
| Resultado obtenido | Devuelve 1 evento, la apertura, porque es el único que guarda el código en sus valores. Los otros 6 eventos del lote salen con `referencia: null` |
| Severidad | Media: el filtro funciona para ingresos, vehículos, minerales, transportistas y usuarios; para lotes se sortea filtrando por la entidad «Lote» |
| Causa | `_por_referencia` y `referencias` (`backend/apps/auditoria/repositories/__init__.py`) no incluyen la entidad `Lote` |
| Corrección | Propuesta, sin aplicar: agregar `LoteProceso` y su campo `codigo` a las dos tablas de referencias |
| Prueba añadida | Propuesta: `test_hu_m09_03_ca02_filtro_por_codigo_de_lote` |
| Estado | Abierto |
| Fecha de detección | 26/11/2026 |
| Fecha de verificación | — |
| Evidencia | `docs/03-pruebas/evidencias/casos-de-prueba/2026-11-26_resumen_casos.json` (`observaciones`) y `casos/2026-11-26_CP12.json` |

```diff
--- a/backend/apps/auditoria/repositories/__init__.py
+++ b/backend/apps/auditoria/repositories/__init__.py
@@ def _por_referencia(texto: str) -> Q:
         "Usuario": Usuario.objects.filter(username__icontains=texto),
+        "Lote": LoteProceso.objects.filter(codigo__icontains=texto),
@@ def referencias(eventos) -> dict[tuple[str, int], str]:
         "Usuario": (Usuario, "username"),
+        "Lote": (LoteProceso, "codigo"),
```

### DEF-014 — Prueba de Postman del ticket legible

| Campo | Valor |
|---|---|
| Historia y criterio | HU-M04-01 / CA01 |
| Módulo | M04 |
| Entorno y versión | Desarrollo, Newman 6.2.1, commit `4ea05a1` |
| Precondición | `RECONOCEDOR_ACTIVO=trocr` |
| Pasos | 1. Correr la carpeta F3 de la colección |
| Resultado esperado | "Dado que la imagen es legible, cuando el sistema la procesa, entonces presenta los tres campos precargados junto con su nivel de confianza." |
| Resultado obtenido | El motor no lee `postman/archivos/ticket_legible.jpg` (`exito: false`) y la petición pasa porque solo comprueba el código 200 y el tiempo |
| Severidad | Baja: es un hueco de la prueba, no del sistema |
| Causa | El ticket sintético tiene el formato impreso de la maqueta; el motor vigente se entrenó con tickets manuscritos |
| Corrección | Propuesta, sin aplicar: que la petición compruebe `reconocimiento.exito` y los tres valores, y reemplazar el ticket por uno que el motor lea, sin datos de la empresa |
| Prueba añadida | La misma petición de la colección, con las aserciones nuevas |
| Estado | Abierto |
| Fecha de detección | 26/11/2026 |
| Fecha de verificación | — |
| Evidencia | `docs/03-pruebas/evidencias/casos-de-prueba/2026-11-26_CP02.json` |

### DEF-015 — Prueba del calendario que depende del mes en curso

| Campo | Valor |
|---|---|
| Historia y criterio | HU-M07-03 |
| Módulo | M07 (frontend) |
| Entorno y versión | Desarrollo, `npm run test:ci` (Karma 6.4.4, Chrome Headless 158), frontend commit `92367bf`, 03/12/2026 |
| Precondición | La fecha del equipo cae en un mes de 31 días (diciembre de 2026) |
| Pasos | 1. Correr `npm run test:ci` en el repositorio del frontend |
| Resultado esperado | 540 de 540 pruebas aprobadas, como en la corrida del 26/11/2026 |
| Resultado obtenido | 539 aprobadas y 1 fallida: «CalendarioPage (HU-M07-03) el resumen del mes dice ingresos, toneladas, días con llegadas y los En proceso» con «Expected 'de 31 días' to be 'de 30 días'» (`consulta-pantallas.spec.ts:486`) |
| Severidad | Baja: es un hueco de la prueba, no del sistema; el calendario muestra bien los 31 días de diciembre |
| Causa | La prueba abre el calendario del mes en curso (`mesActual()` toma la fecha del equipo) y compara con el texto fijo «de 30 días»: solo pasa en los meses de 30 días, y la corrida del 26/11 fue en noviembre |
| Corrección | Propuesta, sin aplicar: fijar la fecha de la prueba (por ejemplo, con `jasmine.clock().mockDate()`) o calcular el texto esperado con los días del mes |
| Prueba añadida | La misma prueba, con la fecha fija |
| Estado | Abierto |
| Fecha de detección | 03/12/2026 |
| Fecha de verificación | — |
| Evidencia | `docs/03-pruebas/evidencias/defectos/2026-12-03_DEF-015_karma_mes_de_31_dias.png` |

## Correcciones

| Defecto | Commit | Prueba añadida | Verificación |
|---|---|---|---|
| DEF-001 | `9e5c600` | Instalación desde cero en el CI | 26/11/2026: 46 migraciones sobre base vacía |
| DEF-002 | `f338b6a` | Peticiones de la colección con barra final | 26/11/2026: 265 peticiones sin error 500 |
| DEF-003 | `f338b6a` | `reporte_trazabilidad.py --estricto` limitado a `backend/apps` | 26/11/2026: sin códigos huérfanos |
| DEF-004 | `04b2537` | `test_hu_m01_01_ca06_sesion_expirada` | 26/11/2026: aprobada |
| DEF-005 | `c1240c6` | Intentos de bloqueo encadenados en serie en la colección | 26/11/2026: carpeta F1 sin fallos |
| DEF-006 | `3653a66` | `--ds=config.settings.test` en `backend/pytest.ini` | 26/11/2026: 562 pruebas con la configuración de pruebas |
| DEF-007 | `3845675` | `validar_docs.py` en el CI | 26/11/2026: «OK: documentación coherente» |
| DEF-009 | `1cefc08`, `11aaa8e` | `spectacular --validate` | 26/11/2026: 0 errores |
| DEF-010 | `3653a66` | Cierre explícito de la imagen en `test_hu_m03_03_ca05` y `test_hu_m07_01_ca03` | 26/11/2026: suite sin `ResourceWarning` |

## Dependencias, permisos y riesgo de implementación

- **Dependencias:** PLAN-01 §7 (severidad y formato), `plan_de_pruebas.md`, las corridas de
  `docs/03-pruebas/evidencias/`.
- **Permisos:** el tester registra y cierra los defectos; el responsable técnico aprueba cada
  corrección y su prueba antes de aplicarla.
- **Consecuencia de violar una regla:** una corrección sin la prueba que habría detectado el defecto
  no se aprueba (PLAN-01 §7.2); un defecto sin evidencia no entra en el registro.
- **Riesgo de implementación:** las correcciones de DEF-011 a DEF-015 están propuestas y no
  aplicadas. Mientras sigan abiertas, la primera lectura del día puede superar el tiempo de espera y la
  búsqueda de la auditoría por código de lote devuelve solo la apertura.
