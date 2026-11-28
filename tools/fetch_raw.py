#!/usr/bin/env python3
"""GitHub Actions 里跑:按固定窗口抓指定日期的候选(不下 PDF),写 data/<日期>.json、data/index.json、data/status.json,供网页在线分析用。
日期来自环境变量 DATE:留空=今天(北京时间);"2026-11-22";"2026-11-22,2026-11-23";"2026-11-20..2026-11-23"。
第 D 天 = 北京时间 D-1 日 9:00 到 D 日 9:00 提交的论文(今天点的话到此刻为止),相邻两天不重叠。
只用标准库。仓库根目录 = 本文件的上一级。"""
import datetime as dt, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

TOOLS = Path(__file__).parent
REPO = TOOLS.parent
BJ = dt.timezone(dt.timedelta(hours=8))
today = dt.datetime.now(BJ).date()


def parse(spec):
    spec = (spec or "").strip()
    if not spec:
        return [today]
    out = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:\.\.(\d{4}-\d{2}-\d{2}))?", part)
        if not m:
            sys.exit("日期格式不对: %r (要 YYYY-MM-DD,或 a..b)" % part)
        a = dt.date.fromisoformat(m.group(1)); b = dt.date.fromisoformat(m.group(2) or m.group(1))
        if b < a:
            sys.exit("区间起止颠倒: %s" % part)
        out += [a + dt.timedelta(days=i) for i in range((b - a).days + 1)]
    out = sorted(set(out))
    if len(out) > 10:
        sys.exit("一次最多 10 天(arXiv 会限流),请分批")
    if out[-1] > today:
        sys.exit("不能抓未来的日期: %s" % out[-1])
    return out


def one(d):
    ds = d.isoformat()
    r = subprocess.run([sys.executable, str(TOOLS / "arxiv_daily.py"), "--no-pdf", "--date", ds, "--bj-day", ds,
                        "--min-score", "3", "--top", "15"], cwd=TOOLS, capture_output=True, text=True)
    print(r.stdout[-800:]); print(r.stderr[-800:], file=sys.stderr)
    if r.returncode:
        sys.exit("arxiv_daily.py 失败: " + ds)
    warn = r.stderr.count("WARN query failed")
    cj = TOOLS / ds / "candidates.json"
    papers = json.loads(cj.read_text(encoding="utf-8")) if cj.exists() else []
    shutil.rmtree(TOOLS / ds, ignore_errors=True)
    keep = ("id", "title", "abstract", "published", "authors", "cats", "score", "topic", "hit")
    return [{k: p.get(k) for k in keep} for p in papers], warn


dd = REPO / "data"
dd.mkdir(exist_ok=True)


def load(name):
    f = dd / name
    return json.loads(f.read_text()) if f.exists() else {}


days, status = load("index.json"), load("status.json")
dates = parse(os.environ.get("DATE", ""))
for i, d in enumerate(dates):
    if i:
        time.sleep(10)
    out, warn = one(d)
    ds = d.isoformat()
    # 这次检索有失败且结果比上次少,不覆盖,避免限流把已有结果冲掉
    old = dd / f"{ds}.json"
    if warn and old.exists() and len(json.loads(old.read_text(encoding="utf-8"))) > len(out):
        print("保留旧结果:", ds, "(本次 %d 个检索失败,只得到 %d 篇)" % (warn, len(out)))
        status[ds] = dict(status.get(ds, {}), last_try_warn=warn)
        continue
    old.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    days[ds] = len(out)
    status[ds] = {"warn": warn, "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    print("完成:", ds, len(out), "篇", "(有 %d 个检索请求失败)" % warn if warn else "")
(dd / "index.json").write_text(json.dumps(days, ensure_ascii=False, indent=1))
(dd / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=1))
