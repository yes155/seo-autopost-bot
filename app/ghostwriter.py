import json
import os
import re

import requests


def load_prompt(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _strip_html(text):
    return re.sub(r"<[^>]+>", " ", text or "").strip()


def build_source_material(item):
    parts = [f"Title: {item.title}"]
    if item.summary:
        parts.append(f"Summary: {_strip_html(item.summary)}")
    parts.append(f"Source: {item.source}")
    if item.published:
        parts.append(f"Published: {item.published:%Y-%m-%d}")
    parts.append(f"URL: {item.url}")
    return "\n".join(parts)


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


def generate(item, prompt_template):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    source_material = build_source_material(item)
    system = prompt_template.replace("{{source_material}}", source_material)
    try:
        resp = requests.post(
            _endpoint(),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                "messages": [
                    {"role": "system", "content": system},
                    {
                        "role": "user",
                        "content": (
                            "Write the post(s) for the SOURCE_MATERIAL above. "
                            "Return only the JSON object."
                        ),
                    },
                ],
                "temperature": 0.6,
            },
            timeout=90,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        return _extract_json(content)
    except (requests.RequestException, KeyError, json.JSONDecodeError, IndexError):
        return None


def fits(text, limit):
    return len(text) <= limit