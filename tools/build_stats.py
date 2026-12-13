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

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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
    latest = stamps[-1]
    latest_dt = datetime.fromisoformat(latest)

    # 1週間前付近のスナップショット (無ければ最古) を比較対象にする
    target = latest_dt - timedelta(days=7)
    prev = min(stamps[:-1], key=lambda s: abs(datetime.fromisoformat(s) - target)) if len(stamps) > 1 else None

    def aggregate(stamp):
        agg = {}
        for r in rows:
            if r["measured_at"] != stamp:
                continue
            key = (r["channel"], r["platform"])
            a = agg.setdefault(key, {"views": 0, "likes": 0, "videos": 0,
                                     "subscribers": None, "top": None})
            a["views"] += num(r["views"])
            a["likes"] += num(r["likes"])
            a["videos"] += 1
            if r.get("subscribers"):
                a["subscribers"] = num(r["subscribers"])
            if a["top"] is None or num(r["views"]) > a["top"]["views"]:
                a["top"] = {"views": num(r["views"]), "url": r["url"]}
        return agg

    cur = aggregate(latest)
    old = aggregate(prev) if prev else {}

    channels = []
    for (name, platform), a in sorted(cur.items(), key=lambda kv: -kv[1]["views"]):
        o = old.get((name, platform), {})
        channels.append({
            "name": name,
            "platform": platform,
            "views": a["views"],
            "likes": a["likes"],
            "videos": a["videos"],
            "subscribers": a["subscribers"],
            "delta_views": a["views"] - o.get("views", a["views"]),
            "top_video": a["top"],
            "url": CHANNEL_URLS.get((name, platform)) or (a["top"] or {}).get("url"),
        })

    # 日ごとの総再生数 (その日の最後のスナップショット)
    by_day = {}
    for s in stamps:
        by_day[s[:10]] = s
    series = []
    for day in sorted(by_day):
        agg = aggregate(by_day[day])
        series.append({"date": day, "views": sum(a["views"] for a in agg.values())})

    totals = {
        "views": sum(c["views"] for c in channels),
        "likes": sum(c["likes"] for c in channels),
        "videos": sum(c["videos"] for c in channels),
        "subscribers": (sum(c["subscribers"] for c in channels if c["subscribers"] is not None)
                        if any(c["subscribers"] is not None for c in channels) else None),
        "delta_views": sum(c["delta_views"] for c in channels),
    }

    data = {
        "updated_at": latest[:10],
        "prev_at": prev[:10] if prev else None,
        "totals": totals,
        "channels": channels,
        "series": series,
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(json.dumps(data, ensure_ascii=False))


if __name__ == "__main__":
    main()
