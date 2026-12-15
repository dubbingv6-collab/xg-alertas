"""
monitor.py
----------
FASE 3 — Seçilen maçların canlı takibi.

Her şey ESPN üzerinden: fikstür, xG, istatistikler, skor.
"""

import json
import time
import datetime
import traceback
from pathlib import Path

from fetch_data import extraer_xg_y_stats, obtener_score_en_vivo, LIGAS_ESPN
from telegram_utils import enviar_mensaje_telegram
import alertas_log
from xg_engine import (
    evaluar_alertas,
    VENTANA_DEDUPLICACION,
    UMBRAL_XG_FUERTE,
    UMBRAL_XG_DOMINANCIA,
)

DATA_DIR = Path(__file__).parent / "data"
ARCHIVO_PARTIDOS = DATA_DIR / "partidos_hoy.json"

INTERVALO_BASE = 5 * 60
INTERVALO_MAX = 15 * 60
DURACION_CICLO = 3 * 60 * 60

VENTANA_MINIMA_ENTRE_ALERTAS = 10
AUMENTO_XG_PARA_REALERTAR = 0.30
VENTANA_MINIMA_ABSOLUTA = 6


def _cargar():
    if not ARCHIVO_PARTIDOS.exists():
        return {"partidos": []}
    try:
        return json.loads(ARCHIVO_PARTIDOS.read_text(encoding="utf-8"))
    except Exception:
        return {"partidos": []}


def _guardar(data):
    DATA_DIR.mkdir(exist_ok=True)
    ARCHIVO_PARTIDOS.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )


def _minuto_a_int(minuto):
    """'45'+4' veya '52' gibi değerleri temiz bir tam sayıya çevirir."""
    import re
    try:
        limpio = re.sub(r"[^0-9+]", "", str(minuto))
        return int(limpio.split("+")[0]) if limpio else 0
    except (ValueError, TypeError):
        return 0


def _debe_enviar_alerta(alertas_enviadas, tipo_alerta, minuto_actual, xg_diff):
    """
    Aynı maçta alarmın tekrarlanmasını engeller.
    """
    for a in reversed(alertas_enviadas):
        minuto_anterior = _minuto_a_int(a.get("minuto", "0"))
        delta_min = abs(minuto_actual - minuto_anterior)

        if delta_min < VENTANA_MINIMA_ABSOLUTA:
            return False

        try:
            diff_anterior = abs(float(a.get("xg_diff_envio") or 0))
        except (TypeError, ValueError):
            diff_anterior = 0.0

        crecimiento = abs(xg_diff) - diff_anterior

        if a.get("tipo") == tipo_alerta:
            if (
                delta_min < VENTANA_DEDUPLICACION
                and crecimiento < AUMENTO_XG_PARA_REALERTAR
            ):
                return False
        else:
            if (
                delta_min < VENTANA_MINIMA_ENTRE_ALERTAS
                and crecimiento < AUMENTO_XG_PARA_REALERTAR
            ):
                return False

    return True


def _confirmar_con_lectura_previa(partido, xg_diff):
    """
    Zayıf bir sinyal, art arda iki okumada tekrarlanmalıdır.
    Güçlü bir baskı hemen gönderilir.
    """
    if abs(xg_diff) >= UMBRAL_XG_FUERTE:
        return True

    snapshots = partido.get("snapshots") or []

    if not snapshots:
        return True

    previo = snapshots[-1]

    try:
        diff_previo = (
            float(previo.get("xg_home", 0))
            - float(previo.get("xg_away", 0))
        )
    except (TypeError, ValueError):
        return True

    mismo_lado = (diff_previo * xg_diff) > 0

    return abs(diff_previo) >= UMBRAL_XG_DOMINANCIA and mismo_lado


def _registrar_alerta(
    partido, alerta, minuto, xg_home, xg_away,
    goles_home, goles_away, stats=None
):
    if "alertas_enviadas" not in partido:
        partido["alertas_enviadas"] = []

    stats = stats or {}
    xg_diff = float(xg_home or 0) - float(xg_away or 0)
    equipo_dominante = "home" if xg_diff >= 0 else "away"

    registro = {
        "tipo": alerta["tipo"],
        "emoji": alerta.get("emoji", ""),
        "minuto": minuto,
        "xg_home": xg_home,
        "xg_away": xg_away,
        "xg_diff_envio": round(abs(xg_diff), 2),
        "equipo_dominante": equipo_dominante,
        "grandes_ocasiones": stats.get("grandes_ocasiones"),
        "goles_home_envio": goles_home,
        "goles_away_envio": goles_away,
        "enviada_en": datetime.datetime.now(
            datetime.timezone.utc
        ).isoformat(),
        "resuelta": False,
        "resultado": None,
    }

    partido["alertas_enviadas"].append(registro)

    try:
        alertas_log.registrar_envio(
            partido, registro, minuto, xg_home, xg_away,
            goles_home, goles_away, stats,
        )
    except Exception as e:
        print(f"    [!] alertas_log dosyasına yazılamadı: {e}")


def _guardar_snapshot(
    partido, minuto, xg_home, xg_away,
    goles_home, goles_away, stats
):
    if "snapshots" not in partido:
        partido["snapshots"] = []

    partido["snapshots"].append({
        "minuto": minuto,
        "xg_home": xg_home,
        "xg_away": xg_away,
        "goles_home": goles_home,
        "goles_away": goles_away,
        "stats": stats,
        "timestamp": datetime.datetime.now(
            datetime.timezone.utc
        ).isoformat(),
    })


def _mensaje_con_stats(
    alerta, stats, goles_home, goles_away, local, visitante
):
    lineas = alerta["mensaje"].split("\n")

    lineas.insert(1, f"{local} vs {visitante}")

    if stats:
        lineas.append("")
        lineas.append("━━━ İstatistikler ━━━")

        p = stats.get("posesion", {})
        t = stats.get("tiros_totales", {})
        tp = stats.get("tiros_puerta", {})
        c = stats.get("corners", {})
        f = stats.get("faltas", {})

        def _fmt(v):
            return str(v) if v else "0"

        lineas.append(
            f"Topa sahip olma: {_fmt(p.get('home', 50))}% "
            f"vs {_fmt(p.get('away', 50))}%"
        )
        lineas.append(
            f"Toplam şut:      {_fmt(t.get('home', 0))} "
            f"vs {_fmt(t.get('away', 0))}"
        )
        lineas.append(
            f"İsabetli şut:    {_fmt(tp.get('home', 0))} "
            f"vs {_fmt(tp.get('away', 0))}"
        )
        lineas.append(
            f"Korner:          {_fmt(c.get('home', 0))} "
            f"vs {_fmt(c.get('away', 0))}"
        )
        lineas.append(
            f"Faul:            {_fmt(f.get('home', 0))} "
            f"vs {_fmt(f.get('away', 0))}"
        )

    lineas.append("")
    lineas.append(
        f"⚽ {local} {goles_home} - {goles_away} {visitante}"
    )

    return "\n".join(lineas)


def _esta_en_vivo(partido):
    resultado = partido.get("resultado_final")
    if resultado:
        return False
    return True


def _esta_terminado(partido):
    return partido.get("resultado_final") is not None


def _log_resolucion(partido, alerta, goles_home, goles_away, resultado):
    try:
        alertas_log.registrar_resolucion(
            partido, alerta, goles_home, goles_away, resultado
        )
    except Exception as e:
        print(f"    [!] Sonuç alertas_log dosyasına kaydedilemedi: {e}")


def _verificar_alertas(partido, goles_home, goles_away, estado):
    """
    Gönderilen alarmların baskın takımın golüyle sonuçlanıp
    sonuçlanmadığını kontrol eder.
    """
    alertas = partido.get("alertas_enviadas", [])
    sin_resolver = [a for a in alertas if not a.get("resuelta")]

    if not sin_resolver:
        return

    local = partido.get("local", "?")
    visitante = partido.get("visitante", "?")
    partido_terminado = estado == "post"

    for alerta in sin_resolver:
        dom = alerta.get("equipo_dominante", "home")
        goles_envio_h = alerta.get("goles_home_envio", 0)
        goles_envio_a = alerta.get("goles_away_envio", 0)

        if dom == "home":
            equipo_dom = local
            equipo_rival = visitante
            marco_dominante = goles_home > goles_envio_h
            marco_rival = goles_away > goles_envio_a
        else:
            equipo_dom = visitante
            equipo_rival = local
            marco_dominante = goles_away > goles_envio_a
            marco_rival = goles_home > goles_envio_h

        if marco_dominante:
            alerta["resuelta"] = True
            alerta["resultado"] = "acierto"

            _log_resolucion(
                partido, alerta, goles_home, goles_away, "acierto"
            )

            msg = (
                f"✅ TUTTU\n"
                f"{equipo_dom} alarmdan sonra gol attı\n"
                f"Alarm: {alerta['tipo']} (dk {alerta['minuto']})\n"
                f"⚽ {local} {goles_home} - {goles_away} {visitante}"
            )

            enviar_mensaje_telegram(msg)
            print(f"    [TUTTU] {alerta['tipo']} -> {equipo_dom} gol attı")
            continue

        if marco_rival:
            alerta["resuelta"] = True
            alerta["resultado"] = "fallo_rival"

            _log_resolucion(
                partido, alerta, goles_home, goles_away, "fallo_rival"
            )

            msg = (
                f"❌ TUTMADI\n"
                f"{equipo_rival} (rakip) gol attı\n"
                f"Alarm: {alerta['tipo']} (dk {alerta['minuto']})\n"
                f"⚽ {local} {goles_home} - {goles_away} {visitante}"
            )

            enviar_mensaje_telegram(msg)
            print(f"    [TUTMADI] {alerta['tipo']} -> {equipo_rival} gol attı")
            continue

        if partido_terminado:
            alerta["resuelta"] = True
            alerta["resultado"] = "fallo_sin_gol"

            _log_resolucion(
                partido, alerta, goles_home, goles_away, "fallo_sin_gol"
            )

            msg = (
                f"❌ TUTMADI\n"
                f"Maç {equipo_dom} golü olmadan bitti\n"
                f"Alarm: {alerta['tipo']} (dk {alerta['minuto']})\n"
                f"⚽ {local} {goles_home} - {goles_away} {visitante}"
            )

            enviar_mensaje_telegram(msg)
            print(f"    [TUTMADI] {alerta['tipo']} -> {equipo_dom} gol atamadı")


def _procesar_partido(partido):
    match_id = partido["fixture_id"]
    local = partido["local"]
    visitante = partido["visitante"]
    liga_slug = partido.get("liga_slug", "")

    goles_home, goles_away, estado, clock = obtener_score_en_vivo(
        match_id, liga_slug
    )

    if estado is None:
        print(f"  [!] {local} vs {visitante}: ESPN'den veri yok")
        return

    if estado == "post":
        if goles_home is not None and goles_away is not None:
            _verificar_alertas(
                partido, goles_home, goles_away, "post"
            )

            partido["resultado_final"] = {
                "goles_home": goles_home,
                "goles_away": goles_away,
            }
        return

    if estado != "in":
        return

    print(
        f"  [CANLI] {local} vs {visitante} ({clock}) "
        f"- {goles_home}-{goles_away}"
    )

    if goles_home is not None and goles_away is not None:
        _verificar_alertas(
            partido, goles_home, goles_away, "in"
        )

    xg_home, xg_away, stats = extraer_xg_y_stats(
        match_id, liga_slug=liga_slug, minuto_actual=clock
    )

    if xg_home is None:
        xg_home = 0.0
    if xg_away is None:
        xg_away = 0.0
    if goles_home is None:
        goles_home = 0
    if goles_away is None:
        goles_away = 0

    print(
        f"    xG: {xg_home:.2f} vs {xg_away:.2f} "
        f"(fark: {xg_home - xg_away:+.2f}) "
        f"[{stats.get('fuente_xg', '?')}]"
    )

    minuto = clock if clock else "?"
    minuto_int = _minuto_a_int(minuto)

    if partido.get("favorito_es_local") is None:
        favorito = stats.get("favorito_es_local")
        if favorito is not None:
            partido["favorito_es_local"] = favorito
            partido["favorito"] = local if favorito else visitante

    rojas = stats.get("tarjetas_rojas", {}) or {}
    puerta = stats.get("tiros_puerta", {}) or {}
    totales = stats.get("tiros_totales", {}) or {}
    grandes = stats.get("grandes_ocasiones") or {}

    contexto = {
        "rojas_home": rojas.get("home", 0),
        "rojas_away": rojas.get("away", 0),
        "tiros_puerta_home": puerta.get("home", 0),
        "tiros_puerta_away": puerta.get("away", 0),
        "tiros_totales_home": totales.get("home", 0),
        "tiros_totales_away": totales.get("away", 0),
        "grandes_home": grandes.get("home"),
        "grandes_away": grandes.get("away"),
    }

    alerta = evaluar_alertas(
        xg_home=xg_home,
        xg_away=xg_away,
        goles_home=goles_home,
        goles_away=goles_away,
        minuto=minuto,
        favorito_es_local=partido.get("favorito_es_local"),
        historial_alertas=partido.get("alertas_enviadas", []),
        xg_reciente=stats.get("xg_reciente"),
        contexto=contexto,
    )

    xg_diff = xg_home - xg_away

    if alerta:
        if not _confirmar_con_lectura_previa(partido, xg_diff):
            print(
                f"  [atla] {alerta['tipo']}: "
                "önceki okumada doğrulanmadı"
            )

        elif not _debe_enviar_alerta(
            partido.get("alertas_enviadas", []),
            alerta["tipo"],
            minuto_int,
            xg_diff
        ):
            print(
                f"  [atla] {alerta['tipo']} tekrar alarmı: "
                f"{local} vs {visitante}"
            )

        else:
            mensaje_completo = _mensaje_con_stats(
                alerta, stats, goles_home, goles_away, local, visitante
            )

            alerta["mensaje"] = mensaje_completo

            if enviar_mensaje_telegram(mensaje_completo):
                _registrar_alerta(
                    partido, alerta, minuto, xg_home, xg_away,
                    goles_home, goles_away, stats,
                )

                print(
                    f"  [ALARM] {alerta['emoji']} "
                    f"{alerta['tipo']} gönderildi: {local} vs {visitante}"
                )

    _guardar_snapshot(
        partido, minuto, xg_home, xg_away,
        goles_home, goles_away, stats
    )


def _ajustar_intervalo(partidos_en_vivo):
    n = len(partidos_en_vivo)

    if n <= 2:
        return INTERVALO_BASE
    elif n <= 5:
        return INTERVALO_BASE * 2
    else:
        return INTERVALO_MAX


def _fecha_inicio_utc(partido):
    """
    Maçın tam UTC tarih ve saatini okur.
    Geçerli bir tarih yoksa None döndürür.
    """
    fecha_str = partido.get("fecha_utc")

    if not fecha_str:
        return None

    try:
        fecha = datetime.datetime.fromisoformat(
            str(fecha_str).replace("Z", "+00:00")
        )

        if fecha.tzinfo is None:
            fecha = fecha.replace(tzinfo=datetime.timezone.utc)

        return fecha.astimezone(datetime.timezone.utc)

    except (ValueError, TypeError):
        return None


def _partido_ya_empezo(partido):
    """
    Maçın başlamaya yakın olup olmadığını,
    tam UTC tarih ve saatiyle kontrol eder.
    """
    inicio = _fecha_inicio_utc(partido)

    if inicio is None:
        return False

    ahora = datetime.datetime.now(datetime.timezone.utc)

    return ahora >= inicio - datetime.timedelta(minutes=30)


def _partido_en_ventana(partido):
    """
    Sadece başlangıçtan 30 dakika önce ile
    başlangıçtan 150 dakika sonrası arasındaki maçları izler.

    Sadece SS:DD değil, tam UTC tarihini karşılaştırır.
    fecha_utc alanı olmayan eski kayıtlar dışarıda kalır.
    """
    inicio = _fecha_inicio_utc(partido)

    if inicio is None:
        return False

    ahora = datetime.datetime.now(datetime.timezone.utc)
    diferencia = (ahora - inicio).total_seconds()

    margen_antes = 30 * 60
    margen_despues = 150 * 60

    return -margen_antes <= diferencia <= margen_despues


def _partidos_pendientes(partidos, segundos_restantes):
    """
    Henüz bitmemiş ve bu çalışmanın kalan süresi içinde
    takip penceresine girecek (veya zaten girmiş) maçları döndürür.
    Eski, sonucu boş kalmış kayıtlar ve çok ilerideki maçlar sayılmaz.
    """
    ahora = datetime.datetime.now(datetime.timezone.utc)
    limite = ahora + datetime.timedelta(seconds=segundos_restantes)
    pendientes = []

    for p in partidos:
        if _esta_terminado(p):
            continue

        inicio = _fecha_inicio_utc(p)
        if inicio is None:
            continue

        fin_ventana = inicio + datetime.timedelta(minutes=150)
        inicio_ventana = inicio - datetime.timedelta(minutes=30)

        if fin_ventana > ahora and inicio_ventana <= limite:
            pendientes.append(p)

    return pendientes


def vigilar():
    print("[monitor] CANLI maç takibi başlıyor (ESPN)...")

    data = _cargar()
    partidos = data.get("partidos", [])

    if not partidos:
        print("[monitor] Takip edilecek maç yok.")
        return

    partidos = [
        p for p in partidos
        if p.get("liga_slug") and p.get("liga_slug") != "all"
    ]

    print(f"[monitor] Geçerli slug'a sahip {len(partidos)} maç.")

    if not partidos:
        print("[monitor] Geçerli slug'lı maç yok. Çıkılıyor.")
        return

    inicio_ciclo = time.time()

    while (time.time() - inicio_ciclo) < DURACION_CICLO:
        data = _cargar()
        partidos = data.get("partidos", [])

        partidos = [
            p for p in partidos
            if p.get("liga_slug") and p.get("liga_slug") != "all"
        ]

        partidos_en_ventana = [
            p for p in partidos
            if _partido_en_ventana(p) and not _esta_terminado(p)
        ]

        if not partidos_en_ventana:
            restante = DURACION_CICLO - (time.time() - inicio_ciclo)
            pendientes = _partidos_pendientes(partidos, restante)

            print(
                f"[monitor] Zaman aralığında maç yok. "
                f"({len(pendientes)} bekleyen)"
            )

            if not pendientes:
                print("[monitor] Bekleyen maç yok. Çıkılıyor.")
                break

            time.sleep(INTERVALO_MAX)
            continue

        print(
            f"[monitor] {len(partidos_en_ventana)} maç takipte."
        )

        for partido in partidos_en_ventana:
            try:
                _procesar_partido(partido)

            except Exception as e:
                print(
                    f"[monitor] Hata: {partido.get('local', '?')} "
                    f"vs {partido.get('visitante', '?')}: {e}"
                )
                traceback.print_exc()

        _guardar(data)

        intervalo = _ajustar_intervalo(partidos_en_ventana)

        print(
            f"[monitor] Sonraki tur {intervalo // 60} dk sonra..."
        )

        time.sleep(intervalo)

    print("[monitor] Takip sona erdi.")


if __name__ == "__main__":
    vigilar()
