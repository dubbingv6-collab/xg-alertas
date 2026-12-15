"""
resumen.py
----------
FASE 2: Bugün ve yarın oynanacak maçların özetini
UTC tarihine göre Telegram'a gönderir.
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
            "XG Alarmları\n\nBugün için seçilmiş maç yok."
        )
        return

    try:
        data = json.loads(
            ARCHIVO_PARTIDOS.read_text(encoding="utf-8")
        )
    except Exception as e:
        print(f"[resumen] Dosya okunurken hata: {e}")
        enviar_mensaje_telegram(
            "XG Alarmları\n\nGünün maçları okunurken hata oluştu."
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
        liga = p.get("liga", "Diğer")
        por_liga[liga] = por_liga.get(liga, 0) + 1

    lineas = [
        "XG Alarmları",
        f"📊 Günün özeti: {hoy.isoformat()}",
        "",
        f"Toplam maç: {len(partidos_actuales)}",
        "(Bugün ve yarın, UTC)",
        "",
    ]

    for liga in sorted(por_liga):
        lineas.append(f"• {liga}: {por_liga[liga]}")

    if not partidos_actuales:
        lineas.append("Geçerli tarihli maç yok.")

    msg = "\n".join(lineas)

    enviar_mensaje_telegram(msg)

    print(
        f"[resumen] Gönderildi: {len(por_liga)} ligden "
        f"{len(partidos_actuales)} güncel maç. "
        f"Toplam dosya: {len(partidos)}"
    )


if __name__ == "__main__":
    enviar_resumen()
