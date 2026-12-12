"""
seleccionar_partidos.py
-----------------------
FASE 1: Obtiene partidos del dia y del dia siguiente desde ESPN.

Guarda la fecha UTC exacta de cada partido para que el monitor
pueda distinguir partidos actuales de partidos antiguos.

Conserva el historial de alertas, snapshots y resultados.
"""

import datetime
import json
from pathlib import Path

from fetch_data import obtener_fixtures_por_fecha

DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)
ARCHIVO_SALIDA = DATA_DIR / "partidos_hoy.json"
VERSION_SELECCION = 4


def _partido_para_vigilar(fx):
    """Construye el registro del partido para partidos_hoy.json."""

    fav = fx.get("_favorito_es_local")

    if fav is True:
        nombre_fav = fx["teams"]["home"]["name"]
    elif fav is False:
        nombre_fav = fx["teams"]["away"]["name"]
    else:
        nombre_fav = ""

    return {
        "fixture_id": str(fx["fixture"]["id"]),
        "fecha_utc": fx.get("fixture", {}).get("date", ""),
        "liga_slug": fx.get("_liga_slug", ""),
        "liga": fx["league"]["name"],
        "liga_pais": fx["league"]["country"],
        "local": fx["teams"]["home"]["name"],
        "visitante": fx["teams"]["away"]["name"],
        "home_id": fx["teams"]["home"]["id"],
        "away_id": fx["teams"]["away"]["id"],
        "hora_utc": fx.get("_hora_utc", ""),
        "favorito": nombre_fav,
        "favorito_es_local": fav,
        "tipo_pronostico": "monitoreo_automatico",
        "confianza": "",
        "cuota_local": None,
        "cuota_visitante": None,
        "seleccionado_en": datetime.datetime.now(
            datetime.timezone.utc
        ).isoformat(),
        "version_seleccion": VERSION_SELECCION,
        "alertas_enviadas": [],
        "snapshots": [],
        "resultado_final": None,
    }


def _cargar_existentes():
    """Carga partidos existentes sin perder historial."""

    if not ARCHIVO_SALIDA.exists():
        return None, []

    try:
        data = json.loads(
            ARCHIVO_SALIDA.read_text(encoding="utf-8")
        )

        partidos = data.get("partidos", [])
        fecha_archivo = data.get("fecha", "")

        hoy = datetime.datetime.now(
            datetime.timezone.utc
        ).date()

        try:
            fecha = datetime.date.fromisoformat(fecha_archivo)
        except (TypeError, ValueError):
            fecha = None

        if fecha is None or abs((fecha - hoy).days) <= 1:
            return data, partidos

        # Conservar partidos antiguos que tengan alertas pendientes.
        pendientes = [
            p for p in partidos
            if p.get("alertas_enviadas")
            and p.get("resultado_final") is None
        ]

        if pendientes:
            return data, pendientes

    except Exception as e:
        print(f"[seleccion] Error leyendo archivo anterior: {e}")

    return None, []


CAMPOS_METADATA = (
    "fecha_utc",
    "liga_slug",
    "liga",
    "liga_pais",
    "local",
    "visitante",
    "home_id",
    "away_id",
    "hora_utc",
    "favorito",
    "favorito_es_local",
)


def _actualizar_metadata(partido, fx):
    """Actualiza datos ESPN sin borrar el historial."""

    nuevo = _partido_para_vigilar(fx)

    for campo in CAMPOS_METADATA:
        valor = nuevo.get(campo)

        if valor in (None, ""):
            continue

        partido[campo] = valor

    partido["actualizado_en"] = datetime.datetime.now(
        datetime.timezone.utc
    ).isoformat()

    partido["version_seleccion"] = VERSION_SELECCION


def seleccionar(forzar=False):

    hoy = datetime.datetime.now(
        datetime.timezone.utc
    ).date()

    fecha_iso = hoy.isoformat()

    data_existente, partidos_existentes = _cargar_existentes()

    por_id = {
        str(p["fixture_id"]): p
        for p in partidos_existentes
    }

    if por_id and not forzar:
        print(
            f"[seleccion] Ya hay {len(por_id)} partidos "
            "seleccionados. Use --forzar para complementar."
        )
        return partidos_existentes

    # Consultar hoy y mañana en UTC.
    fechas = [
        fecha_iso,
        (hoy + datetime.timedelta(days=1)).isoformat(),
    ]

    fixtures = []
    vistos = set()

    for fecha in fechas:
        print(
            f"[seleccion] Buscando partidos del {fecha} en ESPN..."
        )

        for fx in obtener_fixtures_por_fecha(fecha):

            fid = str(fx["fixture"]["id"])

            if fid in vistos:
                continue

            # No añadir partidos terminados que sean nuevos.
            if fx.get("_estado") == "post" and fid not in por_id:
                continue

            vistos.add(fid)
            fixtures.append(fx)

    if not fixtures:
        print("[seleccion] No se encontraron fixtures en ESPN.")
        return partidos_existentes

    nuevos = 0
    actualizados = 0

    for fx in fixtures:

        fid = str(fx["fixture"]["id"])
        existente = por_id.get(fid)

        if existente is None:

            partido = _partido_para_vigilar(fx)

            partidos_existentes.append(partido)
            por_id[fid] = partido

            nuevos += 1

        elif forzar:

            _actualizar_metadata(existente, fx)
            actualizados += 1

    # Conservar los partidos que no aparecen en la consulta ESPN.
    # Sus alertas y snapshots no se eliminan.

    fecha_salida = fecha_iso

    if data_existente:
        try:
            previa = datetime.date.fromisoformat(
                data_existente.get("fecha", "")
            )

            if previa > hoy:
                fecha_salida = previa.isoformat()

        except (TypeError, ValueError):
            pass

    salida = {
        "fecha": fecha_salida,
        "generado": datetime.datetime.now(
            datetime.timezone.utc
        ).isoformat(),
        "total": len(partidos_existentes),
        "partidos": partidos_existentes,
    }

    DATA_DIR.mkdir(exist_ok=True)

    ARCHIVO_SALIDA.write_text(
        json.dumps(
            salida,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8",
    )

    ligas = set(
        p["liga"] for p in partidos_existentes
    )

    print(
        f"\n[seleccion] {len(partidos_existentes)} partidos total "
        f"({nuevos} nuevos, {actualizados} actualizados) "
        f"de {len(ligas)} liga(s)."
    )

    for liga in sorted(ligas):

        count = sum(
            1 for p in partidos_existentes
            if p["liga"] == liga
        )

        print(f"  - {liga}: {count}")

    return partidos_existentes


if __name__ == "__main__":

    import argparse

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--forzar",
        action="store_true"
    )

    args = parser.parse_args()

    seleccionar(forzar=args.forzar)
