import json
import os
import re
import sys
from html import unescape
from html.parser import HTMLParser
from datetime import datetime, timezone

import requests

ARTICLE_EXCERPT_CHARS = 2400
PRACTITIONER_NOTE_CHARS = 1000
RECENT_HOOK_COUNT = 5
RECENT_HOOK_CHARS = 160
DEFAULT_REQUEST_TIMEOUT = 90
DEFAULT_COMPOUND_FALLBACK_MODEL = "openai/gpt-oss-120b"
QUANTITATIVE_CLAIM_RE = re.compile(
    r"(?<![\w])~?\d+(?:\.\d+)?(?:\s*[\u2013\u2014-]\s*\d+(?:\.\d+)?)?\s*"
    r"(?:%|million\b|billion\b|thousand\b|[kmb]\b|[x\u00d7]\b)",
    re.IGNORECASE,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _print(text):
    print(text)


class RateLimitedError(Exception):
    """Raised when the provider is rate limited for a long period and further
    immediate retries would just burn the request budget."""

    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


class _ArticleTextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "nav", "header", "footer", "form", "aside"}:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "nav", "header", "footer", "form", "aside"} and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            value = " ".join(data.split())
            if len(value) >= 30:
                self.parts.append(value)


def _retry_after(resp):
    try:
        seconds = float(resp.headers.get("Retry-After", "").strip())
        if seconds > 0:
            return seconds
    except (TypeError, ValueError):
        pass
    try:
        body = resp.json()
        match = re.search(r"try again in ([\d.]+)s", body.get("error", {}).get("message", ""))
        if match:
            return float(match.group(1))
    except Exception:
        pass
    return None


def load_prompt(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _strip_html(text):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def _article_excerpt(item):
    cached = getattr(item, "article_excerpt", None)
    if cached is not None:
        return cached
    excerpt = ""
    try:
        response = requests.get(
            item.url,
            headers={"User-Agent": "seo-autopost-bot/1.0"},
            timeout=8,
        )
        response.raise_for_status()
        if "html" in response.headers.get("Content-Type", "").lower():
            parser = _ArticleTextParser()
            parser.feed(response.text[:1_000_000])
            excerpt = "\n".join(parser.parts)[:ARTICLE_EXCERPT_CHARS]
    except requests.RequestException:
        pass
    item.article_excerpt = excerpt
    return excerpt


def build_source_material(item):
    parts = [f"Title: {item.title}"]
    if item.summary:
        parts.append(f"Summary: {_strip_html(item.summary)}")
    article = _article_excerpt(item)
    if article:
        parts.append(f"Article excerpt:\n{article}")
    parts.append(f"Source: {item.source}")
    if item.published:
        parts.append(f"Published: {item.published:%Y-%m-%d}")
    parts.append(f"URL: {item.url}")
    return "\n".join(parts)


def has_substantive_source(item):
    """Reject title-only feed entries before they consume a generation call."""
    article = _article_excerpt(item).strip()
    if len(article) >= 240:
        return True
    summary = _strip_html(getattr(item, "summary", ""))
    title = " ".join(str(getattr(item, "title", "")).split())
    if len(summary) < 180:
        return False
    summary_words = set(re.findall(r"[a-z0-9]+", summary.lower()))
    title_words = set(re.findall(r"[a-z0-9]+", title.lower()))
    added_words = summary_words - title_words
    return len(added_words) >= 12


def _take_bsky_chunk(text, minimum, maximum):
    words = text.split()
    chunk = []
    length = 0
    for word in words:
        candidate = length + (1 if chunk else 0) + len(word)
        if candidate > maximum:
            break
        chunk.append(word)
        length = candidate
    if length < minimum:
        return "", text
    used = len(chunk)
    return " ".join(chunk), " ".join(words[used:])


def repair_bsky_thread(x_thread, website="https://farrukh.top"):
    """Build a compliant Bluesky thread from already generated X copy."""
    cta = f"Want help with SEO, GEO or local search? \u2192 {website}"
    cleaned = []
    for value in x_thread or []:
        value = re.sub(r"https?://\S+", "", value or "")
        value = value.replace("Want help with SEO, GEO or local search?", "")
        value = " ".join(value.split()).strip(" -\u2192")
        if value and len(value) >= 35:
            cleaned.append(value)
    body = " ".join(cleaned)
    final_min = max(1, 250 - len(cta) - 2)
    final_max = 290 - len(cta) - 2
    post_count = 3 if len(body) >= (500 + final_min) else 2
    chunks = []
    remaining = body
    for _ in range(post_count - 1):
        chunk, remaining = _take_bsky_chunk(remaining, 250, 290)
        if not chunk:
            return []
        chunks.append(chunk)
    final_body, _ = _take_bsky_chunk(remaining, final_min, final_max)
    if not final_body:
        return []
    chunks.append(f"{final_body}\n\n{cta}")
    return chunks


def _normalize_quantitative_claim(value):
    value = value.lower().replace("\u2013", "-").replace("\u2014", "-").replace("\u00d7", "x")
    value = value.replace("~", "")
    value = re.sub(r"\bm\b", "million", value)
    value = re.sub(r"\bb\b", "billion", value)
    value = re.sub(r"\bk\b", "thousand", value)
    return re.sub(r"\s+", "", value)


def _quantitative_claims(text):
    return {
        _normalize_quantitative_claim(match.group(0))
        for match in QUANTITATIVE_CLAIM_RE.finditer(text or "")
    }


def _remove_unsupported_quantitative_sentences(text, supported):
    parts = re.split(r"(?<=[.!?])\s+", text or "")
    kept = []
    removed = 0
    for part in parts:
        claims = _quantitative_claims(part)
        if claims - supported:
            removed += 1
            continue
        if part.strip():
            kept.append(part.strip())
    return " ".join(kept), removed


def ground_quantitative_claims(parsed, source_material):
    """Remove sentences containing measured claims absent from the supplied source."""
    if not isinstance(parsed, dict) or not isinstance(parsed.get("threads"), dict):
        return parsed, 0
    supported = _quantitative_claims(source_material)
    removed = 0
    for platform, value in list(parsed["threads"].items()):
        if isinstance(value, list):
            cleaned = []
            for part in value:
                safe, count = _remove_unsupported_quantitative_sentences(part, supported)
                removed += count
                if safe:
                    cleaned.append(safe)
            parsed["threads"][platform] = cleaned
        elif isinstance(value, str):
            safe, count = _remove_unsupported_quantitative_sentences(value, supported)
            removed += count
            parsed["threads"][platform] = safe
    return parsed, removed


def build_user_message(user_template, item, topic_category="", practitioner_note="", matching_page=None):
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    note = (practitioner_note or "").strip()[:PRACTITIONER_NOTE_CHARS]
    return (
        user_template.replace("{{topic_category}}", topic_category or "")
        .replace("{{today_date}}", today)
        .replace("{{matching_page}}", matching_page or "null")
        .replace("{{practitioner_note}}", note)
        .replace("{{source_material}}", build_source_material(item))
    )


def _extract_json(text):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start : end + 1])
        return None


def _endpoint():
    base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    return base.rstrip("/") + "/chat/completions"


def _request_timeout():
    try:
        value = float(os.getenv("OPENAI_TIMEOUT_SECONDS", DEFAULT_REQUEST_TIMEOUT))
    except (TypeError, ValueError):
        value = DEFAULT_REQUEST_TIMEOUT
    return max(10, min(value, 240))


def _error_detail(resp):
    """Return a short provider error without logging headers or credentials."""
    try:
        detail = resp.json().get("error", {}).get("message", "")
    except Exception:
        detail = getattr(resp, "text", "")
    return " ".join(str(detail or "").split())[:400]


def _completion_payload(model, system, user, platforms):
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.6,
        "max_tokens": 700 if platforms and set(platforms) == {"bsky"} else 1600,
    }
    if model.startswith("openai/gpt-oss-"):
        payload["reasoning_effort"] = "low"
        payload["response_format"] = {"type": "json_object"}
    return payload


def generate(
    item,
    system_template,
    user_template,
    topic_category="",
    practitioner_note="",
    matching_page=None,
    platforms=None,
    recent_hooks=None,
):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    system = system_template.replace("{{source_material}}", build_source_material(item))
    user = build_user_message(
        user_template, item, topic_category=topic_category, practitioner_note=practitioner_note,
        matching_page=matching_page,
    )
    if platforms:
        keep = [p for p in ("x", "bsky", "linkedin", "facebook", "instagram") if p in platforms]
        if keep:
            user = (
                f"{user}\n\nGenerate content for ONLY these platforms: {', '.join(keep)}. "
                f"Do NOT output any other platform. If a platform is not listed, omit it from the threads object."
            )
    if recent_hooks:
        hooks = "\n".join(
            f"- {str(hook)[:RECENT_HOOK_CHARS]}"
            for hook in list(recent_hooks)[-RECENT_HOOK_COUNT:]
        )
        user += f"\n\nDo not reuse or closely paraphrase these recent hooks:\n{hooks}"
    _print(f"[ghostwriter] source: {item.title} | {item.source} | {item.url}")
    _print(f"[ghostwriter] SOURCE_MATERIAL:\n{build_source_material(item)}")
    import time as _time

    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    fallback_model = os.getenv(
        "OPENAI_FALLBACK_MODEL",
        DEFAULT_COMPOUND_FALLBACK_MODEL if model.startswith("groq/compound") else "",
    ).strip()
    active_model = model
    last_exc = None
    max_attempts = 2
    for attempt in range(max_attempts):
        try:
            resp = requests.post(
                _endpoint(),
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=_completion_payload(active_model, system, user, platforms),
                timeout=_request_timeout(),
            )
            if resp.status_code == 429:
                wait = _retry_after(resp)
                if wait is None or wait > 15 or attempt == max_attempts - 1:
                    raise RateLimitedError(
                        f"rate limited by {active_model} (retry after ~{wait:.0f}s)" if wait
                        else f"rate limited by {active_model}",
                        retry_after=wait,
                    )
                _print(f"[ghostwriter] rate limited (429), retry once in {wait:.1f}s")
                _time.sleep(wait)
                continue
            if resp.status_code == 413:
                detail = _error_detail(resp)
                if attempt == 0 and fallback_model and fallback_model != active_model:
                    _print(
                        f"[ghostwriter] {active_model} rejected the request (413); "
                        f"retrying once with {fallback_model}"
                    )
                    active_model = fallback_model
                    continue
                _print(
                    f"[ghostwriter] API error: 413 request rejected by {active_model}"
                    + (f": {detail}" if detail else "")
                )
                return None
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            parsed = _extract_json(content)
            if isinstance(parsed, dict):
                parsed, removed_claims = ground_quantitative_claims(
                    parsed, build_source_material(item)
                )
                if removed_claims:
                    _print(
                        f"[ghostwriter] removed {removed_claims} unsupported quantitative claim sentence(s)"
                    )
                threads = parsed.get("threads") or {}
                total = sum(len(v) for v in threads.values() if isinstance(v, list)) + sum(
                    1 for v in threads.values() if isinstance(v, str) and v
                )
                _print(f"[ghostwriter] generated ({total} platform pieces, "
                       f"status={parsed.get('status')}):")
                for platform in ("x", "bsky", "linkedin", "facebook", "instagram"):
                    val = threads.get(platform)
                    if not val:
                        continue
                    if isinstance(val, list):
                        for i, part in enumerate(val, 1):
                            _print(f"[ghostwriter]   {platform} part {i}: {part}")
                    else:
                        _print(f"[ghostwriter]   {platform}: {val}")
                return parsed
            _print("[ghostwriter] WARNING: model returned non-JSON, first 500 chars: "
                   + content[:500])
            return None
        except requests.HTTPError as exc:
            last_exc = exc
            if getattr(exc.response, "status_code", None) == 429:
                wait = _retry_after(exc.response)
                if wait is None or wait > 15 or attempt == max_attempts - 1:
                    raise RateLimitedError(
                        f"rate limited by {active_model} (retry after ~{wait:.0f}s)" if wait
                        else f"rate limited by {active_model}",
                        retry_after=wait,
                    )
                _print(f"[ghostwriter] rate limited (429), retry once in {wait:.1f}s")
                _time.sleep(wait)
                continue
            _print(f"[ghostwriter] API error: {type(exc).__name__}: {exc}")
            return None
        except RateLimitedError:
            raise
        except Exception as exc:
            last_exc = exc
            _print(f"[ghostwriter] API error: {type(exc).__name__}: {exc}")
            return None
    if last_exc:
        _print(f"[ghostwriter] API error after retries: {type(last_exc).__name__}: {last_exc}")
    return None


def fits(text, limit):
    return len(text) <= limit
