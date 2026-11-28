#!/usr/bin/env python3
"""GitHub Actions 里跑:抓当天候选(不下 PDF),写 data/<日期>.json 和 data/index.json,供网页在线分析用。
只用标准库。仓库根目录 = 本文件的上一级。"""
import datetime as dt, json, shutil, subprocess, sys
from pathlib import Path

TOOLS = Path(__file__).parent
REPO = TOOLS.parent
date = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date().isoformat()  # 按北京时间

r = subprocess.run([sys.executable, str(TOOLS / "arxiv_daily.py"), "--no-pdf", "--date", date],
                   cwd=TOOLS, capture_output=True, text=True)
print(r.stdout[-1500:]); print(r.stderr[-1500:], file=sys.stderr)
if r.returncode:
    sys.exit("arxiv_daily.py 失败")
warn = r.stderr.count("WARN query failed")
cj = TOOLS / date / "candidates.json"
papers = json.loads(cj.read_text(encoding="utf-8")) if cj.exists() else []

keep = ("id", "title", "abstract", "published", "authors", "cats", "score", "topic", "hit")
out = [{k: p.get(k) for k in keep} for p in papers]
dd = REPO / "data"
dd.mkdir(exist_ok=True)
(dd / f"{date}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
st = dd / "index.json"
days = json.loads(st.read_text()) if st.exists() else {}
days[date] = len(out)
st.write_text(json.dumps(days, ensure_ascii=False, indent=1))
shutil.rmtree(TOOLS / date, ignore_errors=True)  # 只留 seen.json,日期目录不入库
print("完成:", date, len(out), "篇", "（有 %d 个检索请求失败）" % warn if warn else "")
