"""
app.py - سرویس API تولید گرافیک پست برای AhwazSatoshi
قابل دیپلوی رایگان روی Render.com / Railway / PythonAnywhere

اجرای لوکال برای تست:
    pip install flask pillow arabic_reshaper python-bidi requests --break-system-packages
    python3 app.py

نحوه فراخوانی (از n8n یا هرجای دیگر):
    POST /generate
    Content-Type: application/json
    {
        "bg_image_url": "https://...jpg (لینک عمومی تصویر پس‌زمینه)",
        "title": "M50 موجود است",
        "subtitle": "قیمت ویژه - موجودی محدود",
        "price": "۱۲۵,۰۰۰,۰۰۰ تومان",
        "brand_tag": "احواز ساتوشی"
    }

خروجی: تصویر PNG نهایی (باینری) + هدر Content-Type: image/png
"""

import os
import io
import uuid
import requests
from flask import Flask, request, send_file, jsonify
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
import arabic_reshaper
from bidi.algorithm import get_display

app = Flask(__name__)

FONT_DIR = os.path.join(os.path.dirname(__file__), "fonts")
FONT_BOLD = os.path.join(FONT_DIR, "Vazirmatn-Bold.ttf")
FONT_MEDIUM = os.path.join(FONT_DIR, "Vazirmatn-Medium.ttf")
CANVAS_SIZE = (1080, 1350)


def reshape_rtl(text: str) -> str:
    return get_display(arabic_reshaper.reshape(text))


def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)


def draw_rtl_text(draw, xy, text, font, fill, anchor_right=None):
    shaped = reshape_rtl(text)
    bbox = draw.textbbox((0, 0), shaped, font=font, direction="rtl")
    text_w = bbox[2] - bbox[0]
    x, y = xy
    if anchor_right is not None:
        x = anchor_right - text_w
    draw.text((x - bbox[0], y), shaped, font=font, fill=fill, direction="rtl")
    return text_w, bbox[3] - bbox[1]


def apply_cinematic_grade(img: Image.Image) -> Image.Image:
    img = ImageEnhance.Contrast(img).enhance(1.18)
    img = ImageEnhance.Color(img).enhance(1.35)
    img = ImageEnhance.Brightness(img).enhance(0.96)

    overlay = Image.new("L", img.size, 0)
    grad = ImageDraw.Draw(overlay)
    h = img.size[1]
    for y in range(h):
        if y < h * 0.45:
            alpha = 0
        else:
            progress = (y - h * 0.45) / (h * 0.55)
            alpha = int(200 * min(1.0, progress))
        grad.line([(0, y), (img.size[0], y)], fill=alpha)
    black = Image.new("RGB", img.size, (10, 8, 6))
    img = Image.composite(black, img, overlay)

    vignette = Image.new("L", img.size, 0)
    vg = ImageDraw.Draw(vignette)
    vg.ellipse([-img.size[0]*0.25, -img.size[1]*0.25, img.size[0]*1.25, img.size[1]*1.25], fill=255)
    vignette = vignette.filter(ImageFilter.GaussianBlur(180))
    dark = Image.new("RGB", img.size, (5, 5, 8))
    img = Image.composite(img, dark, vignette)
    return img


def fetch_background(url: str) -> Image.Image:
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    return Image.open(io.BytesIO(resp.content)).convert("RGB")


def build_post(bg: Image.Image, title, subtitle, price, brand_tag) -> Image.Image:
    target_ratio = CANVAS_SIZE[0] / CANVAS_SIZE[1]
    w, h = bg.size
    cur_ratio = w / h
    if cur_ratio > target_ratio:
        new_w = int(h * target_ratio)
        left = (w - new_w) // 2
        bg = bg.crop((left, 0, left + new_w, h))
    else:
        new_h = int(w / target_ratio)
        top = (h - new_h) // 2
        bg = bg.crop((0, top, w, top + new_h))
    bg = bg.resize(CANVAS_SIZE, Image.LANCZOS)
    bg = apply_cinematic_grade(bg)

    draw = ImageDraw.Draw(bg)
    margin = 70
    right_edge = CANVAS_SIZE[0] - margin

    tag_font = load_font(FONT_MEDIUM, 34)
    draw_rtl_text(draw, (0, 60), brand_tag, tag_font, (255, 200, 80), anchor_right=right_edge)

    title_font = load_font(FONT_BOLD, 78)
    title_y = CANVAS_SIZE[1] - 430
    draw_rtl_text(draw, (0, title_y), title, title_font, (255, 255, 255), anchor_right=right_edge)

    if subtitle:
        sub_font = load_font(FONT_MEDIUM, 42)
        sub_y = title_y + 110
        draw_rtl_text(draw, (0, sub_y), subtitle, sub_font, (225, 225, 225), anchor_right=right_edge)
    else:
        sub_y = title_y + 20

    if price:
        price_font = load_font(FONT_BOLD, 56)
        price_y = sub_y + 90
        pw, ph = draw_rtl_text(draw, (0, price_y), price, price_font, (255, 200, 80), anchor_right=right_edge)
        draw.line([(right_edge - pw, price_y + ph + 14), (right_edge, price_y + ph + 14)], fill=(255, 200, 80), width=4)

    return bg


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


@app.route("/generate", methods=["POST"])
def generate():
    data = request.get_json(force=True)
    bg_url = data.get("bg_image_url")
    title = data.get("title", "")
    subtitle = data.get("subtitle", "")
    price = data.get("price", "")
    brand_tag = data.get("brand_tag", "احواز ساتوشی")

    if not bg_url or not title:
        return jsonify({"error": "bg_image_url و title الزامی هستند"}), 400

    try:
        bg = fetch_background(bg_url)
        result = build_post(bg, title, subtitle, price, brand_tag)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    buf = io.BytesIO()
    result.save(buf, format="PNG", quality=95)
    buf.seek(0)
    filename = f"post-{uuid.uuid4().hex[:8]}.png"
    return send_file(buf, mimetype="image/png", as_attachment=False, download_name=filename)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
