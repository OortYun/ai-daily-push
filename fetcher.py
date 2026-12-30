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
                # Google News RSS description usually repeats title + media domain
                desc_clean, desc_media = split_media_suffix(desc)
                if not media and desc_media:
                    media = desc_media
                t_norm = re.sub(r"[\W_]+", "", title.lower())
                d_norm = re.sub(r"[\W_]+", "", desc_clean.lower())
                if desc_clean and d_norm and not d_norm.startswith(t_norm[:14]) and not t_norm.startswith(d_norm[:14]):
                    desc = desc_clean
                else:
                    desc = ""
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


def _recency_score(item: Dict[str, Any], now_ts: float, prefer_chinese: bool) -> Tuple[int, int, int, float]:
    """Rank freshest high-insight quotes first (demoting trivial denials/PR disputes)."""
    age_hours = max(0.0, (now_ts - float(item.get("published_ts", 0))) / 3600.0)
    if age_hours <= 48:
        freshness_bucket = 0
    elif age_hours <= 120:
        freshness_bucket = 1
    else:
        freshness_bucket = 2
    lang_rank = 0 if (not prefer_chinese or item.get("lang") == "zh") else 1
    title = item.get("title", "")
    # Demote minor pricing/discount denials below substantive AI predictions & warnings
    substance_rank = 1 if any(w in title for w in ("折扣", "付的钱一样", "否认享受")) else 0
    return (freshness_bucket, lang_rank, substance_rank, -float(item.get("published_ts", 0)))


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


def _normalize_chinese_quote(text: str) -> str:
    """Clean awkward news-headline spacing/quotes so teleprompter reading feels natural."""
    s = (text or "").strip()
    # Fix backwards paired quotes like ”双重使命“ -> “双重使命”
    s = re.sub(r"”([^“”]{1,30})“", r"“\1”", s)
    # Turn headline clause breaks (two substantial phrases separated by space) into a comma,
    # while collapsing stray intra-word spaces (like "AI监管 机构" -> "AI监管机构").
    parts = [p.strip() for p in re.split(r"\s{1,}", s) if p.strip()]
    if len(parts) > 1:
        rebuilt = parts[0]
        for nxt in parts[1:]:
            prev_is_ascii = bool(re.search(r"[A-Za-z0-9]$", rebuilt))
            nxt_is_ascii = bool(re.match(r"^[A-Za-z0-9]", nxt))
            if prev_is_ascii and nxt_is_ascii:
                rebuilt += " " + nxt
            elif len(rebuilt.split("，")[-1]) >= 8 and len(nxt) >= 7:
                rebuilt += "，" + nxt
            elif prev_is_ascii or nxt_is_ascii:
                rebuilt += " " + nxt
            else:
                rebuilt += nxt
        s = rebuilt
    return s.strip(" ：:，,。")


def _extract_quote_core(title: str, item: Optional[Dict[str, Any]] = None) -> str:
    """Strip redundant '某CEO某人表示：' prefix so the spoken line doesn't repeat the speaker."""
    raw = (title or "").strip()
    # 1) Speaker-colon pattern: only drop left side if it is short speaker attribution (e.g. "奥尔特曼：")
    for sep in ("：", ": "):
        if sep in raw:
            left, right = raw.split(sep, 1)
            left_s, right_s = left.strip(), right.strip()
            if len(right_s) >= 8 and len(left_s) <= 14 and not any(w in left_s for w in ("否认", "反驳", "质疑")):
                return _normalize_chinese_quote(right_s)

    # 2) Strip leading leader title + alias + speech verb (e.g. "微软AI CEO苏莱曼预判...")
    cleaned = raw
    aliases: List[str] = []
    if item:
        for leader in AI_LEADERS:
            if leader["id"] == item.get("leader_id"):
                aliases = sorted(leader["aliases"], key=len, reverse=True)
                break
        if item.get("leader_name"):
            aliases.append(item["leader_name"])

    if aliases:
        alias_pat = "|".join(re.escape(a) for a in aliases if a)
        verb_pat = r"(?:最新)?(?:预判|预言|预测|警告|预警|警示|放话|表示|称|坦言|直言|回应|炮轰|呼吁|提议|强调|断言|谈|揭秘)"
        m = re.match(
            rf"^[^，,。]{{0,20}}?(?:{alias_pat})[^，,。]{{0,10}}?{verb_pat}[：:\s，,]*(.+)$",
            cleaned,
            flags=re.I,
        )
        if m and len(m.group(1).strip()) >= 8:
            cleaned = m.group(1).strip()

    return _normalize_chinese_quote(cleaned)


def _classify_theme(text: str) -> str:
    if any(w in text for w in ("灾难", "切尔诺贝利", "末日", "失控", "风险", "危机", "警告", "预警", "警示", "外星生命")):
        return "risk"
    if any(w in text for w in ("监管", "政府", "立法", "政策", "双重使命", "国会")):
        return "regulation"
    if any(w in text for w in ("转型", "淘汰", "出局", "就业", "饭碗", "人的黄金时代", "打工人", "岗位", "智能体")):
        return "work"
    if any(w in text for w in ("开源", "开放权重", "算力", "芯片", "模型", "商品化", "基准", "硬件", "光速")):
        return "tech"
    if any(w in text for w in ("2027", "趋势", "预判", "预言", "机器人", "未来", "超级智能", "AGI")):
        return "future"
    return "general"


def build_oral_script(item: Dict[str, Any]) -> Dict[str, str]:
    """Turn a top AI leader's quote into a punchy, natural, teleprompter-ready Chinese oral script."""
    title = item.get("title", "").strip()
    summary = item.get("summary", "").strip()
    leader_name = item.get("leader_name", "AI 行业顶流").strip()
    leader_title = item.get("leader_title", "AI 领军人物").strip()
    # Keep title concise for speaking aloud
    short_role = leader_title.split("·")[0].strip() if "·" in leader_title else leader_title
    core = _extract_quote_core(title, item=item)
    theme = _classify_theme(f"{title} {core}")
    variant = int(hashlib.md5(f"{leader_name}|{title}".encode("utf-8")).hexdigest()[:4], 16)

    hooks = {
        "risk": [
            f"刚看到{short_role}{leader_name}放出的一句狠话，听完真的让人背脊发凉。",
            f"连站在金字塔尖的{short_role}{leader_name}都坐不住了，他刚刚发出了一条重磅警告。",
        ],
        "regulation": [
            f"AI 接下来到底该踩刹车还是踩油门？{short_role}{leader_name}刚刚亮出了底牌。",
            f"{short_role}{leader_name}刚刚就 AI 规则公开发声，这句话信息量非常大。",
        ],
        "work": [
            f"如果你还觉得 AI 离自己很远，一定要听听{short_role}{leader_name}刚刚说的这句大实话。",
            f"普通人和企业接下来怎么不被淘汰？{short_role}{leader_name}刚把窗户纸直接捅破了。",
        ],
        "tech": [
            f"别光看 AI 表面热闹了，{short_role}{leader_name}刚刚点破了行业最核心的底层真相。",
            f"{short_role}{leader_name}刚扔出一个重磅观点，直接给整个 AI 圈泼了一盆清醒水。",
        ],
        "future": [
            f"明年 AI 会把世界改成什么样？{short_role}{leader_name}刚刚给出了最新判断。",
            f"站在行业最前线的{short_role}{leader_name}刚放出最新预测，听完你就知道风往哪吹了。",
        ],
        "general": [
            f"AI 行业最顶流的人物之一，{short_role}{leader_name}刚刚公开发声了。",
            f"今天必须把{short_role}{leader_name}刚说的这句话分享给你，特别值得反复品。",
        ],
    }

    insights = {
        "risk": [
            "这话最值得警惕的地方在于，说它的人不是外面蹭热度的博主，而是亲手推动这场技术革命的顶级人物。当造工具的人都在反复提醒失控边界，说明 AI 进化的速度已经远远跑在了普通人的认知前面。",
            "你想想，连最懂底层原理的顶尖大佬都在敲警钟，说明 AI 早就不是陪你聊天的玩具了。我们既没必要恐慌，但也绝不能继续装看不见。",
        ],
        "regulation": [
            "把这句话翻译成大白话就是：全球巨头和监管正在重新划定起跑线，既要防住失控风险，又不想丢掉技术红利。未来几年，懂规则、会借势用 AI 干活的人，优势会越来越大。",
            "说白了，顶流掌门人都在抢话语权，背后拼的是下一阶段谁能定义 AI 怎么落地。对我们普通人来说，看懂大方向，才知道该把时间押在哪些真能长期吃香的技能上。",
        ],
        "work": [
            "话虽然扎心，但这就是正在发生的现实。AI 真正先替代的，从来不是某个岗位名字，而是那些只做重复搬运、不肯升级工作方式的人；反过来，能把 AI 变成自己杠杆的人，效率直接翻倍。",
            "换句人话说，接下来最吃香的不是比谁加班狠，而是比谁能把 AI 嵌进自己的日常工作流里，把过去半天的活压缩到十分钟搞定。",
        ],
        "tech": [
            "这句话背后的潜台词其实很清楚：底层模型和工具的门槛正在被疯狂打穿，以后光靠信息差很难赚钱了，真正值钱的是你结合具体场景、用 AI 把结果做出来的能力。",
            "说白了，算力和模型越卷越便宜，对普通创作者和中小团队其实是巨大利好——大厂在拼基建，我们正好顺手拿最便宜、最强的工具去解决身边的真实痛点。",
        ],
        "future": [
            "顶流掌门人敢公开立下这种判断，背后都是拿真金白银和一线数据喂出来的判断。普通人不用去造大模型，但只要比身边人早半年把这些新能力用起来，就已经甩开一大截了。",
            "你会发现，真正走在最前面的人，关注的从来不是今天又出了什么噱头，而是接下来一两年哪些行业会被彻底重构。提前把 AI 用顺手，就是咱们普通人成本最低的入场券。",
        ],
        "general": [
            "站在金字塔尖的这批人，每天看到的都是行业最前沿的牌桌。把他们的大实话听懂、落到自己的日常提效和选题里，比盲目刷一百条快讯都有用。",
            "一句话总结：跟紧最懂行的人看趋势，再回到自己的生活和工作里找能立刻用上的场景，这才是普通人面对 AI 时代最稳的姿态。",
        ],
    }

    ctas = {
        "risk": [
            f"听完{leader_name}的警告，你觉得 AI 真的会失控，还是大佬们太焦虑了？评论区说说你的看法。",
            f"如果是你，面对越来越猛的 AI，你更担心风险还是更看重机会？评论区聊聊。",
        ],
        "regulation": [
            f"你赞同{leader_name}这个看法吗？AI 到底该严管还是放开跑，评论区见。",
            f"听完{leader_name}的表态，你觉得这一轮 AI 变局对普通人是机会多还是挑战多？评论区告诉我。",
        ],
        "work": [
            f"听完{leader_name}这句大实话，你现在工作里已经把 AI 用起来了吗？评论区打个卡。",
            f"你觉得未来两年，哪些工作最先被 AI 改写？评论区聊聊你的真实感受。",
        ],
        "tech": [
            f"同意{leader_name}这个判断的扣个 1，有不同看法也欢迎评论区直接聊。",
            f"你平时用得最顺手的 AI 工具是哪一个？评论区分享一下，我也去实测看看。",
        ],
        "future": [
            f"你觉得{leader_name}这个预判明年真能兑现吗？评论区留个言，咱们年底回头验证。",
            f"面对{leader_name}说的这波趋势，你最想先用 AI 帮你搞定哪件事？评论区告诉我。",
        ],
        "general": [
            f"听完{leader_name}这番话，你有什么启发？评论区一起聊聊。",
            f"还想听我每天替你盯哪位 AI 顶流大佬的大实话？评论区点名，我给你安排。",
        ],
    }

    hook = hooks[theme][variant % len(hooks[theme])]
    insight = insights[theme][variant % len(insights[theme])]
    cta = ctas[theme][variant % len(ctas[theme])]

    extra = ""
    if summary:
        t_norm = re.sub(r"[\W_]+", "", title.lower())
        s_norm = re.sub(r"[\W_]+", "", summary.lower())
        if s_norm and not s_norm.startswith(t_norm[:12]) and not t_norm.startswith(s_norm[:12]):
            extra = f"他还补充到，{_normalize_chinese_quote(summary)}。"

    quote_line = f"他最新直言：{core}。{extra}"
    full_script = f"{hook}\n\n{quote_line}{insight}\n\n{cta}"
    return {
        "title": title,
        "core_quote": core,
        "hook": hook,
        "full_script": full_script,
    }
