"""Turn top AI leader quotes into direct-to-camera Chinese short-video oral scripts.

Uses GitHub Models (free inside GitHub Actions via GITHUB_TOKEN with `models: read`)
or any OpenAI-compatible endpoint when configured, with deterministic fallback.
"""
import json
import os
import re
import ssl
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from fetcher import build_oral_script

SSL_CTX = ssl.create_default_context()
DEFAULT_MODELS_ENDPOINT = "https://models.github.ai/inference/chat/completions"
DEFAULT_MODEL_CANDIDATES = ["openai/gpt-4.1-mini", "openai/gpt-4o-mini", "openai/gpt-4o"]

SYSTEM_PROMPT = """你是一位专门帮 20 出头的短视频创作者「杨鑫乾」写爆款 AI 观点口播稿的资深编导。
你的任务是从候选素材中，**严格筛选并加工**出「AI 行业最顶流人物最新说过的、有洞察力的 AI 观点」，并直接写成**可以贴进提词器张嘴开拍的中文口播稿**。

必须严格遵守以下规则：
1. 只保留真正有干货的「AI 顶流发声/观点/警告/预言/访谈原话」：
   - 如果某条只是某大佬出席会议、公司财务、八卦、政治口水、没有表达清晰 AI 观点，直接剔除，不要返回。
   - 如果多条素材讲的是同一位大佬的同一番话（含中英文重复报道），合并只保留最好的一条。
2. 全部输出地道自然中文：
   - 英文素材必须准确翻译成中文，不要在口播稿中夹杂英文整句，也不要写“据外媒报道/建议自行翻译”之类的提示语。
3. 口播稿（oral_script）要求——拿到就能直接对着镜头拍：
   - 长度 130～200 字，纯口语自然连贯，**绝对不要**出现任何【开场】【正文】【结尾】之类的方括号标签或序号。
   - 开头第一句直接抛「顶流身份 + 姓名 + 他说的最狠/最颠覆的一句话」，3 秒抓人。
   - 中间 2～3 句用大白话讲透大佬到底表达了什么判断、底层逻辑是什么（严格忠于素材，绝不编造原文没有的数字或事实）。
   - 结尾 1～2 句落到普通人/工作/未来趋势怎么看，并自然留一句不油腻的评论区互动提问。
4. 严格输出纯 JSON 对象，不要包含 Markdown 代码块或任何多余文字，格式如下：
{
  "selected": [
    {
      "id": "原素材id",
      "leader_name": "大佬中文规范姓名",
      "leader_title": "简短权威头衔（如：OpenAI CEO / AI教父·诺奖得主）",
      "core_quote": "18-42字精炼原话要点",
      "oral_script": "130-200字可直接对着镜头念的纯口播逐字稿"
    }
  ]
}"""


def _extract_json_object(raw_text: str) -> Optional[Dict[str, Any]]:
    text = (raw_text or "").strip()
    if not text:
        return None
    # Strip markdown code fences if model included them
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _call_chat_completion(
    endpoint: str,
    api_key: str,
    model: str,
    candidates: List[Dict[str, Any]],
    max_output: int = 8,
) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
    compact_input = [
        {
            "id": it.get("id", ""),
            "leader_name": it.get("leader_name", ""),
            "leader_title": it.get("leader_title", ""),
            "lang": it.get("lang", "zh"),
            "published_at": it.get("published_at", ""),
            "media": it.get("media_name") or it.get("source_name", ""),
            "title": it.get("title", ""),
            "summary": it.get("summary", ""),
        }
        for it in candidates
    ]
    user_msg = (
        f"以下是抓取到的 {len(compact_input)} 条候选 AI 顶流发声素材。"
        f"请严格过滤、合并重复观点，按「最新 + 观点含金量」排序，挑出最多 {max_output} 条最值得拍短视频的顶流发言，"
        "并直接写成可开拍口播稿：\n\n"
        + json.dumps(compact_input, ensure_ascii=False)
    )
    payload = {
        "model": model,
        "temperature": 0.5,
        "max_tokens": 3500,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Accept-Encoding": "identity",
            "User-Agent": "ai-daily-push/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=50, context=SSL_CTX) as resp:
            status_code = getattr(resp, "status", 200)
            ct = resp.headers.get("Content-Type", "")
            raw_bytes = resp.read()
        raw_text = raw_bytes.decode("utf-8", errors="ignore").strip()
        if not raw_text:
            return None, f"{model}: empty body (status={status_code}, ct={ct})"
        try:
            body = json.loads(raw_text)
        except Exception as je:
            return None, f"{model}: non-JSON (status={status_code}, ct={ct}, preview={raw_text[:120]!r}): {je}"
        content = (
            body.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )
        parsed = _extract_json_object(content)
        if not parsed or not isinstance(parsed.get("selected"), list):
            return None, f"{model}: invalid JSON content (preview={content[:120]!r})"
        return parsed["selected"], None
    except urllib.error.HTTPError as exc:
        err_detail = exc.read().decode("utf-8", errors="ignore")[:240]
        return None, f"{model}: HTTP {exc.code} {err_detail}"
    except Exception as exc:
        return None, f"{model}: {exc}"


def _clean_oral_script(script: str) -> str:
    text = (script or "").strip()
    # Strip accidental bracket section headers like 【开场3秒】
    text = re.sub(r"【[^】]{1,16}】\s*", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def polish_leader_items(
    raw_items: List[Dict[str, Any]],
    max_items: int = 10,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Enrich filtered AI titan items with direct-to-camera Chinese oral scripts.

    Returns `(enriched_items, meta)` where `meta` records whether LLM polishing succeeded.
    """
    if not raw_items:
        return [], {"used_llm": False, "model": None, "note": "no raw items"}

    api_key = (
        os.environ.get("LLM_API_KEY", "").strip()
        or os.environ.get("GITHUB_TOKEN", "").strip()
        or os.environ.get("OPENAI_API_KEY", "").strip()
    )
    endpoint = os.environ.get("LLM_API_URL", DEFAULT_MODELS_ENDPOINT).strip() or DEFAULT_MODELS_ENDPOINT
    custom_model = os.environ.get("LLM_MODEL", "").strip()
    models = [custom_model] if custom_model else list(DEFAULT_MODEL_CANDIDATES)

    zh_cands = [it for it in raw_items if it.get("lang") == "zh"][:12]
    en_cands = [it for it in raw_items if it.get("lang") != "zh"][:4]
    candidates = zh_cands + en_cands
    if len(candidates) < 16:
        used_c = {it.get("id") for it in candidates}
        for it in raw_items:
            if it.get("id") not in used_c:
                candidates.append(it)
                used_c.add(it.get("id"))
            if len(candidates) >= 16:
                break
    by_id = {it.get("id", ""): it for it in candidates}

    llm_errors: List[str] = []
    if api_key:
        for model in models:
            selected, err = _call_chat_completion(
                endpoint=endpoint,
                api_key=api_key,
                model=model,
                candidates=candidates,
                max_output=max_items,
            )
            if err or not selected:
                llm_errors.append(err or f"{model}: empty selection")
                continue

            results: List[Dict[str, Any]] = []
            used_ids = set()
            for row in selected:
                if not isinstance(row, dict):
                    continue
                rid = str(row.get("id", "")).strip()
                base = by_id.get(rid)
                if not base or rid in used_ids:
                    continue
                oral = _clean_oral_script(str(row.get("oral_script", "")))
                if len(oral) < 40:
                    continue
                used_ids.add(rid)
                merged = dict(base)
                merged["leader_name"] = str(row.get("leader_name") or base.get("leader_name", "")).strip()
                merged["leader_title"] = str(row.get("leader_title") or base.get("leader_title", "")).strip()
                merged["tag"] = merged["leader_title"]
                merged["core_quote"] = str(row.get("core_quote") or base.get("core_quote") or base.get("title", "")).strip()
                merged["oral_script"] = oral
                merged["polished_by_ai"] = True
                results.append(merged)
                if len(results) >= max_items:
                    break

            if results:
                return results, {"used_llm": True, "model": model, "note": "ok"}
            llm_errors.append(f"{model}: no valid items matched")

    # Deterministic fallback: prioritize Chinese items so no untranslated English is pushed
    zh_items = [it for it in raw_items if it.get("lang") == "zh"]
    fallback_pool = zh_items if zh_items else raw_items
    fallback_out: List[Dict[str, Any]] = []
    for it in fallback_pool[:max_items]:
        script_data = build_oral_script(it)
        merged = dict(it)
        merged["core_quote"] = script_data.get("core_quote") or it.get("title", "")
        merged["oral_script"] = _clean_oral_script(script_data["full_script"])
        merged["polished_by_ai"] = False
        fallback_out.append(merged)

    return fallback_out, {
        "used_llm": False,
        "model": None,
        "note": "; ".join(llm_errors) if llm_errors else "fallback without API token",
    }
