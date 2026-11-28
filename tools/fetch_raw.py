#!/usr/bin/env python3
"""GitHub Actions 里跑:抓当天候选(不下 PDF),生成未分析的原文页 raw-<日期>.html 并更新 raw_index.html。
只用标准库。仓库根目录 = 本文件的上一级。"""
import datetime as dt, html, json, shutil, subprocess, sys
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

CSS = """body{font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;margin:0;background:#f5f6f8;color:#222;line-height:1.7}
.w{max-width:760px;margin:0 auto;padding:12px}h1{font-size:1.3em}a{color:#0a58ca}
.card{background:#fff;border-radius:10px;padding:14px;margin:12px 0;box-shadow:0 1px 3px #0002}.card h2{font-size:1.05em;margin:.2em 0}
.note{border-left:5px solid #e67e22;background:#fff8ef}.btn{display:inline-block;background:#0a58ca;color:#fff;border-radius:6px;padding:6px 14px;margin-top:8px;text-decoration:none}
details{margin-top:8px}summary{cursor:pointer;color:#0a58ca}small{color:#777}"""
e = html.escape


def page(title, body):
    return (f"<!doctype html><html lang='zh'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{e(title)}</title><style>{CSS}</style></head><body><div class='w'>{body}</div></body></html>")


b = [f"<p><a href='raw_index.html'>← 原文页列表</a> · <a href='index.html'>已分析的日期</a></p><h1>原文版 {date}</h1>",
     "<div class='card note'>这是自动抓取的<b>未分析、未筛选</b>版本：只有英文摘要和关键词打分，没有中文翻译、优先级和 Top 1。"
     + (f"本次有 {warn} 个检索请求失败（多半是 arXiv 限流），可能漏了论文。" if warn else "") + "</div>"]
if not papers:
    b.append("<div class='card'>本次没有新的候选（回看 7 天内的论文已经出现过，或得分不够）。</div>")
for i, p in enumerate(papers, 1):
    au = p["authors"]
    au = ", ".join(au[:6]) + (" 等" if len(au) > 6 else "")
    b.append(f"<div class='card'><small>{e(p['published'])}｜得分 {p['score']:.0f}｜{e(p['topic'])}</small><h2>{i}. {e(p['title'])}</h2>"
             f"<div><small>{e(au)}</small></div><details><summary>英文摘要</summary><p>{e(p['abstract'])}</p></details>"
             f"<small>命中：{e(', '.join(p['hit']))}</small><br><a class='btn' href='https://arxiv.org/abs/{e(p['id'])}'>在 arXiv 阅读</a></div>")
(REPO / f"raw-{date}.html").write_text(page(f"原文版 {date}", "".join(b)), encoding="utf-8")

# 列表页:同一天点多次,覆盖当天的条目
st = REPO / "raw_days.json"
days = json.loads(st.read_text()) if st.exists() else {}
days[date] = len(papers)
st.write_text(json.dumps(days, ensure_ascii=False, indent=1))
items = "".join(f"<div class='card'><a href='raw-{d}.html'><b>{d}</b></a> <small>{n} 篇</small></div>" for d, n in sorted(days.items(), reverse=True))
(REPO / "raw_index.html").write_text(page("原文版列表", "<p><a href='index.html'>← 已分析的日期</a></p><h1>未分析的原文版</h1>" + items), encoding="utf-8")
shutil.rmtree(TOOLS / date, ignore_errors=True)  # 只留 seen.json,日期目录不入库
print("完成:", date, len(papers), "篇")
