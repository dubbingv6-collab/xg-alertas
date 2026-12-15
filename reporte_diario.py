"""
reporte_diario.py
-----------------
Sabah 6 raporunu Telegram'a gönderir: sonuçlar ve
alarm türüne göre tutma oranı.
"""

import json
import datetime
from pathlib import Path

from telegram_utils import enviar_mensaje_telegram, escapar_html
from estado_diario import ya_se_hizo, marcar_hecho
from alertas_log import formatear_resumen

DATA_DIR = Path(__file__).parent / "data"
DIR_HISTORIAL_DIAS = DATA_DIR / "historial_dias"


def _cargar_historial(fecha):
    """Belirli bir günün geçmişini yükler."""
    archivo = DIR_HISTORIAL_DIAS / f"{fecha}.json"
    if not archivo.exists():
        return []
    try:
        return json.loads(archivo.read_text(encoding="utf-8"))
    except Exception:
        return []


def _calcular_estadisticas(partidos):
    """Alarm türüne göre tutma istatistiklerini hesaplar."""
    stats = {}
    for p in partidos:
        for a in p.get("alertas_enviadas", []):
            tipo = a.get("tipo", "desconocido")
            if tipo not in stats:
                stats[tipo] = {"total": 0, "aciertos": 0}
            stats[tipo]["total"] += 1
            if a.get("acierto"):
                stats[tipo]["aciertos"] += 1
    return stats


def _emoji_tipo(tipo):
    """Her alarm türü için emojiyi döndürür."""
    mapa = {
        "dominancia_xg": "🟠",
        "no_fav_domina": "🔴",
        "xg_vs_marcador": "🎯",
        "cierre": "⏰",
        "ampliacion": "🔵",
    }
    return mapa.get(tipo, "❓")


def _nombre_tipo(tipo):
    """Her alarm türü için okunabilir ad."""
    mapa = {
        "dominancia_xg": "xG Baskısı",
        "no_fav_domina": "Favori Olmayan Baskın",
        "xg_vs_marcador": "xG - Skor Farkı",
        "cierre": "Kapanış",
        "ampliacion": "Genişletme",
    }
    return mapa.get(tipo, tipo)


def generar_reporte(fecha=None):
    """Günlük raporu oluşturur ve Telegram'a gönderir."""
    if ya_se_hizo("reporte"):
        print("[rapor] Bugünün raporu zaten gönderildi.")
        return

    if fecha is None:
        ayer = datetime.date.today() - datetime.timedelta(days=1)
        fecha = ayer.isoformat()

    partidos = _cargar_historial(fecha)
    if not partidos:
        print(f"[rapor] {fecha} için geçmiş kaydı yok.")
        return

    stats = _calcular_estadisticas(partidos)
    total_alertas = sum(s["total"] for s in stats.values())
    total_aciertos = sum(s["aciertos"] for s in stats.values())
    pct_total = round(total_aciertos / total_alertas * 100, 1) if total_alertas > 0 else 0

    lineas = [
        f"<b>📊 Günlük rapor — {fecha}</b>",
        f"",
        f"Maç sayısı: {len(partidos)}",
        f"Toplam alarm: {total_alertas}",
        f"Tutan: {total_aciertos} (%{pct_total})",
        f"",
        f"<b>Alarm türüne göre:</b>",
    ]

    for tipo, s in sorted(stats.items()):
        emoji = _emoji_tipo(tipo)
        nombre = _nombre_tipo(tipo)
        pct = round(s["aciertos"] / s["total"] * 100, 1) if s["total"] > 0 else 0
        barra = "█" * int(pct / 10) + "░" * (10 - int(pct / 10))
        lineas.append(f"  {emoji} {nombre}: {s['aciertos']}/{s['total']} (%{pct}) {barra}")

    # Maç detayları
    lineas.append("")
    lineas.append("<b>Detay:</b>")
    for p in partidos:
        resultado = p.get("resultado_final", {})
        goles_h = resultado.get("goles_home", "?")
        goles_a = resultado.get("goles_away", "?")
        alertas = p.get("alertas_enviadas", [])
        aciertos = sum(1 for a in alertas if a.get("acierto"))

        xg_h = None
        xg_a = None
        snapshots = p.get("snapshots", [])
        if snapshots:
            xg_h = snapshots[-1].get("xg_home")
            xg_a = snapshots[-1].get("xg_away")

        xg_str = ""
        if xg_h is not None and xg_a is not None:
            xg_str = f" (xG: {xg_h:.2f} - {xg_a:.2f})"

        lineas.append(
            f"  {escapar_html(p.get('local', '?'))} {goles_h} - {goles_a} "
            f"{escapar_html(p.get('visitante', '?'))}{xg_str}"
        )
        if alertas:
            lineas.append(f"    Alarm: {len(alertas)}, Tutan: {aciertos}")

    # Kalıcı kayıttan tüm zamanların toplamı (Faz 1'den etkilenmez)
    try:
        acumulado = formatear_resumen()
        if acumulado and "Sin alertas" not in acumulado:
            lineas.append("")
            lineas.append(acumulado)
    except Exception as e:
        print(f"[rapor] alertas_log okunamadı: {e}")

    texto = "\n".join(lineas)

    print(f"[rapor] {fecha} raporu gönderiliyor...")
    exito = enviar_mensaje_telegram(texto)

    if exito:
        marcar_hecho("reporte")
        print("[rapor] Rapor gönderildi.")
    else:
        print("[rapor] Rapor gönderilirken hata oluştu.")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--fecha", help="Tarih YYYY-MM-DD (varsayılan: dün)")
    args = parser.parse_args()
    generar_reporte(fecha=args.fecha)
