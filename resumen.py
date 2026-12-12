
"""
resumen.py
----------
FASE 2: Envia a Telegram un resumen de los partidos
de hoy y manana usando la fecha UTC exacta.
"""

import json
import datetime
from pathlib import Path

from telegram_utils import enviar_mensaje_telegram

DATA_DIR = Path(__file__).parent / "data"
ARCHIVO_PARTIDOS = DATA_DIR / "partidos_hoy.json"


def enviar_resumen():
    if not ARCHIVO_PARTIDOS.exists():
        enviar_mensaje_telegram(
            "Alertas XG\n\nNo hay partidos seleccionados para hoy."
        )
        return

    try:
        data = json.loads(
            ARCHIVO_PARTIDOS.read_text(encoding="utf-8")
        )
    except Exception as e:
        print(f"[resumen] Error leyendo archivo: {e}")
        enviar_mensaje_telegram(
            "Alertas XG\n\nError leyendo partidos del dia."
        )
        return

    hoy = datetime.datetime.now(
        datetime.timezone.utc
    ).date()

    manana = hoy + datetime.timedelta(days=1)

    partidos = data.get("partidos", [])
    partidos_actuales = []

    for p in partidos:
        fecha_str = p.get("fecha_utc", "")

        if not fecha_str:
            continue

        try:
            fecha_partido = datetime.datetime.fromisoformat(
                fecha_str.replace("Z", "+00:00")
            ).date()
        except (ValueError, TypeError):
            continue

        if fecha_partido in (hoy, manana):
            partidos_actuales.append(p)

    por_liga = {}

    for p in partidos_actuales:
        liga = p.get("liga", "Otra")
        por_liga[liga] = por_liga.get(liga, 0) + 1

    lineas = [
        "Alertas XG",
        f"📊 Resumen del {hoy.isoformat()}",
        "",
        f"Total partidos: {len(partidos_actuales)}",
        "(Hoy y manana, UTC)",
        "",
    ]

    for liga in sorted(por_liga):
        lineas.append(f"• {liga}: {por_liga[liga]}")

    if not partidos_actuales:
        lineas.append("No hay partidos con fecha valida.")

    msg = "\n".join(lineas)

    enviar_mensaje_telegram(msg)

    print(
        f"[resumen] Enviado: {len(partidos_actuales)} "
        f"partidos actuales de {len(por_liga)} ligas. "
        f"Archivo completo: {len(partidos)}"
    )


if __name__ == "__main__":
    enviar_resumen()
                
