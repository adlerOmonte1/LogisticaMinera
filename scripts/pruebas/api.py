"""Cliente mínimo de la API para ejecutar los casos de prueba (solo biblioteca estándar).

Las credenciales se leen del entorno de Postman (cuentas de prueba de
`cargar_datos_prueba`) y nunca se escriben en las evidencias.
"""

import json
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ENTORNO = RAIZ / "postman" / "entornos" / "local.postman_environment.json"


def _entorno():
    valores = json.loads(ENTORNO.read_text(encoding="utf-8"))["values"]
    return {v["key"]: v["value"] for v in valores}


class Api:
    def __init__(self, base=None):
        env = _entorno()
        self.base = (base or env["base_url"]).rstrip("/")
        self._cred = {
            "ADMINISTRADOR": (env["usuario_admin"], env["clave_admin"]),
            "ADMINISTRATIVO": (env["usuario_administrativo"], env["clave_administrativo"]),
            "SUPERVISOR": (env["usuario_supervisor"], env["clave_supervisor"]),
        }
        self.usuarios = {rol: c[0] for rol, c in self._cred.items()}
        self.tokens = {}
        self.bitacora = []  # cada petición con su respuesta, sin cabeceras ni claves

    def sesion(self, rol):
        usuario, clave = self._cred[rol]
        r = self._enviar("POST", "/auth/login/", {"username": usuario, "password": clave},
                         registrar=False)
        self.tokens[rol] = r["json"]["access"]
        return r

    def _enviar(self, metodo, ruta, cuerpo=None, rol=None, archivos=None, campos=None,
                registrar=True, nota=""):
        url = self.base + ruta
        cabeceras = {}
        datos = None
        if archivos is not None or campos is not None:
            limite = uuid.uuid4().hex
            partes = []
            for k, v in (campos or {}).items():
                partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
            for k, ruta_archivo in (archivos or {}).items():
                p = Path(ruta_archivo)
                tipo = "image/png" if p.suffix == ".png" else "image/jpeg" if p.suffix in (".jpg", ".jpeg") else "application/pdf"
                partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="{k}"; filename="{p.name}"\r\nContent-Type: {tipo}\r\n\r\n'.encode() + p.read_bytes() + b"\r\n")
            partes.append(f"--{limite}--\r\n".encode())
            datos = b"".join(partes)
            cabeceras["Content-Type"] = f"multipart/form-data; boundary={limite}"
        elif cuerpo is not None:
            datos = json.dumps(cuerpo).encode()
            cabeceras["Content-Type"] = "application/json"
        if rol:
            cabeceras["Authorization"] = f"Bearer {self.tokens[rol]}"
        req = urllib.request.Request(url, data=datos, method=metodo, headers=cabeceras)
        inicio = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                codigo, crudo, tipo = resp.status, resp.read(), resp.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            codigo, crudo, tipo = e.code, e.read(), e.headers.get("Content-Type", "")
        ms = round((time.perf_counter() - inicio) * 1000)
        cuerpo_json = None
        if "json" in tipo:
            cuerpo_json = json.loads(crudo or b"null")
        r = {"metodo": metodo, "ruta": ruta, "rol": rol, "codigo": codigo, "ms": ms,
             "tipo": tipo, "json": cuerpo_json, "bytes": len(crudo), "crudo": crudo}
        if registrar:
            entrada = {k: v for k, v in r.items() if k != "crudo"}
            if cuerpo is not None:
                entrada["enviado"] = cuerpo
            if campos:
                entrada["enviado_formulario"] = campos
            if archivos:
                entrada["archivos"] = {k: Path(v).name for k, v in archivos.items()}
            if nota:
                entrada["nota"] = nota
            self.bitacora.append(entrada)
        return r

    def get(self, ruta, rol, **kw):
        return self._enviar("GET", ruta, rol=rol, **kw)

    def post(self, ruta, cuerpo, rol, **kw):
        return self._enviar("POST", ruta, cuerpo, rol=rol, **kw)

    def patch(self, ruta, cuerpo, rol, **kw):
        return self._enviar("PATCH", ruta, cuerpo, rol=rol, **kw)

    def multipart(self, ruta, rol, archivos=None, campos=None, **kw):
        return self._enviar("POST", ruta, rol=rol, archivos=archivos, campos=campos, **kw)
