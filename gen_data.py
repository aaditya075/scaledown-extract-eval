"""Generate synthetic receipts + ground-truth labels into data/.   python gen_data.py
Includes 'cash tendered' and 'change' lines on purpose: "total amount paid" is ambiguous
and a good instruction-sensitivity test. About 25% of English receipts have no tax line
(label null) so wrong-answer / hallucination behaviour can be measured.
"""
import glob
import json
import pathlib
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

random.seed(7)
OUT = pathlib.Path("data")
OUT.mkdir(exist_ok=True)
EN_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
JP_FONT = (glob.glob("/usr/share/fonts/**/NotoSansCJK*Regular*.ttc", recursive=True)
           + glob.glob("/usr/share/fonts/**/*CJK*.ttc", recursive=True))[0]

EN_STORES = ["Blue Door Cafe", "Maple Street Market", "QuickFuel Station", "Northside Pharmacy", "Urban Threads", "Harbor Fish & Chips"]
EN_ITEMS = [("Latte", 4.50), ("Croissant", 3.25), ("Sparkling Water", 2.00), ("Notebook A5", 6.99), ("Ibuprofen 200mg", 8.49),
            ("USB-C Cable", 12.99), ("Fish & Chips", 14.50), ("Side Salad", 5.25), ("Orange Juice", 3.75),
            ("Batteries AA 4pk", 7.99), ("T-Shirt", 19.00), ("Bagel", 2.75)]
JP_STORES = ["ファミリーマート 渋谷道玄坂店", "ローソン 新宿三丁目店", "セブン-イレブン 秋葉原駅前店", "スターバックス 銀座店",
             "松屋 品川港南口店", "ドン・キホーテ 池袋東口店", "マツモトキヨシ 上野店", "ユニクロ 銀座店"]
JP_ITEMS = [("おにぎり 鮭", 150), ("緑茶 500ml", 140), ("サンドイッチ ハム", 330), ("カフェラテ", 480), ("牛めし 並", 430),
            ("ボールペン", 110), ("ティッシュ 5箱", 398), ("のど飴", 198), ("唐揚げ弁当", 598), ("チョコレート", 180),
            ("ヘアゴム", 330), ("ミネラルウォーター", 110)]


def render(rows, font_path, idx=0, size=22, width=520):
    font = ImageFont.truetype(font_path, size, index=idx) if font_path.endswith(".ttc") else ImageFont.truetype(font_path, size)
    line_h = size + 14
    img = Image.new("RGB", (width, line_h * len(rows) + 60), "white")
    d = ImageDraw.Draw(img)
    y = 30
    for left, right, kind in rows:
        if kind == "line":
            d.line([(20, y + line_h // 2), (width - 20, y + line_h // 2)], fill="black", width=1)
        elif kind == "c":
            w = d.textlength(left, font=font)
            d.text(((width - w) / 2, y), left, fill="black", font=font)
        else:
            d.text((20, y), left, fill="black", font=font)
            if right:
                d.text((width - 20 - d.textlength(right, font=font), y), right, fill="black", font=font)
        y += line_h
    return img


def make_en():
    store, items = random.choice(EN_STORES), random.sample(EN_ITEMS, random.randint(2, 6))
    sub = round(sum(p for _, p in items), 2)
    tax = round(sub * 0.08, 2) if random.random() > 0.25 else None
    total = round(sub + (tax or 0), 2)
    tender = float(int(total) + random.choice([1, 5, 10]))
    date = f"{random.choice(['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun'])} {random.randint(1, 28):02d}, 2026"
    rows = [(store.upper(), None, "c"), ("123 Main St", None, "c"), (f"Date: {date}", None, "l"), ("", None, "line")]
    rows += [(n, f"${p:.2f}", "l") for n, p in items] + [("", None, "line"), ("Subtotal", f"${sub:.2f}", "l")]
    if tax is not None:
        rows.append(("Tax 8%", f"${tax:.2f}", "l"))
    rows += [("TOTAL", f"${total:.2f}", "l"), ("Cash tendered", f"${tender:.2f}", "l"),
             ("Change", f"${tender - total:.2f}", "l"), ("Thank you!", None, "c")]
    label = {"merchant": store.upper(), "date": date, "total": f"${total:.2f}",
             "tax": None if tax is None else f"${tax:.2f}", "line_items": [n for n, _ in items]}
    return render(rows, EN_FONT), label


def make_jp():
    store, items = random.choice(JP_STORES), random.sample(JP_ITEMS, random.randint(2, 6))
    total = sum(p for _, p in items)
    rate = random.choice([8, 10])
    tax = total * rate // (100 + rate)
    tender = (total // 1000 + 1) * 1000
    date = f"2026年12月{random.randint(1, 12):02d}日"
    rows = [(store, None, "c"), ("領収書", None, "c"), (f"{date} {random.randint(8, 22):02d}:{random.randint(0, 59):02d}", None, "l"), ("", None, "line")]
    rows += [(n, f"¥{p:,}", "l") for n, p in items] + [("", None, "line"), ("合計", f"¥{total:,}", "l"),
             (f"(内消費税等 {rate}%)", f"¥{tax:,}", "l"), ("お預り", f"¥{tender:,}", "l"), ("お釣り", f"¥{tender - total:,}", "l")]
    label = {"merchant": store, "date": date, "total": f"¥{total:,}", "tax": f"¥{tax:,}", "line_items": [n for n, _ in items]}
    return render(rows, JP_FONT), label


def degrade(img, kind):
    if kind == "lowres":
        w, h = img.size
        return img.resize((w // 2, h // 2)).resize((w, h))
    if kind == "photo":
        bg = Image.new("RGB", (img.width + 80, img.height + 80), (90, 90, 95))
        bg.paste(img, (40, 40))
        return bg.rotate(random.uniform(-5, 5), expand=True, fillcolor=(90, 90, 95)).filter(ImageFilter.GaussianBlur(0.8))
    return img


labels = {}
kinds = ["clean", "clean", "lowres", "photo"]
for lang, maker in (("en", make_en), ("jp", make_jp)):
    for i in range(20):
        kind = kinds[i % 4]
        img, label = maker()
        img = degrade(img, kind)
        name = f"{lang}_{i:02d}_{kind}." + ("png" if kind == "clean" else "jpg")
        img.save(OUT / name, quality=70) if name.endswith("jpg") else img.save(OUT / name)
        labels[name] = label
(OUT / "labels.json").write_text(json.dumps(labels, ensure_ascii=False, indent=2))
print(f"Wrote {len(labels)} receipts + labels.json to {OUT}/")
