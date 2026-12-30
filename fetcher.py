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

from config import AI_LEADERS, SOURCE_CATALOG, save_news_cache

TZ_CN = timezone(timedelta(hours=8))

AI_KEYWORDS = [
    "ai", "agi", "asi", "人工智能", "大模型", "语言模型", "多模态", "智能体", "agent",
    "超级智能", "通用人工智能", "openai", "chatgpt", "gpt-", "gpt ", "sora", "claude",
    "anthropic", "gemini", "deepmind", "deepseek", "grok", "xai", "llama", "qwen",
    "千问", "通义", "豆包", "文心", "智谱", "kimi", "月之暗面", "minimax", "开源模型",
    "开放权重", "算力", "英伟达", "nvidia", "芯片", "gpu", "推理", "强化学习", "人形机器人",
    "具身智能", "机器人", "token", "llm", "aigc", "生成式", "空间智能", "世界模型",
    "ai安全", "ai监管", "ai转型", "ai时代", "ai领域", "ai行业", "ai末日", "ai泡沫",
]

# Strong signals that the article contains an actual remark, quote, interview, or prediction
SPEECH_SIGNALS_ZH = [
    "称", "表示", "坦言", "直言", "警告", "预警", "警示", "预言", "预判",
    "预测", "放话", "回应", "专访", "对话", "访谈", "演讲", "发声", "反思", "喊出",
    "炮轰", "质疑", "否认", "反驳", "强调", "呼吁", "提议", "观点", "谈ai", "谈中国ai",
    "认为", "断言", "揭秘", "痛批", "点评", "定调", "支招", "忠告", "表态",
]

SPEECH_SIGNALS_EN = [
    "says", "said", "warns", "warned", "predicts", "predicted", "claims", "claimed",
    "believes", "interview", "called", "calls", "told", "urges", "urged", "argues",
    "argued", "admits", "admitted", "denies", "denied", "thinks", "explains",
    "reveals", "tells", "speech", "keynote", "quote", "podcast",
]

# Headlines that mention leaders without carrying an actual AI viewpoint/quote
NOISE_PATTERNS = [
    r"将出席.*听证会",
    r"将赴.*作证",
    r"将首次.*听证会",
    r"将齐赴国会",
    r"将集体出席",
    r"的家乡如何",
    r"斥资.*改建",
    r"豪宅|牧场|离婚|绯闻|恋情|婚外情|私人飞机|身家|富豪榜|市值蒸发|股价涨|股价跌|股票",
    r"地月通信|星链|俄乌|乌克兰|日本正在走向衰亡|出生率|火星移民|选举|总统|关税战",
    r"执行长职务.*年薪降至1美元|间谍丑闻",
    r"重大故障|服务中断|宕机|受邀观看电影|从华尔街到陆家嘴",
    r"AI早报\s*\|",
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


def clean_text(raw: Optional[str], max_len: int = 200) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<script[^>]*>.*?</script>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<style[^>]*>.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    # Remove social spam hashtags like #微博视频号...#
    text = re.sub(r"#[^#]{2,30}#", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if max_len and len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text


def split_media_suffix(title: str) -> Tuple[str, str]:
    """Split Google News style 'Headline - MediaName' into (clean_title, media_name)."""
    t = clean_text(title, max_len=160)
    m = re.match(r"^(.*?)\s+-\s+([^\-]{2,36})$", t)
    media = ""
    if m and len(m.group(1).strip()) >= 8:
        media = m.group(2).strip()
        media = re.sub(r"^https?://(www\.)?", "", media).rstrip("/")
        t = m.group(1).strip()
    t = re.sub(r"[-—]\s*(?:市场参考|产业观察|每日经济新闻|财联社)\s*$", "", t).strip()
    return t, media


def is_ai_related(title: str, summary: str = "") -> bool:
    hay = f" {title} {summary} ".lower()
    for kw in AI_KEYWORDS:
        if kw in ("ai", "agi", "asi", "gpu", "llm", "xai"):
            if re.search(rf"(?<![a-z]){re.escape(kw)}(?![a-z])", hay):
                return True
        elif kw in hay:
            return True
    return False


def match_top_leader(title: str, summary: str = "") -> Optional[Dict[str, Any]]:
    """Return the primary matched top AI titan (preferring match in title)."""
    t_low = title.lower()
    s_low = (summary or "").lower()

    def _alias_hit(text_low: str, alias: str) -> bool:
        a = alias.lower()
        if re.fullmatch(r"[a-z0-9\-\s]+", a):
            return bool(re.search(rf"(?<![a-z]){re.escape(a)}(?![a-z])", text_low))
        return a in text_low

    # Pass 1: exact match in title (strongest signal that this leader is the speaker)
    best: Optional[Tuple[int, Dict[str, Any]]] = None
    for leader in AI_LEADERS:
        for alias in leader["aliases"]:
            if _alias_hit(t_low, alias):
                pos = t_low.find(alias.lower())
                if best is None or pos < best[0]:
                    best = (pos, leader)
                break
    if best is not None:
        return best[1]

    # Pass 2: match in summary only if title didn't match
    for leader in AI_LEADERS:
        for alias in leader["aliases"]:
            if _alias_hit(s_low, alias):
                return leader
    return None


def has_speech_signal(title: str, summary: str = "", lang: str = "zh", leader: Optional[Dict[str, Any]] = None) -> bool:
    hay_title = title.lower()
    hay_all = f"{title} {summary}".lower()
    signals = SPEECH_SIGNALS_ZH if lang == "zh" else SPEECH_SIGNALS_EN
    if any(sig in hay_title for sig in signals):
        return True
    # Speaker colon pattern in title (e.g. "奥尔特曼：..." / "杨立昆：...") — require leader BEFORE colon
    for sep in ("：", ": "):
        if sep in title:
            prefix = title.split(sep, 1)[0].lower()
            if not leader or any(a.lower() in prefix for a in leader.get("aliases", [])):
                return True
    # Check secondary strong speech signals in summary
    if lang == "zh":
        return any(sig in hay_all for sig in ("专访", "访谈", "演讲", "直言", "坦言", "警告", "预言", "预判", "发声"))
    return any(sig in hay_all for sig in ("interview", "warns", "predicts", "says", "argues", "speech"))


def is_noise_headline(title: str, summary: str = "") -> bool:
    text = f"{title} {summary}"
    for pat in NOISE_PATTERNS:
        if re.search(pat, text, flags=re.I):
            return True
    return False


def evaluate_leader_quote(
    title: str,
    summary: str = "",
    lang: str = "zh",
) -> Optional[Dict[str, Any]]:
    """Strict gate: ONLY keep genuine AI quotes/remarks by top-tier AI titans."""
    if not title or len(title) < 8:
        return None
    if is_noise_headline(title, summary):
        return None
    leader = match_top_leader(title, summary)
    if not leader:
        return None
    # Every item must be AI-related; for general tech leaders (Musk, Zuck, etc.), require AI keyword in title!
    if leader.get("strict_ai"):
        if not is_ai_related(title, ""):
            return None
    else:
        if not is_ai_related(title, summary):
            return None
    if not has_speech_signal(title, summary, lang=lang, leader=leader):
        return None
    return leader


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


def _build_item(
    meta: Dict[str, Any],
    leader: Dict[str, Any],
    title: str,
    summary: str,
    url: str,
    published_ts: float,
    published_at: str,
    media_name: str = "",
) -> Dict[str, Any]:
    clean_sum = summary if summary and summary != title else title
    return {
        "id": _make_id(meta["id"], title, url),
        "source_id": meta["id"],
        "source_name": media_name or meta["name"],
        "media_name": media_name or meta["name"],
        "lang": meta["lang"],
        "category": leader["group"],
        "tag": leader["title"],
        "leader_id": leader["id"],
        "leader_name": leader["name"],
        "leader_en_name": leader["en_name"],
        "leader_title": leader["title"],
        "leader_group": leader["group"],
        "title": title,
        "summary": clean_sum,
        "core_quote": title,
        "url": url,
        "published_ts": published_ts,
        "published_at": published_at,
    }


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
        title = clean_text(h3_m.group(1), max_len=120)
        if len(title) < 8:
            continue
        seen.add(href)
        after_h3 = inner[h3_m.end():]
        p_m = re.search(r"<(?:p|div)[^>]*>(.*?)</(?:p|div)>", after_h3, flags=re.S)
        summary = clean_text(p_m.group(1) if p_m else after_h3, max_len=200)
        leader = evaluate_leader_quote(title, summary, lang="zh")
        if not leader:
            continue
        items.append(
            _build_item(
                meta=meta,
                leader=leader,
                title=title,
                summary=summary,
                url=f"https://news.aibase.com{href}",
                published_ts=now_ts - idx * 60,
                published_at=f"今日 · {now_str}",
                media_name="AIbase",
            )
        )
    return items


def _parse_rss_or_atom(meta: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = _http_get(meta["url"], timeout=14).strip()
    root = ET.fromstring(raw)
    items: List[Dict[str, Any]] = []
    is_gnews = meta["id"].startswith("gnews_")
    max_scan = 45 if is_gnews else 30

    rss_items = root.findall(".//item")
    if rss_items:
        for node in rss_items[:max_scan]:
            raw_title = node.findtext("title") or ""
            title, media = split_media_suffix(raw_title) if is_gnews else (clean_text(raw_title, max_len=130), "")
            link = (node.findtext("link") or "").strip()
            raw_desc = node.findtext("description") or ""
            desc = clean_text(raw_desc, max_len=200)
            if is_gnews:
                # Google News RSS description often repeats title + source name
                desc_clean, desc_media = split_media_suffix(desc)
                if not media and desc_media:
                    media = desc_media
                if desc_clean and desc_clean.lower() != title.lower():
                    desc = desc_clean
                else:
                    desc = title
            pub = node.findtext("pubDate") or node.findtext("{http://purl.org/dc/elements/1.1/}date")
            if not title or not link:
                continue
            leader = evaluate_leader_quote(title, desc, lang=meta["lang"])
            if not leader:
                continue
            ts, display = _parse_datetime(pub)
            items.append(
                _build_item(
                    meta=meta,
                    leader=leader,
                    title=title,
                    summary=desc,
                    url=link,
                    published_ts=ts,
                    published_at=display,
                    media_name=media or meta["name"],
                )
            )
        return items

    ns = {"a": "http://www.w3.org/2005/Atom"}
    entries = root.findall(".//a:entry", ns)
    for node in entries[:max_scan]:
        title = clean_text(node.findtext("a:title", namespaces=ns), max_len=130)
        link_el = node.find("a:link", ns)
        link = link_el.attrib.get("href", "").strip() if link_el is not None else ""
        desc = clean_text(
            node.findtext("a:summary", namespaces=ns) or node.findtext("a:content", namespaces=ns),
            max_len=200,
        )
        pub = node.findtext("a:published", namespaces=ns) or node.findtext("a:updated", namespaces=ns)
        if not title or not link:
            continue
        leader = evaluate_leader_quote(title, desc, lang=meta["lang"])
        if not leader:
            continue
        ts, display = _parse_datetime(pub)
        items.append(
            _build_item(
                meta=meta,
                leader=leader,
                title=title,
                summary=desc,
                url=link,
                published_ts=ts,
                published_at=display,
                media_name=meta["name"],
            )
        )
    return items


def fetch_source(meta: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
    sid = meta["id"]
    try:
        if sid == "aibase":
            return sid, _parse_aibase(meta), None
        return sid, _parse_rss_or_atom(meta), None
    except Exception as exc:
        return sid, [], str(exc)


def _char_bigrams(text: str) -> set:
    norm = re.sub(r"[\W_]+", "", text.lower())
    if len(norm) < 2:
        return {norm} if norm else set()
    return {norm[i : i + 2] for i in range(len(norm) - 1)}


def _is_same_topic(item_a: Dict[str, Any], item_b: Dict[str, Any]) -> bool:
    t1 = item_a.get("title", "")
    t2 = item_b.get("title", "")
    n1 = re.sub(r"[\W_]+", "", t1.lower())[:28]
    n2 = re.sub(r"[\W_]+", "", t2.lower())[:28]
    if n1 and n1 == n2:
        return True
    if item_a.get("leader_id") and item_a.get("leader_id") == item_b.get("leader_id"):
        b1 = _char_bigrams(t1)
        b2 = _char_bigrams(t2)
        if b1 and b2:
            overlap = len(b1 & b2) / max(1, min(len(b1), len(b2)))
            if overlap >= 0.38:
                return True
    return False


def _recency_score(item: Dict[str, Any], now_ts: float, prefer_chinese: bool) -> Tuple[int, int, float]:
    """Rank freshest quotes first, giving strong preference to Chinese & within 72h."""
    age_hours = max(0.0, (now_ts - float(item.get("published_ts", 0))) / 3600.0)
    if age_hours <= 48:
        freshness_bucket = 0
    elif age_hours <= 120:
        freshness_bucket = 1
    else:
        freshness_bucket = 2
    lang_rank = 0 if (not prefer_chinese or item.get("lang") == "zh") else 1
    return (freshness_bucket, lang_rank, -float(item.get("published_ts", 0)))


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

    now_ts = datetime.now(TZ_CN).timestamp()
    # Filter out stale items older than 21 days
    fresh_items = [
        it for it in all_items
        if (now_ts - float(it.get("published_ts", now_ts))) <= 21 * 86400
    ]
    fresh_items.sort(key=lambda x: _recency_score(x, now_ts, prefer_chinese))

    # Deduplicate same leader + same quote across outlets, and cap max items per leader for variety
    deduped: List[Dict[str, Any]] = []
    per_leader_count: Dict[str, int] = {}
    for it in fresh_items:
        if any(_is_same_topic(it, existing) for existing in deduped):
            continue
        lid = it.get("leader_id", "")
        if lid and per_leader_count.get(lid, 0) >= 3:
            continue
        per_leader_count[lid] = per_leader_count.get(lid, 0) + 1
        deduped.append(it)
        if len(deduped) >= 24:
            break

    payload = {
        "fetched_at": datetime.now(TZ_CN).strftime("%Y-%m-%d %H:%M:%S"),
        "items": deduped,
        "source_stats": source_stats,
    }
    save_news_cache(payload)
    return payload


def _extract_quote_core(title: str, leader_name: str) -> str:
    """Pull out the spoken statement after colon/verb if present."""
    for sep in ("：", ":"):
        if sep in title:
            left, right = title.split(sep, 1)
            if len(right.strip()) >= 8:
                return right.strip()
    return title.strip()


def build_oral_script(item: Dict[str, Any]) -> Dict[str, str]:
    """Deterministic fallback that turns a top AI leader's quote into ready-to-read spoken Chinese."""
    title = item.get("title", "").strip()
    summary = item.get("summary", "").strip()
    leader_name = item.get("leader_name", "AI 行业顶流").strip()
    leader_title = item.get("leader_title", "AI 领军人物").strip()
    core = item.get("core_quote") or _extract_quote_core(title, leader_name)
    is_en = item.get("lang") == "en"

    if any(w in title for w in ("警告", "预警", "警示", "灾难", "风险", "末日", "淘汰", "出局", "危机")):
        hook = f"{leader_title}{leader_name}刚刚放出一句非常扎心的警告，听完真的让人背脊发凉。"
    elif any(w in title for w in ("预言", "预判", "未来", "2027", "趋势", "时代")):
        hook = f"普通人接下来怎么不被 AI 甩开？{leader_title}{leader_name}刚刚给出了最新判断。"
    elif any(w in title for w in ("开源", "芯片", "算力", "模型", "智能体")):
        hook = f"站在 AI 最前线的{leader_title}{leader_name}，刚刚说了一句大实话。"
    else:
        hook = f"AI 圈最顶流的人物之一——{leader_title}{leader_name}，刚刚发声了。"

    if is_en:
        body = (
            f"他最新表达的核心意思是：{core}。"
            f"说白了，站在最顶层造 AI 的这些人，看到的从来不是眼前的热闹，而是未来一两年直接影响我们每个人饭碗和机会的底层变化。"
        )
    else:
        detail = ""
        if summary and summary != title and len(summary) > len(title) + 8:
            detail = f"他还补充提到，{summary}"
        body = (
            f"他原话的核心意思非常直接：{core}。{detail}"
            f"用大白话翻译一下，就是以后光会追热点、当工具人已经不够了，真正值钱的是提前看懂大方向、学会让 AI 替你放大结果的人。"
        )

    cta = f"听完{leader_name}这番话，你是觉得他说太夸张了，还是已经在发生？评论区聊聊你的真实感受。"

    full_script = f"{hook}\n\n{body}\n\n{cta}"
    return {
        "title": title,
        "core_quote": core,
        "hook": hook,
        "full_script": full_script,
    }
