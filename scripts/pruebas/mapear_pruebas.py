"""Relaciona cada prueba automatizada con su caso CP-HU-Mxx-nn-nn y su criterio de aceptación.

Uso:
    python scripts/pruebas/mapear_pruebas.py docs/03-pruebas/evidencias/suites-automatizadas/AAAA-MM-DD_suite_pytest_junit.xml

Lee los criterios de docs/modulos/M*/HU.md y las reglas de requerimientos/reglas_negocio.md, y el
resultado de cada prueba del XML de JUnit que deja pytest. La nomenclatura es la de
convenciones_codigo.md §1 y PLAN_DE_TRABAJO.md §6.2: `test_hu_m03_01_ca02_...` verifica el criterio
CA02 de HU-M03-01, es decir, el caso CP-HU-M03-01-02. Una prueba puede citar varios criterios
(`..._ca04_y_ca05_...`). Escribe docs/03-pruebas/evidencias/casos-por-criterio/casos_por_criterio.json.
"""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

RAIZ = Path(__file__).resolve().parents[2]
MODULOS = RAIZ / "docs" / "modulos"
SALIDA = RAIZ / "docs" / "03-pruebas" / "evidencias" / "casos-por-criterio" / "casos_por_criterio.json"

HU_CA = re.compile(r"^test_hu_m(\d\d)_(\d\d)((?:_(?:y_)?ca\d\d)+)", re.I)
RN = re.compile(r"^test_rn_m(\d\d)_(\d\d)", re.I)


def criterios():
    out = {}
    for f in sorted(MODULOS.glob("M*/HU.md")):
        texto = f.read_text(encoding="utf-8")
        partes = re.split(r"^## (HU-M\d\d-\d\d) — (.+)$", texto, flags=re.M)
        for i in range(1, len(partes), 3):
            hu, titulo, cuerpo = partes[i], partes[i + 1].strip(), partes[i + 2]
            for m in re.finditer(r"\*\*(CA\d\d)\.\*\*(.+?)(?=\n>?\s*\n|\n> \*\*CA|\Z)", cuerpo, re.S):
                enunciado = " ".join(x.strip(" >") for x in m.group(2).splitlines()).strip()
                ca = m.group(1)
                out[f"{hu} {ca}"] = {"hu": hu, "titulo_hu": titulo, "ca": ca, "enunciado": enunciado,
                                     "cp": f"CP-{hu}-{ca[2:]}", "modulo": hu[3:6]}
    return out


def reglas():
    out = {}
    for f in sorted(MODULOS.glob("M*/requerimientos/reglas_negocio.md")):
        for m in re.finditer(r"^\| (RN-M\d\d-\d\d) \| (.+?) \|", f.read_text(encoding="utf-8"), re.M):
            out[m.group(1)] = m.group(2).strip()
    return out


def resultados(junit):
    raiz = ET.parse(junit).getroot()
    for caso in raiz.iter("testcase"):
        nombre = caso.get("name").split("[")[0]
        estado = "Aprobada"
        if caso.find("failure") is not None or caso.find("error") is not None:
            estado = "Fallida"
        elif caso.find("skipped") is not None:
            estado = "Omitida"
        yield caso.get("classname"), nombre, estado


def main():
    junit = Path(sys.argv[1])
    cas, rns = criterios(), reglas()
    por_criterio, por_regla = defaultdict(list), defaultdict(list)
    sin_codigo, total = [], 0
    for clase, nombre, estado in resultados(junit):
        total += 1
        m = HU_CA.match(nombre)
        if m:
            hu = f"HU-M{m.group(1)}-{m.group(2)}"
            for ca in re.findall(r"ca(\d\d)", m.group(3), re.I):
                por_criterio[f"{hu} CA{ca}"].append({"prueba": nombre, "clase": clase, "estado": estado})
            continue
        m = RN.match(nombre)
        if m:
            por_regla[f"RN-M{m.group(1)}-{m.group(2)}"].append({"prueba": nombre, "clase": clase, "estado": estado})
            continue
        sin_codigo.append({"prueba": nombre, "clase": clase, "estado": estado})

    filas = []
    for clave, d in cas.items():
        pruebas = por_criterio.get(clave, [])
        if not pruebas:
            resultado = "Sin prueba automatizada"
        elif all(p["estado"] == "Aprobada" for p in pruebas):
            resultado = "Aprobado"
        else:
            resultado = "Rechazado"
        filas.append({**d, "pruebas": pruebas, "resultado": resultado})
    citados_sin_definir = sorted(set(por_criterio) - set(cas))

    datos = {
        "junit": junit.name,
        "pruebas_ejecutadas": total,
        "criterios_definidos": len(cas),
        "criterios_con_prueba": sum(1 for f in filas if f["pruebas"]),
        "criterios_aprobados": sum(1 for f in filas if f["resultado"] == "Aprobado"),
        "criterios_rechazados": sum(1 for f in filas if f["resultado"] == "Rechazado"),
        "criterios_sin_prueba": [f["cp"] for f in filas if not f["pruebas"]],
        "reglas_definidas": len(rns),
        "reglas_con_prueba": sum(1 for r in rns if r in por_regla),
        "reglas_sin_prueba": sorted(r for r in rns if r not in por_regla),
        "pruebas_por_criterio": sum(len(v) for v in por_criterio.values()),
        "pruebas_por_regla": sum(len(v) for v in por_regla.values()),
        "pruebas_sin_codigo": sin_codigo,
        "criterios_citados_no_definidos": citados_sin_definir,
        "casos": filas,
    }
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    for k in ("pruebas_ejecutadas", "criterios_definidos", "criterios_con_prueba", "criterios_aprobados",
              "criterios_rechazados", "reglas_definidas", "reglas_con_prueba", "pruebas_por_criterio", "pruebas_por_regla"):
        print(f"{k}: {datos[k]}")
    print("criterios sin prueba:", datos["criterios_sin_prueba"])
    print("reglas sin prueba:", len(datos["reglas_sin_prueba"]), datos["reglas_sin_prueba"][:10])
    print("pruebas sin código:", len(sin_codigo))
    print("citados no definidos:", citados_sin_definir)


if __name__ == "__main__":
    main()
