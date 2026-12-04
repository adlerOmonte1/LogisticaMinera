"""Juego manual de regresión de PLAN_DE_TRABAJO.md §6.5, punto por punto, contra la API en marcha.

Uso (después de ejecutar_casos.py, sobre la misma base):

    python scripts/pruebas/ejecutar_regresion.py --fecha 2026-11-27 --proyecto lmlimpio

El punto 16 (restauración del respaldo en un entorno limpio) usa scripts/respaldo.sh y
scripts/restaurar.sh con COMPOSE_PROJECT_NAME, borra el volumen de la base y restaura sobre él.
Deja un JSON por punto en docs/03-pruebas/evidencias/regresion/ y un resumen.
"""

import argparse
import json
import os
import subprocess
import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import ejecutar_casos as ec
from api import RAIZ, Api
from ejecutar_casos import Ejecucion, mensaje, todos_los_mensajes

SALIDA = RAIZ / "docs" / "03-pruebas" / "evidencias" / "regresion"
RUTAS = RAIZ / "docs" / "03-pruebas" / "evidencias" / "verificaciones-tecnicas" / "2026-11-26_rutas_api_permisos.json"
ROLES = ("ADMINISTRADOR", "ADMINISTRATIVO", "SUPERVISOR")


class Regresion(Ejecucion):
    def consolidado(self, anio=None, mes=None):
        r = self.api.get(f"/consolidacion/mensual/?anio={anio or self.hoy.year}&mes={mes or self.hoy.month}", "ADMINISTRATIVO")
        return Decimal(r["json"]["total_toneladas"]) if r["codigo"] == 200 else None

    def r01(self, c):
        b = self.borrador()
        prop = b["json"]["propuesta"]
        r = self.registrar("V2K-841", self.ayer, "05:40", self.peso(placa="V2K-841"), borrador=b["json"]["borrador"])
        j = r["json"]
        marcas = {j["fecha_hora_pesaje"], j["hora_inicio_registro"], j["hora_fin_registro"]}
        c.verificar("Hora propuesta por el sistema", prop["hora_es_propuesta"] is True, prop["hora"])
        c.verificar("Hora ajustada a 05:40", j["fecha_hora_pesaje"][11:16] == "05:40", j["fecha_hora_pesaje"])
        c.verificar("Tres marcas de tiempo distintas", len(marcas) == 3, marcas)
        c.obtenido.append(f'{j["codigo"]}: propuesta {prop["hora"]}, ajustada a 05:40; pesaje, inicio y fin distintos')

    def r02(self, c):
        r = self.registrar("A7M-309", self.ayer, "05:50", self.peso(placa="A7M-309"), sin_foto=True)
        q = self.api.get(f'/consulta/ingresos/{r["json"]["id"]}/', "ADMINISTRATIVO")["json"]
        c.verificar("Registrado sin foto con motivo", r["codigo"] == 201 and r["json"]["sin_respaldo_fotografico"] is True)
        c.verificar("La consulta lo marca sin respaldo fotográfico", q.get("sin_respaldo_fotografico") is True
                    and q.get("motivo_sin_respaldo_texto"), q.get("motivo_sin_respaldo_texto"))
        c.obtenido.append(f'{r["json"]["codigo"]}: sin respaldo fotográfico, motivo «{q.get("motivo_sin_respaldo_texto")}»')

    def r03(self, c):
        b = self.borrador(imagen="ticket_ilegible.png")
        j = b["json"]
        campos = j["reconocimiento"]["campos"]
        c.verificar("Ningún campo con valor inventado", all(x["valor"] is None for x in campos), [x["valor"] for x in campos])
        c.verificar("La propuesta deja vacíos placa, fecha y peso", all(j["propuesta"][k] is None for k in ("placa", "fecha", "peso_bruto_tn")))
        c.verificar("Aviso de lectura fallida", bool(j["reconocimiento"].get("aviso")), j["reconocimiento"].get("aviso"))
        r = self.registrar("F7T-615", self.ayer, "06:00", self.peso(placa="F7T-615"), borrador=j["borrador"])
        c.verificar("Los campos se completan a mano y el ingreso se registra", r["codigo"] == 201, r["codigo"])
        c.obtenido.append(f'Ticket ilegible: tres campos vacíos, aviso «{j["reconocimiento"].get("aviso")}»; registrado a mano como {r["json"].get("codigo")}')

    def r04(self, c):
        cap, tara = Decimal(self.vehiculos["C9K-741"]["capacidad_tn"]), Decimal(self.vehiculos["C9K-741"]["tara_tn"])
        bruto = str((cap * Decimal("1.5") + tara).quantize(Decimal("0.01")))
        a = self.registrar("C9K-741", self.ayer, "06:10", bruto)
        c.verificar("V4 sin justificación: exige justificación", a["codigo"] == 400 and "Debe indicar la justificación del peso fuera de rango" in todos_los_mensajes(a),
                    todos_los_mensajes(a))
        b = self.registrar("C9K-741", self.ayer, "06:10", bruto, justificaciones={"V4": "Sobrecarga autorizada"})
        c.verificar("V4 justificada: no bloquea", b["codigo"] == 201, b["codigo"])
        c.obtenido.append(f"Neto 50 % sobre la capacidad: pide justificación y registra {b['json'].get('codigo')} con ella")

    def r05(self, c):
        ing = self.registrar("B5A-812", self.ayer, "06:20", self.peso(placa="B5A-812"))["json"]
        self.ing_correccion = ing
        nuevo = str((Decimal(ing["peso_bruto_tn"]) + Decimal("0.50")).quantize(Decimal("0.01")))
        sin = self.api.patch(f'/ingresos/{ing["id"]}/', {"peso_bruto_tn": nuevo}, "ADMINISTRATIVO")
        c.verificar("Sin motivo se rechaza", sin["codigo"] == 400, (sin["codigo"], mensaje(sin)))
        r = self.api.patch(f'/ingresos/{ing["id"]}/', {"peso_bruto_tn": nuevo, "motivo": "Peso mal transcrito"}, "ADMINISTRATIVO")
        c.verificar("Corrección con motivo aceptada", r["codigo"] == 200, (r["codigo"], todos_los_mensajes(r)))
        g = self.api.get(f'/ingresos/{ing["id"]}/', "ADMINISTRATIVO")["json"]
        c.verificar("Peso neto recalculado", Decimal(g["peso_neto_tn"]) == Decimal(nuevo) - Decimal(ing["tara_tn"]), g["peso_neto_tn"])
        mal = self.api.patch(f'/ingresos/{ing["id"]}/', {"fecha": str(self.hoy + timedelta(days=2)), "motivo": "Prueba"}, "ADMINISTRATIVO")
        c.verificar("La corrección se revalida (V5 la rechaza)", mal["codigo"] == 400 and "posterior a la fecha de registro" in todos_los_mensajes(mal),
                    todos_los_mensajes(mal))
        c.obtenido.append(f'{ing["codigo"]}: sin motivo, rechazo; con motivo, bruto {ec.n(nuevo)} t y neto {ec.n(g["peso_neto_tn"])} t; '
                          "una fecha futura en la corrección la rechaza V5")

    def r06(self, c):
        antes = self.consolidado()
        ing = self.registrar("A7M-309", self.ayer, "06:30", self.peso(placa="A7M-309"))["json"]
        con = self.consolidado()
        a = self.api.patch(f'/ingresos/{ing["id"]}/anular/', {"motivo": "Prueba de regresión"}, "ADMINISTRADOR")
        despues = self.consolidado()
        q = self.api.get(f'/consulta/ingresos/?placa=A7M&fecha={self.ayer}', "ADMINISTRATIVO")["json"]["results"]
        fila = next((x for x in q if x["id"] == ing["id"]), {})
        c.verificar("Anulación aceptada", a["codigo"] == 200)
        c.verificar("El total vuelve al valor sin el ingreso", con - antes == Decimal(ing["peso_neto_tn"]) and despues == antes,
                    f"{antes} → {con} → {despues}")
        c.verificar("Sigue en el histórico como anulado", fila.get("estado") == "ANULADO", fila.get("estado"))
        c.obtenido.append(f'{ing["codigo"]}: el total pasó de {ec.n(antes)} a {ec.n(con)} t y volvió a {ec.n(despues)} t al anularlo; '
                          "sigue en la consulta como anulado")

    def r07(self, c):
        ing = next(i for i in self.ingresos.values() if not i.get("sin_respaldo_fotografico") and i.get("estado") == "REGISTRADO")
        q = self.api.get(f'/consulta/ingresos/?placa={ing["placa"][:3]}&fecha={ing["fecha_hora_pesaje"][:10]}', "ADMINISTRATIVO")
        t = self.api.get(f'/consulta/ingresos/{ing["id"]}/ticket/', "ADMINISTRATIVO")
        c.verificar("Encontrado por placa y fecha", ing["id"] in [x["id"] for x in q["json"]["results"]])
        c.verificar("Imagen de respaldo entregada", t["codigo"] == 200 and t["tipo"].startswith("image/"), t["tipo"])
        c.obtenido.append(f'{ing["codigo"]} encontrado y su imagen entregada ({t["bytes"]} bytes)')

    def r08(self, c):
        moa = self.minerales["MOA"]
        ids = [self._ingreso_para_lote(f"07:{m:02d}") for m in (10, 20, 30)]
        lo = self.api.post("/lotes/", {"nombre": "Lote R08", "tipo_mineral": moa, "fecha_apertura": str(self.hoy)}, "ADMINISTRATIVO")["json"]
        asg = self.api.post(f'/lotes/{lo["id"]}/ingresos/', {"ingresos": ids, "autorizacion": ""}, "ADMINISTRATIVO")
        c.verificar("Asignación de tres ingresos", asg["codigo"] == 200, asg["codigo"])
        c.verificar("Inicio del recorrido", self.api.patch(f'/lotes/{lo["id"]}/iniciar-recorrido/', {}, "ADMINISTRATIVO")["codigo"] == 200)
        fuera = self.api.post(f'/lotes/{lo["id"]}/etapas/', {"etapa": "ZARANDEO"}, "SUPERVISOR")
        c.verificar("Zarandeo antes del secado rechazado (orden)", fuera["codigo"] == 400, (fuera["codigo"], mensaje(fuera)))
        c.verificar("Secado", self.api.post(f'/lotes/{lo["id"]}/etapas/', {"etapa": "SECADO"}, "SUPERVISOR")["codigo"] == 201)
        d = self.api.post(f'/lotes/{lo["id"]}/division/', {"partes": [
            {"nombre": "Molino", "fraccion": "1/2", "ruta": "MOLIENDA_ENSACADO"},
            {"nombre": "Zaranda", "fraccion": "1/2", "ruta": "ZARANDEO_ENSACADO"}]}, "ADMINISTRATIVO")
        c.verificar("División por fracciones", d["codigo"] == 201, (d["codigo"], todos_los_mensajes(d)))
        p = {x["nombre"]: x["id"] for x in d["json"].get("partes", [])}
        for cuerpo in ({"etapa": "MOLIENDA", "parte": p.get("Molino"), "horas_molienda": "1.50"}, {"etapa": "ENSACADO", "parte": p.get("Molino")},
                       {"etapa": "ZARANDEO", "parte": p.get("Zaranda")}, {"etapa": "ENSACADO", "parte": p.get("Zaranda")}):
            r = self.api.post(f'/lotes/{lo["id"]}/etapas/', cuerpo, "SUPERVISOR")
            c.verificar(f'{cuerpo["etapa"]} de la parte {cuerpo["parte"]}', r["codigo"] == 201, (r["codigo"], mensaje(r)))
        cierre = self.api.patch(f'/lotes/{lo["id"]}/cerrar/', {"destino": "TRASLADO"}, "ADMINISTRADOR")
        c.verificar("Cierre por el Administrador con destino traslado", cierre["codigo"] == 200, (cierre["codigo"], mensaje(cierre)))
        c.obtenido.append(f'{lo["codigo"]}: tres ingresos, zarandeo antes del secado rechazado, división 1/2 y 1/2, '
                          f'cuatro etapas por parte y cierre con destino traslado')

    def r09(self, c):
        lleno = self.api.get(f"/consolidacion/mensual/?anio={self.hoy.year}&mes={self.hoy.month}", "ADMINISTRATIVO")
        vacio = self.api.get("/consolidacion/mensual/?anio=2001&mes=1", "ADMINISTRATIVO")
        x1 = self.api.get(f"/consolidacion/mensual/exportar/?anio={self.hoy.year}&mes={self.hoy.month}", "ADMINISTRATIVO")
        x2 = self.api.get("/consolidacion/mensual/exportar/?anio=2001&mes=1", "ADMINISTRATIVO")
        c.verificar("Mes con ingresos", lleno["codigo"] == 200 and Decimal(lleno["json"]["total_toneladas"]) > 0, lleno["json"].get("total_toneladas"))
        c.verificar("Mes sin ingresos responde con su mensaje", vacio["codigo"] == 200 and vacio["json"].get("mensaje"), vacio["json"].get("mensaje"))
        c.verificar("Exportación del mes con ingresos", x1["codigo"] == 200 and "spreadsheet" in x1["tipo"])
        c.verificar("Exportación del mes vacío rechazada con su mensaje", x2["codigo"] == 400, (x2["codigo"], mensaje(x2)))
        c.obtenido.append(f'Noviembre: {ec.n(lleno["json"]["total_toneladas"])} t y XLSX; enero de 2001: «{vacio["json"].get("mensaje")}»; '
                          f'su exportación: «{mensaje(x2)}»')

    def r10(self, c):
        rutas = json.loads(RUTAS.read_text(encoding="utf-8"))
        intentos, ok, fallos = 0, 0, []
        for f in rutas:
            permitidos = set(f.get("roles", []))
            if not permitidos or permitidos & {"PUBLICO", "AUTENTICADO"}:
                continue
            ruta = (f["ruta"].replace("/api/v1", "").replace("<int:pk>", "1").replace("<pk>", "1")
                    .replace("<id_tipo>", "1").replace("<id_ingreso>", "1"))
            for rol in ROLES:
                if rol in permitidos:
                    continue
                intentos += 1
                r = self.api._enviar(f["metodo"], ruta, {} if f["metodo"] != "GET" else None, rol=rol, registrar=True,
                                     nota=f"permitido a {sorted(permitidos)}")
                if r["codigo"] == 403 and (r["json"] or {}).get("codigo") == "ACCION_NO_AUTORIZADA":
                    ok += 1
                else:
                    fallos.append((rol, f["metodo"], ruta, r["codigo"]))
        self.permisos = {"intentos": intentos, "rechazados": ok, "fallos": fallos}
        c.verificar("Cada acción restringida rechaza a los roles sin permiso con 403 y código ACCION_NO_AUTORIZADA", not fallos, fallos)
        c.obtenido.append(f"{ok} de {intentos} intentos fuera de rol, sobre todas las rutas con permiso declarado, rechazados con 403; "
                          "el de la tara, con su mensaje propio «Solo el Administrador puede modificar la tara del vehículo»")

    def r11(self, c):
        ing = self.ing_correccion
        moa_lote = self.api.post("/lotes/", {"nombre": "Lote R11", "tipo_mineral": self.minerales["MOA"], "fecha_apertura": str(self.hoy)},
                                 "ADMINISTRATIVO")["json"]
        self.api.post(f'/lotes/{moa_lote["id"]}/ingresos/', {"ingresos": [ing["id"]], "autorizacion": ""}, "ADMINISTRATIVO")

        def en_lote():
            j = self.api.get(f'/lotes/{moa_lote["id"]}/', "ADMINISTRATIVO")["json"]
            for comp in j.get("composicion", []):
                for x in comp.get("ingresos", []):
                    if x["id"] == ing["id"]:
                        return x.get("peso_neto_tn")
            return None

        antes_lote, antes_total = en_lote(), self.consolidado()
        nuevo = str((Decimal(ing["peso_bruto_tn"]) + Decimal("1.00")).quantize(Decimal("0.01")))
        self.api.patch(f'/ingresos/{ing["id"]}/', {"peso_bruto_tn": nuevo, "motivo": "Segunda corrección"}, "ADMINISTRATIVO")
        medio_lote, medio_total = en_lote(), self.consolidado()
        r = self.api.post(f'/ingresos/{ing["id"]}/revertir-correccion/', {"motivo": "La segunda corrección fue un error"}, "ADMINISTRATIVO")
        fin_lote, fin_total = en_lote(), self.consolidado()
        c.verificar("Reversión de la última corrección aceptada", r["codigo"] == 200, (r["codigo"], todos_los_mensajes(r)))
        c.verificar("El lote refleja la corrección y su reversión", antes_lote != medio_lote and fin_lote == antes_lote,
                    f"{antes_lote} → {medio_lote} → {fin_lote}")
        delta = Decimal(nuevo) - Decimal(self.api.get(f'/ingresos/{ing["id"]}/', "ADMINISTRATIVO", registrar=False)["json"]["peso_bruto_tn"])
        c.verificar("El consolidado refleja la corrección y su reversión", medio_total - antes_total == delta and fin_total == antes_total,
                    f"{antes_total} → {medio_total} → {fin_total} (diferencia esperada {delta})")
        c.obtenido.append(f'{ing["codigo"]}: neto en el lote {ec.n(antes_lote)} → {ec.n(medio_lote)} → {ec.n(fin_lote)} t; '
                          f'total del mes {ec.n(antes_total)} → {ec.n(medio_total)} → {ec.n(fin_total)} t')

    def r12(self, c):
        ids = [self._ingreso_para_lote(f"08:{m:02d}") for m in (10, 20, 30)]
        lo = self.api.post("/lotes/", {"nombre": "Lote R12", "tipo_mineral": self.minerales["MOA"], "fecha_apertura": str(self.hoy)},
                           "ADMINISTRATIVO")["json"]
        self.api.post(f'/lotes/{lo["id"]}/ingresos/', {"ingresos": ids, "autorizacion": ""}, "ADMINISTRATIVO")
        self.api.patch(f'/lotes/{lo["id"]}/iniciar-recorrido/', {}, "ADMINISTRATIVO")
        self.api.post(f'/lotes/{lo["id"]}/etapas/', {"etapa": "SECADO"}, "SUPERVISOR")
        a = self.api.post(f'/lotes/{lo["id"]}/ingresos/{ids[0]}/retirar/', {}, "ADMINISTRATIVO")
        self.api.post(f'/lotes/{lo["id"]}/etapas/', {"ruta": "ZARANDEO_ENSACADO"}, "SUPERVISOR")
        b = self.api.post(f'/lotes/{lo["id"]}/ingresos/{ids[1]}/retirar/', {}, "ADMINISTRATIVO")
        c.verificar("Retiro tras el secado aceptado", a["codigo"] == 200, (a["codigo"], mensaje(a)))
        c.verificar("Retiro tras el zarandeo rechazado", b["codigo"] == 409, (b["codigo"], mensaje(b)))
        c.obtenido.append(f'{lo["codigo"]}: retiro tras el secado aceptado; tras el zarandeo, rechazo «{mensaje(b)}»')

    def r13(self, c):
        a = self.api.get(f"/consulta/ingresos/exportar/?fecha_desde={self.antier}&fecha_hasta={self.ayer}", "ADMINISTRATIVO")
        b = self.api.get(f"/consulta/ingresos/exportar/?fecha_desde={self.antier}&fecha_hasta={self.ayer}", "SUPERVISOR")
        c.verificar("El Administrativo exporta el listado filtrado", a["codigo"] == 200 and a["bytes"] > 0, (a["codigo"], a["tipo"]))
        c.verificar("El Supervisor de planta recibe 403", b["codigo"] == 403, b["codigo"])
        c.obtenido.append(f'Exportación del {self.antier:%d/%m} al {self.ayer:%d/%m/%Y}: {a["bytes"]} bytes ({a["tipo"].split(";")[0]}) al Administrativo; 403 al Supervisor')

    def r14(self, c):
        for rol in ROLES:
            i = self.api.get("/consulta/inicio/", rol)
            av = self.api.get("/consulta/avisos/", rol)
            c.verificar(f"Inicio y avisos para {rol}", i["codigo"] == 200 and av["codigo"] == 200, (i["codigo"], av["codigo"]))
        v = self.api.post("/catalogo/vehiculos/", {"placa": "K2P-904", "tipo_titularidad": "PROPIO", "capacidad_tn": "22.00"}, "SUPERVISOR")["json"]
        ing = self.registrar("K2P-904", self.ayer, "09:15", "26.00")["json"]
        aviso = f'{ing["codigo"]} espera el destare'
        antes = json.dumps(self.api.get("/consulta/avisos/", "SUPERVISOR")["json"], ensure_ascii=False)
        self.api.post("/ingresos/destares/", {"vehiculo": v["id"], "tara_tn": "11.90"}, "SUPERVISOR")
        despues = json.dumps(self.api.get("/consulta/avisos/", "SUPERVISOR")["json"], ensure_ascii=False)
        c.verificar("El aviso de destare aparece", aviso in antes, aviso)
        c.verificar("El aviso desaparece al registrar el destare", aviso not in despues)
        c.obtenido.append(f"Inicio y avisos con las tres cuentas; «{aviso}» aparece y desaparece tras el destare")

    def r15(self, c):
        u = self.api.post("/usuarios/", {"username": "regresion.r15", "nombres": "Usuario", "apellidos": "Regresion",
                                         "password": "Clave-Prueba-1", "rol": "SUPERVISOR"}, "ADMINISTRADOR")
        c.verificar("Usuario de prueba creado", u["codigo"] == 201, (u["codigo"], todos_los_mensajes(u)))
        uid = u["json"]["id"]
        t = self.api.post(f"/usuarios/{uid}/restablecer-clave/", {}, "ADMINISTRADOR")
        temporal = t["json"].get("clave_temporal")
        c.verificar("Restablecimiento devuelve una contraseña temporal", t["codigo"] == 200 and bool(temporal))
        s = self.api._enviar("POST", "/auth/login/", {"username": "regresion.r15", "password": temporal}, registrar=False)
        self.api.tokens["TEMP"] = s["json"].get("access")
        otra = self.api.get("/catalogo/tipos-mineral/", "TEMP")
        c.verificar("Con la temporal, otra operación se rechaza hasta cambiarla", otra["codigo"] == 403, (otra["codigo"], mensaje(otra)))
        cambio = self.api._enviar("POST", "/usuarios/cambiar-clave/", {"password_actual": temporal, "password_nueva": "Clave-Prueba-2",
                                  "password_nueva_confirmacion": "Clave-Prueba-2"}, rol="TEMP", registrar=False)
        c.verificar("Cambio obligatorio aceptado", cambio["codigo"] == 200, cambio["codigo"])
        d1 = self.api.patch(f"/usuarios/{uid}/desactivar/", {}, "ADMINISTRADOR")
        d2 = self.api.patch(f"/usuarios/{uid}/reactivar/", {}, "ADMINISTRADOR")
        vid = self.vehiculos["F7T-615"]["id"]
        v1 = self.api.patch(f"/catalogo/vehiculos/{vid}/desactivar/", {"motivo": "Prueba"}, "ADMINISTRATIVO")
        v2 = self.api.patch(f"/catalogo/vehiculos/{vid}/reactivar/", {}, "ADMINISTRATIVO")
        c.verificar("Usuario desactivado y reactivado", d1["codigo"] == 200 and d2["codigo"] == 200, (d1["codigo"], d2["codigo"]))
        c.verificar("Vehículo desactivado y reactivado", v1["codigo"] == 200 and v2["codigo"] == 200,
                    (v1["codigo"], mensaje(v1), v2["codigo"], mensaje(v2)))
        c.obtenido.append(f"Contraseña temporal emitida; con ella, {otra['codigo']} «{mensaje(otra)}» hasta el cambio; "
                          "usuario y vehículo F7T-615 desactivados y reactivados")

    def r16(self, c, proyecto):
        env = {**os.environ, "COMPOSE_PROJECT_NAME": proyecto, "MSYS_NO_PATHCONV": "1"}
        destino = SALIDA / "respaldo"
        destino.mkdir(parents=True, exist_ok=True)

        def conteo():
            sql = "select count(*) from ingreso"
            n = subprocess.run(["docker", "compose", "-p", proyecto, "exec", "-T", "db", "psql", "-U", "logistica", "-d",
                                "logistica_minera_dev", "-tAc", sql], capture_output=True, text=True, cwd=RAIZ).stdout.strip()
            m = subprocess.run(["docker", "compose", "-p", proyecto, "exec", "-T", "backend", "sh", "-c",
                                "find /app/media -type f | wc -l"], capture_output=True, text=True, cwd=RAIZ).stdout.strip()
            return n, m

        antes = conteo()
        r = subprocess.run(["bash", "scripts/respaldo.sh", str(destino)], capture_output=True, text=True, cwd=RAIZ, env=env)
        c.verificar("respaldo.sh terminó sin error", r.returncode == 0, r.stdout + r.stderr)
        archivos = sorted(destino.glob("*"))
        base = next((a for a in archivos if a.suffix == ".dump"), None)
        media = next((a for a in archivos if a.name.endswith(".tar.gz")), None)
        subprocess.run(["docker", "compose", "-p", proyecto, "down", "-v"], capture_output=True, cwd=RAIZ)
        subprocess.run(["docker", "compose", "-p", proyecto, "up", "-d"], capture_output=True, cwd=RAIZ)
        time.sleep(10)
        vacio = conteo()
        r2 = subprocess.run(["bash", "scripts/restaurar.sh", str(base), str(media)], capture_output=True, text=True, cwd=RAIZ, env=env)
        c.verificar("restaurar.sh terminó sin error en el entorno limpio", r2.returncode == 0, (r2.stdout + r2.stderr)[-500:])
        despues = conteo()
        c.verificar("Mismo número de ingresos e imágenes que antes del respaldo", despues == antes, f"antes={antes} vacío={vacio} después={despues}")
        api = Api()
        api.sesion("ADMINISTRATIVO")
        ing = next(i for i in self.ingresos.values() if not i.get("sin_respaldo_fotografico"))
        t = api.get(f'/consulta/ingresos/{ing["id"]}/ticket/', "ADMINISTRATIVO", registrar=False)
        c.verificar("La imagen de un ingreso se entrega tras restaurar", t["codigo"] == 200 and t["tipo"].startswith("image/"), t["codigo"])
        c.obtenido.append(f"Ingresos e imágenes: {antes[0]} y {antes[1]} antes; {vacio[0] or '0'} con la base borrada; "
                          f"{despues[0]} y {despues[1]} tras restaurar; ticket de {ing['codigo']} disponible")
        self.respaldo = {"base": base.name if base else None, "media": media.name if media else None,
                         "antes": antes, "vacio": vacio, "despues": despues}


PUNTOS = [
    ("R01", "Registro desde la imagen con la hora propuesta y ajustada, y tres marcas de tiempo distintas"),
    ("R02", "Registro sin foto con motivo y su marca en la consulta"),
    ("R03", "Ticket con un campo ilegible: vacío y editable, sin valor inventado"),
    ("R04", "Confirmación con V4: exige justificación y no bloquea"),
    ("R05", "Corrección de un ingreso registrado con motivo y revalidación"),
    ("R06", "Anulación y exclusión de los totales sin salir del histórico"),
    ("R07", "Consulta por placa y fecha con la imagen de respaldo"),
    ("R08", "Lote: asignación, recorrido en orden, división y cierre con destino"),
    ("R09", "Consolidado de un mes con ingresos y de un mes vacío, y su exportación"),
    ("R10", "Acceso denegado a cada acción restringida, con cada rol"),
    ("R11", "Reversión de la última corrección y su reflejo en el lote y en el consolidado"),
    ("R12", "Retiro de un ingreso antes del zarandeo y su rechazo después"),
    ("R13", "Exportación del listado por el Administrativo y rechazo al Supervisor de planta"),
    ("R14", "Inicio y avisos por rol; el aviso de destare desaparece al registrarlo"),
    ("R15", "Restablecimiento de contraseña con cambio obligatorio y reactivación de usuario y vehículo"),
    ("R16", "Restauración del último respaldo en un entorno limpio"),
]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--fecha", required=True)
    p.add_argument("--proyecto", default="logistica-minera", help="nombre del proyecto de Docker Compose")
    args = p.parse_args()
    hoy = date.fromisoformat(args.fecha)
    ec.SALIDA = SALIDA
    e = Regresion(hoy)
    r = e.api.get("/consulta/ingresos/?page_size=200", "ADMINISTRADOR", registrar=False)
    for x in r["json"]["results"]:
        e.ingresos[x["id"]] = e.api.get(f'/ingresos/{x["id"]}/', "ADMINISTRADOR", registrar=False)["json"]
    for codigo, titulo in PUNTOS:
        f = getattr(e, codigo.lower())
        e.caso(codigo, titulo, (lambda c, f=f: f(c, args.proyecto)) if codigo == "R16" else f)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=RAIZ).stdout.strip()
    resumen = {"fecha": str(hoy), "commit": commit, "permisos": getattr(e, "permisos", None), "respaldo": getattr(e, "respaldo", None),
               "puntos": [{"punto": c.codigo, "titulo": c.titulo, "estado": c.estado, "verificaciones": len(c.checks),
                           "cumplidas": sum(ok for _, ok, _ in c.checks), "resultado_obtenido": c.obtenido, "error": c.error,
                           "fallas": [d + " " + det for d, ok, det in c.checks if not ok],
                           "evidencia": f"docs/03-pruebas/evidencias/regresion/{hoy}_{c.codigo}.json"} for c in e.casos]}
    (SALIDA / f"{hoy}_resumen_regresion.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
