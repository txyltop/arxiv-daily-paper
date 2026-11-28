#!/usr/bin/env python3
"""每日 arXiv 追踪：按四份研究文档（训练谱分析研究/）的主题检索 AI/CS 新论文，
按相关性从高到低排序，下载 PDF 到 arxiv_daily/<日期>/<主题>/，并写 index.md。
只用标准库（宿主机 python3.9 可跑）。arXiv API 要求 ≥3 秒间隔、单线程；PDF 也一篇一篇下。

用法: python3 arxiv_daily.py [--days 7] [--top 20] [--per-topic 5] [--min-score 8] [--date YYYY-MM-DD] [--no-pdf] [--dry-run] [--scope research|all]
"""
import argparse, datetime as dt, json, os, re, sys, time
import urllib.parse, urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.abspath(__file__))
SEEN = os.path.join(ROOT, "seen.json")
NS = {"a": "http://www.w3.org/2005/Atom"}
CATS = ["cs.CL", "cs.AI", "cs.LG", "cs.IR", "cs.MA", "stat.ML", "cs.NE", "cs.IT", "math.ST", "cond-mat.dis-nn"]

GENERAL_TOPICS = ["llm_nlp_eval_alignment", "agent_planning_knowledge", "llm_training_rl_tts"]  # --scope all 才启用

# 主题 -> [(短语, 权重)]。短语在 标题(权重x3) 和 摘要(x1) 中不区分大小写匹配。
TOPICS = {
    # ---- 优先范围:cs.CL / cs.AI / cs.LG 的通用方向 ----
    "llm_nlp_eval_alignment": [  # cs.CL
        ("retrieval-augmented", 4), ("reasoning model", 4), ("chain-of-thought", 3), ("long-context", 3),
        ("llm-as-a-judge", 4), ("llm evaluation", 3), ("reward model", 3), ("preference optimization", 4),
        ("rlhf", 4), ("alignment", 1), ("hallucination", 3), ("in-context learning", 3), ("agent memory", 5),
        ("long-term memory", 4), ("memory mechanism", 3), ("large language model", 1), ("instruction following", 2),
        ("mechanistic interpretability", 3), ("benchmark", 1),
    ],
    "agent_planning_knowledge": [  # cs.AI / cs.MA
        ("llm agent", 4), ("language agent", 4), ("agentic", 3), ("tool use", 3), ("tool learning", 3),
        ("multi-agent", 3), ("task planning", 3), ("planning", 1), ("knowledge graph", 3),
        ("knowledge representation", 4), ("neuro-symbolic", 3), ("world model", 3), ("deep research", 3),
        ("computer use", 3), ("web agent", 3), ("code agent", 3), ("reasoning", 1),
    ],
    "llm_training_rl_tts": [  # cs.LG
        ("post-training", 4), ("verifiable reward", 5), ("rlvr", 5), ("grpo", 5), ("test-time scaling", 5),
        ("test-time compute", 5), ("inference-time scaling", 5), ("reinforcement learning", 1),
        ("supervised fine-tuning", 3), ("distillation", 2), ("mixture-of-experts", 3), ("mixture of experts", 3),
        ("pretraining", 2), ("pre-training", 2), ("synthetic data", 3), ("self-improvement", 3),
        ("process reward", 4), ("continual pretraining", 3), ("llm training", 4), ("reinforcement learning for llm", 4),
    ],
    "scaling_law": [
        ("scaling law", 5), ("scaling laws", 5), ("neural scaling", 5), ("power law", 3), ("power-law", 3),
        ("compute-optimal", 4), ("learning curve", 4), ("loss curve", 3), ("data-constrained", 3),
        ("loss extrapolation", 4), ("irreducible loss", 4), ("emergent abilit", 2), ("phase transition", 2),
        ("training dynamics", 2), ("downstream scaling", 3), ("scaling exponent", 5),
        ("chinchilla", 4), ("data scaling", 3), ("scaling behavior", 3), ("loss scaling", 4), ("critical batch size", 4),
        ("hyperparameter transfer", 4), ("maximal update", 4), ("learning rate scaling", 4), ("compute budget", 3),
    ],
    "spectral_representation": [
        ("eigenspectrum", 5), ("spectral analysis", 4), ("spectral", 2), ("singular value", 3),
        ("effective rank", 5), ("rankme", 5), ("alpha-req", 5), ("powerlaw spectrum", 5), ("power-law spectrum", 5),
        ("covariance spectrum", 5), ("representation geometry", 4), ("heavy-tailed self-regularization", 5),
        ("weightwatcher", 5), ("dimensional collapse", 4), ("intrinsic dimension", 3), ("anisotropy", 2),
        ("kernel eigen", 4), ("representation spectr", 5), ("eigenvalue decay", 4), ("heavy-tailed", 2),
        ("neural collapse", 2), ("hidden representation", 1),
        ("rank collapse", 4), ("representation collapse", 4), ("spectral bias", 4), ("isotropy", 3), ("superposition", 3),
        ("representation similarity", 3), ("feature geometry", 3), ("embedding geometry", 3), ("eigenvalue", 2), ("residual stream", 2),
    ],
    "training_dynamics_theory": [
        ("dynamical mean field", 5), ("mean-field theory", 3), ("solvable model", 4), ("random feature", 4),
        ("linear regression", 1), ("excess risk", 4), ("generalization error", 2), ("feature learning", 4),
        ("neural tangent kernel", 3), ("lazy regime", 3), ("kernel regime", 3), ("source condition", 4),
        ("capacity condition", 4), ("high-dimensional", 2), ("gradient flow", 3), ("sgd dynamics", 3),
        ("learning dynamics", 4), ("diagonal network", 4), ("grokking", 3), ("edge of stability", 3),
        ("loss landscape", 2), ("hessian spectrum", 5), ("adaptive optimizer", 1), ("muon", 2),
        ("training dynamics", 4), ("implicit bias", 4), ("implicit regularization", 4), ("loss plateau", 4), ("sharpness", 3),
        ("optimization dynamics", 4), ("single-index", 4), ("multi-index", 4), ("statistical physics", 4),
        ("phase diagram", 3), ("catapult", 4), ("transformer theory", 3),
    ],
    "random_matrix_statistics": [
        ("random matrix", 5), ("marchenko", 5), ("tracy-widom", 5), ("free probability", 5),
        ("spiked", 4), ("level spacing", 4), ("wigner", 3), ("bulk spectrum", 4), ("empirical spectral distribution", 5),
        ("stieltjes transform", 4), ("deterministic equivalent", 5), ("replica", 2), ("zeros of", 2),
        ("gue ", 3), ("determinantal", 3), ("universality", 2),
    ],
    "complex_analysis_zeta": [
        ("riemann hypothesis", 5), ("riemann zeta", 5), ("mellin transform", 5), ("analytic continuation", 5),
        ("zeta function", 4), ("hilbert space of entire", 4), ("de branges", 5), ("complex analysis", 2),
        ("meromorphic", 4), ("functional equation", 3), ("spectral zeta", 5), ("lee-yang", 3),
        ("hilbert-polya", 5), ("hilbert-pólya", 5), ("zero statistics", 3),
    ],
    "data_and_evaluation": [
        ("pretraining data", 2), ("data mixture", 3), ("data mixing", 3), ("data quality", 2),
        ("data pruning", 2), ("benchmark contamination", 1), ("mmlu", 1), ("cloze", 1), ("eval loss", 3),
        ("checkpoint", 1), ("pythia", 3), ("olmo", 3), ("small language model", 1), ("loss prediction", 4),
        ("performance prediction", 3), ("downstream performance", 3), ("annealing", 2), ("learning rate schedule", 3),
        ("learning-rate schedule", 3), ("warmup-stable-decay", 3), ("model merging", 0),
        ("data selection", 3), ("data curation", 3), ("pretraining corpus", 3), ("intermediate checkpoints", 4),
        ("training checkpoints", 3), ("language model pretraining", 3), ("predicting downstream", 4), ("perplexity", 2),
    ],
}


def http_get(url, tries=4, timeout=60):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "arxiv-daily-tracker/1.0 (research use)"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # 重试并退避
            last = e
            time.sleep(5 * (i + 1))
    raise RuntimeError("GET failed %s: %s" % (url, last))


def query(search, n=100):
    q = urllib.parse.urlencode({"search_query": search, "start": 0, "max_results": n,
                                "sortBy": "submittedDate", "sortOrder": "descending"})
    data = http_get("https://export.arxiv.org/api/query?" + q)
    root = ET.fromstring(data)
    out = []
    for e in root.findall("a:entry", NS):
        aid = e.find("a:id", NS).text.rsplit("/abs/", 1)[-1]
        out.append({
            "id": re.sub(r"v\d+$", "", aid),
            "title": " ".join(e.find("a:title", NS).text.split()),
            "abstract": " ".join(e.find("a:summary", NS).text.split()),
            "published": e.find("a:published", NS).text[:10],
            "authors": [a.find("a:name", NS).text for a in e.findall("a:author", NS)],
            "cats": [c.get("term") for c in e.findall("a:category", NS)],
        })
    return out


def score(p):
    t, ab = p["title"].lower(), p["abstract"].lower()
    res = {}
    for topic, kws in TOPICS.items():
        s, hit = 0.0, []
        for kw, w in kws:
            if w <= 0:
                continue
            k = kw.lower()
            c = (3 if k in t else 0) + (1 if k in ab else 0)
            if c:
                s += w * c
                hit.append(kw)
        res[topic] = (s, hit)
    return res


def slug(s, n=70):
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")
    return s[:n]



def extract_conclusion(pdf_path):
    """用 PyMuPDF 从 PDF 抽取结论章节原文（Conclusion/Discussion 到 References/Appendix 之前）。失败返回 None。"""
    sys.path.insert(0, "/shared/users/wangc/.cache/pytools/lib")
    try:
        import fitz
        doc = fitz.open(pdf_path)
        text = "\n".join(pg.get_text() for pg in doc)
    except Exception:
        return None
    heads = list(re.finditer(r"(?im)^\s*(?:\d+\.?|[IVX]+\.?)?\s*(conclusions?(?: and [a-z ]+)?|[a-z ]+ and conclusions?|concluding remarks|summary and conclusions?|discussion and conclusions?|conclusions? and (?:future work|outlook))\s*$", text))
    if not heads:  # 没有 Conclusion 章节时退而取 Discussion / Outlook
        heads = list(re.finditer(r"(?im)^\s*(?:\d+\.?|[IVX]+\.?)\s*(discussion(?: and [a-z ]+)?|outlook|perspectives?|future work|limitations and [a-z ]+)\s*$", text))
    if not heads:
        return None
    start = heads[-1].start()  # 取最后一个，避开目录/正文中的提及
    tail = text[start:]
    m = re.search(r"(?im)^\s*(?:\d+\.?|[A-Z]\.?)?\s*(references|bibliography|acknowledg\w*|appendix|appendices|broader impacts?|ethics statement|reproducibility statement)\b", tail[40:])
    body = tail[: 40 + m.start()] if m else tail[:6000]
    body = re.sub(r"-\n(?=[a-z])", "", body)          # 连字符断行
    body = re.sub(r"(?<!\n)\n(?!\n)", " ", body)       # 单换行合并成空格
    return body.strip()[:6000]

def first_page_text(pdf_path, n=1500):
    """PDF 首页前 n 字,用来查作者机构(arXiv API 不给机构)。"""
    sys.path.insert(0, "/shared/users/wangc/.cache/pytools/lib")
    try:
        import fitz
        return fitz.open(pdf_path)[0].get_text()[:n]
    except Exception:
        return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7, help="回看天数")
    ap.add_argument("--top", type=int, default=20, help="候选上限;最终 10–15 篇由人工筛,质量不够不凑数")
    ap.add_argument("--per-topic", type=int, default=5)
    ap.add_argument("--dry-run", action="store_true", help="只打印排序,不写文件")
    ap.add_argument("--min-score", type=float, default=8)
    ap.add_argument("--date", default=dt.date.today().isoformat())
    ap.add_argument("--no-pdf", action="store_true")
    ap.add_argument("--bj-day", default="", help="按固定窗口抓某一天:北京时间 前一天9:00 到 当天9:00 提交的论文(不去重、不写 seen.json)")
    ap.add_argument("--scope", choices=["research", "all"], default="research",
                    help="research=只含与课题相关的主题(默认); all=再加 cs.CL/AI/LG 通用方向")
    a = ap.parse_args()
    if a.scope == "research":
        for k in GENERAL_TOPICS:
            TOPICS.pop(k, None)

    seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}
    cutoff = (dt.date.fromisoformat(a.date) - dt.timedelta(days=a.days)).isoformat()
    catq = "(" + " OR ".join("cat:" + c for c in CATS) + ")"
    win = ""
    if a.bj_day:  # 北京 D-1 09:00 = UTC D-1 01:00;北京 D 09:00 = UTC D 01:00
        d1 = dt.date.fromisoformat(a.bj_day)
        win = " AND submittedDate:[%s0100 TO %s0100]" % ((d1 - dt.timedelta(days=1)).strftime("%Y%m%d"), d1.strftime("%Y%m%d"))
        cutoff = "0000-00-00"

    pool = {}
    for topic, kws in TOPICS.items():
        phr = ['all:"%s"' % k.strip() for k, w in kws if w >= 3]
        for i in range(0, len(phr), 8):  # 分批，避免 URL 过长
            s = catq + " AND (" + " OR ".join(phr[i:i + 8]) + ")" + win
            try:
                for p in query(s):
                    if p["published"] >= cutoff:
                        pool[p["id"]] = p
            except Exception as e:
                print("WARN query failed:", e, file=sys.stderr)
            time.sleep(3.5)

    ranked = []
    for pid, p in pool.items():
        if pid in seen and not a.bj_day:
            continue
        sc = score(p)
        topic, (best, hit) = max(sc.items(), key=lambda kv: kv[1][0])
        total = sum(v[0] for v in sc.values())
        if best >= a.min_score:
            ranked.append((total, topic, best, hit, p))
    ranked.sort(key=lambda x: -x[0])
    chosen, cnt = [], {}
    for r in ranked:  # 每个主题最多 per_topic 篇，避免全被同一方向占满
        if cnt.get(r[1], 0) < a.per_topic:
            chosen.append(r); cnt[r[1]] = cnt.get(r[1], 0) + 1
        if len(chosen) >= a.top:
            break
    ranked = chosen
    if a.dry_run:
        print("候选池 %d 篇,入选 %d" % (len(pool), len(ranked)))
        for r in ranked: print("%5.1f %-26s %s %s" % (r[0], r[1], r[4]["id"], r[4]["title"][:80]))
        return

    day = os.path.join(ROOT, a.date)
    os.makedirs(day, exist_ok=True)
    lines = ["# arXiv 每日追踪 %s" % a.date, "",
             "回看 %d 天（发表日 ≥ %s），按相关性得分从高到低；去重后入选 %d 篇。得分 = 各主题关键词加权（标题×3 + 摘要×1）之和。"
             % (a.days, cutoff, len(ranked)), ""]
    for n, (total, topic, best, hit, p) in enumerate(ranked, 1):
        d = os.path.join(day, topic)
        os.makedirs(d, exist_ok=True)
        fn = "%02d_%s_%s.pdf" % (n, p["id"].replace("/", "_"), slug(p["title"]))
        status = "未下载"
        if not a.no_pdf:
            path = os.path.join(d, fn)
            try:
                if not os.path.exists(path):
                    data = http_get("https://arxiv.org/pdf/%s" % p["id"], timeout=180)
                    if not data.startswith(b"%PDF"):
                        raise RuntimeError("not a pdf")
                    open(path, "wb").write(data)
                    time.sleep(3.5)
                status = topic + "/" + fn
            except Exception as e:
                status = "下载失败: %s" % e
        concl = None
        if status.endswith(".pdf"):
            concl = extract_conclusion(os.path.join(day, status))
        p["conclusion"] = concl
        p["first_page"] = first_page_text(os.path.join(day, status)) if status.endswith(".pdf") else ""
        p["topic"], p["score"], p["hit"], p["pdf"] = topic, total, hit, status
        if not a.bj_day:
            seen[p["id"]] = a.date
        lines += ["## %d. %s" % (n, p["title"]),
                  "- 得分 %.0f｜主题 %s｜命中：%s" % (total, topic, ", ".join(hit)),
                  "- arXiv：https://arxiv.org/abs/%s｜发表 %s｜%s" % (p["id"], p["published"], ", ".join(p["cats"][:4])),
                  "- 作者：%s" % ", ".join(p["authors"][:6]) + (" 等" if len(p["authors"]) > 6 else ""),
                  "- 文件：%s" % status,
                  "- 摘要：%s" % p["abstract"], ""]
    open(os.path.join(day, "index.md"), "w").write("\n".join(lines))
    # 原文摘要与结论（英文原文，逐字保存），供写 总结.md 时引用
    raw = ["# %s 原文摘要与结论（逐字摘录）" % a.date, ""]
    for n, (total, topic, best, hit, p) in enumerate(ranked, 1):
        raw += ["## %d. %s" % (n, p["title"]), "arXiv：https://arxiv.org/abs/%s" % p["id"], "",
                "### Abstract", "", p["abstract"], "",
                "### Conclusion", "", p.get("conclusion") or "（未能从 PDF 自动提取，需手动查看原文）", ""]
    open(os.path.join(day, "原文摘要与结论.md"), "w").write("\n".join(raw))
    json.dump([r[4] for r in ranked], open(os.path.join(day, "candidates.json"), "w"), ensure_ascii=False, indent=1)
    if not a.bj_day:
        json.dump(seen, open(SEEN, "w"), indent=0)
    print("候选 %d，入选 %d，写入 %s" % (len(pool), len(ranked), day))


if __name__ == "__main__":
    main()
