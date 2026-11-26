"""Generate synthetic Vietnamese receipts with exact ground truth.

40 receipts = 20 layouts x 2 conditions:
  clean: straight, sharp, white background
  noisy: rotation +-3 deg, Gaussian blur, speckle noise, JPEG quality 35
The data is synthetic (names and prices are random); it tests the pipeline's
mechanics and robustness to scan noise, not performance on real receipts.

Run: python scripts/make_receipts.py  ->  data/receipts/*.jpg + labels.jsonl
"""

from __future__ import annotations

import io
import json
import random
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "receipts"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

MERCHANTS = [
    "Cà Phê Sáng Sớm",
    "Nhà Thuốc An Khang",
    "Siêu Thị Mini Hòa Bình",
    "Tiệm Bánh Mì Phượng",
    "Quán Phở Lý Quốc Sư",
    "Cửa Hàng Điện Máy Đông Á",
    "Nhà Sách Tri Thức",
    "Trà Sữa Mây Hồng",
    "Văn Phòng Phẩm Hướng Dương",
    "Cơm Tấm Sài Gòn Xưa",
]
ITEMS = [
    ("Cà phê sữa đá", 29000),
    ("Bánh mì thịt", 25000),
    ("Nước suối", 10000),
    ("Trà đào cam sả", 45000),
    ("Phở bò tái", 55000),
    ("Vở kẻ ngang", 12000),
    ("Bút bi xanh", 6000),
    ("Khẩu trang y tế", 35000),
    ("Sữa tươi không đường", 32000),
    ("Bánh flan", 15000),
    ("Cơm sườn bì chả", 50000),
    ("Pin tiểu AA", 28000),
]


def money(n: int) -> str:
    return f"{n:,}".replace(",", ".") + "đ"


def render(rng: random.Random) -> tuple[Image.Image, dict, str]:
    merchant = rng.choice(MERCHANTS)
    day = date(2026, 1, 1) + timedelta(days=rng.randrange(330))
    chosen = rng.sample(ITEMS, rng.randint(2, 4))
    lines_items = [(name, qty, price) for name, price in chosen for qty in [rng.randint(1, 3)]]
    total = sum(q * p for _, q, p in lines_items)

    font, bold = ImageFont.truetype(FONT, 22), ImageFont.truetype(FONT_BOLD, 26)
    text_lines = [
        (merchant.upper(), bold),
        (
            f"Ngày: {day.strftime('%d/%m/%Y')}  Giờ: {rng.randint(7, 21):02d}:"
            f"{rng.randint(0, 59):02d}",
            font,
        ),
        (f"Số HĐ: {rng.randint(10000, 99999)}", font),
        ("-" * 34, font),
    ]
    text_lines += [
        (f"{name} x{qty}   {money(qty * price)}", font) for name, qty, price in lines_items
    ]
    text_lines += [
        ("-" * 34, font),
        (f"TỔNG CỘNG: {money(total)}", bold),
        ("Cảm ơn quý khách!", font),
    ]

    image = Image.new("L", (560, 70 + 42 * len(text_lines)), 255)
    draw = ImageDraw.Draw(image)
    y = 30
    for text, f in text_lines:
        draw.text((30, y), text, font=f, fill=0)
        y += 42
    truth = {"merchant": merchant.upper(), "date": day.isoformat(), "total_vnd": total}
    full_text = "\n".join(t for t, _ in text_lines)
    return image, truth, full_text


def add_noise(image: Image.Image, rng: random.Random) -> Image.Image:
    image = image.rotate(rng.uniform(-3, 3), expand=True, fillcolor=255)
    image = image.filter(ImageFilter.GaussianBlur(radius=1.2))
    pixels = np.asarray(image, dtype=np.int16)
    noise = np.random.default_rng(rng.randrange(10**6)).normal(0, 18, pixels.shape)
    image = Image.fromarray(np.clip(pixels + noise, 0, 255).astype(np.uint8))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=35)
    return Image.open(io.BytesIO(buffer.getvalue()))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(7)
    labels = []
    for i in range(20):
        image, truth, full_text = render(rng)
        for condition in ("clean", "noisy"):
            img = image if condition == "clean" else add_noise(image, rng)
            name = f"receipt_{i:02d}_{condition}.jpg"
            img.convert("L").save(OUT / name, quality=90 if condition == "clean" else 35)
            labels.append({"file": name, "condition": condition, "text": full_text, **truth})
    (OUT / "labels.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in labels), "utf-8"
    )
    print(f"wrote {len(labels)} receipts to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
