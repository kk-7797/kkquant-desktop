"""Generate KK quant desktop app icon (1024x1024 source)."""
from PIL import Image, ImageDraw, ImageFilter
import math

W, H = 1024, 1024


def lerp(a, b, t):
    return a + (b - a) * t


def gradient_bg(img):
    """135deg diagonal gradient: #5b9bd5 -> #b88add."""
    c1 = (0x5B, 0x9B, 0xD5)
    c2 = (0xB8, 0x8A, 0xDD)
    px = img.load()
    for y in range(H):
        for x in range(W):
            t = (x + y) / (W + H)
            r = int(lerp(c1[0], c2[0], t))
            g = int(lerp(c1[1], c2[1], t))
            b = int(lerp(c1[2], c2[2], t))
            px[x, y] = (r, g, b, 255)


def squircle_mask(size, radius_ratio=0.22):
    """Rounded square mask (iOS-style superellipse approximation)."""
    mask = Image.new('L', (size, size), 0)
    d = ImageDraw.Draw(mask)
    r = int(size * radius_ratio)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=r, fill=255)
    return mask


def draw_candlestick(draw, cx, cy, w, h, color, gap=0.18):
    """Draw a single candlestick: wick + body. cx,cy = center of body."""
    body_w = w
    body_h = h
    wick_x = cx
    wick_top = cy - body_h / 2 - h * 0.55
    wick_bot = cy + body_h / 2 + h * 0.35
    draw.line([(wick_x, wick_top), (wick_x, wick_bot)], fill=color, width=max(2, int(w * 0.12)))
    draw.rectangle(
        [cx - body_w / 2, cy - body_h / 2, cx + body_w / 2, cy + body_h / 2],
        fill=color,
    )


def main():
    base = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    grad = Image.new('RGBA', (W, H))
    gradient_bg(grad)

    mask = squircle_mask(W, radius_ratio=0.22)
    base.paste(grad, (0, 0), mask)

    draw = ImageDraw.Draw(base)

    white = (255, 255, 255, 255)
    accent = (255, 255, 255, 230)

    candle_y = H * 0.52
    candle_w = W * 0.085
    candle_h_base = H * 0.16

    positions = [
        (W * 0.26, candle_y, candle_h_base * 0.8),
        (W * 0.42, candle_y - H * 0.06, candle_h_base * 1.0),
        (W * 0.58, candle_y - H * 0.02, candle_h_base * 0.7),
        (W * 0.74, candle_y - H * 0.12, candle_h_base * 1.15),
    ]

    for i, (cx, cy, ch) in enumerate(positions):
        draw_candlestick(draw, cx, cy, candle_w, ch, white)

    pts = []
    for cx, cy, ch in positions:
        pts.append((cx, cy - ch / 2 - ch * 0.55))
    for i in range(len(pts) - 1):
        draw.line([pts[i], pts[i + 1]], fill=accent, width=max(2, int(W * 0.012)))

    arrow_tip = (pts[-1][0] + W * 0.04, pts[-1][1] - H * 0.06)
    draw.polygon(
        [
            arrow_tip,
            (pts[-1][0] - W * 0.02, pts[-1][1] + H * 0.005),
            (pts[-1][0] + W * 0.005, pts[-1][1] + H * 0.035),
        ],
        fill=white,
    )

    base = base.filter(ImageFilter.GaussianBlur(radius=0.6))

    out_path = 'app-icon.png'
    base.save(out_path, 'PNG')
    print(f'saved {out_path} ({base.size})')


if __name__ == '__main__':
    main()