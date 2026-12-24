import concurrent.futures
import email.utils
import hashlib
import html
import json
import re
import ssl
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from config import SOURCE_CATALOG, save_news_cache

TZ_CN = timezone(timedelta(hours=8))

AI_KEYWORDS = [
    "ai", "人工智能", "大模型", "语言模型", "多模态", "智能体", "agent",
    "openai", "chatgpt", "gpt-", "gpt ", "sora", "claude", "anthropic",
    "gemini", "deepmind", "deepseek", "grok", "xai", "llama", "qwen",
    "千问", "通义", "豆包", "文心", "智谱", "kimi", "月之暗面", "minimax",
    "可灵", "即梦", "midjourney", "runway", "cursor", "copilot", "hugging",
    "算力", "英伟达", "nvidia", "gpu", "推理", "强化学习", "人形机器人",
    "具身智能", "机器人", "token", "llm", "aigc", "生成式", "开源模型",
    "芯片", "ai手机", "ai眼镜", "ai硬件", "自动驾驶", "无人驾驶", "perplexity",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

SSL_CTX = ssl.create_default_context()


def _http_get(url: str, timeout: int = 12) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def clean_text(raw: Optional[str], max_len: int = 180) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<script[^>]*>.*?</script>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<style[^>]*>.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if max_len and len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text


def is_ai_related(title: str, summary: str = "") -> bool:
    hay = (title + " " + summary).lower()
    for kw in AI_KEYWORDS:
        if kw in hay:
            return True
    return False


def _parse_datetime(raw: Optional[str]) -> Tuple[float, str]:
    now = datetime.now(TZ_CN)
    if not raw:
        return now.timestamp(), now.strftime("%m-%d %H:%M")
    raw = raw.strip()
    try:
        dt = email.utils.parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_cn = dt.astimezone(TZ_CN)
        return dt_cn.timestamp(), dt_cn.strftime("%m-%d %H:%M")
    except Exception:
        pass
    try:
        iso = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_cn = dt.astimezone(TZ_CN)
        return dt_cn.timestamp(), dt_cn.strftime("%m-%d %H:%M")
    except Exception:
        return now.timestamp(), now.strftime("%m-%d %H:%M")


def _make_id(source_id: str, title: str, url: str) -> str:
    h = hashlib.md5(f"{source_id}|{url}|{title}".encode("utf-8")).hexdigest()[:12]
    return f"{source_id}_{h}"


def _parse_aibase(meta: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = _http_get(meta["url"])
    anchors = re.findall(r'<a[^>]+href="(/zh/news/\d+)"[^>]*>(.*?)</a>', raw, flags=re.S)
    seen = set()
    items: List[Dict[str, Any]] = []
    now_ts = datetime.now(TZ_CN).timestamp()
    now_str = datetime.now(TZ_CN).strftime("%m-%d %H:%M")

    for idx, (href, inner) in enumerate(anchors):
        if href in seen:
            continue
        h3_m = re.search(r"<h3[^>]*>(.*?)</h3>", inner, flags=re.S)
        if not h3_m:
            continue
        title = clean_text(h3_m.group(1), max_len=100)
        if len(title) < 6:
            continue
        seen.add(href)
        after_h3 = inner[h3_m.end():]
        p_m = re.search(r"<(?:p|div)[^>]*>(.*?)</(?:p|div)>", after_h3, flags=re.S)
        summary = clean_text(p_m.group(1) if p_m else after_h3, max_len=160)
        tag_m = re.search(r'<span[^>]+title="([^"]+)"', inner)
        tag = clean_text(tag_m.group(1), max_len=24) if tag_m else "AI快讯"
        items.append({
            "id": _make_id(meta["id"], title, href),
            "source_id": meta["id"],
            "source_name": meta["name"],
            "lang": meta["lang"],
            "category": meta["category"],
            "tag": tag,
            "title": title,
            "summary": summary or title,
            "url": f"https://news.aibase.com{href}",
            "published_ts": now_ts - idx * 60,
            "published_at": f"今日 · {now_str}",
        })
        if len(items) >= 12:
            break
    return items


def _parse_readhub(meta: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = _http_get(meta["url"])
    data = json.loads(raw)
    raw_items = data.get("data", {}).get("items", [])
    items: List[Dict[str, Any]] = []
    for it in raw_items:
        title = clean_text(it.get("title", ""), max_len=100)
        summary = clean_text(it.get("summary", ""), max_len=180)
        if not title or not is_ai_related(title, summary):
            continue
        agg = it.get("newsAggList") or []
        url = agg[0].get("url") if agg and isinstance(agg[0], dict) else f"https://readhub.cn/topic/{it.get('uid', '')}"
        ts, display = _parse_datetime(it.get("publishDate"))
        items.append({
            "id": _make_id(meta["id"], title, url),
            "source_id": meta["id"],
            "source_name": meta["name"],
            "lang": meta["lang"],
            "category": meta["category"],
            "tag": "热点聚合",
            "title": title,
            "summary": summary or title,
            "url": url,
            "published_ts": ts,
            "published_at": display,
        })
        if len(items) >= 10:
            break
    return items


def _parse_hf_papers(meta: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = _http_get(meta["url"])
    data = json.loads(raw)
    items: List[Dict[str, Any]] = []
    for it in data[:12]:
        paper = it.get("paper") or {}
        title = clean_text(it.get("title") or paper.get("title", ""), max_len=110)
        if not title:
            continue
        pid = paper.get("id", "")
        summary = clean_text(it.get("summary") or paper.get("summary", ""), max_len=170)
        url = f"https://huggingface.co/papers/{pid}" if pid else "https://huggingface.co/papers"
        ts, display = _parse_datetime(it.get("publishedAt") or paper.get("publishedAt"))
        upvotes = paper.get("upvotes")
        tag = f"🔥 {upvotes}赞" if upvotes else "开源论文"
        items.append({
            "id": _make_id(meta["id"], title, url),
            "source_id": meta["id"],
            "source_name": meta["name"],
            "lang": meta["lang"],
            "category": meta["category"],
            "tag": tag,
            "title": title,
            "summary": summary or title,
            "url": url,
            "published_ts": ts,
            "published_at": display,
        })
    return items


def _parse_rss_or_atom(meta: Dict[str, Any], require_ai_filter: bool = False) -> List[Dict[str, Any]]:
    raw = _http_get(meta["url"]).strip()
    root = ET.fromstring(raw)
    items: List[Dict[str, Any]] = []

    rss_items = root.findall(".//item")
    if rss_items:
        for node in rss_items[:30]:
            title = clean_text(node.findtext("title"), max_len=110)
            link = (node.findtext("link") or "").strip()
            desc = clean_text(node.findtext("description"), max_len=170)
            pub = node.findtext("pubDate") or node.findtext("{http://purl.org/dc/elements/1.1/}date")
            if not title or not link:
                continue
            if require_ai_filter and not is_ai_related(title, desc):
                continue
            ts, display = _parse_datetime(pub)
            items.append({
                "id": _make_id(meta["id"], title, link),
                "source_id": meta["id"],
                "source_name": meta["name"],
                "lang": meta["lang"],
                "category": meta["category"],
                "tag": meta["category"],
                "title": title,
                "summary": desc or title,
                "url": link,
                "published_ts": ts,
                "published_at": display,
            })
            if len(items) >= 10:
                break
        return items

    ns = {"a": "http://www.w3.org/2005/Atom"}
    entries = root.findall(".//a:entry", ns)
    for node in entries[:20]:
        title = clean_text(node.findtext("a:title", namespaces=ns), max_len=110)
        link_el = node.find("a:link", ns)
        link = link_el.attrib.get("href", "").strip() if link_el is not None else ""
        desc = clean_text(
            node.findtext("a:summary", namespaces=ns) or node.findtext("a:content", namespaces=ns),
            max_len=170,
        )
        pub = node.findtext("a:published", namespaces=ns) or node.findtext("a:updated", namespaces=ns)
        if not title or not link:
            continue
        if require_ai_filter and not is_ai_related(title, desc):
            continue
        ts, display = _parse_datetime(pub)
        items.append({
            "id": _make_id(meta["id"], title, link),
            "source_id": meta["id"],
            "source_name": meta["name"],
            "lang": meta["lang"],
            "category": meta["category"],
            "tag": meta["category"],
            "title": title,
            "summary": desc or title,
            "url": link,
            "published_ts": ts,
            "published_at": display,
        })
        if len(items) >= 10:
            break
    return items


def fetch_source(meta: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
    sid = meta["id"]
    try:
        if sid == "aibase":
            return sid, _parse_aibase(meta), None
        if sid == "readhub":
            return sid, _parse_readhub(meta), None
        if sid == "hf_papers":
            return sid, _parse_hf_papers(meta), None
        if sid in ("ithome",):
            return sid, _parse_rss_or_atom(meta, require_ai_filter=True), None
        if sid == "qbitai":
            # Keep all AI-focused stories and filter obvious pure non-AI sponsored appliances if any
            all_items = _parse_rss_or_atom(meta, require_ai_filter=False)
            ai_items = [x for x in all_items if is_ai_related(x["title"], x["summary"])]
            return sid, ai_items or all_items[:6], None
        return sid, _parse_rss_or_atom(meta, require_ai_filter=False), None
    except Exception as exc:
        return sid, [], str(exc)


def fetch_all_news(enabled_sources: List[str], prefer_chinese: bool = True) -> Dict[str, Any]:
    meta_map = {s["id"]: s for s in SOURCE_CATALOG}
    targets = [meta_map[sid] for sid in enabled_sources if sid in meta_map]

    all_items: List[Dict[str, Any]] = []
    source_stats: Dict[str, Dict[str, Any]] = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(fetch_source, m) for m in targets]
        for fut in concurrent.futures.as_completed(futures):
            sid, items, err = fut.result()
            source_stats[sid] = {
                "name": meta_map[sid]["name"],
                "count": len(items),
                "ok": err is None,
                "error": err,
            }
            all_items.extend(items)

    # Deduplicate by normalized title
    deduped: List[Dict[str, Any]] = []
    seen_titles = set()
    for it in sorted(all_items, key=lambda x: x.get("published_ts", 0), reverse=True):
        norm = re.sub(r"[\W_]+", "", it["title"].lower())[:28]
        if norm in seen_titles:
            continue
        seen_titles.add(norm)
        deduped.append(it)

    if prefer_chinese:
        deduped.sort(
            key=lambda x: (0 if x.get("lang") == "zh" else 1, -float(x.get("published_ts", 0)))
        )

    payload = {
        "fetched_at": datetime.now(TZ_CN).strftime("%Y-%m-%d %H:%M:%S"),
        "items": deduped,
        "source_stats": source_stats,
    }
    save_news_cache(payload)
    return payload


def build_oral_script(item: Dict[str, Any]) -> Dict[str, str]:
    title = item.get("title", "").strip()
    summary = item.get("summary", "").strip()
    source = item.get("source_name", "AI 资讯")
    is_en = item.get("lang") == "en"

    hook = f"AI 圈刚传出一个大动作，跟咱们普通人还真有关系！"
    if "免费" in title or "成本" in title or "降价" in title or "补贴" in title:
        hook = "普通人用 AI 的门槛又被狠狠打下来了！刚放出的最新消息——"
    elif "机器人" in title or "硬件" in title:
        hook = "以前只在科幻片里看到的画面，现在真的要走进生活了！"
    elif "openai" in title.lower() or "deepseek" in title.lower() or "claude" in title.lower():
        hook = "头部 AI 大厂刚刚又出手了，这次动静不小！"

    body_detail = summary if summary and summary != title else title
    if is_en:
        explain = (
            f"据海外一手媒体 {source} 最新报道，核心消息是：《{title}》。"
            f"简单用大白话来说，就是：{body_detail}（建议开拍前先用浏览器翻译核对一下关键细节，换成自己的话讲出来）。"
        )
    else:
        explain = f"根据 {source} 刚发布的消息：{title}。说白了就是，{body_detail}"

    impact = (
        "这件事对咱们普通人最大的启发是：AI 的迭代速度比想象中更快，"
        "提前了解这些新变化，不管是提效干活还是找新机会，都能比身边人快半步。"
    )
    cta = "你觉得这个新变化实用吗？或者还想听我用大白话拆解哪个 AI 工具，评论区告诉我！"

    full_script = (
        f"【开场 3 秒抓人】\n哈喽大家好，我是杨鑫乾！{hook}\n\n"
        f"【一句话讲清发生了什么】\n{explain}\n\n"
        f"【和普通人有什么关系】\n{impact}\n\n"
        f"【结尾引导互动】\n{cta}"
    )
    return {
        "title": title,
        "hook": hook,
        "full_script": full_script,
    }
