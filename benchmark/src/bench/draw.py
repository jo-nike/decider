"""How the image test was made: the drawn images with their questions, and the questions about COCO's photos.

``python -m bench.draw FOLDER --seed N`` draws a new set. Needs: --extra draw.
"""

from __future__ import annotations

import argparse
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
from PIL import Image, ImageDraw, ImageFont

FONTS = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
SEED = 20261221


def plan(coco: dict, n: int) -> list[dict]:
    """n photos of COCO's instances_val2017.json with one clearly largest object, and what is asked about each."""
    names = {c["id"]: c["name"] for c in coco["categories"]}
    objs: dict[int, list[dict]] = defaultdict(list)
    for a in coco["annotations"]:
        objs[a["image_id"]].append(a)
    freq = Counter(names[c] for anns in objs.values() for c in {a["category_id"] for a in anns})
    rng = random.Random(0)
    images = sorted(coco["images"], key=lambda i: i["id"])
    rng.shuffle(images)
    out = []
    for im in images:
        area: dict[str, float] = defaultdict(float)
        for a in objs[im["id"]]:
            area[names[a["category_id"]]] += a["area"]
        rank = sorted(area, key=lambda k: -area[k])
        if min(im["width"], im["height"]) < 288:
            continue
        # a clear winner, large enough to see
        if not rank or area[rank[0]] < 0.05 * im["width"] * im["height"]:
            continue
        if len(rank) > 1 and area[rank[0]] < 1.5 * area[rank[1]]:
            continue
        absent = sorted(set(freq) - set(area))
        no = rng.choices(absent, weights=[freq[a] for a in absent])[0]
        wrong = [k for k in rank[1:4] if area[k] < area[rank[0]] / 1.5]
        while len(wrong) < 4:
            c = rng.choices(absent, weights=[freq[a] for a in absent])[0]
            if c not in wrong:
                wrong.append(c)
        options = [rank[0], *wrong]
        rng.shuffle(options)
        yes = rng.choice([k for k in rank if area[k] >= 0.01 * im["width"] * im["height"]])
        out.append(
            {
                "file": f"val2017/{im['file_name']}",
                "group": "coco",
                "objects": rank,
                "yes": yes,
                "no": no,
                "options": options,
                "main": rank[0],
            }
        )
        if len(out) == n:
            break
    return out


def font(size: int):
    return ImageFont.truetype(str(FONTS / "DejaVuSans.ttf"), size)


def drawn(folder: Path, n: int, seed: int = SEED) -> list[dict]:
    """n images drawn from a seed, five kinds in turn, each with a yes, a no and a choice question."""
    rng = random.Random(seed)
    colors = {
        "red": "#d03030",
        "blue": "#2f62c9",
        "green": "#2e9a4d",
        "orange": "#e58a1f",
        "purple": "#8145b5",
    }
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(n + n // 10):  # a few come out without a clear answer and are skipped
        kind = ("receipt", "panel", "bars", "gauge", "shapes")[i % 5]
        w, h = rng.choice([(640, 480), (600, 640), (640, 640)])
        im = Image.new("RGB", (w, h), rng.choice(["#ffffff", "#f6f3ea", "#eef2f6"]))
        d = ImageDraw.Draw(im)
        if kind == "receipt":
            goods = ["coffee", "printer paper", "taxi", "lunch", "batteries", "parking", "notebook", "cable"]
            items = rng.sample(goods, 5)
            cost = {k: rng.randrange(300, 9000) / 100 for k in items}
            total = round(sum(cost.values()), 2)
            d.text((40, 25), rng.choice(["RECEIPT", "EXPENSE CLAIM", "INVOICE"]), "#222", font(30))
            for j, k in enumerate(items):
                d.text((40, 90 + j * 48), k, "#222", font(22))
                d.text((w - 170, 90 + j * 48), f"${cost[k]:.2f}", "#222", font(22))
            d.text((40, 90 + 5 * 48 + 20), f"TOTAL   ${total:.2f}", "#222", font(26))
            lo, hi = int(total * rng.uniform(0.6, 0.9)), int(total * rng.uniform(1.1, 1.4)) + 1
            q = (
                f"Is the total more than ${lo}?",
                f"Is the total more than ${hi}?",
                "Which item costs the most?",
            )
            main, options, facts = max(items, key=lambda k: cost[k]), items, {"items": cost, "total": total}
        elif kind == "panel":
            names = rng.sample(
                ["billing", "search", "login", "storage", "email", "maps", "backup", "chat"], 5
            )
            down = rng.choice(names)
            load = {k: rng.randrange(5, 96) for k in names}
            for j, k in enumerate(names):
                y = 40 + j * 80
                d.rounded_rectangle((30, y, w - 30, y + 62), 10, outline="#999", width=2)
                d.ellipse((50, y + 19, 74, y + 43), fill=colors["red" if k == down else "green"])
                d.text((95, y + 16), k, "#222", font(24))
                d.text((w - 190, y + 18), f"load {load[k]}%", "#444", font(20))
            up = rng.choice([k for k in names if k != down])
            q = (
                f"Is the {down} service down?",
                f"Is the {up} service down?",
                "Which service has the highest load?",
            )
            top = max(names, key=lambda k: load[k])
            while sum(load[k] == load[top] for k in names) > 1:  # a tie has no right answer
                load[top] = -1
                top = max(names, key=lambda k: load[k])
            if min(load.values()) < 0:
                continue
            main, options, facts = top, names, {"down": down, "load percent": load}
        elif kind == "bars":
            names = rng.sample(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], 5)
            val = dict(zip(names, rng.sample(range(10, 100, 6), 5), strict=True))
            bw, base = (w - 120) // 5, h - 60
            for j, k in enumerate(names):
                x, top = 70 + j * bw, base - (h - 130) * val[k] / 100
                d.rectangle((x, top, x + bw * 0.65, base), fill=rng.choice(list(colors.values())))
                d.text((x + 4, base + 10), k, "#222", font(20))
            d.line((60, base, w - 30, base), fill="#444", width=2)
            a, b = rng.sample(names, 2)
            a, b = (a, b) if val[a] > val[b] else (b, a)
            q = (f"Is the {a} bar taller than the {b} bar?", f"Is the {b} bar taller than the {a} bar?")
            q = (*q, "Which bar is the tallest?")
            main, options, facts = max(names, key=lambda k: val[k]), names, {"bar heights": val}
        elif kind == "gauge":
            v = rng.choice([x for x in range(3, 98) if min(x % 20, 20 - x % 20) >= 4])
            cx, cy, r = w // 2, int(h * 0.68), int(min(w, h) * 0.42)
            d.arc((cx - r, cy - r, cx + r, cy + r), 180, 360, "#555", 6)
            d.arc((cx - r, cy - r, cx + r, cy + r), 324, 360, colors["red"], 16)
            for t in range(0, 101, 20):
                g = math.radians(180 + 1.8 * t)
                x, y = cx + (r + 28) * math.cos(g), cy + (r + 28) * math.sin(g)
                d.text((x, y), str(t), "#222", font(20), anchor="mm")
                d.line(
                    (
                        cx + r * 0.9 * math.cos(g),
                        cy + r * 0.9 * math.sin(g),
                        cx + r * math.cos(g),
                        cy + r * math.sin(g),
                    ),
                    "#222",
                    3,
                )
            g = math.radians(180 + 1.8 * v)
            d.line((cx, cy, cx + r * 0.82 * math.cos(g), cy + r * 0.82 * math.sin(g)), "#111", 6)
            d.text((cx, cy + 40), "PRESSURE", "#444", font(22), anchor="mm")
            lo, hi = v // 20 * 20, v // 20 * 20 + 20
            q = (f"Does the needle point above {lo}?", f"Does the needle point above {hi}?")
            q = (*q, "Between which two marks is the needle?")
            options = [f"{t} to {t + 20}" for t in range(0, 100, 20)]
            main, facts = f"{lo} to {hi}", {"needle": v}
        else:
            count = dict(zip(colors, rng.sample(range(1, 9), 5), strict=True))
            cells = [(x, y) for x in range(8) for y in range(6)]
            rng.shuffle(cells)
            for c, k in count.items():
                for _ in range(k):
                    x, y = cells.pop()
                    x, y, r = 20 + x * (w - 40) / 8 + 30, 20 + y * (h - 40) / 6 + 32, rng.randrange(16, 27)
                    shape = d.ellipse if rng.random() < 0.5 else d.rectangle
                    shape((x - r, y - r, x + r, y + r), fill=colors[c])
            a, b = rng.sample(list(count), 2)
            a, b = (a, b) if count[a] > count[b] else (b, a)
            q = (f"Are there more {a} shapes than {b} shapes?", f"Are there more {b} shapes than {a} shapes?")
            q = (*q, "Which color has the most shapes?")
            main, options, facts = max(count, key=lambda k: count[k]), list(count), {"shapes": count}
        f = folder / f"{kind}-{i:04}.jpg"
        im.save(f, "JPEG", quality=90)
        out.append(
            {
                "file": f"{folder.name}/{f.name}",
                "group": kind,
                "q": q,
                "options": options,
                "main": main,
                "facts": facts,
            }
        )
    return out[:n]


def questions(p: dict) -> dict:
    """The three questions: one with the answer yes, one with the answer no, one choice of five."""
    if "q" in p:
        return {
            "there": {"type": "noul", "instructions": p["q"][0]},
            "absent": {"type": "noul", "instructions": p["q"][1]},
            "main": {"type": "choice", "instructions": p["q"][2], "criteria": {o: o for o in p["options"]}},
        }
    return {
        "there": {"type": "noul", "instructions": f"Is there a {p['yes']} in the photo?"},
        "absent": {"type": "noul", "instructions": f"Is there a {p['no']} in the photo?"},
        "main": {
            "type": "choice",
            "instructions": "Which of these takes up the largest part of the photo?",
            "criteria": {o: f"{o}" for o in p["options"]},
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--n", type=int, default=500)
    args = parser.parse_args()
    for image in drawn(args.folder, args.n, args.seed):
        gold = {"there": True, "absent": False, "main": image["main"]}
        print(
            json.dumps(
                {"file": image["file"], "group": image["group"], "questions": questions(image), "gold": gold}
            )
        )
