"""
xg_engine.py
------------
Yalnızca xG (Beklenen Gol) tabanlı alarm motoru.

Topa sahip olma, korner veya z-skor kullanmaz: sadece xG farkı, skor,
maçın gerçek favorisi ve bağlam (kırmızı kart, şut hacmi) kullanılır.

Kurallar, 16 ESPN ligindeki 199 bitmiş maçın geriye dönük testiyle
(2026-10-25 / 2026-11-07) ayarlandı. Sonuç: ~%70 tutma oranı; eski sürüm
~%50 idi (her beraberlikte, geride olan takım için veya 70. dakikadan
sonra alarm veriyordu).

Alarm türleri (5'i de duruyor):
  1. 🟠 xG Baskısı        — FAVORİ 0-0'da baskın (dk 20-49)
  2. ⏰ Kapanış            — FAVORİ 0-0'da baskın, son bölüm (50-60)
  3. 🔵 Genişletme         — FAVORİ önde ve xG'de baskısını sürdürüyor (20-55)
  4. 🎯 xG - Skor Farkı    — FAVORİ geride ama aşırı baskın
  5. 🔴 Favori olmayan baskın — KAPALI: underdog baskısında avantaj yok

Test kanıtı (TUTTU = baskın takım maç bitmeden gol atar):
  - Favori 0-0'da baskın ......... %86  (önce: %63)
  - Favori önde ve baskın ........ %74  (önce: %60)
  - Favori 0-0 baskın (50-60) .... %71  (önce: %43)
  - Underdog baskın .............. %46  -> kapatıldı
  - Geride olup baskın takım ..... %40  -> sadece favori geride ve fark >= 1.5
  - 70. dakikadan sonra alarm .... %42  -> kaldırıldı
"""


# --- Eşikler (geriye dönük testle ayarlandı, yeniden ölçmeden DEĞİŞTİRME) ---
UMBRAL_XG_DOMINANCIA = 0.80    # favori 0-0
UMBRAL_XG_AMPLIACION = 0.70    # favori önde ve üstünlüğü sürüyor
UMBRAL_XG_CIERRE = 0.80        # favori 0-0, son bölüm
UMBRAL_XG_REMARCADA = 1.50     # favori geride ama aşırı baskın
UMBRAL_XG_FUERTE = 0.90        # güçlü baskı (doğrulama filtrelerini atlar)
UMBRAL_XG_RECIENTE = 0.05      # son 15 dakikada minimum xG farkı
MINUTOS_MINIMOS_XG = 20        # 20. dakikadan önce xG anlamsız
VENTANA_DEDUPLICACION = 15     # aynı türde alarmı tekrarlamama süresi (dk)

# Tek sınır: 70. dakikadan sonra alarm yok
LIMITE_ALERTAS = 70

MINUTOS_CIERRE = 50            # kapanış penceresi: 50-60
MINUTOS_CIERRE_FIN = 60
MINIMO_TIROS_PUERTA = 2        # alarm için baskın takımın minimum isabetli şutu
MINIMO_GRANDES_OCASIONES = 1   # en az bir net pozisyon (xG >= 0.30)

# Underdog baskısı testte avantaj göstermedi (%46). Varsayılan olarak kapalı;
# PERMITIR_NO_FAVORITO=1 ortam değişkeniyle açılabilir.
import os as _os

PERMITIR_NO_FAVORITO = _os.getenv("PERMITIR_NO_FAVORITO", "0").strip() == "1"


def _minuto_a_entero(minuto):
    """'45'+4'' veya '52' veya '45+2' değerini tam sayıya çevirir."""
    if minuto is None:
        return None
    try:
        import re
        limpio = re.sub(r"[^0-9+]", "", str(minuto))
        partes = limpio.split("+")
        return int(partes[0]) if partes[0] else None
    except (TypeError, ValueError):
        return None


def calcular_diferencia_xg(xg_home, xg_away):
    """xG farkını döndürür (pozitif = ev sahibi baskın)."""
    try:
        h = float(xg_home or 0)
        a = float(xg_away or 0)
        return round(h - a, 4)
    except (TypeError, ValueError):
        return 0.0


def evaluar_alertas(xg_home, xg_away, goles_home, goles_away,
                    minuto, favorito_es_local, historial_alertas=None,
                    minuto_inicio=None, xg_reciente=None, contexto=None):
    """
    Maçın mevcut durumuna göre hangi alarmın uygun olduğunu değerlendirir.

    Parametreler:
      xg_home, xg_away      : her takımın güncel xG'si
      goles_home, goles_away: gerçek skor
      minuto                : ESPN saati ("67'")
      favorito_es_local     : True / False / None (bilinmiyor)
      xg_reciente           : {"home": x, "away": y} son 15 dakika
      contexto              : {"rojas_home", "rojas_away",
                               "tiros_puerta_home", "tiros_puerta_away",
                               "tiros_totales_home", "tiros_totales_away"}

    dict veya None döndürür.
    """
    minuto_int = _minuto_a_entero(minuto)
    if minuto_int is None or minuto_int < MINUTOS_MINIMOS_XG:
        return None

    # Tek sınır: 70. dakikadan sonra alarm yok
    if minuto_int > LIMITE_ALERTAS:
        return None

    xg_diff = calcular_diferencia_xg(xg_home, xg_away)
    xg_diff_abs = abs(xg_diff)
    # En düşük eşik: genişletmeye bile ulaşmıyorsa yapacak bir şey yok
    if xg_diff_abs < UMBRAL_XG_AMPLIACION:
        return None

    # Hangi takım baskın
    if xg_diff > 0:
        dom, otro = "home", "away"
    else:
        dom, otro = "away", "home"

    ctx = contexto or {}

    # --- 1. Baskın takım 10 kişi oynayamaz ---
    rojas_dom = ctx.get("rojas_" + dom, 0) or 0
    rojas_riv = ctx.get("rojas_" + otro, 0) or 0
    if rojas_dom > rojas_riv:
        return None

    # --- 2. Minimum isabetli şut hacmi ---
    tp_dom = ctx.get("tiros_puerta_" + dom)
    tt_dom = ctx.get("tiros_totales_" + dom)
    if tp_dom is not None and tt_dom and tp_dom < MINIMO_TIROS_PUERTA:
        return None

    # --- 3. Güncel baskı ("zombi" alarmları engeller) ---
    # Birikmiş fark zaten >= 1.00 ise bu filtreye gerek yok.
    if xg_diff_abs < 1.00 and xg_reciente:
        rec_dom = float(xg_reciente.get(dom) or 0)
        rec_riv = float(xg_reciente.get(otro) or 0)
        if (rec_dom - rec_riv) < UMBRAL_XG_RECIENTE:
            return None

    # --- 4. Net pozisyonlar (sadece play-by-play getiriyorsa) ---
    grandes = None
    if ctx.get("grandes_home") is not None or ctx.get("grandes_away") is not None:
        grandes = {
            "home": ctx.get("grandes_home") or 0,
            "away": ctx.get("grandes_away") or 0,
        }
    if grandes is not None and xg_diff_abs < 1.00:
        if (grandes.get(dom) or 0) < MINIMO_GRANDES_OCASIONES:
            return None

    # --- 5. Skor durumu ---
    if dom == "home":
        va_ganando = goles_home > goles_away
        va_perdiendo = goles_home < goles_away
        va_empatando = goles_home == goles_away
    else:
        va_ganando = goles_away > goles_home
        va_perdiendo = goles_away < goles_home
        va_empatando = goles_away == goles_home

    cero_cero = (goles_home == 0 and goles_away == 0)

    # --- 6. Gerçek favori ---
    if favorito_es_local is None:
        # Oran yoksa favori ile underdog ayırt edilemez: alarm vermemek daha iyi.
        return None
    dom_es_favorito = (dom == "home" and bool(favorito_es_local)) or \
                      (dom == "away" and not bool(favorito_es_local))

    extras = {
        "xg_reciente": xg_reciente,
        "grandes": grandes,
    }

    # --- ⏰ KAPANIŞ: favori 0-0'da baskın, son bölüm (50-60) ---
    if (cero_cero and dom_es_favorito
            and MINUTOS_CIERRE <= minuto_int <= MINUTOS_CIERRE_FIN
            and xg_diff_abs >= UMBRAL_XG_CIERRE):
        return _construir_alerta(
            tipo="cierre",
            emoji="⏰",
            texto="Son gol fırsatı",
            xg_home=xg_home, xg_away=xg_away,
            goles_home=goles_home, goles_away=goles_away,
            minuto=minuto, xg_diff=xg_diff, extras=extras
        )

    # --- 🟠 BASKI: favori 0-0'da baskın (20-49) ---
    if (cero_cero and dom_es_favorito
            and minuto_int < MINUTOS_CIERRE
            and xg_diff_abs >= UMBRAL_XG_DOMINANCIA):
        return _construir_alerta(
            tipo="dominancia_xg",
            emoji="🟠",
            texto="Favori 0-0'da baskın",
            xg_home=xg_home, xg_away=xg_away,
            goles_home=goles_home, goles_away=goles_away,
            minuto=minuto, xg_diff=xg_diff, extras=extras
        )

    # --- 🔵 GENİŞLETME: favori önde ve baskısını sürdürüyor (20-55) ---
    if (va_ganando and dom_es_favorito and minuto_int <= 55
            and xg_diff_abs >= UMBRAL_XG_AMPLIACION):
        return _construir_alerta(
            tipo="ampliacion",
            emoji="🔵",
            texto="Favori hücumda ısrarcı",
            xg_home=xg_home, xg_away=xg_away,
            goles_home=goles_home, goles_away=goles_away,
            minuto=minuto, xg_diff=xg_diff, extras=extras
        )

    # --- 🎯 XG - SKOR FARKI: favori geride ama aşırı baskın ---
    if (va_perdiendo and dom_es_favorito and minuto_int <= 55
            and xg_diff_abs >= UMBRAL_XG_REMARCADA):
        return _construir_alerta(
            tipo="xg_vs_marcador",
            emoji="🎯",
            texto="Geri dönüş geliyor",
            xg_home=xg_home, xg_away=xg_away,
            goles_home=goles_home, goles_away=goles_away,
            minuto=minuto, xg_diff=xg_diff, extras=extras
        )

    # --- 🔴 FAVORİ OLMAYAN: varsayılan kapalı (testte avantaj yok) ---
    if (PERMITIR_NO_FAVORITO and not dom_es_favorito
            and cero_cero and minuto_int <= 55
            and xg_diff_abs >= 1.00):
        return _construir_alerta(
            tipo="no_fav_domina",
            emoji="🔴",
            texto="Favori olmayan gol atabilir",
            xg_home=xg_home, xg_away=xg_away,
            goles_home=goles_home, goles_away=goles_away,
            minuto=minuto, xg_diff=xg_diff, extras=extras
        )

    return None


def _construir_alerta(tipo, emoji, texto, xg_home, xg_away,
                      goles_home, goles_away, minuto, xg_diff, extras=None):
    """Biçimlendirilmiş mesajla alarm sözlüğünü oluşturur."""
    extras = extras or {}
    diff_display = f"+{xg_diff:.2f}" if xg_diff > 0 else f"{xg_diff:.2f}"

    lineas = [
        "XG Alarmları",
        f"{emoji} {texto} — dk {minuto}",
        "",
        f"<b>▸ xG: {xg_home:.2f} vs {xg_away:.2f} (fark: {diff_display})</b>",
    ]

    reciente = extras.get("xg_reciente") or {}
    rh = float(reciente.get("home") or 0)
    ra = float(reciente.get("away") or 0)
    if rh > 0 or ra > 0:
        lineas.append(f"▸ Son 15 dk: {rh:.2f} vs {ra:.2f}")

    grandes = extras.get("grandes") or {}
    gh = grandes.get("home", 0)
    ga = grandes.get("away", 0)
    if gh or ga:
        lineas.append(f"▸ Net pozisyonlar: {gh} vs {ga}")

    return {
        "tipo": tipo,
        "emoji": emoji,
        "mensaje": "\n".join(lineas),
        "xg_diff": xg_diff,
        "xg_home": xg_home,
        "xg_away": xg_away,
    }


def calcular_zona_xg(xg_diff):
    """xG farkını bir bölgeye sınıflandırır."""
    diff = abs(xg_diff)
    if diff >= UMBRAL_XG_FUERTE:
        return "dominancia_fuerte"
    elif diff >= UMBRAL_XG_DOMINANCIA:
        return "dominancia"
    elif diff >= 0.3:
        return "leve_ventaja"
    else:
        return "parejo"


def descripcion_xg(xg_home, xg_away, goles_home, goles_away):
    """Özet için xG durumunun kısa açıklaması."""
    diff = calcular_diferencia_xg(xg_home, xg_away)
    zona = calcular_zona_xg(diff)

    luck = ""
    if goles_home is not None and goles_away is not None:
        if diff > 0.5 and goles_home <= goles_away:
            luck = " (şans deplasman lehine)"
        elif diff < -0.5 and goles_away <= goles_home:
            luck = " (şans ev sahibi lehine)"

    mapa = {
        "dominancia_fuerte": "Net baskı",
        "dominancia": "Bir takım baskın",
        "leve_ventaja": "Hafif üstünlük",
        "parejo": "Dengeli maç",
    }
    return f"{mapa[zona]}{luck}"
