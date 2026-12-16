#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
圩日卡池 → 静态 JSON 快照
数据源：Cloudflare D1（cards_market / cards_stay）
输出：public/market/<4位市码>.json、public/market/all.json、
      public/stay/<4位市码>.json、public/stay/all.json、public/ver.json
私卡池 cards_private 绝不导出。
环境变量：CF_API_TOKEN、CF_ACCOUNT_ID、CF_D1_ID
"""
import json, os, sys, time, urllib.request, pathlib

TOK = os.environ.get("CF_API_TOKEN", "")
ACC = os.environ.get("CF_ACCOUNT_ID", "")
DB = os.environ.get("CF_D1_ID", "")
if not (TOK and ACC and DB):
    sys.exit("缺少环境变量 CF_API_TOKEN / CF_ACCOUNT_ID / CF_D1_ID")

API = f"https://api.cloudflare.com/client/v4/accounts/{ACC}/d1/database/{DB}/query"


def q(sql):
    body = json.dumps({"sql": sql}).encode("utf-8")
    req = urllib.request.Request(
        API, data=body, method="POST",
        headers={"Authorization": f"Bearer {TOK}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=40) as r:
        d = json.load(r)
    if not d.get("success"):
        sys.exit("D1 查询失败: %s" % json.dumps(d.get("errors"), ensure_ascii=False))
    return (d["result"][0].get("results") or [])


def agg(rows, pool):
    """与 mklist 一致：按 cc|mk 去重计数，首条记录取 lat/lng/ts/own"""
    m, out = {}, []
    for x in rows:
        mk = str(x.get("mk") or "").strip()
        if not mk:
            continue
        cc = str(x.get("cc") or "")
        k = cc + "|" + mk
        if k not in m:
            item = {
                "mk": mk, "cc": cc,
                "kind": "stay" if pool == "stay" else "market",
                "n": 1,
                "lat": x.get("lat"), "lng": x.get("lng"),
                "ts": int(x.get("ts") or 0),
                "own": str(x.get("own") or ""),
            }
            m[k] = item
            out.append(item)
        else:
            m[k]["n"] += 1
    return out


def main():
    root = pathlib.Path("public")
    for sub in ("market", "stay"):
        (root / sub).mkdir(parents=True, exist_ok=True)

    ver = {"ts": int(time.time() * 1000), "pools": {}}

    for pool, tbl in (("market", "cards_market"), ("stay", "cards_stay")):
        has_own = (tbl == "cards_market")
        sel = "cc, mk, kind, lat, lng, ts" + (", own" if has_own else "")
        try:
            rows = q(f"SELECT {sel} FROM {tbl} ORDER BY ts ASC LIMIT 20000")
        except SystemExit:
            rows = []  # 表不存在就当空池
        if not rows:
            try:
                cities = set()
                for c in q(f"SELECT DISTINCT substr(cc,1,4) AS city FROM {tbl} LIMIT 500"):
                    if c.get("city"):
                        cities.add(c["city"])
            except SystemExit:
                cities = set()
            rows = []
        else:
            cities = sorted({str(r.get("cc") or "")[:4] for r in rows if r.get("cc")})

        lst_all = agg(rows, pool)
        (root / pool / "all.json").write_text(
            json.dumps({"ok": True, "pool": pool, "n": len(lst_all), "list": lst_all},
                       ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

        cnt = {}
        for city in sorted(cities):
            sub = [r for r in rows if str(r.get("cc") or "")[:4] == city]
            lst = agg(sub, pool)
            (root / pool / f"{city}.json").write_text(
                json.dumps({"ok": True, "pool": pool, "cc": city, "n": len(lst), "list": lst},
                           ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            cnt[city] = len(lst)

        ver["pools"][pool] = {"n": len(lst_all), "cities": cnt}

    ver["total"] = ver["pools"]
    (root / "ver.json").write_text(
        json.dumps(ver, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps(ver, ensure_ascii=False))


if __name__ == "__main__":
    main()
