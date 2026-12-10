# CrisisLab Mini — veri sözlüğü

Tüm değerler, aksi belirtilmedikçe tamsayıdır. Her şey KURGUSALDIR.
Birimler: aid unit (birim) = bir kişinin bir günlük temel erzakı; maliyet = kC (kurgusal kilo-kredi);
süre = gün (onarım) veya saat (konvoy); seyahat = dakika.

| dosya | sütunlar | anlamı |
|---|---|---|
| communities.csv | id, name, x, y, population, daily_demand, initial_stock, priority | Topluluklar. `priority` 1-3 (3 = en kırılgan). |
| warehouses.csv | id, x, y, initial_stock, daily_replenishment | Depolar. İkmal 2. günden itibaren her sabah gelir. |
| packages.csv | id, warehouse_id, cost, units | Satın alma seçenekleri (Görev 1). Her paket en fazla bir kez; 1. gün kendi deposuna girer. |
| nodes.csv | id, type, x, y | Ağ düğümleri (warehouse, junction, community); harita koordinatları 0..999. |
| roads.csv | id, u, v, length, travel_min, repair_days | Çift yönlü yollar. `travel_min` hasarsız seyahat süresi. |
| routes.csv | community_id, warehouse_id, road_ids, travel_min | Her topluluğun SABİT güzergâhı: kendi deposundan en kısa süreli yol (yol id'leri `;` ile). |
| damage.csv | scenario, seed, road_id, multiplier, earliest_repair_day | Gün 1 deprem hasarı. multiplier 0 = kapalı; 0.25/0.5/0.75 = kapasite/hız düşmüş. Listede olmayan yol hasarsızdır. `baseline` senaryosunda hasar yoktur. |
| repair_jobs.csv | scenario, seed, job_id, road_id, start, finish, benefit | Görev 2: tek ekip için sabit pencereli işler. Ekip start..finish-1 günlerinde çalışır, yol finish gününden itibaren açıktır. `benefit` = floor(Σ priority·daily_demand · (1 − multiplier) · (15 − finish) / 100), toplam güzergâhı bu yoldan geçen topluluklar üzerinden (diğer hasarlı yolları dikkate almayan TAHMİN). Yalnızca benefit > 0 olan işler listelenir. |
| convoy_jobs.csv | scenario, seed, community_id, warehouse_id, reachable, processing_h, deadline_h, daily_demand, priority | Görev 3: ilk dalga konvoy işleri. `processing_h` = ceil((2·hasarlı seyahat dk + 60)/60) + boşaltma saati; `deadline_h` = 24·initial_stock // daily_demand + hane rezervi (2-12 sa). reachable = 0 ise güzergâhta kapalı yol vardır (processing_h boş). |
| instance_meta.json | - | Parametreler, sayımlar, kaynak. |

Senaryolar: baseline (seed 0, yalnızca convoy_jobs), earthquake_mild / earthquake_moderate / earthquake_severe
(seed 2027-2031). Hasar çizelgeleri CrisisLab'ın gün-1 deprem olaylarının aynısıdır.
