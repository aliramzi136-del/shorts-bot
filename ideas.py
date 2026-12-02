"""مولّد أفكار احتياطي: لما أفكار القنوات المصدر تخلص أو تقل، Gemini بيقترح مواضيع ثابتة (Evergreen)
في نفس النيش، بعيدة عن اللي اتنشر قبل كده."""
import hashlib, json, re
import config, gemini

PROMPT = """You plan topics for a {lang} YouTube Shorts channel about: {niche} ({desc}).

Suggest {n} NEW, specific, timeless topic ideas. Each must be a curiosity-driven title in English (a "why / what if / how" question works best), about a concrete subject that can be shown with ordinary stock photos or footage (animals, planets, the human body, weather, geology, physics in daily life, history of inventions).

Rules:
- Cover different areas: space, earth, animals, human body, physics, chemistry, history, how things work.
- No medicine or health advice, no alcohol/drugs/smoking/gambling, nothing sexual, vulgar or toilet-related, no politics, no war, no breaking news, no AI industry topics.
- Use only well-established science. Do not invent facts.
- Avoid anything similar to these recent topics:
{recent}

Return ONLY JSON: {{"ideas": ["title 1", "title 2"]}}"""

def generate(n, recent_titles):
    recent = "\n".join(f"- {t}" for t in recent_titles[-60:]) or "- (none yet)"
    try:
        text = gemini.call(PROMPT.format(lang=config.LANG_NAME, niche=config.NICHE_NAME,
                                         desc=config.NICHE_DESCRIPTION, n=n, recent=recent),
                           json_mode=True, temperature=0.9)
        titles = json.loads(re.search(r"\{.*\}", text, flags=re.S).group(0))["ideas"]
    except Exception as e:
        print(f"[i] مولّد الأفكار الاحتياطي فشل: {str(e)[:150]}")
        return []
    out = []
    for t in titles[:n]:
        t = str(t).strip()
        if t:
            out.append({"id": "gen:" + hashlib.sha1(t.lower().encode()).hexdigest()[:10], "title": t,
                        "description": "", "channel": "AI-ideas", "score": 0.0})
    return out
