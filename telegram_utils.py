"""
telegram_utils.py
------------------
ESPN'ye geçişle DEĞİŞMEDİ. Kendi botunla (ücretsiz) Telegram'a mesaj
gönderir. Uzun mesajları Telegram'ın 4096 karakter sınırına uygun
şekilde böler ve gönderim başarısız olursa tam ayrıntıyı bildirir.
"""

import os
import requests

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

LIMITE_TELEGRAM = 4096
MARGEN_SEGURIDAD = 200
LIMITE_EFECTIVO = LIMITE_TELEGRAM - MARGEN_SEGURIDAD


def escapar_html(texto):
    if texto is None:
        return ""
    return str(texto).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _dividir_mensaje(texto, limite=LIMITE_EFECTIVO):
    if len(texto) <= limite:
        return [texto]

    partes = []
    lineas = texto.split("\n")
    actual = ""
    for linea in lineas:
        candidato = (actual + "\n" + linea) if actual else linea
        if len(candidato) > limite:
            if actual:
                partes.append(actual)
            if len(linea) > limite:
                for i in range(0, len(linea), limite):
                    partes.append(linea[i:i + limite])
                actual = ""
            else:
                actual = linea
        else:
            actual = candidato
    if actual:
        partes.append(actual)
    return partes


def _enviar_una_parte(texto, reply_markup=None):
    if not TOKEN or not CHAT_ID:
        print("[UYARI] TELEGRAM_BOT_TOKEN veya TELEGRAM_CHAT_ID eksik. Mesaj gönderilmedi:")
        print(texto)
        return False

    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = {"chat_id": CHAT_ID, "text": texto, "parse_mode": "HTML"}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    try:
        r = requests.post(url, json=payload, timeout=15)
        if not r.ok:
            print(f"[HATA] Telegram {r.status_code} yanıtı verdi: {r.text}")
        r.raise_for_status()
        return True
    except requests.exceptions.HTTPError as e:
        print(f"[HATA] Telegram mesajı gönderilemedi: {e}")
        return False
    except Exception as e:
        print(f"[HATA] Telegram mesajı gönderilemedi: {e}")
        return False


NOMBRE_PROYECTO = "Alertas Excel"  # önceden "Alertas ESPN" -- açık talep üzerine yeniden adlandırıldı, Ağustos 2026


def enviar_mensaje_telegram(texto, reply_markup=None):
    texto_con_encabezado = f"{texto}"
    partes = _dividir_mensaje(texto_con_encabezado)
    if len(partes) > 1:
        print(f"[BİLGİ] {len(texto_con_encabezado)} karakterlik mesaj Telegram sınırını aşıyor, "
              f"{len(partes)} parçaya bölünüyor.")

    exito_total = True
    for i, parte in enumerate(partes, start=1):
        prefijo = f"(parça {i}/{len(partes)})\n" if len(partes) > 1 else ""
        markup = reply_markup if i == len(partes) else None
        if not _enviar_una_parte(prefijo + parte, reply_markup=markup):
            exito_total = False
    return exito_total
