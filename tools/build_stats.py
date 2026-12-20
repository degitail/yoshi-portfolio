#!/usr/bin/env python3
"""stats_log.csv を集計して assets/stats.json を生成する。

入力: data-src/stats_log.csv (Google Drive からダウンロードしたもの)
出力: assets/stats.json (Shorts ページのダッシュボードが読む)
"""
import csv
import json
import os
import collections
from datetime import datetime, timedelta

# 既知のチャンネルURL (無いものは最も再生された動画へのリンクで代用)
CHANNEL_URLS = {
    ("SNSショート", "tiktok"): "https://www.tiktok.com/@sns48892",
}

# Shortsページに載っている全アカウント (カードの並び順)。
# csv_key が stats_log.csv の (channel, platform) と一致すれば集計値を入れる。
# 一致しないものは views=None (未集計) として行だけ出す。
KNOWN_ACCOUNTS = [
    {"name": "ホラー系", "platform": "youtube",
     "url": "https://www.youtube.com/@testtest-s5c", "csv_key": None},
    {"name": "雑学系 @clawdpractice", "platform": "youtube",
     "url": "https://www.youtube.com/@clawdpractice", "csv_key": None},
    {"name": "SNSをハックする天使ちゃん", "platform": "youtube",
     "url": None, "csv_key": ("SNSをハックする天使ちゃん", "youtube")},
    {"name": "誰ソ彼のルーチン", "platform": "youtube",
     "url": "https://youtube.com/channel/UCM2NA_R9CtYDE6rzHdtVBmw",
     "csv_key": ("誰ソ彼のルーチン", "youtube")},
    {"name": "ペット系 @donchankawaii", "platform": "tiktok",
     "url": "https://www.tiktok.com/@donchankawaii", "csv_key": None},
]

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC_PATH = os.path.join(BASE, "tools", "public_stats.json")
CSV_PATH = os.path.join(BASE, "data-src", "stats_log.csv")
OUT_PATH = os.path.join(BASE, "assets", "stats.json")


def num(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def main():
    rows = list(csv.DictReader(open(CSV_PATH, encoding="utf-8-sig")))
    if not rows:
        raise SystemExit("stats_log.csv is empty")

    stamps = sorted(set(r["measured_at"] for r in rows))
    # 同じ日に複数スナップショットがある (例: 09:00にSNS動画、09:01に
    # 登録者数と誰ソ彼のルーチンの動画) ため、日付単位で集計する。
    days = sorted(set(s[:10] for s in stamps))
    latest = days[-1]
    latest_dt = datetime.fromisoformat(latest)

    # 1週間前付近の日 (無ければ最古) を比較対象にする
    target = latest_dt - timedelta(days=7)
    prev = min(days[:-1], key=lambda s: abs(datetime.fromisoformat(s) - target)) if len(days) > 1 else None

    def aggregate(stamp):
        agg = {}
        for r in rows:
            if r["measured_at"] != stamp:
                continue
            key = (r["channel"], r["platform"])
            a = agg.setdefault(key, {"views": 0, "likes": 0, "videos": 0,
                                     "subscribers": None, "top": None})
            if r.get("subscribers"):
                a["subscribers"] = num(r["subscribers"])
            # (チャンネル) 行は登録者数だけの行で、動画としては数えない
            if r.get("video") == "(チャンネル)":
                continue
            a["views"] += num(r["views"])
            a["likes"] += num(r["likes"])
            a["videos"] += 1
            if a["top"] is None or num(r["views"]) > a["top"]["views"]:
                a["top"] = {"views": num(r["views"]), "url": r["url"]}
        return agg

    def aggregate_day(day):
        # その日のスナップショットをチャンネルごとに統合する。
        # 同じチャンネルの全動画スナップショットが同日に複数ある場合は
        # 動画本数が最も多いもの (同数なら最新) を採用し、二重計上を避ける。
        merged = {}
        for stamp in [s for s in stamps if s[:10] == day]:
            for key, a in aggregate(stamp).items():
                cur_a = merged.get(key)
                if cur_a is None or a["videos"] >= cur_a["videos"]:
                    subs = a["subscribers"]
                    if subs is None and cur_a is not None:
                        subs = cur_a["subscribers"]
                    merged[key] = dict(a, subscribers=subs)
                elif a["subscribers"] is not None:
                    cur_a["subscribers"] = a["subscribers"]
        return merged

    cur = aggregate_day(latest)
    old = aggregate_day(prev) if prev else {}
    _day_cache = {}
    def prev_views(key, cur_views):
        if key in old and old[key]["videos"] > 0:
            return cur_views - old[key]["views"]
        for day in days[:-1]:
            if day not in _day_cache:
                _day_cache[day] = aggregate_day(day)
            a = _day_cache[day].get(key)
            if a and a["videos"] > 0:
                return cur_views - a["views"]
        return None

    public_accounts = {}
    public_prev_accounts = {}
    public_fetched_at = None
    if os.path.exists(PUBLIC_PATH):
        with open(PUBLIC_PATH, encoding="utf-8") as f:
            pub_data = json.load(f)
        public_accounts = pub_data.get("accounts", {})
        public_fetched_at = pub_data.get("fetched_at")
        # 週間差分用: fetched_at の7日前にもっとも近い履歴を選ぶ
        hist = pub_data.get("history", [])
        if hist and public_fetched_at:
            target = datetime.fromisoformat(public_fetched_at) - timedelta(days=7)
            best = min(hist, key=lambda h: abs(datetime.fromisoformat(h["fetched_at"]) - target))
            public_prev_accounts = best.get("accounts", {})

    channels = []
    seen_keys = set()
    for acct in KNOWN_ACCOUNTS:
        key = acct["csv_key"]
        if key and key in cur and cur[key]["videos"] > 0:
            seen_keys.add(key)
            a = cur[key]
            o = old.get(key, {})
            channels.append({
                "name": acct["name"],
                "platform": acct["platform"],
                "views": a["views"],
                "likes": a["likes"],
                "videos": a["videos"],
                "subscribers": a["subscribers"],
                "delta_views": prev_views(key, a["views"]),
                "top_video": a["top"],
                "url": acct["url"] or CHANNEL_URLS.get(key) or (a["top"] or {}).get("url"),
            })
        else:
            pub = public_accounts.get(acct["name"], {})
            prev_pub = public_prev_accounts.get(acct["name"], {})
            def _delta(cur_v, prev_v):
                return cur_v - prev_v if cur_v is not None and prev_v is not None else None
            channels.append({
                "name": acct["name"],
                "platform": acct["platform"],
                "views": pub.get("views"),
                "likes": pub.get("likes"),
                "videos": pub.get("videos"),
                "subscribers": pub.get("subscribers"),
                "followers": pub.get("followers"),
                "delta_views": _delta(pub.get("views"), prev_pub.get("views")),
                "delta_followers": _delta(pub.get("followers"), prev_pub.get("followers")),
                "top_video": None,
                "url": acct["url"],
                "source": "public" if pub else None,
            })
    # 集計から外すチャンネル (2026-12-20 ユーザー指示でSNSショートを除外)
    EXCLUDE_KEYS = {("SNSショート", "tiktok"), ("SNSショート", "youtube")}
    # CSVにあって既知リストに無いチャンネルも落とさず末尾に出す
    for (name, platform), a in sorted(cur.items(), key=lambda kv: -kv[1]["views"]):
        if (name, platform) in seen_keys or (name, platform) in EXCLUDE_KEYS or a["videos"] == 0:
            # 登録者数だけの (チャンネル) 行しか無いものはカードにしない
            continue
        o = old.get((name, platform), {})
        channels.append({
            "name": name,
            "platform": platform,
            "views": a["views"],
            "likes": a["likes"],
            "videos": a["videos"],
            "subscribers": a["subscribers"],
            "delta_views": prev_views(key, a["views"]),
            "top_video": a["top"],
            "url": CHANNEL_URLS.get((name, platform)) or (a["top"] or {}).get("url"),
        })

    # 日ごとの総再生数 (CSV集計分。その日のスナップショットを統合)
    series = []
    for day in days:
        agg = aggregate_day(day)
        series.append({"date": day, "views": sum(a["views"] for a in agg.values())})

    measured = [c for c in channels if c["views"] is not None]
    totals = {
        "views": sum(c["views"] for c in measured),
        "likes": sum(c["likes"] or 0 for c in channels),
        "videos": sum(c["videos"] or 0 for c in channels),
        "subscribers": (sum(c["subscribers"] for c in channels if c["subscribers"] is not None)
                        if any(c["subscribers"] is not None for c in channels) else None),
        "delta_views": sum(c["delta_views"] or 0 for c in measured),
    }

    data = {
        "updated_at": latest[:10],
        "prev_at": prev[:10] if prev else None,
        "totals": totals,
        "channels": channels,
        "public_fetched_at": public_fetched_at,
        "series": series,
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(json.dumps(data, ensure_ascii=False))


if __name__ == "__main__":
    main()
