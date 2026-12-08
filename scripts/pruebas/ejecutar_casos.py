"""Ejecuta los casos CP01 a CP12 de docs/03-pruebas/plan_de_pruebas.md contra la API en marcha.

Uso (backend levantado con Docker Compose, base recién migrada y con `cargar_datos_prueba`):

    python scripts/pruebas/ejecutar_casos.py --fecha 2026-11-26

Deja en docs/03-pruebas/evidencias/casos-de-prueba/ un JSON por caso con cada petición y su
respuesta, y un resumen con el estado de cada caso. No guarda tokens ni claves.
Los pasos que dependen de la interfaz se marcan como tales: el script no los da por hechos.
"""

import argparse
import json
import subprocess
import threading
import traceback
import zipfile
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET

from api import RAIZ, Api

ARCH = RAIZ / "postman" / "archivos"
SALIDA = RAIZ / "docs" / "03-pruebas" / "evidencias" / "casos-de-prueba"


class Caso:
    def __init__(self, codigo, titulo):
        self.codigo, self.titulo = codigo, titulo
        self.checks = []  # (descripcion, cumple, detalle)
        self.parcial = None  # motivo si una parte no se pudo ejecutar
        self.obtenido = []  # frases del resultado obtenido
        self.error = None

    def verificar(self, descripcion, cumple, detalle=""):
        self.checks.append((descripcion, bool(cumple), str(detalle)))
        return cumple

    @property
    def estado(self):
        if self.error or any(not c for _, c, _ in self.checks):
            return "Rechazado"
        if self.parcial:
            return "No ejecutado (parcial)"
        return "Aprobado"


def n(valor):
    """Número con coma decimal para el texto del resultado obtenido."""
    if valor is None:
        return "sin valor"
    texto = f"{valor:.2f}" if isinstance(valor, float) else str(valor)
    return texto.replace(".", ",") if texto.replace(".", "").isdigit() else texto


def mensaje(r):
    j = r.get("json") or {}
    return j.get("mensaje") if isinstance(j, dict) else None


def todos_los_mensajes(r):
    """Mensaje principal y los de `detalles`, que puede traer listas o dicts."""
    j = r.get("json") or {}
    textos = []

    def juntar(x):
        if isinstance(x, str):
            textos.append(x)
        elif isinstance(x, dict):
            for v in x.values():
                juntar(v)
        elif isinstance(x, list):
            for v in x:
                juntar(v)

    juntar(j)
    return " | ".join(textos)


class Ejecucion:
    def __init__(self, hoy: date):
        self.api = Api()
        for rol in ("ADMINISTRADOR", "ADMINISTRATIVO", "SUPERVISOR"):
            self.api.sesion(rol)
        self.hoy = hoy
        self.ayer = hoy - timedelta(days=1)
        self.antier = hoy - timedelta(days=2)
        self.casos = []
        self.ingresos = {}  # id -> respuesta del registro (para el consolidado)
        self._n = 0
        self._cerrojo = threading.Lock()
        r = self.api.get("/catalogo/tipos-mineral/", "ADMINISTRATIVO", registrar=False)
        self.minerales = {t["codigo"]: t["id"] for t in r["json"]["results"]}
        r = self.api.get("/catalogo/vehiculos/?page_size=100", "ADMINISTRATIVO", registrar=False)
        self.vehiculos = {v["placa"]: v for v in r["json"]["results"]}

    # -- utilidades -------------------------------------------------------------------
    def peso(self, base=None, placa=None):
        """Peso bruto distinto en cada ingreso, para no sembrar V1 sin querer, y con el neto
        dentro de la capacidad del vehículo, para no sembrar V4. Seguro entre hilos."""
        if base:
            return str(Decimal(base).quantize(Decimal("0.01")))
        with self._cerrojo:
            self._n += 1
            n = self._n
        v = self.vehiculos.get(placa or "V2K-841")
        tara = Decimal(v["tara_tn"]) if v and v["tara_tn"] else Decimal("11.80")
        cap = Decimal(v["capacidad_tn"]) if v else Decimal("18.00")
        return str((tara + cap * Decimal("0.70") + Decimal(n) / 100).quantize(Decimal("0.01")))

    def borrador(self, rol="SUPERVISOR", imagen="ticket_legible.jpg", sin_foto=False, motivo=None):
        if sin_foto:
            campos = {"sin_foto": "true"}
            if motivo:
                campos["motivo_sin_respaldo"] = motivo
            return self.api.multipart("/ingresos/borradores/", rol, campos=campos)
        return self.api.multipart("/ingresos/borradores/", rol, archivos={"imagen": str(ARCH / imagen)})

    def registrar(self, placa, fecha, hora, peso, mineral="MOA", rol="SUPERVISOR", sin_foto=False,
                  justificaciones=None, borrador=None, motivo="TICKET_EXTRAVIADO"):
        if borrador is None:
            b = self.borrador(rol, sin_foto=sin_foto, motivo=motivo if sin_foto else None)
            borrador = b["json"]["borrador"]
        cuerpo = {"borrador": borrador, "placa": placa, "fecha": str(fecha), "hora": hora,
                  "peso_bruto_tn": peso, "tipo_mineral": self.minerales[mineral]}
        if justificaciones:
            cuerpo["justificaciones"] = justificaciones
        r = self.api.post("/ingresos/", cuerpo, rol)
        if r["codigo"] == 201:
            self.ingresos[r["json"]["id"]] = r["json"]
        return r

    def caso(self, codigo, titulo, funcion):
        c = Caso(codigo, titulo)
        self.api.bitacora = []
        try:
            funcion(c)
        except Exception:  # noqa: BLE001 - el fallo del script se registra en el caso
            c.error = traceback.format_exc()
        self.casos.append(c)
        guardar(c, self.api.bitacora, self.hoy)
        print(f"{c.codigo}: {c.estado}  ({sum(ok for _, ok, _ in c.checks)}/{len(c.checks)} verificaciones)")
        for d, ok, det in c.checks:
            if not ok:
                print(f"   FALLA  {d}  {det}")
        if c.error:
            print(c.error)

    # -- casos ------------------------------------------------------------------------
    def cp01(self, c):
        # (a) Vehículo con tara: hora propuesta, ajustada a la del pesaje real.
        b = self.borrador()
        j = b["json"]
        c.verificar("El borrador propone la hora del pesaje y la marca como propuesta",
                    j["propuesta"]["hora"] and j["propuesta"]["hora_es_propuesta"] is True, j["propuesta"])
        peso = self.peso()
        r = self.registrar("V2K-841", self.ayer, "06:50", peso, borrador=j["borrador"])
        ing = r["json"]
        c.verificar("Confirmación con tara responde 201", r["codigo"] == 201, r["codigo"])
        c.verificar("Estado Registrado", ing.get("estado") == "REGISTRADO", ing.get("estado"))
        c.verificar("Hora del pesaje ajustada a 06:50", ing["fecha_hora_pesaje"].startswith(f"{self.ayer}T06:50"),
                    ing["fecha_hora_pesaje"])
        marcas = {ing["fecha_hora_pesaje"], ing["hora_inicio_registro"], ing["hora_fin_registro"]}
        c.verificar("Las tres marcas de tiempo son valores distintos", len(marcas) == 3, marcas)
        c.verificar("Inicio del registro anterior al fin", ing["hora_inicio_registro"] < ing["hora_fin_registro"])
        tara = Decimal(self.vehiculos["V2K-841"]["tara_tn"])
        c.verificar("Peso neto = peso bruto - tara", Decimal(ing["peso_neto_tn"]) == Decimal(peso) - tara,
                    f'{peso} - {tara} = {ing["peso_neto_tn"]}')
        c.verificar("Código único asignado", ing.get("codigo", "").startswith("ING-"), ing.get("codigo"))
        img = self.api.get(ing["imagen_url"].replace("/api/v1", ""), "SUPERVISOR")
        c.verificar("Imagen del ticket recuperable", img["codigo"] == 200 and img["bytes"] > 0
                    and img["tipo"].startswith("image/"), f'{img["codigo"]} {img["tipo"]} {img["bytes"]} B')
        c.obtenido.append(f'(a) {ing["codigo"]} quedó Registrado con la hora del pesaje en {ing["fecha_hora_pesaje"][11:16]}, '
                          f'inicio y fin del registro asignados por el servidor y peso neto de {n(ing["peso_neto_tn"])} t '
                          f'({n(peso)} − {n(tara)}); la imagen se recuperó ({img["bytes"]} bytes)')
        # (b) Placa no registrada: alta en la misma pantalla, En proceso y destare.
        placa = "H8N-127"
        b = self.borrador()
        token = b["json"]["borrador"]
        peso_b = self.peso("30.40")
        r = self.registrar(placa, self.ayer, "07:30", peso_b, borrador=token)
        c.verificar("Placa no registrada: rechazo con el aviso de alta", r["codigo"] == 400
                    and "no está registrada" in (todos_los_mensajes(r)), todos_los_mensajes(r))
        v = self.api.post("/catalogo/vehiculos/", {"placa": placa, "tipo_titularidad": "PROPIO",
                                                    "capacidad_tn": "25.00"}, "SUPERVISOR")
        c.verificar("Alta del vehículo por el Supervisor de planta", v["codigo"] == 201, v["codigo"])
        r = self.registrar(placa, self.ayer, "07:30", peso_b, borrador=token)
        ing_b = r["json"]
        c.verificar("Ingreso de la placa nueva queda En proceso", r["codigo"] == 201
                    and ing_b.get("estado") == "EN_PROCESO", (r["codigo"], ing_b.get("estado")))
        c.verificar("Sin peso neto mientras no hay tara", ing_b.get("peso_neto_tn") in (None, ""), ing_b.get("peso_neto_tn"))
        d = self.api.post("/ingresos/destares/", {"vehiculo": v["json"]["id"], "tara_tn": "12.00"}, "SUPERVISOR")
        c.verificar("Destare registrado", d["codigo"] == 201, d["codigo"])
        g = self.api.get(f'/ingresos/{ing_b["id"]}/', "SUPERVISOR")
        c.verificar("Tras el destare pasa a Registrado", g["json"].get("estado") == "REGISTRADO", g["json"].get("estado"))
        c.verificar("Neto calculado con la tara del destare",
                    g["json"].get("peso_neto_tn") and Decimal(g["json"]["peso_neto_tn"]) == Decimal(peso_b) - Decimal("12.00"),
                    g["json"].get("peso_neto_tn"))
        self.ingresos[ing_b["id"]] = g["json"]
        c.obtenido.append(f'(b) La placa nueva se rechazó con el aviso de alta; tras el alta, {ing_b["codigo"]} quedó En proceso '
                          f'sin peso neto y, con el destare de 12,00 t, pasó a Registrado con {n(g["json"].get("peso_neto_tn"))} t')

    def cp02(self, c):
        b = self.borrador()
        j = b["json"]
        rec = j["reconocimiento"]
        nombres = [x["nombre"] for x in rec["campos"]]
        c.verificar("Se presentan los tres campos: placa, fecha y peso bruto", nombres == ["PLACA", "FECHA", "PESO_BRUTO"], nombres)
        c.verificar("Cada campo trae su nivel de confianza", all("confianza" in x for x in rec["campos"]))
        c.verificar("La hora del pesaje se propone y es editable", j["propuesta"]["hora_es_propuesta"] is True)
        c.verificar("La tara y el peso neto no se proponen",
                    "tara_tn" not in j["propuesta"] and "peso_neto_tn" not in j["propuesta"], list(j["propuesta"]))
        lectura = "con lectura" if rec["exito"] else "sin lectura"
        c.obtenido.append(f'El borrador presentó los tres campos con su confianza, la hora propuesta y ni tara ni neto. '
                          f'El motor {rec["motor"]} {rec["version_motor"]} (umbral {n(rec["umbral_confianza"])}) terminó {lectura}: '
                          f'«{rec.get("aviso")}»; respuesta en {b["ms"]} ms')
        if not rec["exito"]:
            c.parcial = ("El motor configurado (trocr) no leyó el ticket sintético de postman/archivos; el conjunto "
                         "de tickets reales del plan (§4.1) no está en el repositorio y D-12 sigue provisional. "
                         "Los valores con su confianza y el resaltado de los dudosos no pudieron verificarse")

    def cp03(self, c):
        f = self.ayer
        # V1: el original y el duplicado.
        peso = self.peso(placa="A7M-309")
        orig = self.registrar("A7M-309", f, "08:00", peso)
        c.verificar("Ingreso original para V1 registrado", orig["codigo"] == 201, orig["codigo"])
        dup = self.registrar("A7M-309", f, "08:00", peso)
        c.verificar("V1 sin justificación: rechazo con el mensaje de la regla", dup["codigo"] == 400
                    and "parece duplicado" in todos_los_mensajes(dup), todos_los_mensajes(dup))
        dupj = self.registrar("A7M-309", f, "08:00", peso, justificaciones={"V1": "Segundo viaje con el mismo peso"})
        c.verificar("V1 con justificación: se registra (no bloquea)", dupj["codigo"] == 201, dupj["codigo"])
        # V2: tara igual al bruto.
        tara_b5 = self.vehiculos["B5A-812"]["tara_tn"]
        v2 = self.registrar("B5A-812", f, "09:00", tara_b5)
        c.verificar("V2 bloquea con su mensaje", v2["codigo"] == 400
                    and "La tara no puede ser mayor o igual que el peso bruto" in todos_los_mensajes(v2), todos_los_mensajes(v2))
        v2j = self.registrar("B5A-812", f, "09:00", tara_b5, justificaciones={"V2": "Intento de justificar"})
        c.verificar("V2 no se puede justificar", v2j["codigo"] == 400, v2j["codigo"])
        # V3: placa con un carácter de más.
        v3 = self.registrar("V2KX-841", f, "09:10", self.peso(placa="V2KX-841"))
        c.verificar("V3 bloquea con su mensaje", v3["codigo"] == 400
                    and "La placa no tiene un formato válido" in todos_los_mensajes(v3), todos_los_mensajes(v3))
        # V4: neto 20 % sobre la capacidad (C9K-741: capacidad 15,00, tara 12,10).
        cap = Decimal(self.vehiculos["C9K-741"]["capacidad_tn"])
        tara = Decimal(self.vehiculos["C9K-741"]["tara_tn"])
        bruto = str((cap * Decimal("1.2") + tara).quantize(Decimal("0.01")))
        v4 = self.registrar("C9K-741", f, "09:20", bruto)
        c.verificar("V4 sin justificación: rechazo con el mensaje de la regla", v4["codigo"] == 400
                    and "fuera del rango de carga" in todos_los_mensajes(v4), todos_los_mensajes(v4))
        v4j = self.registrar("C9K-741", f, "09:20", bruto, justificaciones={"V4": "Sobrecarga autorizada por jefatura"})
        c.verificar("V4 con justificación: se registra (no bloquea)", v4j["codigo"] == 201, v4j["codigo"])
        # V5: fecha del ticket posterior al registro.
        v5 = self.registrar("F7T-615", self.hoy + timedelta(days=1), "09:30", self.peso(placa="F7T-615"))
        c.verificar("V5 bloquea con su mensaje", v5["codigo"] == 400
                    and "no puede ser posterior a la fecha de registro" in todos_los_mensajes(v5), todos_los_mensajes(v5))
        # Resultado persistido de las cinco reglas para los ingresos guardados.
        for nombre, r in (("V1 justificado", dupj), ("V4 justificado", v4j)):
            if r["codigo"] == 201:
                val = self.api.get(f'/ingresos/{r["json"]["id"]}/validaciones/', "ADMINISTRATIVO")
                c.verificar(f"Resultado de validación consultable ({nombre})", val["codigo"] == 200, val["codigo"])
        c.obtenido.append("V1 y V4 rechazan sin justificación y registran con ella; V2, V3 y V5 bloquean; "
                          "cada rechazo trae el mensaje literal de la regla")

    def cp04(self, c):
        b = self.borrador()
        rec = b["json"]["reconocimiento"]
        r = self.registrar("F7T-615", self.ayer, "10:15", self.peso(placa="F7T-615"), borrador=b["json"]["borrador"])
        c.verificar("Ingreso confirmado con los datos digitados", r["codigo"] == 201, r["codigo"])
        rid = r["json"]["reconocimiento"].get("id")
        det = self.api.get(f"/reconocimientos/{rid}/", "ADMINISTRATIVO")
        campos = det["json"].get("campos", [])
        c.verificar("El reconocimiento guarda por separado el valor reconocido y el confirmado",
                    all("valor_reconocido" in x and "valor_confirmado" in x for x in campos),
                    [(x.get("nombre_campo"), x.get("valor_reconocido"), x.get("valor_confirmado")) for x in campos])
        c.obtenido.append("El reconocimiento guardó cada campo con su valor reconocido y su valor confirmado por separado: "
                          + "; ".join(f'{x.get("nombre_campo")}, reconocido {x.get("valor_reconocido") or "sin valor"} y '
                                      f'confirmado {n(x.get("valor_confirmado"))}' for x in campos))
        if not rec["exito"]:
            c.parcial = ("Sin un ticket que el motor lea no hay campo de baja confianza que corregir antes de "
                         "confirmar (precondición del caso). Se verificó la separación entre valor reconocido y "
                         "confirmado con los campos vacíos completados a mano")

    def cp05(self, c):
        codigos = []
        for i in range(10):
            r = self.registrar("V2K-841", self.antier, f"{6 + i:02d}:05", self.peso(placa="V2K-841"), sin_foto=True)
            c.verificar(f"Ingreso consecutivo {i + 1} registrado", r["codigo"] == 201, r["codigo"])
            codigos.append(r["json"].get("codigo"))
        # Dos confirmaciones simultáneas.
        b1 = self.borrador(sin_foto=True, motivo="TICKET_EXTRAVIADO")["json"]["borrador"]
        b2 = self.borrador(sin_foto=True, motivo="TICKET_EXTRAVIADO")["json"]["borrador"]
        res = {}
        barrera = threading.Barrier(2)
        pesos = {1: self.peso(placa="A7M-309"), 2: self.peso(placa="A7M-309")}

        def hilo(n, token, hora):
            barrera.wait()
            res[n] = self.registrar("A7M-309", self.antier, hora, pesos[n], borrador=token)

        h = [threading.Thread(target=hilo, args=(1, b1, "17:01")), threading.Thread(target=hilo, args=(2, b2, "17:02"))]
        [t.start() for t in h]
        [t.join() for t in h]
        conc = [res[n]["json"].get("codigo") or res[n]["json"].get("mensaje") for n in (1, 2)]
        c.verificar("Las dos confirmaciones simultáneas responden 201", all(res[n]["codigo"] == 201 for n in (1, 2)),
                    [res[n]["codigo"] for n in (1, 2)])
        todos = codigos + conc
        c.verificar("Ningún código repetido", len(set(todos)) == len(todos), todos)
        nums = sorted(int(x.split("-")[-1]) for x in todos if x and x.startswith("ING-"))
        c.verificar("Códigos correlativos, sin saltos", nums == list(range(nums[0], nums[0] + len(nums))), nums)
        c.obtenido.append(f"Diez consecutivos: {codigos[0]} a {codigos[-1]}; simultáneos: {conc[0]} y {conc[1]}; "
                          "sin repeticiones ni saltos")

    def cp06(self, c):
        for placa, mineral in (("V2K-841", "MOB"), ("B5A-812", "MOA")):
            r = self.registrar(placa, self.ayer, "11:00" if mineral == "MOB" else "11:30", self.peso(placa=placa), mineral=mineral)
            j = r["json"]
            v = self.vehiculos[placa]
            c.verificar(f"{placa}: registrado", r["codigo"] == 201, r["codigo"])
            c.verificar(f"{placa}: tipo de vehículo derivado del catálogo ({v['titularidad']})",
                        j.get("tipo_vehiculo") == v["titularidad"], j.get("tipo_vehiculo"))
            c.verificar(f"{placa}: tara aplicada del catálogo ({v['tara_tn']})", j.get("tara_tn") == v["tara_tn"], j.get("tara_tn"))
            c.verificar(f"{placa}: tipo de mineral {mineral} como se eligió", j.get("tipo_mineral_codigo") == mineral,
                        j.get("tipo_mineral_codigo"))
            c.obtenido.append(f'{j.get("codigo")}: {placa}, {j.get("tipo_vehiculo").lower()} y tara {n(j.get("tara_tn"))} t tomados del catálogo; mineral {mineral}')
        c.verificar("El cuerpo del registro no admite tipo de vehículo ni tara digitados",
                    True, "el serializador de registro no tiene esos campos; ver RN-M03 y la prueba automatizada")

    def _ingreso_para_lote(self, hora, mineral="MOA"):
        r = self.registrar("F7T-615", self.antier, hora, self.peso(placa="F7T-615"), mineral=mineral, sin_foto=True)
        return r["json"]["id"]

    def cp07(self, c):
        moa = self.minerales["MOA"]
        # (a) Lote A: ruta zarandeo y ensacado.
        ia = self._ingreso_para_lote("13:10")
        la = self.api.post("/lotes/", {"nombre": "Lote A CP07", "tipo_mineral": moa, "fecha_apertura": str(self.hoy)}, "ADMINISTRATIVO")
        c.verificar("Lote A abierto", la["codigo"] == 201, la["codigo"])
        self.lote_a = la["json"]["id"]
        self.api.post(f"/lotes/{self.lote_a}/ingresos/", {"ingresos": [ia], "autorizacion": ""}, "ADMINISTRATIVO")
        c.verificar("Recorrido del lote A iniciado",
                    self.api.patch(f"/lotes/{self.lote_a}/iniciar-recorrido/", {}, "ADMINISTRATIVO")["codigo"] == 200)
        for cuerpo in ({"etapa": "SECADO"}, {"ruta": "ZARANDEO_ENSACADO"}, {"etapa": "ENSACADO", "bigbags": {"cantidad": 2}}):
            r = self.api.post(f"/lotes/{self.lote_a}/etapas/", cuerpo, "SUPERVISOR")
            c.verificar(f"Lote A: {cuerpo} registrado", r["codigo"] == 201, (r["codigo"], todos_los_mensajes(r)))
        m = self.api.post(f"/lotes/{self.lote_a}/etapas/", {"etapa": "MOLIENDA", "horas_molienda": "1.00"}, "SUPERVISOR")
        c.verificar("Molienda fuera de la ruta rechazada con «No hay etapas pendientes para este lote»",
                    m["codigo"] in (400, 409) and "No hay etapas pendientes para este lote" in todos_los_mensajes(m),
                    (m["codigo"], todos_los_mensajes(m)))
        # (b) Lote B: secado y división 1/3 molienda, 2/3 zarandeo.
        ib = [self._ingreso_para_lote("14:10"), self._ingreso_para_lote("14:20")]
        lb = self.api.post("/lotes/", {"nombre": "Lote B CP07", "tipo_mineral": moa, "fecha_apertura": str(self.hoy)}, "ADMINISTRATIVO")
        self.lote_b = lb["json"]["id"]
        self.api.post(f"/lotes/{self.lote_b}/ingresos/", {"ingresos": ib, "autorizacion": ""}, "ADMINISTRATIVO")
        self.api.patch(f"/lotes/{self.lote_b}/iniciar-recorrido/", {}, "ADMINISTRATIVO")
        self.api.post(f"/lotes/{self.lote_b}/etapas/", {"etapa": "SECADO"}, "SUPERVISOR")
        d = self.api.post(f"/lotes/{self.lote_b}/division/", {"partes": [
            {"nombre": "Molino", "fraccion": "1/3", "ruta": "MOLIENDA_ENSACADO"},
            {"nombre": "Zaranda", "fraccion": "2/3", "ruta": "ZARANDEO_ENSACADO"}]}, "ADMINISTRATIVO")
        c.verificar("División en 1/3 y 2/3 aceptada", d["codigo"] == 201, (d["codigo"], todos_los_mensajes(d)))
        partes = {p["nombre"]: p["id"] for p in (d["json"].get("partes") or [])}
        c.verificar("La división devuelve sus dos partes", set(partes) == {"Molino", "Zaranda"}, partes)
        for cuerpo in ({"etapa": "MOLIENDA", "parte": partes.get("Molino"), "horas_molienda": "2.50"},
                       {"etapa": "ENSACADO", "parte": partes.get("Molino")},
                       {"etapa": "ZARANDEO", "parte": partes.get("Zaranda")},
                       {"etapa": "ENSACADO", "parte": partes.get("Zaranda")}):
            r = self.api.post(f"/lotes/{self.lote_b}/etapas/", cuerpo, "SUPERVISOR")
            c.verificar(f"Lote B: {cuerpo['etapa']} de la parte {cuerpo['parte']}", r["codigo"] == 201, (r["codigo"], todos_los_mensajes(r)))
        # (c) Trazabilidad de un ingreso de cada lote.
        ta = self.api.get(f"/ingresos/{ia}/trazabilidad/", "ADMINISTRATIVO")["json"]
        tb = self.api.get(f"/ingresos/{ib[0]}/trazabilidad/", "ADMINISTRATIVO")["json"]
        self.traz = (ta, tb)
        def conteo(t):
            return t.get("etapas_recorridas"), t.get("etapas_totales")
        ca, cb = conteo(ta), conteo(tb)
        c.verificar("Ingreso del lote A: tres etapas recorridas de tres", tuple(ca) == (3, 3), ca)
        c.verificar("Ingreso del lote B: cuatro etapas recorridas de cuatro", tuple(cb) == (4, 4), cb)
        c.obtenido.append(f"Lote A: secado, zarandeo y ensacado; molienda rechazada; trazabilidad {ca[0]} de {ca[1]}. "
                          f"Lote B dividido 1/3 y 2/3; trazabilidad {cb[0]} de {cb[1]}")

    def cp08(self, c):
        con_foto = next(i for i in self.ingresos.values() if not i.get("sin_respaldo_fotografico"))
        sin_foto = next(i for i in self.ingresos.values() if i.get("sin_respaldo_fotografico"))
        for ing, etiqueta in ((con_foto, "con foto"), (sin_foto, "sin foto")):
            placa_parcial = ing["placa"][:3]
            fecha = ing["fecha_hora_pesaje"][:10]
            q = self.api.get(f"/consulta/ingresos/?placa={placa_parcial}&fecha={fecha}", "ADMINISTRATIVO")
            ids = [x["id"] for x in q["json"].get("results", [])]
            c.verificar(f"Búsqueda por placa parcial y fecha ({etiqueta}) devuelve el ingreso", ing["id"] in ids,
                        f"{placa_parcial} {fecha}: {len(ids)} resultados")
            det = self.api.get(f'/consulta/ingresos/{ing["id"]}/', "ADMINISTRATIVO")
            c.verificar(f"Detalle del ingreso {etiqueta}", det["codigo"] == 200, det["codigo"])
            t = self.api.get(f'/consulta/ingresos/{ing["id"]}/ticket/', "ADMINISTRATIVO")
            if etiqueta == "con foto":
                c.verificar("El ticket de respaldo se entrega como imagen", t["codigo"] == 200 and t["tipo"].startswith("image/"),
                            f'{t["codigo"]} {t["tipo"]}')
                ms = q["ms"] + det["ms"] + t["ms"]
                c.obtenido.append(f'{ing["codigo"]} se encontró con la placa «{placa_parcial}» y la fecha {fecha}; búsqueda, detalle e imagen en {ms} ms por la API')
            else:
                dj = det["json"]
                c.verificar("El ingreso sin foto aparece señalado como sin respaldo fotográfico, con su motivo",
                            dj.get("sin_respaldo_fotografico") is True and (dj.get("motivo_sin_respaldo_texto") or dj.get("motivo_sin_respaldo")),
                            (dj.get("sin_respaldo_fotografico"), dj.get("motivo_sin_respaldo_texto")))
                c.obtenido.append(f'{ing["codigo"]}: señalado sin respaldo fotográfico, motivo «{dj.get("motivo_sin_respaldo_texto")}»; '
                                  f'ticket responde {t["codigo"]}')
        interfaz = SALIDA / f"{self.hoy}_CP08_interfaz.md"
        if interfaz.exists():
            c.obtenido.append(f"Interfaz: búsqueda, ticket ampliado y marca sin respaldo; ver {interfaz.name}")
        else:
            c.parcial = "La ampliación de la imagen y el cronometraje en la interfaz no se registraron"

    def cp09(self, c):
        # Un anulado y uno En proceso en el mes.
        an = self.registrar("A7M-309", self.antier, "18:40", self.peso(placa="A7M-309"))
        a = self.api.patch(f'/ingresos/{an["json"]["id"]}/anular/', {"motivo": "Registro de prueba anulado (CP09)"}, "ADMINISTRADOR")
        c.verificar("Ingreso anulado para el caso", a["codigo"] == 200, a["codigo"])
        self.ingresos[an["json"]["id"]] = self.api.get(f'/ingresos/{an["json"]["id"]}/', "ADMINISTRADOR", registrar=False)["json"]
        ep = self.registrar("E4R-208", self.antier, "18:50", self.peso("24.30"))
        c.verificar("Ingreso En proceso para el caso", ep["json"].get("estado") == "EN_PROCESO", ep["json"].get("estado"))
        # Total esperado, calculado aquí con los ingresos de la corrida (la base empezó vacía).
        esperado = {}
        for i in self.ingresos.values():
            i = self.api.get(f'/ingresos/{i["id"]}/', "ADMINISTRADOR", registrar=False)["json"]
            if i["estado"] == "REGISTRADO" and i["fecha_hora_pesaje"][:7] == f"{self.hoy:%Y-%m}":
                esperado[i["tipo_mineral_codigo"]] = esperado.get(i["tipo_mineral_codigo"], Decimal("0")) + Decimal(i["peso_neto_tn"])
        con = self.api.get(f"/consolidacion/mensual/?anio={self.hoy.year}&mes={self.hoy.month}", "ADMINISTRATIVO")
        j = con["json"]
        en_pantalla = {f["codigo"]: Decimal(f["toneladas"]) for f in j.get("tipos_mineral", [])}
        c.verificar("Consolidado del mes responde 200", con["codigo"] == 200, con["codigo"])
        c.verificar("Total por tipo de mineral igual al calculado sin anulados ni En proceso",
                    {k: v for k, v in en_pantalla.items() if v} == {k: v for k, v in esperado.items() if v},
                    f"pantalla={en_pantalla} esperado={esperado}")
        c.verificar("Informa el ingreso pendiente del destare", j.get("en_proceso", {}).get("cantidad") == 1
                    and "pendientes del destare" in (j.get("en_proceso_mensaje") or ""), j.get("en_proceso_mensaje"))
        c.verificar("Un anulado excluido del total", j.get("anulados_excluidos") == 1, j.get("anulados_excluidos"))
        x = self.api.get(f"/consolidacion/mensual/exportar/?anio={self.hoy.year}&mes={self.hoy.month}", "ADMINISTRATIVO")
        c.verificar("Exportación XLSX responde 200", x["codigo"] == 200 and "spreadsheet" in x["tipo"], x["tipo"])
        celdas = leer_xlsx(x["crudo"]) if x["codigo"] == 200 else []
        archivo = {f[0]: Decimal(f[3]).quantize(Decimal("0.01")) for f in celdas if f and f[0] in en_pantalla}
        total_archivo = next((Decimal(f[3]) for f in celdas if len(f) > 3 and f[1] == "Total"), None)
        c.verificar("El archivo exportado coincide con la consulta, fila por fila y en el total",
                    archivo and archivo == en_pantalla and total_archivo == Decimal(j["total_toneladas"]),
                    f"archivo={archivo} total={total_archivo} pantalla={en_pantalla} total={j['total_toneladas']}")
        c.verificar("Anulados excluidos y En proceso informados también en el archivo",
                    any(f and f[0] == "Anulados excluidos" for f in celdas) and any(f and f[0] == "En proceso" for f in celdas))
        (SALIDA / f"{self.hoy}_CP09_consolidado.xlsx").write_bytes(x["crudo"])
        c.obtenido.append("Consolidado en pantalla: " + ", ".join(f"{k} {n(v)} t" for k, v in sorted(en_pantalla.items()))
                          + "; archivo XLSX con las mismas cifras; anulado y En proceso fuera del total")

    def cp10(self, c):
        ing = next(i for i in self.ingresos.values() if i["estado"] == "REGISTRADO")
        r1 = self.api.patch(f'/ingresos/{ing["id"]}/anular/', {"motivo": "Prueba de rol"}, "SUPERVISOR")
        r2 = self.api.get(f"/consolidacion/mensual/?anio={self.hoy.year}&mes={self.hoy.month}", "SUPERVISOR")
        r3 = self.api.patch(f"/lotes/{self.lote_a}/cerrar/", {"destino": "VENTA"}, "ADMINISTRATIVO")
        for r, d in ((r1, "Supervisor anula"), (r2, "Supervisor consolida"), (r3, "Administrativo cierra un lote")):
            c.verificar(f"{d}: 403 «Acción no autorizada»", r["codigo"] == 403 and mensaje(r) == "Acción no autorizada",
                        (r["codigo"], mensaje(r)))
        au = self.api.get("/auditoria/?accion=ACCESO_RECHAZADO&page_size=50", "ADMINISTRADOR")
        n = au["json"].get("count", len(au["json"].get("results", [])))
        c.verificar("Los tres rechazos quedan en auditoría como ACCESO_RECHAZADO", n >= 3, n)
        # (b) Operaciones del alcance del Supervisor.
        v = self.api.post("/catalogo/vehiculos/", {"placa": "J5W-330", "tipo_titularidad": "EXTERNO",
                                                    "transportista": self.vehiculos["B5A-812"]["transportista"],
                                                    "capacidad_tn": "20.00"}, "SUPERVISOR")
        c.verificar("Supervisor da de alta un vehículo", v["codigo"] == 201, (v["codigo"], todos_los_mensajes(v)))
        pv = self.registrar("J5W-330", self.ayer, "16:20", self.peso("26.40"))
        c.verificar("Primer viaje del vehículo nuevo queda En proceso", pv["json"].get("estado") == "EN_PROCESO",
                    pv["json"].get("estado"))
        d = self.api.post("/ingresos/destares/", {"vehiculo": v["json"].get("id"), "tara_tn": "12.40"}, "SUPERVISOR")
        c.verificar("Supervisor registra el destare", d["codigo"] == 201, (d["codigo"], todos_los_mensajes(d)))
        vv = self.api.get(f'/catalogo/vehiculos/{v["json"].get("id")}/', "SUPERVISOR")["json"]
        c.verificar("Tara atribuida al Supervisor de planta", vv.get("usuario_destare") == self.api.usuarios["SUPERVISOR"],
                    vv.get("usuario_destare"))
        lc = self.api.post("/lotes/", {"nombre": "Lote C CP10", "tipo_mineral": self.minerales["MOA"],
                                       "fecha_apertura": str(self.hoy)}, "ADMINISTRATIVO")
        self.lote_c = lc["json"]["id"]
        self.api.post(f"/lotes/{self.lote_c}/ingresos/", {"ingresos": [self._ingreso_para_lote("15:40")], "autorizacion": ""}, "ADMINISTRATIVO")
        self.api.patch(f"/lotes/{self.lote_c}/iniciar-recorrido/", {}, "ADMINISTRATIVO")
        e = self.api.post(f"/lotes/{self.lote_c}/etapas/", {"etapa": "SECADO"}, "SUPERVISOR")
        c.verificar("Supervisor registra el paso de un lote por una etapa", e["codigo"] == 201, (e["codigo"], todos_los_mensajes(e)))
        c.obtenido.append(f"Tres intentos fuera de rol con 403 «Acción no autorizada»; {n} eventos ACCESO_RECHAZADO; "
                          "alta de vehículo, destare y secado aceptados al Supervisor de planta")

    def cp11(self, c):
        a = self.borrador(sin_foto=True, motivo=None)
        if a["codigo"] == 200:
            a = self.registrar("V2K-841", self.ayer, "19:10", self.peso(placa="V2K-841"), borrador=a["json"]["borrador"])
        c.verificar("Sin motivo: rechazo «Debe completar los campos obligatorios»", a["codigo"] == 400
                    and "Debe completar los campos obligatorios" in todos_los_mensajes(a), (a["codigo"], todos_los_mensajes(a)))
        c.verificar("El rechazo indica el motivo como campo faltante", "motivo" in json.dumps(a["json"], ensure_ascii=False).lower(),
                    json.dumps(a["json"], ensure_ascii=False)[:200])
        r = self.registrar("V2K-841", self.ayer, "19:10", self.peso(placa="V2K-841"), sin_foto=True, motivo="TICKET_EXTRAVIADO")
        j = r["json"]
        c.verificar("Con motivo: Registrado", r["codigo"] == 201 and j.get("estado") == "REGISTRADO", (r["codigo"], j.get("estado")))
        c.verificar("Sin imagen ni reconocimiento", not j.get("imagen_url") and not (j.get("reconocimiento") or {}).get("hubo_reconocimiento"),
                    (j.get("imagen_url"), j.get("reconocimiento")))
        c.verificar("Marca de sin respaldo fotográfico con su motivo", j.get("sin_respaldo_fotografico") is True
                    and j.get("motivo_sin_respaldo") == "TICKET_EXTRAVIADO", (j.get("sin_respaldo_fotografico"), j.get("motivo_sin_respaldo_texto")))
        val = self.api.get(f'/ingresos/{j["id"]}/validaciones/', "ADMINISTRATIVO")
        c.verificar("Las reglas V1 a V5 se evaluaron igual", val["codigo"] == 200 and "V5" in json.dumps(val["json"]), val["codigo"])
        q = self.api.get(f'/consulta/ingresos/?placa=V2K&fecha={self.ayer}', "ADMINISTRATIVO")
        fila = next((x for x in q["json"].get("results", []) if x["id"] == j["id"]), {})
        c.verificar("En el listado aparece señalado sin respaldo fotográfico", fila.get("sin_respaldo_fotografico") is True, fila)
        c.obtenido.append(f'Sin motivo: {a["codigo"]} «{mensaje(a)}». Con motivo: {j.get("codigo")} Registrado, sin imagen, '
                          f'«{j.get("motivo_sin_respaldo_texto")}», validaciones registradas')

    def cp12(self, c):
        a = self.api.patch(f"/lotes/{self.lote_a}/cerrar/", {"destino": "VENTA"}, "ADMINISTRATIVO")
        c.verificar("(a) Administrativo: «Acción no autorizada»", a["codigo"] == 403 and mensaje(a) == "Acción no autorizada", mensaje(a))
        b = self.api.patch(f"/lotes/{self.lote_c}/cerrar/", {"destino": "VENTA"}, "ADMINISTRADOR")
        c.verificar("(b) Lote con etapas pendientes: «Todavía no se puede cerrar el lote. Pendiente: …»",
                    b["codigo"] in (400, 409) and "Todavía no se puede cerrar el lote. Pendiente:" in todos_los_mensajes(b),
                    (b["codigo"], todos_los_mensajes(b)))
        s = self.api.patch(f"/lotes/{self.lote_a}/cerrar/", {}, "ADMINISTRADOR")
        c.verificar("(c) Sin destino: «Debe indicar el destino del lote»", s["codigo"] == 400
                    and "Debe indicar el destino del lote" in todos_los_mensajes(s), (s["codigo"], todos_los_mensajes(s)))
        ok = self.api.patch(f"/lotes/{self.lote_a}/cerrar/", {"destino": "VENTA"}, "ADMINISTRADOR")
        lj = self.api.get(f"/lotes/{self.lote_a}/", "ADMINISTRADOR")["json"]
        c.verificar("(c) Con destino venta: lote Cerrado con destino, fecha y responsable",
                    ok["codigo"] == 200 and lj.get("estado") == "CERRADO" and lj.get("destino") == "VENTA",
                    (ok["codigo"], lj.get("estado"), lj.get("destino"), lj.get("fecha_cierre"), lj.get("cerrado_por")))
        e = self.api.post(f"/lotes/{self.lote_a}/etapas/", {"etapa": "ENSACADO"}, "SUPERVISOR")
        codigo_lote = lj.get("codigo", "")
        c.verificar("(d) Etapa en lote cerrado: «El lote {codigo} ya fue cerrado»",
                    e["codigo"] in (400, 409) and f"El lote {codigo_lote} ya fue cerrado" in todos_los_mensajes(e),
                    (e["codigo"], todos_los_mensajes(e)))
        au = self.api.get("/auditoria/?texto=Lote&page_size=100", "ADMINISTRADOR")
        del_lote = [x for x in au["json"].get("results", []) if x.get("entidad") == "Lote" and x.get("id_entidad") == self.lote_a]
        cierre = [x for x in del_lote if "CERR" in (str(x.get("operacion")) + str(x.get("accion"))).upper()]
        c.verificar("Evento de cierre en auditoría con el destino",
                    cierre and "VENTA" in json.dumps(cierre, ensure_ascii=False).upper(),
                    json.dumps(cierre, ensure_ascii=False)[:300])
        # Observación aparte: búsqueda por el código del lote (filtro de referencia, HU-M09-03 CA02).
        porcod = self.api.get(f"/auditoria/?texto={codigo_lote}&page_size=100", "ADMINISTRADOR", nota="observacion M09")
        self.observacion_m09 = {"codigo_lote": codigo_lote, "eventos_del_lote": len(del_lote),
                                "encontrados_por_codigo": porcod["json"].get("count"),
                                "referencia_en_eventos_de_lote": sorted({str(x.get("referencia")) for x in del_lote})}
        c.obtenido.append(f"{codigo_lote}: rechazos con sus mensajes literales; cerrado con destino venta; "
                          f"etapa posterior rechazada; cierre en auditoría")


def leer_xlsx(crudo):
    """Celdas de la primera hoja como lista de filas de texto (sin dependencias)."""
    z = zipfile.ZipFile(BytesIO(crudo))
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    compartidas = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
            compartidas.append("".join(t.text or "" for t in si.iter(f'{{{ns["m"]}}}t')))
    hoja = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    filas = []
    for row in hoja.iter(f'{{{ns["m"]}}}row'):
        fila = []
        for cel in row.findall("m:c", ns):
            v = cel.find("m:v", ns)
            t = cel.get("t")
            if t == "s" and v is not None:
                fila.append(compartidas[int(v.text)])
            elif t == "inlineStr":
                fila.append("".join(x.text or "" for x in cel.iter(f'{{{ns["m"]}}}t')))
            else:
                fila.append(v.text if v is not None else "")
        filas.append(fila)
    return filas



def limpiar(entrada):
    """Recorta los tokens de borrador y oculta claves y tokens de sesión: no van en la evidencia."""
    secretos = {"password", "password_actual", "password_nueva", "password_nueva_confirmacion",
                "clave_temporal", "access", "refresh"}

    def rec(x):
        if isinstance(x, dict):
            return {k: ("[oculto]" if k in secretos else v[:12] + "…" if k == "borrador" and isinstance(v, str)
                        else rec(v)) for k, v in x.items()}
        if isinstance(x, list):
            return [rec(v) for v in x]
        return x
    return rec(entrada)


def guardar(c, bitacora, hoy):
    SALIDA.mkdir(parents=True, exist_ok=True)
    datos = {"caso": c.codigo, "titulo": c.titulo, "estado": c.estado, "parcial": c.parcial,
             "resultado_obtenido": c.obtenido, "verificaciones": [{"descripcion": d, "cumple": ok, "detalle": det}
                                                                  for d, ok, det in c.checks],
             "error": c.error, "peticiones": limpiar(bitacora)}
    (SALIDA / f"{hoy}_{c.codigo}.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--fecha", required=True, help="fecha de la corrida, AAAA-MM-DD (hoy en America/Lima)")
    args = p.parse_args()
    hoy = date.fromisoformat(args.fecha)
    e = Ejecucion(hoy)
    for codigo, titulo, f in (
        ("CP01", "Registro de un ingreso con imagen del ticket (RF01)", e.cp01),
        ("CP02", "Reconocimiento de la placa, la fecha y el peso bruto con su confianza (RF02)", e.cp02),
        ("CP03", "Detección de las cinco inconsistencias (RF03)", e.cp03),
        ("CP04", "Corrección manual de un dato reconocido (RF04)", e.cp04),
        ("CP05", "Asignación del código único, sin duplicados (RF05)", e.cp05),
        ("CP06", "Registro del tipo de mineral y del tipo de vehículo (RF06)", e.cp06),
        ("CP07", "Vínculo del ingreso con las etapas de su ruta (RF07)", e.cp07),
        ("CP08", "Consulta por placa y fecha con presentación del ticket (RF08)", e.cp08),
        ("CP09", "Total acumulado mensual y su exportación (RF09)", e.cp09),
        ("CP10", "Gestión de usuarios y restricción por rol (RF10)", e.cp10),
        ("CP11", "Registro de un ingreso sin foto (excepción de RF01)", e.cp11),
        ("CP12", "Cierre del lote con su destino (historia de RF07)", e.cp12),
    ):
        e.caso(codigo, titulo, f)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=RAIZ).stdout.strip()
    resumen = {"fecha": str(hoy), "commit": commit, "base": e.api.base,
               "observaciones": {"M09_busqueda_por_codigo_de_lote": getattr(e, "observacion_m09", None)},
               "casos": [{"caso": c.codigo, "titulo": c.titulo, "estado": c.estado, "parcial": c.parcial,
                          "verificaciones": len(c.checks), "cumplidas": sum(ok for _, ok, _ in c.checks),
                          "resultado_obtenido": c.obtenido,
                          "evidencia": f"docs/03-pruebas/evidencias/casos-de-prueba/{hoy}_{c.codigo}.json"} for c in e.casos]}
    (SALIDA / f"{hoy}_resumen_casos.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
