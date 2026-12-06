"""
Algoritma Analizi — Proje
Crisis Lab — Dinamik Programlama ve Greedy

============================================================
STUDENT TEMPLATE — TODO ile işaretli bölümleri doldurun
============================================================

Öğrenci Adı:    Yunus Emre Coşkun
Öğrenci No:     2021221055

Talimatlar:
    1. Bu dosyada "TODO" araması yapın — doldurmanız gereken 6 bölüm var
       (+1 isteğe bağlı bonus).
    2. TODO bölümleri DIŞINDAKİ hiçbir kodu değiştirmeyin.
    3. Yalnızca Python standart kütüphanesi (+ grafikler için matplotlib).
       Hazır knapsack / scheduling / optimizasyon kütüphaneleri (numpy, scipy,
       pulp, ortools, networkx ...) KULLANMAYIN. bisect ve heapq serbesttir.
    4. Deterministik olun: hash() ve tohumsuz rastgelelik kullanmayın,
       belirtilen eşitlik (tie) kurallarına uyun.
    5. Çalıştırın:  python student_template.py
       (önce birim testler, sonra deneyler, en sonda grafikler)

Bu projedeki tüm sayılar KURGUSALDIR. "Deprem" yalnızca sentetik bir
hasar çizelgesinin adıdır; hiçbir sonuç gerçek bir afet için tahmin değildir.
"""

import csv
import itertools
import json
import math
import platform
import random
import sys
import time
from bisect import bisect_right
from collections import namedtuple
from fractions import Fraction
from pathlib import Path

# matplotlib yüklü değilse grafik çizimi atlanır
try:
    import matplotlib
    matplotlib.use("Agg")  # Ekran gerektirmeyen backend
    import matplotlib.pyplot as plt
    HAS_MATPLOTLIB = True
except Exception:
    HAS_MATPLOTLIB = False
    print("UYARI: matplotlib yüklü değil. Grafikler atlanacak.")
    print("Kurulum: pip install matplotlib\n")

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "results"
SEEDS = (2027, 2028, 2029, 2030, 2031)
HORIZON = 14                       # gün
MAX_TABLE_CELLS = 20_000_000       # (n+1)*(B+1) tablosu için bellek koruması


# ============================================================
# PART 0: Veri modeli ve yükleyiciler (PROVIDED — DEĞİŞTİRMEYİN)
# ============================================================

Package = namedtuple("Package", "id warehouse_id cost units")
RepairJob = namedtuple("RepairJob", "id road_id start finish benefit")
ConvoyJob = namedtuple("ConvoyJob", "id warehouse_id processing deadline demand priority")
Community = namedtuple("Community", "id name x y population daily_demand initial_stock priority")
Warehouse = namedtuple("Warehouse", "id x y initial_stock daily_replenishment")

# Görev 1 sonucu
SelectionResult = namedtuple(
    "SelectionResult", "policy selected_ids total_units total_cost operations table_cells runtime_s")
# Görev 2 sonucu (selected_ids: seçilen işler, ZAMAN SIRASINDA)
ScheduleResult = namedtuple("ScheduleResult", "policy selected_ids total_benefit operations runtime_s")
# Görev 3 sonucu: bir konvoy işinin zamanlaması
ConvoySlot = namedtuple("ConvoySlot", "id start finish lateness")


def _read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Instance:
    """Bir veri katmanı (data/<tier>/).  Alanlar:
        communities  {id: Community}         warehouses {id: Warehouse}
        packages     [Package]               routes     {community_id: (warehouse_id, [road_id, ...])}
        damage       {(scenario, seed): {road_id: Fraction(multiplier)}}
        repair_jobs  {(scenario, seed): [RepairJob]}
        convoy_rows  {(scenario, seed): [satır sözlüğü]}
        meta         instance_meta.json içeriği
    """

    def __init__(self, tier, data_dir=DATA_DIR):
        d = Path(data_dir) / tier
        self.tier = tier
        self.meta = json.loads((d / "instance_meta.json").read_text(encoding="utf-8"))
        self.budget = int(self.meta["procurement_budget"])
        self.communities = {}
        for r in _read_csv(d / "communities.csv"):
            self.communities[r["id"]] = Community(r["id"], r["name"], int(r["x"]), int(r["y"]),
                                                  int(r["population"]), int(r["daily_demand"]),
                                                  int(r["initial_stock"]), int(r["priority"]))
        self.warehouses = {r["id"]: Warehouse(r["id"], int(r["x"]), int(r["y"]), int(r["initial_stock"]),
                                              int(r["daily_replenishment"]))
                           for r in _read_csv(d / "warehouses.csv")}
        self.packages = [Package(r["id"], r["warehouse_id"], int(r["cost"]), int(r["units"]))
                         for r in _read_csv(d / "packages.csv")]
        self.routes = {r["community_id"]: (r["warehouse_id"], [x for x in r["road_ids"].split(";") if x])
                       for r in _read_csv(d / "routes.csv")}
        self.damage = {}
        for r in _read_csv(d / "damage.csv"):
            key = (r["scenario"], int(r["seed"]))
            self.damage.setdefault(key, {})[r["road_id"]] = Fraction(r["multiplier"])
        self.repair_jobs = {}
        for r in _read_csv(d / "repair_jobs.csv"):
            key = (r["scenario"], int(r["seed"]))
            self.repair_jobs.setdefault(key, []).append(
                RepairJob(r["job_id"], r["road_id"], int(r["start"]), int(r["finish"]), int(r["benefit"])))
        self.convoy_rows = {}
        for r in _read_csv(d / "convoy_jobs.csv"):
            self.convoy_rows.setdefault((r["scenario"], int(r["seed"])), []).append(r)

    def jobs(self, scenario, seed):
        """O senaryonun onarım işleri (boş olabilir)."""
        return list(self.repair_jobs.get((scenario, seed), []))

    def convoy_jobs(self, scenario, seed):
        """{warehouse_id: [ConvoyJob]} (yalnızca ULAŞILABİLİR topluluklar) ve ulaşılamayanların listesi."""
        by_w, unreachable = {}, []
        for r in self.convoy_rows.get((scenario, seed), []):
            if r["reachable"] != "1":
                unreachable.append(r["community_id"])
                continue
            by_w.setdefault(r["warehouse_id"], []).append(
                ConvoyJob(r["community_id"], r["warehouse_id"], int(r["processing_h"]), int(r["deadline_h"]),
                          int(r["daily_demand"]), int(r["priority"])))
        return by_w, unreachable


def check_budget(budget):
    if not isinstance(budget, int) or isinstance(budget, bool) or budget < 0:
        raise ValueError(f"budget negatif olmayan bir int olmalı, gelen: {budget!r}")


def check_packages(packages):
    seen = set()
    for p in packages:
        if p.id in seen:
            raise ValueError(f"tekrarlanan paket id {p.id}")
        seen.add(p.id)
        if not (isinstance(p.cost, int) and isinstance(p.units, int)) or p.cost <= 0 or p.units <= 0:
            raise ValueError(f"paket {p.id}: cost ve units pozitif int olmalı")


def ratio_sort_key(p):
    """Greedy sırası: units/cost AZALAN (tam kesir), sonra daha çok units,
    sonra daha düşük cost, sonra artan id."""
    return (-Fraction(p.units, p.cost), -p.units, p.cost, p.id)


def job_sort_key(j):
    """Görev 2'de işlerin ortak sırası: bitiş, sonra başlangıç, sonra id."""
    return (j.finish, j.start, j.id)


def verify_selection(packages, budget, res):
    """Seçimi bağımsız olarak yeniden hesaplar. Hata mesajlarının listesini döndürür."""
    by_id = {p.id: p for p in packages}
    if any(i not in by_id for i in res.selected_ids):
        return ["bilinmeyen paket id"]
    errs = []
    if len(set(res.selected_ids)) != len(res.selected_ids):
        errs.append("bir paket birden fazla seçilmiş")
    cost = sum(by_id[i].cost for i in res.selected_ids)
    units = sum(by_id[i].units for i in res.selected_ids)
    if cost != res.total_cost:
        errs.append(f"bildirilen maliyet {res.total_cost} != {cost}")
    if units != res.total_units:
        errs.append(f"bildirilen units {res.total_units} != {units}")
    if cost > budget:
        errs.append(f"maliyet {cost} bütçeyi ({budget}) aşıyor")
    if list(res.selected_ids) != sorted(res.selected_ids):
        errs.append("selected_ids sıralı olmalı")
    return errs


def verify_schedule(jobs, res):
    """Seçilen işler çakışmıyor mu, toplam fayda doğru mu? Hata listesini döndürür."""
    by_id = {j.id: j for j in jobs}
    if any(i not in by_id for i in res.selected_ids):
        return ["bilinmeyen iş id"]
    chosen = [by_id[i] for i in res.selected_ids]
    errs = []
    if len(set(res.selected_ids)) != len(chosen):
        errs.append("bir iş birden fazla seçilmiş")
    if chosen != sorted(chosen, key=job_sort_key):
        errs.append("selected_ids zaman sırasında (job_sort_key) olmalı")
    for a, b in zip(chosen, chosen[1:]):
        if a.finish > b.start:
            errs.append(f"{a.id} ve {b.id} çakışıyor")
    if sum(j.benefit for j in chosen) != res.total_benefit:
        errs.append("total_benefit seçilen işlerin toplamına eşit değil")
    return errs


# ---- Hazır baseline'lar (karşılaştırma için) -----------------------------------
def random_selection(packages, budget, seed):
    """Baseline: id sırası -> random.Random(seed).shuffle -> sığanı al."""
    check_budget(budget)
    check_packages(packages)
    t0 = time.perf_counter()
    order = sorted(packages, key=lambda p: p.id)
    random.Random(seed).shuffle(order)
    left, chosen = budget, []
    for p in order:
        if p.cost <= left:
            chosen.append(p)
            left -= p.cost
    return SelectionResult("random", tuple(sorted(p.id for p in chosen)), sum(p.units for p in chosen),
                           sum(p.cost for p in chosen), len(order), 0, time.perf_counter() - t0)


def greedy_max_benefit(jobs):
    """Baseline: en büyük faydalı iş önce (eşitlikte job_sort_key); seçilenlerle
    çakışmıyorsa al."""
    t0 = time.perf_counter()
    chosen = []
    for j in sorted(jobs, key=lambda j: (-j.benefit,) + job_sort_key(j)):
        if all(j.finish <= c.start or c.finish <= j.start for c in chosen):
            chosen.append(j)
    chosen.sort(key=job_sort_key)
    return ScheduleResult("max_benefit", tuple(j.id for j in chosen), sum(j.benefit for j in chosen),
                          len(jobs), time.perf_counter() - t0)


def fifo_order(jobs):
    """Baseline: topluluk id sırası."""
    return [j.id for j in sorted(jobs, key=lambda j: j.id)]


def spt_order(jobs):
    """Baseline: en kısa işlem süresi önce (Shortest Processing Time)."""
    return [j.id for j in sorted(jobs, key=lambda j: (j.processing, j.deadline, j.id))]


def priority_order(jobs):
    """Baseline: en yüksek öncelik önce, sonra son teslim, sonra id."""
    return [j.id for j in sorted(jobs, key=lambda j: (-j.priority, j.deadline, j.id))]


# ============================================================
# PART 1: Görev 1 — Yardım paketi satın alma (TODO 1a, 1b)
# ============================================================

def greedy_ratio_selection(packages, budget):
    """Oran greedy'si.

    Paketleri ratio_sort_key ile sıralayın (units/cost azalan; eşitlikte daha
    çok units, daha düşük cost, id).  Listeyi baştan sona dolaşın; paket kalan
    bütçeye SIĞIYORSA alın, sığmıyorsa ATLAYIP devam edin (durmayın).

    Döndürün: SelectionResult("greedy", sıralı id tuple'ı, toplam units,
              toplam cost, operations=incelenen paket sayısı, table_cells=0,
              runtime_s=time.perf_counter() farkı)
    Önce check_budget(budget) ve check_packages(packages) çağırın.
    """
    # TODO 1a: greedy_ratio_selection'ı implement edin (5 puan)
    check_budget(budget)
    check_packages(packages)
    t0 = time.perf_counter()
    remaining = budget
    chosen = []
    for p in sorted(packages, key=ratio_sort_key):
        if p.cost <= remaining:
            chosen.append(p)
            remaining -= p.cost
    return SelectionResult("greedy", tuple(sorted(p.id for p in chosen)),
                           sum(p.units for p in chosen), sum(p.cost for p in chosen),
                           len(packages), 0, time.perf_counter() - t0)


def knapsack_01(packages, budget):
    """Optimal 0/1 knapsack: bütçe içinde toplam units'i maksimize et.

    Paketleri ARTAN id sırasında işleyin (i = 1..n):
        K[0][b] = 0
        K[i][b] = K[i-1][b]                                   eğer cost_i > b
                = max(K[i-1][b], units_i + K[i-1][b - cost_i]) aksi halde
    Eşitlik kuralı: iki seçenek eşitse i'yi ALMAYIN.
    (n, budget) hücresinden geriye doğru giderek (traceback) GERÇEK seçimi bulun.

    Döndürün: SelectionResult("dp", sıralı id tuple'ı, units, cost,
              operations=n*(budget+1), table_cells=(n+1)*(budget+1), runtime_s)
    Tabloyu ayırmadan ÖNCE: (n+1)*(budget+1) > MAX_TABLE_CELLS ise MemoryError.
    Önce check_budget ve check_packages çağırın.
    """
    # TODO 1b: knapsack_01'i implement edin (15 puan)
    check_budget(budget)
    check_packages(packages)
    t0 = time.perf_counter()
    items = sorted(packages, key=lambda p: p.id)
    n = len(items)
    cells = (n + 1) * (budget + 1)
    if cells > MAX_TABLE_CELLS:
        raise MemoryError(f"knapsack tablosu çok büyük: {cells} hücre > {MAX_TABLE_CELLS}")

    K = [[0] * (budget + 1)]
    for p in items:
        prev = K[-1]
        row = prev[:]
        for b in range(p.cost, budget + 1):
            take = p.units + prev[b - p.cost]
            if take > prev[b]:
                row[b] = take
        K.append(row)

    chosen = []
    b = budget
    for i in range(n, 0, -1):
        if K[i][b] != K[i - 1][b]:
            chosen.append(items[i - 1])
            b -= items[i - 1].cost

    return SelectionResult("dp", tuple(sorted(p.id for p in chosen)),
                           sum(p.units for p in chosen), sum(p.cost for p in chosen),
                           n * (budget + 1), cells, time.perf_counter() - t0)


# ============================================================
# PART 2: Görev 2 — Tek onarım ekibinin çizelgesi (TODO 2a, 2b)
# ============================================================
# Bir iş j, [start, finish) yarı-açık aralığını kaplar: ekip start..finish-1
# günlerinde çalışır, yol finish gününden itibaren kullanılabilir.
# i ve j UYUMLU  <=>  i.finish <= j.start  veya  j.finish <= i.start.

def greedy_earliest_finish(jobs):
    """Earliest-finish-time greedy (ağırlıksız interval scheduling için optimal).

    İşleri job_sort_key ile sıralayın; son seçilen işin bitişinden önce
    başlamayan her işi alın.
    Döndürün: ScheduleResult("earliest_finish", zaman sıralı id tuple'ı,
              toplam benefit, operations=len(jobs), runtime_s)
    """
    # TODO 2a: greedy_earliest_finish'i implement edin (5 puan)
    t0 = time.perf_counter()
    chosen = []
    last_finish = None
    for j in sorted(jobs, key=job_sort_key):
        if last_finish is None or j.start >= last_finish:
            chosen.append(j)
            last_finish = j.finish
    return ScheduleResult("earliest_finish", tuple(j.id for j in chosen),
                          sum(j.benefit for j in chosen), len(jobs), time.perf_counter() - t0)


def weighted_interval_scheduling(jobs):
    """Weighted Interval Scheduling (dinamik programlama).

    1. İşleri job_sort_key ile sıralayın: 1..n
    2. p(j) = j ile uyumlu olan ve j'den önce gelen en büyük indeks
             (finish_i <= start_j); yoksa 0.  bisect_right kullanın: O(log n)
    3. M[0] = 0;  M[j] = max(M[j-1], benefit_j + M[p(j)])
       Eşitlik kuralı: iki seçenek eşitse j'yi ALMAYIN.
    4. Traceback ile seçilen işleri bulun (iteratif — özyineleme yok).

    Döndürün: ScheduleResult("wis", zaman sıralı id tuple'ı, M[n],
              operations=n, runtime_s).   Karmaşıklık: O(n log n).
    """
    # TODO 2b: weighted_interval_scheduling'i implement edin (15 puan)
    t0 = time.perf_counter()
    ordered = sorted(jobs, key=job_sort_key)
    n = len(ordered)
    finishes = [j.finish for j in ordered]

    p = [0] * (n + 1)
    for idx, j in enumerate(ordered, start=1):
        p[idx] = bisect_right(finishes, j.start, 0, idx - 1)

    M = [0] * (n + 1)
    for idx, j in enumerate(ordered, start=1):
        M[idx] = max(M[idx - 1], j.benefit + M[p[idx]])

    chosen = []
    idx = n
    while idx > 0:
        j = ordered[idx - 1]
        if j.benefit + M[p[idx]] > M[idx - 1]:
            chosen.append(j)
            idx = p[idx]
        else:
            idx -= 1
    chosen.reverse()

    return ScheduleResult("wis", tuple(j.id for j in chosen), M[n], n, time.perf_counter() - t0)


# ============================================================
# PART 3: Görev 3 — İlk konvoy dalgası (TODO 3a, 3b)
# ============================================================
# Her depo tek bir konvoy ekibine sahiptir. ConvoyJob j: processing (saat),
# deadline (saat, t=0 anına göre). Ekip işleri art arda, boşluksuz yapar.

def edd_order(jobs):
    """Earliest Deadline First (minimizing lateness için optimal greedy).
    Sıralama anahtarı: (deadline, processing, id).  Id listesi döndürün."""
    # TODO 3a: edd_order'ı implement edin (5 puan)
    return [j.id for j in sorted(jobs, key=lambda j: (j.deadline, j.processing, j.id))]


def build_schedule(order, jobs, start_time=0):
    """Verilen sıradaki işleri start_time'dan itibaren boşluksuz yerleştirin.

    Her iş için ConvoySlot(id, start, finish, lateness) üretin;
    lateness = max(0, finish - deadline).
    Döndürün: (slot listesi order sırasında, max_lateness)   (boş girdi -> ([], 0))
    order, jobs'taki id'lerin bir permütasyonu değilse ValueError fırlatın.
    """
    # TODO 3b: build_schedule'ı implement edin (5 puan)
    by_id = {j.id: j for j in jobs}
    order = list(order)
    if len(order) != len(jobs) or len(set(order)) != len(order) or set(order) != set(by_id):
        raise ValueError("order, jobs içindeki id'lerin bir permütasyonu olmalı")

    slots = []
    t = start_time
    for job_id in order:
        j = by_id[job_id]
        finish = t + j.processing
        slots.append(ConvoySlot(job_id, t, finish, max(0, finish - j.deadline)))
        t = finish
    return slots, max((s.lateness for s in slots), default=0)


# ============================================================
# BONUS (isteğe bağlı, +5): Interval Partitioning
# ============================================================

def min_crews(jobs):
    """TÜM onarım işlerini yapmak için gereken en az ekip sayısı (interval
    partitioning greedy'si).  İşleri (start, finish, id) sırasında dolaşın; bir
    min-heap'te ekiplerin boşalma günlerini tutun; boşalmış ekip varsa onu,
    yoksa yeni ekip kullanın.
    Döndürün: (ekip_sayısı, {job_id: ekip_no (0'dan başlar)})"""
    # TODO BONUS: min_crews'u implement edin (+5 puan)
    import heapq

    free_at = []
    assignment = {}
    n_crews = 0
    for j in sorted(jobs, key=lambda j: (j.start, j.finish, j.id)):
        if free_at and free_at[0][0] <= j.start:
            _, crew = heapq.heappop(free_at)
        else:
            crew = n_crews
            n_crews += 1
        assignment[j.id] = crew
        heapq.heappush(free_at, (j.finish, crew))
    return n_crews, assignment


# ============================================================
# PART 4: 14 günlük sonuç değerlendiricisi (PROVIDED — DEĞİŞTİRMEYİN)
# ============================================================

def simulate(inst, scenario, seed, purchased_ids=(), repair_ids=(), horizon=HORIZON):
    """Seçilen paketler ve onarım işleriyle 14 günü oynatır.

    Kurallar (proje tanımı Bölüm 4):
      * Paketler 1. gün kendi deposuna girer. Depolar 2. günden itibaren her sabah
        daily_replenishment alır.
      * Her topluluk, routes.csv'deki SABİT güzergâhla kendi deposundan beslenir.
        Güzergâh katsayısı f = güzergâhtaki yolların en küçük çarpanı (hasarsız
        veya onarımı bitmiş yol = 1, kapalı yol = 0).
      * Topluluklar (öncelik azalan, id) sırasında: ihtiyaç = max(0, talep - stok),
        gönderilen = min(ihtiyaç, floor(talep * f), depo stoğu).
      * Tüketim = min(stok, talep); karşılanmayan kısım "unmet" (kişi-gün).
    """
    jobs = {j.id: j for j in inst.jobs(scenario, seed)}
    rep = [jobs[i] for i in repair_ids]
    rep.sort(key=job_sort_key)
    for a, b in zip(rep, rep[1:]):
        if a.finish > b.start:
            raise ValueError(f"onarım işleri çakışıyor: {a.id}, {b.id}")
    repaired_on = {j.road_id: j.finish for j in rep}
    dmg = inst.damage.get((scenario, seed), {})
    by_pkg = {p.id: p for p in inst.packages}
    w_stock = {w.id: w.initial_stock for w in inst.warehouses.values()}
    purchased_units = 0
    for pid in purchased_ids:
        p = by_pkg[pid]
        w_stock[p.warehouse_id] += p.units
        purchased_units += p.units
    c_stock = {c.id: c.initial_stock for c in inst.communities.values()}
    order = sorted(inst.communities.values(), key=lambda c: (-c.priority, c.id))
    stats = {c.id: dict(received=0, unmet=0, isolated_days=0, first_delivery=None) for c in order}
    demand_total = delivered = unmet = w_unmet = 0
    for d in range(1, horizon + 1):
        if d >= 2:
            for w in inst.warehouses.values():
                w_stock[w.id] += w.daily_replenishment
        for c in order:
            wid, path = inst.routes[c.id]
            f = Fraction(1)
            for rid in path:
                if rid in dmg and repaired_on.get(rid, horizon + 99) > d:
                    f = min(f, dmg[rid])
            need = max(0, c.daily_demand - c_stock[c.id])
            cap = math.floor(c.daily_demand * f)
            send = min(need, cap, w_stock[wid])
            w_stock[wid] -= send
            c_stock[c.id] += send
            s = stats[c.id]
            if f == 0:
                s["isolated_days"] += 1
            if send > 0:
                s["received"] += send
                if s["first_delivery"] is None:
                    s["first_delivery"] = d
            eat = min(c_stock[c.id], c.daily_demand)
            c_stock[c.id] -= eat
            miss = c.daily_demand - eat
            s["unmet"] += miss
            demand_total += c.daily_demand
            delivered += send
            unmet += miss
            w_unmet += c.priority * miss
    never = sorted(cid for cid, s in stats.items() if s["received"] == 0 and s["unmet"] > 0)
    return dict(purchased_units=purchased_units, delivered=delivered, demand=demand_total, unmet=unmet,
                weighted_unmet=w_unmet, coverage=round(1 - unmet / demand_total, 4) if demand_total else 1.0,
                isolated_community_days=sum(s["isolated_days"] for s in stats.values()),
                never_reached=len(never), never_reached_ids=";".join(never),
                warehouse_leftover=sum(w_stock.values()), per_community=stats)


def convoy_metrics(slots, jobs):
    """Bir depo çizelgesinin metrikleri (build_schedule çıktısından)."""
    by_id = {j.id: j for j in jobs}
    late = [s for s in slots if s.lateness > 0]
    return dict(max_lateness=max((s.lateness for s in slots), default=0),
                total_lateness=sum(s.lateness for s in slots),
                n_late=len(late),
                # gecikme saati x günlük talep / 24  => yaklaşık karşılanmayan kişi-gün
                late_person_days=round(sum(s.lateness * by_id[s.id].demand for s in slots) / 24, 1),
                weighted_late=sum(s.lateness * by_id[s.id].priority for s in slots),
                makespan=max((s.finish for s in slots), default=0))


# ============================================================
# PART 5: Birim testler (PROVIDED)
# ============================================================

GREEDY_COUNTEREXAMPLE = [Package("A", "W0", 10, 60), Package("B", "W0", 20, 100), Package("C", "W0", 30, 120)]
WIS_COUNTEREXAMPLE = [RepairJob("A", "r1", 1, 3, 5), RepairJob("B", "r2", 2, 4, 8), RepairJob("C", "r3", 3, 5, 8),
                      RepairJob("D", "r4", 5, 8, 3), RepairJob("E", "r5", 5, 9, 9)]
CONVOY_EXAMPLE = [ConvoyJob("K1", "W", 3, 6, 100, 1), ConvoyJob("K2", "W", 2, 8, 100, 1),
                  ConvoyJob("K3", "W", 1, 9, 100, 1), ConvoyJob("K4", "W", 4, 9, 100, 3),
                  ConvoyJob("K5", "W", 3, 14, 100, 2)]


def _brute_knapsack(packages, budget):
    best = 0
    for r in range(len(packages) + 1):
        for combo in itertools.combinations(packages, r):
            if sum(p.cost for p in combo) <= budget:
                best = max(best, sum(p.units for p in combo))
    return best


def _brute_wis(jobs):
    best = 0
    for r in range(len(jobs) + 1):
        for combo in itertools.combinations(sorted(jobs, key=job_sort_key), r):
            if all(a.finish <= b.start for a, b in zip(combo, combo[1:])):
                best = max(best, sum(j.benefit for j in combo))
    return best


def _brute_lmax(jobs):
    best = None
    for perm in itertools.permutations(jobs):
        t, lmax = 0, 0
        for j in perm:
            t += j.processing
            lmax = max(lmax, t - j.deadline)
        best = lmax if best is None else min(best, lmax)
    return best or 0


def _safe(fn):
    """Bir testi çalıştır; eksik/hatalı implementasyon exception fırlatırsa False say."""
    try:
        return bool(fn())
    except NotImplementedError:
        return None
    except Exception:
        return False


def test_implementation():
    """Elle kontrol edilebilir örnekler ve brute-force karşılaştırmaları."""
    print("  Birim testler çalışıyor...")
    tests = []

    # ---- Görev 1 --------------------------------------------------------------
    def t_greedy_counter():
        g = greedy_ratio_selection(GREEDY_COUNTEREXAMPLE, 50)
        return g.selected_ids == ("A", "B") and g.total_units == 160 and g.total_cost == 30
    tests.append(("1a greedy: karşı örnekte A+B = 160 birim", t_greedy_counter))

    def t_greedy_skip():
        pk = [Package("A", "W", 8, 80), Package("B", "W", 5, 40), Package("C", "W", 2, 10)]
        return greedy_ratio_selection(pk, 10).selected_ids == ("A", "C")
    tests.append(("1a greedy: sığmayanı atlar ve devam eder", t_greedy_skip))

    def t_dp_counter():
        d = knapsack_01(GREEDY_COUNTEREXAMPLE, 50)
        return d.selected_ids == ("B", "C") and d.total_units == 220 and d.table_cells == 4 * 51
    tests.append(("1b knapsack: karşı örnekte B+C = 220 birim", t_dp_counter))

    def t_dp_edge():
        for fn in (greedy_ratio_selection, knapsack_01):
            r = fn([], 100)
            if (r.selected_ids, r.total_units, r.total_cost) != ((), 0, 0):
                return False
            r = fn(GREEDY_COUNTEREXAMPLE, 0)
            if (r.selected_ids, r.total_units, r.total_cost) != ((), 0, 0):
                return False
        tie = [Package("P1", "W", 5, 10), Package("P2", "W", 5, 10)]
        return knapsack_01(tie, 5).selected_ids == ("P1",)
    tests.append(("1b knapsack: boş girdi, sıfır bütçe, eşitlik kuralı", t_dp_edge))

    def t_dp_invalid():
        try:
            knapsack_01(GREEDY_COUNTEREXAMPLE, -1)
        except ValueError:
            return True
        return False
    tests.append(("1b knapsack: negatif bütçe -> ValueError", t_dp_invalid))

    def t_dp_brute():
        rng = random.Random(11)
        for _ in range(40):
            pk = [Package(f"P{i:02d}", "W", rng.randint(1, 9), rng.randint(1, 30)) for i in range(rng.randint(0, 9))]
            b = rng.randint(0, 25)
            d = knapsack_01(pk, b)
            if verify_selection(pk, b, d) or d.total_units != _brute_knapsack(pk, b):
                return False
        return True
    tests.append(("1b knapsack: 40 rastgele örnekte brute-force ile aynı + traceback doğru", t_dp_brute))

    # ---- Görev 2 --------------------------------------------------------------
    def t_eft():
        r = greedy_earliest_finish(WIS_COUNTEREXAMPLE)
        return r.selected_ids == ("A", "C", "D") and r.total_benefit == 16 and not verify_schedule(WIS_COUNTEREXAMPLE, r)
    tests.append(("2a earliest-finish: A, C, D = 16", t_eft))

    def t_eft_count():
        rng = random.Random(5)
        for _ in range(30):
            jobs = []
            for i in range(rng.randint(0, 8)):
                s = rng.randint(1, 12)
                jobs.append(RepairJob(f"J{i}", "r", s, s + rng.randint(1, 4), 1))
            if greedy_earliest_finish(jobs).total_benefit != _brute_wis(jobs):
                return False
        return True
    tests.append(("2a earliest-finish: tüm faydalar 1 iken optimal", t_eft_count))

    def t_wis_counter():
        r = weighted_interval_scheduling(WIS_COUNTEREXAMPLE)
        return r.selected_ids == ("A", "C", "E") and r.total_benefit == 22
    tests.append(("2b WIS: karşı örnekte A, C, E = 22 (greedy'ler 16 ve 17)", t_wis_counter))

    def t_wis_edge():
        if weighted_interval_scheduling([]).total_benefit != 0:
            return False
        tie = [RepairJob("X", "r", 1, 3, 5), RepairJob("Y", "r", 2, 4, 5)]
        touch = [RepairJob("P", "r", 1, 3, 2), RepairJob("Q", "r", 3, 5, 2)]   # finish == start -> uyumlu
        return (weighted_interval_scheduling(tie).selected_ids == ("X",)
                and weighted_interval_scheduling(touch).selected_ids == ("P", "Q"))
    tests.append(("2b WIS: boş girdi, eşitlik kuralı, uç uca işler", t_wis_edge))

    def t_wis_brute():
        rng = random.Random(7)
        for _ in range(40):
            jobs = []
            for i in range(rng.randint(0, 9)):
                s = rng.randint(1, 12)
                jobs.append(RepairJob(f"J{i}", "r", s, s + rng.randint(1, 4), rng.randint(0, 20)))
            r = weighted_interval_scheduling(jobs)
            if verify_schedule(jobs, r) or r.total_benefit != _brute_wis(jobs):
                return False
        return True
    tests.append(("2b WIS: 40 rastgele örnekte brute-force ile aynı", t_wis_brute))

    # ---- Görev 3 --------------------------------------------------------------
    def t_edd():
        return edd_order(CONVOY_EXAMPLE) == ["K1", "K2", "K3", "K4", "K5"]
    tests.append(("3a EDD: örnek sıralama", t_edd))

    def t_schedule():
        slots, lmax = build_schedule(["K1", "K2", "K3", "K4", "K5"], CONVOY_EXAMPLE)
        ok = [tuple(s) for s in slots] == [("K1", 0, 3, 0), ("K2", 3, 5, 0), ("K3", 5, 6, 0),
                                           ("K4", 6, 10, 1), ("K5", 10, 13, 0)]
        return ok and lmax == 1 and build_schedule([], []) == ([], 0)
    tests.append(("3b build_schedule: başlangıç/bitiş/gecikme", t_schedule))

    def t_schedule_invalid():
        try:
            build_schedule(["K1", "K1"], CONVOY_EXAMPLE[:2])
        except ValueError:
            return True
        return False
    tests.append(("3b build_schedule: geçersiz sıra -> ValueError", t_schedule_invalid))

    def t_edd_brute():
        rng = random.Random(3)
        for _ in range(30):
            jobs = [ConvoyJob(f"K{i}", "W", rng.randint(1, 6), rng.randint(0, 20), 100, 1)
                    for i in range(rng.randint(1, 6))]
            _, lmax = build_schedule(edd_order(jobs), jobs)
            if lmax != _brute_lmax(jobs):
                return False
        return True
    tests.append(("3a EDD: 30 rastgele örnekte max gecikme optimal (tüm permütasyonlar)", t_edd_brute))

    # ---- Bonus ----------------------------------------------------------------
    def t_bonus():
        k, assign = min_crews(WIS_COUNTEREXAMPLE)
        return k == 2 and len(assign) == 5
    bonus = _safe(t_bonus)

    passed = 0
    for name, fn in tests:
        r = _safe(fn)
        mark = "✓" if r else ("·" if r is None else "✗")
        note = "  (TODO — henüz implement edilmedi)" if r is None else ""
        print(f"    {mark} {name}{note}")
        passed += bool(r)
    print(f"    {'✓' if bonus else '·'} BONUS min_crews: WIS örneği 2 ekip ister"
          + ("" if bonus else "  (isteğe bağlı)"))
    print(f"  {passed}/{len(tests)} test geçti.")
    return passed == len(tests)


# ============================================================
# PART 6: Deneyler (PROVIDED)
# ============================================================

def _implemented(fn, *args):
    try:
        fn(*args)
        return True
    except NotImplementedError:
        return False


def _write(name, rows):
    RESULTS_DIR.mkdir(exist_ok=True)
    if not rows:
        return
    with open(RESULTS_DIR / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"    -> {RESULTS_DIR.name}/{name} ({len(rows)} satır)")


def _repair_policy(name):
    return {"none": lambda jobs: ScheduleResult("none", (), 0, 0, 0.0),
            "max_benefit": greedy_max_benefit,
            "earliest_finish": greedy_earliest_finish,
            "wis": weighted_interval_scheduling}[name]


def experiment_1_procurement(instances):
    """E1: random / greedy / dp satın alma, farklı bütçeler. Satın alınan vs teslim edilen."""
    rows = []
    rep = "wis" if _implemented(weighted_interval_scheduling, []) else "none"
    for inst in instances:
        for mult in (0, 0.25, 0.5, 1, 2):
            budget = int(inst.budget * mult)
            for pol in ("random", "greedy", "dp"):
                for seed in SEEDS:
                    if pol == "random":
                        sel = random_selection(inst.packages, budget, seed)
                    elif pol == "greedy":
                        sel = greedy_ratio_selection(inst.packages, budget)
                    else:
                        sel = knapsack_01(inst.packages, budget)
                    jobs = inst.jobs("earthquake_moderate", seed)
                    sch = _repair_policy(rep)(jobs)
                    out = simulate(inst, "earthquake_moderate", seed, sel.selected_ids, sch.selected_ids)
                    by_w = {}
                    for pid in sel.selected_ids:
                        p = next(q for q in inst.packages if q.id == pid)
                        by_w[p.warehouse_id] = by_w.get(p.warehouse_id, 0) + p.units
                    rows.append(dict(tier=inst.tier, budget=budget, policy=pol, seed=seed, repair_policy=rep,
                                     n_packages=len(sel.selected_ids), cost=sel.total_cost,
                                     purchased_units=sel.total_units,
                                     units_by_warehouse=";".join(f"{k}:{v}" for k, v in sorted(by_w.items())),
                                     delivered=out["delivered"], unmet=out["unmet"],
                                     weighted_unmet=out["weighted_unmet"], coverage=out["coverage"],
                                     warehouse_leftover=out["warehouse_leftover"],
                                     operations=sel.operations, table_cells=sel.table_cells,
                                     runtime_ms=round(sel.runtime_s * 1000, 3)))
    _write("e1_procurement.csv", rows)
    return rows


def experiment_2_scaling():
    """E2: DP'lerin ölçeklenmesi. Knapsack: n sabit B değişken ve B sabit n değişken. WIS: n değişken."""
    rows = []
    rng = random.Random(2026)
    base = [Package(f"P{i:03d}", "W", rng.randint(5, 60), rng.randint(100, 1500)) for i in range(160)]
    for B in (250, 500, 1000, 2000, 4000, 8000):
        pk = base[:40]
        best = min(_timed(knapsack_01, pk, B) for _ in range(3))
        rows.append(dict(algorithm="knapsack_01", vary="B", n=len(pk), B=B, time_ms=round(best * 1000, 3),
                         cells=(len(pk) + 1) * (B + 1), time_per_cell_ns=round(best * 1e9 / (len(pk) * (B + 1)), 2)))
    for n in (10, 20, 40, 80, 160):
        pk, B = base[:n], 1000
        best = min(_timed(knapsack_01, pk, B) for _ in range(3))
        rows.append(dict(algorithm="knapsack_01", vary="n", n=n, B=B, time_ms=round(best * 1000, 3),
                         cells=(n + 1) * (B + 1), time_per_cell_ns=round(best * 1e9 / (n * (B + 1)), 2)))
    for n in (1000, 4000, 16000, 64000):
        r2 = random.Random(n)
        jobs = []
        for i in range(n):
            s = r2.randint(1, 10 * n)
            jobs.append(RepairJob(f"J{i:06d}", "r", s, s + r2.randint(1, 50), r2.randint(1, 100)))
        best = min(_timed(weighted_interval_scheduling, jobs) for _ in range(3))
        rows.append(dict(algorithm="wis", vary="n", n=n, B="", time_ms=round(best * 1000, 3), cells="",
                         time_per_cell_ns=round(best * 1e9 / (n * math.log2(n)), 2)))
    _write("e2_scaling.csv", rows)
    return rows


def _timed(fn, *args):
    t0 = time.perf_counter()
    fn(*args)
    return time.perf_counter() - t0


def experiment_3_repair(instances):
    """E3: onarım politikaları. Hedef (tahmini fayda) vs sonuç (karşılanmayan kişi-gün)."""
    rows = []
    for inst in instances:
        purchase = knapsack_01(inst.packages, inst.budget).selected_ids
        for sev in ("mild", "moderate", "severe"):
            scen = f"earthquake_{sev}"
            for seed in SEEDS:
                jobs = inst.jobs(scen, seed)
                for pol in ("none", "max_benefit", "earliest_finish", "wis"):
                    sch = _repair_policy(pol)(jobs)
                    out = simulate(inst, scen, seed, purchase, sch.selected_ids)
                    rows.append(dict(tier=inst.tier, scenario=scen, seed=seed, policy=pol, n_jobs=len(jobs),
                                     jobs_done=len(sch.selected_ids), estimated_benefit=sch.total_benefit,
                                     unmet=out["unmet"], weighted_unmet=out["weighted_unmet"],
                                     coverage=out["coverage"],
                                     isolated_community_days=out["isolated_community_days"],
                                     never_reached=out["never_reached"], never_reached_ids=out["never_reached_ids"],
                                     selected=";".join(sch.selected_ids)))
    _write("e3_repair.csv", rows)
    return rows


def experiment_4_convoys(instances):
    """E4: ilk konvoy dalgası. FIFO / SPT / öncelik / EDD."""
    rows = []
    policies = {"fifo": fifo_order, "spt": spt_order, "priority": priority_order, "edd": edd_order}
    for inst in instances:
        cases = [("baseline", 0)] + [(f"earthquake_{s}", seed) for s in ("mild", "moderate", "severe")
                                     for seed in SEEDS]
        for scen, seed in cases:
            by_w, unreachable = inst.convoy_jobs(scen, seed)
            for pol, fn in policies.items():
                agg = dict(max_lateness=0, total_lateness=0, n_late=0, late_person_days=0.0, weighted_late=0,
                           makespan=0)
                for wid in sorted(by_w):
                    slots, _ = build_schedule(fn(by_w[wid]), by_w[wid])
                    m = convoy_metrics(slots, by_w[wid])
                    agg["max_lateness"] = max(agg["max_lateness"], m["max_lateness"])
                    agg["makespan"] = max(agg["makespan"], m["makespan"])
                    for k in ("total_lateness", "n_late", "late_person_days", "weighted_late"):
                        agg[k] += m[k]
                agg["late_person_days"] = round(agg["late_person_days"], 1)
                rows.append(dict(tier=inst.tier, scenario=scen, seed=seed, policy=pol,
                                 n_jobs=sum(len(v) for v in by_w.values()), unreachable=len(unreachable), **agg))
    _write("e4_convoys.csv", rows)
    return rows


# ============================================================
# PART 7: Görselleştirme (Plot 4 TODO)
# ============================================================

def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else 0


def plot_knapsack_scaling(ax, e2):
    """Plot 4: knapsack çalışma süresi vs bütçe B."""
    # ============================================================
    # TODO 4: Knapsack süre-bütçe grafiği (10 puan)
    # e2 içinden algorithm == "knapsack_01" ve vary == "B" satırlarını alın.
    #   * x ekseni: B,  y ekseni: ölçülen süre (time_ms) -> nokta + çizgi
    #   * Aynı eksende teorik maliyet n*(B+1)'i, B = 1000 noktasında ölçülen
    #     süreye eşitlenecek şekilde ölçekleyerek kesikli çizgiyle çizin.
    #   * İki eksen de log ölçekte olmalı; başlık, eksen etiketleri ve legend ekleyin.
    # ============================================================
    rows = sorted((r for r in e2 if r["algorithm"] == "knapsack_01" and r["vary"] == "B"),
                  key=lambda r: r["B"])
    budgets = [r["B"] for r in rows]
    measured = [r["time_ms"] for r in rows]
    ax.loglog(budgets, measured, "-o", color="tab:blue", label="ölçülen süre")

    anchor = next((r for r in rows if r["B"] == 1000), None)
    if anchor is not None:
        scale = anchor["time_ms"] / (anchor["n"] * (anchor["B"] + 1))
        theory = [scale * r["n"] * (r["B"] + 1) for r in rows]
        ax.loglog(budgets, theory, "--", color="tab:red",
                  label="teorik n·(B+1) (B = 1000'e ölçekli)")

    ax.set_title("Plot 4 — E2 Knapsack çalışma süresi vs bütçe B (n = 40)")
    ax.set_xlabel("Bütçe B (kC, log)")
    ax.set_ylabel("Süre (ms, log)")
    ax.legend(fontsize=8)
    ax.grid(True, which="both", alpha=0.3)


def create_plots(e1, e2, e3, e4, tier="small"):
    if not HAS_MATPLOTLIB:
        print("  matplotlib yok — grafikler atlandı.")
        return
    fig, axes = plt.subplots(2, 2, figsize=(13, 10))

    # Plot 1: Satın alınan vs teslim edilen (E1, seçilen katman)
    ax = axes[0][0]
    for pol, color in (("random", "tab:gray"), ("greedy", "tab:orange"), ("dp", "tab:blue")):
        rows = [r for r in e1 if r["policy"] == pol and r["tier"] == tier]
        budgets = sorted({r["budget"] for r in rows})
        ax.plot(budgets, [_mean(r["purchased_units"] for r in rows if r["budget"] == b) for b in budgets],
                "--", color=color, label=f"{pol}: satın alınan")
        ax.plot(budgets, [_mean(r["delivered"] for r in rows if r["budget"] == b) for b in budgets],
                "-o", color=color, label=f"{pol}: teslim edilen")
    ax.set_title(f"Plot 1 — E1 Satın alınan vs teslim edilen ({tier})")
    ax.set_xlabel("Bütçe (kC)")
    ax.set_ylabel("Birim (5 seed ortalaması)")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)

    # Plot 2: Onarım — hedef vs sonuç (E3, şiddetli deprem, ortalama, yüzde olarak)
    ax = axes[0][1]
    pols = ["max_benefit", "earliest_finish", "wis"]
    tiers = sorted({r["tier"] for r in e3})
    width = 0.8 / (2 * max(1, len(tiers)))
    for k, t in enumerate(tiers):
        def m(p, key):
            return _mean(r[key] for r in e3 if r["policy"] == p and r["tier"] == t
                         and r["scenario"] == "earthquake_severe")
        base_unmet, best_ben = m("none", "unmet") or 1, m("wis", "estimated_benefit") or 1
        x0 = [i + 2 * k * width for i in range(len(pols))]
        ax.bar(x0, [100 * m(p, "estimated_benefit") / best_ben for p in pols], width,
               label=f"{t}: tahmini fayda (WIS = %100)")
        ax.bar([x + width for x in x0], [100 * m(p, "unmet") / base_unmet for p in pols], width, hatch="//",
               label=f"{t}: karşılanmayan (onarımsız = %100)")
    ax.set_xticks([i + (2 * len(tiers) - 1) * width / 2 for i in range(len(pols))])
    ax.set_xticklabels(pols)
    ax.set_title("Plot 2 — E3 Onarım: hedef vs sonuç (şiddetli deprem)")
    ax.set_ylabel("%")
    ax.legend(fontsize=8, loc="lower left")
    ax.grid(axis="y", alpha=0.3)

    # Plot 3: Konvoylar (E4) — max gecikme ve toplam gecikme
    ax = axes[1][0]
    pols4 = ["fifo", "spt", "priority", "edd"]
    rows4 = [r for r in e4 if r["scenario"] != "baseline"]
    lmax = [_mean(r["max_lateness"] for r in rows4 if r["policy"] == p) for p in pols4]
    tot = [_mean(r["total_lateness"] for r in rows4 if r["policy"] == p) for p in pols4]
    xs = range(len(pols4))
    ax.bar([x - 0.2 for x in xs], lmax, 0.4, label="maksimum gecikme (saat)")
    ax.bar([x + 0.2 for x in xs], tot, 0.4, label="toplam gecikme (saat)")
    ax.set_xticks(list(xs))
    ax.set_xticklabels(pols4)
    ax.set_title("Plot 3 — E4 İlk konvoy dalgası (deprem senaryoları ortalaması)")
    ax.set_ylabel("Saat")
    ax.legend(fontsize=8)
    ax.grid(axis="y", alpha=0.3)

    # Plot 4: Knapsack çalışma süresi vs bütçe B (TODO 4)
    plot_knapsack_scaling(axes[1][1], e2)

    plt.tight_layout()
    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / "crisislab_results.png"
    plt.savefig(out, dpi=150)
    plt.close(fig)
    print(f"    -> {RESULTS_DIR.name}/{out.name}")


# ============================================================
# PART 8: Ana program
# ============================================================

def _summary(e1, e3, e4):
    print("\n  ÖZET (5 seed ortalaması)")
    if e1:
        print("  E1 small, earthquake_moderate:")
        for b in sorted({r["budget"] for r in e1 if r["tier"] == "small"}):
            line = "    bütçe {:>4}: ".format(b)
            for pol in ("random", "greedy", "dp"):
                rows = [r for r in e1 if r["tier"] == "small" and r["budget"] == b and r["policy"] == pol]
                line += f"{pol}: alınan {_mean(r['purchased_units'] for r in rows):7.0f} " \
                        f"karşılanmayan {_mean(r['unmet'] for r in rows):7.0f} | "
            print(line)
    if e3:
        print("  E3 earthquake_severe:")
        for t in sorted({r["tier"] for r in e3}):
            for pol in ("none", "max_benefit", "earliest_finish", "wis"):
                rows = [r for r in e3 if r["tier"] == t and r["policy"] == pol and r["scenario"] == "earthquake_severe"]
                print(f"    {t:<6} {pol:<16} tahmini fayda {_mean(r['estimated_benefit'] for r in rows):7.1f}   "
                      f"karşılanmayan {_mean(r['unmet'] for r in rows):8.0f}   "
                      f"hiç ulaşılamayan {_mean(r['never_reached'] for r in rows):.1f}")
    if e4:
        print("  E4 deprem senaryoları:")
        for pol in ("fifo", "spt", "priority", "edd"):
            rows = [r for r in e4 if r["policy"] == pol and r["scenario"] != "baseline"]
            print(f"    {pol:<9} max gecikme {_mean(r['max_lateness'] for r in rows):5.1f} sa   "
                  f"toplam gecikme {_mean(r['total_lateness'] for r in rows):6.1f} sa   "
                  f"geç kalan {_mean(r['n_late'] for r in rows):4.1f}")


def main():
    print("=" * 64)
    print("Crisis Lab — Dinamik Programlama ve Greedy")
    print("=" * 64)
    print("\n[1] Birim testler")
    ok = test_implementation()
    if not ok:
        print("\n  [!] Bazı testler geçmedi. Sonuçlara güvenmeden önce TODO'ları düzeltin!\n")

    instances = [Instance("small"), Instance("medium")]
    e1 = e2 = e3 = e4 = []
    print("\n[2] Deneyler")
    t0 = time.perf_counter()
    if _implemented(knapsack_01, [], 0) and _implemented(greedy_ratio_selection, [], 0):
        print("  E1 satın alma...")
        e1 = experiment_1_procurement(instances)
        print("  E2 ölçeklenme...")
        if _implemented(weighted_interval_scheduling, []):
            e2 = experiment_2_scaling()
        else:
            print("    (atlandı: TODO 2b)")
    else:
        print("  E1/E2 atlandı: TODO 1a/1b")
    if _implemented(weighted_interval_scheduling, []) and _implemented(greedy_earliest_finish, []) \
            and _implemented(knapsack_01, [], 0):
        print("  E3 onarım...")
        e3 = experiment_3_repair(instances)
    else:
        print("  E3 atlandı: TODO 1b/2a/2b")
    if _implemented(edd_order, []) and _implemented(build_schedule, [], []):
        print("  E4 konvoylar...")
        e4 = experiment_4_convoys(instances)
    else:
        print("  E4 atlandı: TODO 3a/3b")
    elapsed = time.perf_counter() - t0
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / "run_info.json").write_text(json.dumps(dict(
        python=sys.version.split()[0], platform=platform.platform(), seeds=list(SEEDS), horizon=HORIZON,
        tests_passed=ok, experiments_seconds=round(elapsed, 2)), indent=2), encoding="utf-8")

    _summary(e1, e3, e4)
    print("\n[3] Grafikler")
    if e1 and e2 and e3 and e4:
        create_plots(e1, e2, e3, e4)
    else:
        print("  Tüm deneyler tamamlanınca çizilir.")
    print(f"\nBitti ({elapsed:.1f} sn). Sonuçlar: {RESULTS_DIR}")


if __name__ == "__main__":
    main()
