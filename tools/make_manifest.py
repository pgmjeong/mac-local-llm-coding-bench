#!/usr/bin/env python3
"""Regenerate manifest.json from problems/*/*/meta.json."""
import json, os, glob
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
order = {"cpp": 0, "csharp": 1, "python": 2}
items = []
for mp in glob.glob(f"{root}/problems/*/*/meta.json"):
    m = json.load(open(mp))
    items.append({"id": m["id"], "lang": m["lang"], "difficulty": m["difficulty"], "title": m["title"],
                  "path": os.path.relpath(os.path.dirname(mp), root)})
items.sort(key=lambda x: (order[x["lang"]], x["id"]))
json.dump(items, open(f"{root}/manifest.json", "w"), indent=2, ensure_ascii=False)
open(f"{root}/manifest.json", "a").write("\n")
print(len(items), "problems")
