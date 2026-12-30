import json
import ssl
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from config import append_history, load_config, load_history, load_news_cache
from fetcher import build_oral_script, fetch_all_news

TZ_CN = timezone(timedelta(hours=8))
SSL_CTX = ssl.create_default_context()
# Stay comfortably below iOS APNs 4096-byte payload limit after JSON/title/url overhead
MAX_BARK_BODY_BYTES = 3100


def send_bark_notification(
    title: str,
    body: str,
    url: Optional[str] = None,
    group: Optional[str] = None,
    bark_server: Optional[str] = None,
    bark_key: Optional[str] = None,
) -> Dict[str, Any]:
    cfg = load_config()
    server = (bark_server or cfg["bark_server"]).rstrip("/")
    key = (bark_key or cfg["bark_key"]).strip()
    if not key:
        return {"ok": False, "code": 400, "message": "未填写手机 Bark 推送密钥"}

    payload: Dict[str, Any] = {
        "device_key": key,
        "title": title,
        "body": body,
        "group": group or cfg["bark_group"],
        "isArchive": 1,
    }
    if url:
        payload["url"] = url

    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{server}/push",
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15, context=SSL_CTX) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            parsed = json.loads(raw) if raw else {}
            ok = resp.status == 200 and parsed.get("code") == 200
            return {
                "ok": ok,
                "code": parsed.get("code", resp.status),
                "message": parsed.get("message", "success" if ok else raw),
            }
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")
        return {"ok": False, "code": exc.code, "message": f"推送失败：{err_body or exc.reason}"}
    except Exception as exc:
        return {"ok": False, "code": 500, "message": f"网络异常：{exc}"}


def _truncate_utf8(text: str, max_bytes: int) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    clipped = encoded[: max(0, max_bytes - 3)].decode("utf-8", errors="ignore").rstrip()
    return clipped + "…"


def format_digest_message(items: List[Dict[str, Any]], count: int = 3) -> Dict[str, Any]:
    """Format ONLY top AI leaders' ready-to-shoot oral scripts directly into the Bark push."""
    picked = items[: max(1, count)]
    today_str = datetime.now(TZ_CN).strftime("%m月%d日")
    title = f"AI顶流口播（{today_str}）"

    blocks: List[str] = []
    included_ids: List[str] = []
    used_bytes = 0

    for idx, it in enumerate(picked, start=1):
        leader_name = (it.get("leader_name") or "AI顶流").strip()
        leader_title = (it.get("leader_title") or it.get("tag") or "").strip()
        header = f"【{idx}】{leader_name}" + (f"（{leader_title}）" if leader_title else "")
        script = (it.get("oral_script") or "").strip()
        if not script:
            script = build_oral_script(it)["full_script"]
        # Collapse blank lines inside Bark body to keep mobile reading tight and crisp
        compact_script = "\n".join(line.strip() for line in script.splitlines() if line.strip())
        block = f"{header}\n{compact_script}"
        sep_bytes = 2 if blocks else 0
        block_bytes = len(block.encode("utf-8"))

        if blocks and used_bytes + sep_bytes + block_bytes > MAX_BARK_BODY_BYTES:
            break
        if not blocks and block_bytes > MAX_BARK_BODY_BYTES:
            block = _truncate_utf8(block, MAX_BARK_BODY_BYTES)
            block_bytes = len(block.encode("utf-8"))

        blocks.append(block)
        included_ids.append(it.get("id"))
        used_bytes += sep_bytes + block_bytes

    body = "\n\n".join(blocks) if blocks else "今日暂未抓到新的 AI 顶流人物发声，已跳过无关快讯。"
    first_url = picked[0].get("url") if picked else None
    return {
        "title": title,
        "body": body,
        "url": first_url,
        "count": len(blocks),
        "item_ids": included_ids,
    }


def push_daily_digest(
    refresh: bool = True,
    force: bool = True,
    trigger: str = "手动推送",
) -> Dict[str, Any]:
    cfg = load_config()
    today_key = datetime.now(TZ_CN).strftime("%Y-%m-%d")

    if not force:
        for h in load_history():
            if (
                h.get("ok")
                and h.get("mode") == "digest"
                and h.get("date_key") == today_key
            ):
                return {
                    "ok": True,
                    "skipped": True,
                    "message": "今天已经定时推送过一次，已跳过重复推送",
                }

    if refresh:
        cache = fetch_all_news(cfg["enabled_sources"], prefer_chinese=cfg["prefer_chinese"])
    else:
        cache = load_news_cache()
        if not cache.get("items"):
            cache = fetch_all_news(cfg["enabled_sources"], prefer_chinese=cfg["prefer_chinese"])

    items = cache.get("items", [])
    if not items:
        res = {"ok": False, "code": 404, "message": "未抓到 AI 顶流人物发声，已跳过无关快讯"}
        append_history({
            "time": datetime.now(TZ_CN).strftime("%Y-%m-%d %H:%M:%S"),
            "date_key": today_key,
            "mode": "digest",
            "trigger": trigger,
            "title": "未抓到顶流发声，未推送",
            "preview": res["message"],
            "count": 0,
            "ok": False,
            "message": res["message"],
        })
        return res

    digest = format_digest_message(items, count=cfg["push_count"])
    send_res = send_bark_notification(
        title=digest["title"],
        body=digest["body"],
        url=digest["url"],
        group=cfg["bark_group"],
    )
    entry = {
        "time": datetime.now(TZ_CN).strftime("%Y-%m-%d %H:%M:%S"),
        "date_key": today_key,
        "mode": "digest",
        "trigger": trigger,
        "title": digest["title"],
        "preview": digest["body"][:220],
        "count": digest["count"],
        "ok": send_res["ok"],
        "message": send_res["message"],
    }
    append_history(entry)
    return {
        "ok": send_res["ok"],
        "message": "已成功推送到苹果手机" if send_res["ok"] else send_res["message"],
        "entry": entry,
        "fetched_count": len(items),
    }


def push_single_item(item: Dict[str, Any], trigger: str = "单条精选") -> Dict[str, Any]:
    cfg = load_config()
    today_key = datetime.now(TZ_CN).strftime("%Y-%m-%d")
    leader_name = (item.get("leader_name") or "AI顶流").strip()
    leader_title = (item.get("leader_title") or item.get("tag") or "").strip()
    title = f"AI顶流口播｜{leader_name}"
    script = (item.get("oral_script") or "").strip()
    if not script:
        script = build_oral_script(item)["full_script"]
    header = f"{leader_name}（{leader_title}）\n" if leader_title else ""
    body = _truncate_utf8(f"{header}{script}", MAX_BARK_BODY_BYTES)
    send_res = send_bark_notification(
        title=title,
        body=body,
        url=item.get("url"),
        group=cfg["bark_group"],
    )
    entry = {
        "time": datetime.now(TZ_CN).strftime("%Y-%m-%d %H:%M:%S"),
        "date_key": today_key,
        "mode": "single",
        "trigger": trigger,
        "title": item.get("title", leader_name),
        "preview": body[:180],
        "count": 1,
        "ok": send_res["ok"],
        "message": send_res["message"],
    }
    append_history(entry)
    return {
        "ok": send_res["ok"],
        "message": "已推到你的苹果手机" if send_res["ok"] else send_res["message"],
        "entry": entry,
    }
