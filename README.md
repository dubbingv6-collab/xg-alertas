# xg-alertas

ESPN'den canlı xG verisiyle baskı alarmları. 16 ligdeki maçları izleyen ve favori takım gol atmak üzereyken Telegram'dan haber veren otomatik bir sistem.

Kurallar, 199 bitmiş maçlık bir geriye dönük testle (`python backtest.py`) ayarlandı. Güncel tutma oranı: **%78** (önceki: %56).

## 5 Aşama

| Aşama | Ne zaman | Ne yapar |
|---|---|---|
| 1. Seçim | 04:00 | ESPN'den günün fikstürünü çeker |
| 2. Özet | 07:00 | Günün maç listesini Telegram'a gönderir |
| 3. Takip | 09:00-20:00 | Her 5-15 dk'da xG ve istatistikleri alır, alarmları değerlendirir |
| 4. Kapanış | 23:30 | Sonuçları alır, alarmları denetler, günü arşivler |
| Rapor | 06:00 (ertesi gün) | Alarm türüne göre tutma istatistikleri |

(Saatler Ekvador saatidir.)

## Alarm Türleri

| Emoji | Tür | Ne zaman | Ölçülen tutma |
|---|---|---|---|
| 🟠 | xG Baskısı | Favori 0-0'da baskın, dk 20-49, fark ≥ 0.80 | %88 |
| ⏰ | Kapanış | Favori 0-0'da baskın, dk 50-60, fark ≥ 0.80 | %67 |
| 🔵 | Genişletme | Favori önde ve baskısını sürdürüyor, dk 20-55, fark ≥ 0.70 | %77 |
| 🎯 | xG - Skor Farkı | Favori geride ama aşırı baskın (fark ≥ 1.50) | %100* |
| 🔴 | Favori olmayan baskın | Underdog baskın | kapalı |

\* Testte sadece 2 vaka: çok nadir ama aşırı güçlü bir sinyal olduğu için tutuluyor.

70. dakikadan sonra hiçbir alarm gönderilmez.

## 🔴 Neden Kapalı?

Testte underdog xG'de baskın olduğunda daha sonra gol atma oranı sadece %46 çıktı (yazı tura'dan kötü). Piyasa onu zaten daha zayıf takım olarak görüyor ve "baskı" çoğunlukla küçük örneklem gürültüsü. `PERMITIR_NO_FAVORITO=1` ortam değişkeniyle açılabilir ama önerilmez.

## Neden Sadece 0-0, 1-1 Değil?

0-0'da baskın takım sonradan %76 oranında gol atıyor. 1-1'de bu oran %57'ye düşüyor (test kümesinde %37): zaten açılmış bir maçta iki takım da gol atabileceğini göstermiş oluyor ve xG üstünlüğü etkisini kaybediyor.

## xG Nasıl Hesaplanır

ESPN xG yayınlamaz ama play-by-play içinde her şutun koordinatları vardır. Sistem, kaleye olan mesafe ve açıya dayalı bir lojistik model uygular:

```
xG = sigmoid(-1.85 - 0.08·mesafe_m + 2.40·açı_rad)
```

- Kafa vuruşları: ×0.65
- Penaltılar: 0.78
- Play-by-play eksikse (boxscore şutlarının %60'ından azı), her iki takım için hacme dayalı tahmin kullanılır (isabetli / isabetsiz / engellenen şutlar).

## Yanlış Alarm Filtreleri

- **Sadece favori:** Alarmlar yalnızca ESPN oranlarına göre favori olan takım baskın olduğunda verilir. `favorite` bayrağı varsa o kullanılır; lig sadece moneyline yayınlıyorsa (Ekvador, Kolombiya vb.) en düşük oran kullanılır. Oran yoksa alarm verilmez.
- **Baskı ve kapanış için sadece 0-0.**
- **Güncel baskı:** Son 15 dakikadaki xG farkı ≥ 0.05 olmalı, birikmiş fark ≥ 1.00 ise bu şart aranmaz.
- **Net pozisyonlar:** En az 1 pozisyon xG ≥ 0.30 olmalı, fark ≥ 1.00 ise aranmaz.
- **Bağlam:** Baskın takım 10 kişi oynuyorsa veya en az 2 isabetli şutu yoksa elenir.
- **Doğrulama:** Zayıf bir sinyal art arda iki okumada tekrarlanmalı.
- **Tekrar önleme:** Aynı maçta alarmlar arasında en az 6 dk, aynı türde 15 dk; xG farkı ≥ 0.30 artarsa istisna.

## Tutma Takibi

Her alarm, baskın takımı ve gönderim anındaki skoru kaydeder. Sonra:

- ✅ **TUTTU:** Baskın takım gol atarsa.
- ❌ **TUTMADI:** Rakip önce gol atarsa veya maç baskın takımın golü olmadan biterse.

Her şey `data/alertas_log.jsonl` dosyasına (sadece ekleme) kaydedilir ve Faz 1'in yeniden başlamalarından etkilenmez. Toplamı görmek için:

```
python alertas_log.py
```

## Geriye Dönük Test

```
python backtest.py               # motoru yerel önbellekle ölçer
python backtest.py --recolectar  # ESPN'den maçları yeniden indirir
```

199 maçla sonuç (eğitim/test doğrulaması):

```
EĞİTİM   56 alarm (0.57/maç)  TUTMA %80.4
TEST     68 alarm (0.68/maç)  TUTMA %76.5
TÜMÜ    124 alarm (0.62/maç)  TUTMA %78.2
```

Önceki sürüm 517 alarm (maç başına 2.60) üretiyor ve %55.9 tutturuyordu.

## Yapı

```
xg_engine.py            -> xG tabanlı alarm motoru
fetch_data.py           -> fikstürler, koordinatlardan xG, istatistikler, oranlar
seleccionar_partidos.py -> Faz 1: günün fikstürü (geçmişi korur)
resumen.py              -> Faz 2: maç öncesi özet
monitor.py              -> Faz 3: canlı takip + alarmlar + TUTTU/TUTMADI
cerrar_resultados.py    -> Faz 4: sonuçlar + denetim
reporte_diario.py       -> sabah 6 raporu
alertas_log.py          -> alarmların ve sonuçlarının kalıcı kaydı
backtest.py             -> bitmiş maçlarda tutma ölçümü
telegram_utils.py       -> Telegram mesaj gönderimi
estado_diario.py        -> "bugün yapıldı mı" kontrolü
```

## Yapılandırma

`xg_engine.py` içindeki eşikler:

- `UMBRAL_XG_DOMINANCIA = 0.80`: favori 0-0
- `UMBRAL_XG_AMPLIACION = 0.70`: favori önde
- `UMBRAL_XG_CIERRE = 0.80`: favori 0-0, son bölüm
- `UMBRAL_XG_REMARCADA = 1.50`: favori geride ama çok baskın
- `UMBRAL_XG_FUERTE = 0.90`: güçlü baskı (doğrulamayı atlar)
- `UMBRAL_XG_RECIENTE = 0.05`: son 15 dk'da minimum xG farkı
- `LIMITE_ALERTAS = 70`: herhangi bir alarm için son dakika
- `VENTANA_DEDUPLICACION = 15`: aynı türü tekrarlamama süresi (dk)

Ligler `fetch_data.py` içinde `LIGAS_ESPN` listesindedir.

## Gereksinimler

- Python 3.12+
- `requests>=2.31.0`
- `openpyxl>=3.1.0`

## GitHub Actions Secret'ları

| Ad | Değer |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Botunun token'ı (@BotFather) |
| `TELEGRAM_CHAT_ID` | Senin chat ID'n |
