from random import choice, seed

from app.models import Post

HASHTAGS = {
    "semantic_seo": "#SemanticSEO #TopicalAuthority #EntitySEO",
    "geo": "#GEO #GenerativeEngineOptimization #AISearch",
    "aiseo": "#AISEO #ChatGPTSEO #AIOverview",
    "technical_seo": "#TechnicalSEO #CoreWebVitals #SchemaMarkup",
    "local_seo": "#LocalSEO #GoogleBusinessProfile #NearMe",
    "general_seo": "#SEO #ContentStrategy",
}

LINKEDIN_HASHTAGS = {
    "semantic_seo": "#SemanticSEO #SEMrush #SEOGPT #EntitySEO",
    "geo": "#GenerativeEngineOptimization #AISearch #LLM",
    "aiseo": "#AISEO #ArtificialIntelligence #Search",
    "technical_seo": "#TechnicalSEO #WebPerformance #CoreWebVitals",
    "local_seo": "#LocalSEO #SmallBusiness #GoogleBusinessProfile",
    "general_seo": "#SEO #DigitalMarketing #Growth",
}

LIMITS = {"x": 280, "bsky": 300, "linkedin": 1500}
OPTIONAL = ["hashtags", "hashtags_linkedin", "tagline", "angle"]


def _fill(template, vars_map, disabled):
    out = template
    for key, value in vars_map.items():
        token = "{" + key + "}"
        if key in disabled:
            out = out.replace(token, "")
        else:
            out = out.replace(token, value)
    return " ".join(out.split())


def _fit(out, link, limit):
    if len(out) <= limit:
        return out
    if link and link in out:
        rest = out.replace(link, "", 1).strip()
        keep = limit - len(link) - 1
        if keep > 20:
            return rest[:keep].strip() + " " + link
    return out[: limit - 1] + "\u2026"


def _topic_for(item, topics):
    for tag in item.tags:
        for topic in topics:
            if topic["name"] == tag:
                return topic
    return topics[-1]


def build_post(item, config, index=0):
    topics = config["topics"]
    topic = _topic_for(item, topics)
    brand = config["brand"]
    seed(f"{item.url}-{index}")
    angles = config["templates"].get("angles", [])
    angle = choice(angles)
    vars_map = {
        "headline": item.title,
        "link": item.url,
        "angle": angle,
        "tagline": brand["tagline"],
        "tagline_human": f"I'm {brand['name']} \u2014 {brand['tagline']}.",
        "handle": brand["x_handle"],
        "hashtags": HASHTAGS.get(topic["name"], HASHTAGS["general_seo"]),
        "hashtags_linkedin": LINKEDIN_HASHTAGS.get(topic["name"], LINKEDIN_HASHTAGS["general_seo"]),
        "topic": topic["label"],
        "brand": brand["name"],
    }
    text = {}
    for platform, templates in config["templates"].items():
        if platform not in LIMITS:
            continue
        tpl = templates[index % len(templates)]
        disabled = set()
        out = _fill(tpl, vars_map, disabled)
        for key in OPTIONAL:
            if len(out) > LIMITS[platform]:
                disabled.add(key)
                out = _fill(tpl, vars_map, disabled)
        text[platform] = _fit(out, item.url, LIMITS[platform])
    return Post(text=text, source_item=item), topic