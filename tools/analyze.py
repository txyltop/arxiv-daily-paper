#!/usr/bin/env python3
"""GitHub Actions 里跑:对 data/<日期>.json 里还没分析的论文调用大模型,写 data/analysis/<日期>.json。
接口配置只从环境变量读(来自仓库 Secrets):LLM_URL、LLM_MODEL、LLM_KEY,可选 LLM_FORMAT=openai|anthropic。
没配好就跳过,不报错。key 只放在请求头里,不打印。只用标准库。"""
import json, os, re, sys, time, urllib.request, urllib.error
from pathlib import Path

REPO = Path(__file__).parent.parent
DATA = REPO / "data"
URL, MODEL, KEY = (os.environ.get(k, "").strip() for k in ("LLM_URL", "LLM_MODEL", "LLM_KEY"))
FMT = (os.environ.get("LLM_FORMAT", "") or "openai").strip().lower()
if not (URL and MODEL and KEY):
    print("未配置 LLM_URL / LLM_MODEL / LLM_KEY,跳过分析"); sys.exit(0)

SYS = ("你是帮博士生追踪 arXiv 的研究助理。研究方向:谱分析、scaling law、训练动力学、随机矩阵、复分析、数据与评测。"
       "只依据给定的标题和摘要写分析,不得编造摘要里没有的内容;需要推断的地方在句末标注“(推断)”;不要假装读过全文。"
       "所有数学符号、指数、下标、希腊字母一律写成 LaTeX 行内公式 $...$,不要用 Unicode 拼公式。全部用中文,摘要翻译要忠实,不是改写。")
FIELDS = [("tags", "方向标签,3–5 个,用顿号分隔"), ("affiliations", "作者机构;摘要里没有就写“未知(仅凭摘要无法确定)”"),
          ("one_liner", "一句话总结"), ("why", "为什么重要"), ("highlights", "方法亮点"),
          ("limits", "局限性(含是否工程堆叠;论文自陈的局限也写上)"), ("inspiration", "对我的研究方向的启发"),
          ("value", "内容价值判断"), ("priority", "只写一个字母 A、B 或 C(A=建议精读,C=基本无关)"), ("abstract_zh", "摘要的忠实中文翻译")]


def chat(system, user, max_tokens=4000):
    u = URL.rstrip("/")
    if FMT == "anthropic":
        if not u.endswith("/messages"):
            u += ("" if u.endswith("/v1") else "/v1") + "/messages"
        hd = {"x-api-key": KEY, "anthropic-version": "2023-06-01"}
        body = {"model": MODEL, "max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": user}]}
    else:
        if re.fullmatch(r"https?://[^/]+", u):
            u += "/v1"
        if not u.endswith("/chat/completions"):
            u += "/chat/completions"
        hd = {"Authorization": "Bearer " + KEY}
        body = {"model": MODEL, "temperature": 0.2, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    hd["Content-Type"] = "application/json"
    last = None
    for i in range(4):
        try:
            req = urllib.request.Request(u, data=json.dumps(body).encode(), headers=hd, method="POST")
            with urllib.request.urlopen(req, timeout=180) as r:
                j = json.load(r)
            return "".join(x.get("text", "") for x in j["content"]) if FMT == "anthropic" else j["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            last = "HTTP %d %s" % (e.code, e.read().decode(errors="replace")[:200])
            if e.code in (400, 401, 403, 404):
                break  # 重试没用
        except Exception as e:
            last = str(e)
        time.sleep(5 * (i + 1))
    raise RuntimeError(last)


def parse(t):
    ms = list(re.finditer(r"\[\[(\w+)\]\]", t))
    o = {m.group(1): t[m.end(): ms[i + 1].start() if i + 1 < len(ms) else len(t)].strip() for i, m in enumerate(ms)}
    miss = [k for k, _ in FIELDS if not o.get(k)]
    if miss:
        raise ValueError("模型输出缺字段: " + ",".join(miss))
    m = re.search(r"[ABC]", o["priority"])
    o["priority"] = m.group() if m else "C"
    return o


def prompt(p):
    s = "论文标题:%s\n作者:%s\n发表日期:%s\n摘要:%s\n\n请按下面的字段输出。每个字段以单独一行的 [[字段名]] 开头,后面是内容;不要输出其他东西,不要用代码块。\n" % (
        p["title"], ", ".join(p.get("authors") or []), p["published"], p["abstract"])
    return s + "".join("[[%s]] %s\n" % f for f in FIELDS)


def top1(papers, an):
    L = [(p, an[p["id"]]) for p in papers if p["id"] in an]
    if not L:
        return None
    u = ("下面是今天已分析的论文。选出最值得我精读的一篇;如果都不值得,id 写 none。按两行输出:\n[[id]] arXiv 编号\n[[reason]] 理由(中文,说清比其他几篇强在哪,不要凑数)\n\n"
         + "\n".join("%s|%s|优先级%s|%s" % (p["id"], p["title"], a["priority"], a["one_liner"]) for p, a in L))
    t = chat(SYS, u, 1500)
    mid = re.search(r"\[\[id\]\]\s*(\S+)", t); rs = re.search(r"\[\[reason\]\]\s*([\s\S]*)", t)
    pid = mid.group(1) if mid else "none"
    return {"id": pid if pid in an else "none", "reason": (rs.group(1).strip() if rs else "")}


days = json.loads((DATA / "index.json").read_text()) if (DATA / "index.json").exists() else {}
(DATA / "analysis").mkdir(exist_ok=True)
for d in sorted(days, reverse=True)[:10]:
    papers = json.loads((DATA / f"{d}.json").read_text(encoding="utf-8"))
    af = DATA / "analysis" / f"{d}.json"
    res = json.loads(af.read_text(encoding="utf-8")) if af.exists() else {"papers": {}}
    todo = [p for p in papers if p["id"] not in res["papers"]]
    if not todo:
        continue
    print(d, "待分析", len(todo), "篇")
    fail = 0
    for p in todo:
        try:
            a = parse(chat(SYS, prompt(p)))
            a["model"] = MODEL
            res["papers"][p["id"]] = a
        except Exception as e:
            fail += 1; print("  失败", p["id"], str(e)[:200])
            if fail >= 3:
                print("  连续失败过多,停止这一天"); break
        time.sleep(2)
    try:
        res["top1"] = top1(papers, res["papers"])
    except Exception as e:
        print("  Top 1 失败", str(e)[:200])
    af.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    if fail >= 3 and not res["papers"]:
        sys.exit("分析全部失败,请检查 Secrets 里的接口地址、模型名和 key")
