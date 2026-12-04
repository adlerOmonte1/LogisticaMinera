"""Lista las rutas de la API con su método, la clase de permiso y los roles que la admiten.

Se ejecuta dentro del contenedor del backend, que es donde Django se configura:

    docker compose exec -T backend python manage.py shell < scripts/pruebas/inventario_rutas.py

Escribe un JSON por la salida estándar. Los roles salen del atributo `roles` de cada
clase de permiso de apps/accounts/permissions.py; no se escriben a mano.
"""

import json

from django.urls import get_resolver
from django.urls.resolvers import URLPattern, URLResolver
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.test import APIRequestFactory

METODOS = ["get", "post", "patch", "put", "delete"]
fabrica = APIRequestFactory()


def recorrer(patrones, prefijo=""):
    for p in patrones:
        if isinstance(p, URLResolver):
            yield from recorrer(p.url_patterns, prefijo + str(p.pattern))
        elif isinstance(p, URLPattern):
            yield prefijo + str(p.pattern), p


def roles_de(permisos):
    nombres, roles = [], set()
    for perm in permisos:
        nombres.append(type(perm).__name__)
        if isinstance(perm, AllowAny):
            roles.add("PUBLICO")
        elif hasattr(perm, "roles") and perm.roles:
            roles.update(str(r) for r in perm.roles)
        elif isinstance(perm, IsAuthenticated):
            roles.add("AUTENTICADO")
    if len(roles) > 1:
        roles.discard("AUTENTICADO")  # el rol concreto ya exige sesión
    return nombres, sorted(roles)


filas = []
for ruta, patron in recorrer(get_resolver().url_patterns):
    if not ruta.startswith("api/v1/"):
        continue
    callback = patron.callback
    clase = getattr(callback, "cls", None)
    if clase is None:
        continue
    acciones = getattr(callback, "actions", None)  # ViewSet: {"get": "list", ...}
    if "<drf_format_suffix" in ruta or "(?P<format>" in ruta:
        continue  # variantes con sufijo de formato: misma vista, misma regla
    permitidos = getattr(clase, "http_method_names", METODOS)
    for metodo in METODOS:
        if metodo not in permitidos:
            continue  # la vista lo excluye: responde 405
        if acciones is not None:
            if metodo not in acciones:
                continue
            accion = acciones[metodo]
        else:
            if not hasattr(clase, metodo):
                continue
            accion = metodo
        vista = clase()
        vista.action = accion
        vista.request = fabrica.generic(metodo.upper(), "/")
        vista.kwargs = {}
        vista.format_kwarg = None
        try:
            permisos = vista.get_permissions()
        except Exception as exc:  # noqa: BLE001 - se informa y se sigue
            filas.append({"ruta": "/" + ruta, "metodo": metodo.upper(), "error": str(exc)})
            continue
        nombres, roles = roles_de(permisos)
        filas.append({
            "ruta": "/" + ruta.replace("^", "").replace("$", "").replace("(?P<pk>[/.]+)", "<pk>").replace(r"(?P<pk>\d+)", "<pk>").replace(r"(?P<id_tipo>\d+)", "<id_tipo>").replace(r"(?P<id_ingreso>\d+)", "<id_ingreso>"),
            "metodo": metodo.upper(),
            "vista": f"{clase.__module__}.{clase.__name__}",
            "accion": accion,
            "permisos": nombres,
            "roles": roles,
        })

print(json.dumps(filas, ensure_ascii=False, indent=1))
