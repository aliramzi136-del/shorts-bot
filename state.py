import json, os

# كل قناة ليها ملف حالة خاص بيها (القناة العربية: state.json)
_NAME = os.environ.get("CHANNEL", "")
PATH = os.path.join(os.path.dirname(__file__), f"state_{_NAME}.json" if _NAME else "state.json")

def load():
    if os.path.exists(PATH):
        with open(PATH, encoding="utf-8") as f:
            return json.load(f)
    return {"used_source_ids": [], "published": []}

def save(st):
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
