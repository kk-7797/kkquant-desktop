# -*- coding: utf-8 -*-
"""v3：日记体 / 过程叙事（对标「36岁失业程序员手搓量化」那种连载 vlog）。

差异点（相对 v2 口播演示）：
  - 左上常驻日期戳「11.30 · 第 42 天」→ 连载感
  - 字幕改成左下角 vlog 式小字（左对齐、不居中、不描粗边），不像海报
  - 截图里画一个鼠标指针 → 像录屏，而不是 PPT 插图
  - 句子更短、留白更长，讲"今天干了什么、干砸了什么"
用法：C:\\Python312\\python.exe scripts\\make_promo_video_v3.py
"""
import os
import wave
import shutil
import subprocess
from PIL import Image, ImageDraw, ImageFont, ImageFilter

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(REPO, 'docs', 'video-shots')
OUT_DIR = os.path.join(REPO, 'docs', 'video')
VOICE = os.path.join(OUT_DIR, 'voice3')
SEG = os.path.join(OUT_DIR, 'segments_v3')
os.makedirs(SEG, exist_ok=True)

W, H, FPS = 1080, 1920, 25
FONT_BD = r'C:\Windows\Fonts\msyhbd.ttc'
FONT_RG = r'C:\Windows\Fonts\msyh.ttc'
WHITE = (240, 238, 234)
GREY = (132, 130, 126)

LEAD, TAIL = 0.30, 0.55   # 日记体节奏更慢
CAP_TOP = 1382            # 字幕上沿
STAMP = '11.30 · 这个仓库的第 11 天'


def f(cp, size):
    return ImageFont.truetype(cp, size)


def wav_dur(path):
    with wave.open(path, 'rb') as w:
        return w.getnframes() / float(w.getframerate())


def backdrop():
    img = Image.new('RGB', (W, H), (8, 8, 10))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / (H - 1)
        c = tuple(int(8 + 13 * t) for _ in range(3))
        d.line([(0, y), (W, y)], fill=c)
    return img


def vignette(img):
    ov = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(ov)
    for i in range(360):
        a = int(118 * (1 - i / 360))
        d.line([(0, i), (W, i)], fill=a)
        d.line([(0, H - 1 - i), (W, H - 1 - i)], fill=a)
    black = Image.new('RGBA', (W, H), (0, 0, 0, 255))
    return Image.composite(black, img.convert('RGBA'), ov).convert('RGB')


def draw_cursor(img, x, y, s=1.5):
    """画一个 Windows 风格鼠标指针，制造"录屏"感。"""
    base = [(0, 0), (0, 20), (5, 15), (8, 23), (11, 22), (8, 14), (14, 14)]
    pts = [(x + px * s, y + py * s) for px, py in base]
    d = ImageDraw.Draw(img)
    d.polygon(pts, fill=(255, 255, 255), outline=(0, 0, 0), width=2)
    return img


def detail_crop(img, shot, box, top=420, cursor=(None, None)):
    si = load_shot(shot).crop(box)
    tw = 1000
    th = int(round(si.height * tw / si.width))
    si = si.resize((tw, th), Image.LANCZOS)
    x = (W - tw) // 2
    mask = Image.new('L', (tw, th), 255)
    md = ImageDraw.Draw(mask)
    fade = max(24, min(56, th // 8))
    for i in range(fade):
        a = int(255 * i / fade)
        md.line([(0, i), (tw, i)], fill=a)
        md.line([(0, th - 1 - i), (tw, th - 1 - i)], fill=a)
    canvas = img.convert('RGBA')
    shadow = Image.new('RGBA', (tw + 60, th + 60), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([30, 36, tw + 30, th + 36], 18, fill=(0, 0, 0, 150))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    canvas.paste(shadow, (x - 30, top - 30), shadow)
    canvas.paste(si, (x, top), mask)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([x, top, x + tw, top + th], 14, outline=(62, 60, 58), width=1)
    out = canvas.convert('RGB')
    if cursor[0] is not None:
        cx = int((x + cursor[0] * tw) * 1) if cursor[0] <= 1 else int(x + cursor[0])
        cy = int(top + (cursor[1] * th if cursor[1] <= 1 else cursor[1]))
        draw_cursor(out, cx, cy)
    return out, th


def stamp(img, text=STAMP):
    d = ImageDraw.Draw(img)
    d.text((64, 132), text, font=f(FONT_RG, 27), fill=GREY)
    return img


def caption(img, text, top=CAP_TOP):
    """vlog 式字幕：左下角、左对齐、小字号、不加粗描边。"""
    d = ImageDraw.Draw(img)
    ft = f(FONT_BD, 46)
    y = top
    for line in text.split('\n'):
        d.text((108, y), line, font=ft, fill=WHITE, stroke_width=3, stroke_fill=(0, 0, 0))
        y += 66
    return img


def wrap(text, ft, maxw, d):
    out, cur = [], ''
    for ch in text:
        if ch == '\n':
            out.append(cur); cur = ''
            continue
        if d.textlength(cur + ch, font=ft) > maxw:
            out.append(cur); cur = ch
        else:
            cur += ch
    out.append(cur)
    return [l for l in out if l]


def cover_card(out_png):
    img = vignette(backdrop())
    d = ImageDraw.Draw(img)
    d.text((64, 132), STAMP, font=f(FONT_RG, 27), fill=GREY)
    ft1 = f(FONT_BD, 132)
    t1 = '第 11 天'
    tw = d.textlength(t1, font=ft1)
    d.text(((W - tw) / 2, 720), t1, font=ft1, fill=WHITE, stroke_width=4, stroke_fill=(0, 0, 0))
    ft2 = f(FONT_RG, 40)
    for i, line in enumerate(['那根画不出来的净值线', '我还在修']):
        tw2 = d.textlength(line, font=ft2)
        d.text(((W - tw2) / 2, 900 + i * 62), line, font=ft2, fill=(176, 174, 170))
    ft3 = f(FONT_RG, 26)
    for i, line in enumerate(['KKQuant · 桌面端开发日记']):
        tw3 = d.textlength(line, font=ft3)
        d.text(((W - tw3) / 2, 1060), line, font=ft3, fill=(112, 110, 106))
    d.text((64, 1786), '演示数据 · 不构成投资建议', font=f(FONT_RG, 23), fill=(96, 94, 92))
    img.save(out_png, 'PNG')


# 脱敏：把股票代码区域做马赛克（发布版的合规处理）
MASK = {
    '02-模拟盘-转实盘门槛.png': [(236, 506, 322, 806)],
}


def pixelate(img, rects, block=8):
    for (x0, y0, x1, y1) in rects:
        box = img.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(6))
        img.paste(box, (x0, y0))
    return img


def load_shot(name):
    img = Image.open(os.path.join(SHOTS, name)).convert('RGB')
    if name in MASK:
        img = pixelate(img, MASK[name])
    return img


SEGS = [
    # (配音序号, 截图, 裁切框, 字幕, 光标相对位置)
    (1, '03-回测结果指标.png', (200, 545, 1600, 830), '今天只干一件事：\n把那根线画出来', (0.62, 0.42)),
    (2, '03-回测结果指标.png', (200, 575, 1600, 960), '二百五十个点\n画了三种，还是白的', (0.34, 0.28)),
    (3, '07-策略列表.png', (200, 210, 1600, 820), '朋友说：\n这不像软件，像坏了的', (0.70, 0.46)),
    (4, '03-回测结果指标.png', (200, 560, 1600, 940), '他说得对', (0.55, 0.30)),
    (5, '04-成交明细与成本.png', (200, 200, 1600, 800), '晚上重造了一遍演示数据\n好看得不像真的', (0.58, 0.55)),
    (6, '07-策略列表.png', (200, 200, 1600, 860), '因为它本来就不是真的', (0.30, 0.44)),
    (7, '05-月度收益热力图.png', (200, 430, 1600, 960), '都在证明自己赚过钱\n没人给你看亏的几个月', (0.62, 0.30)),
    (8, '02-模拟盘-转实盘门槛.png', (200, 290, 1600, 980), '亏的月份标红\n二十个交易日才准转实盘', (0.55, 0.76)),
    (9, '11-渠道管理-通道拦截.png', (200, 220, 1600, 820), '拦得住手\n拦不住想发财的心', (0.66, 0.62)),
    (10, '07-策略列表.png', (200, 380, 1600, 940), '免费，没兑换码\n点个关注，我私信发你', (0.40, 0.34)),
    (11, '08-设置-单机模式.png', (200, 150, 1600, 800), '关注是我改下去的动力\n明天继续修那根线', (0.60, 0.50)),
]


def ts(x):
    ms = int(round(x * 1000))
    return f'{ms//3600000:02d}:{ms%3600000//60000:02d}:{ms%60000//1000:02d},{ms%1000:03d}'


def main():
    ff = shutil.which('ffmpeg')
    if not ff:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()

    voice_paths = [os.path.join(VOICE, f'line{i:02d}.wav') for i in range(12)]
    durs = [wav_dur(p) for p in voice_paths]

    cover = os.path.join(SEG, 'seg_cover.png')
    cover_card(cover)

    plan, srt, t = [], [], 0.0
    plan.append((cover, durs[0] + 0.9, voice_paths[0], None, t))
    t += durs[0] + 0.9

    for vidx, shot, box, cap, cs in SEGS:
        png = os.path.join(SEG, f'seg{vidx:02d}.png')
        img = stamp(vignette(backdrop()))
        img, _ = detail_crop(img, shot, box, top=420, cursor=cs)
        caption(img, cap)
        img.save(png)
        dur = LEAD + durs[vidx] + TAIL
        plan.append((png, dur, voice_paths[vidx], cap, t))
        t += dur

    parts = []
    for i, (png, dur, vpath, cap, start) in enumerate(plan):
        mp4 = os.path.join(SEG, f'v{i:02d}.mp4')
        n = max(2, int(round(dur * FPS)))
        step = 0.022 / n     # 推得更慢，更像长时间录屏
        vf = (f"zoompan=z='min(1+{step:.6f}*on,1.022)':"
              f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
              f"d={n}:s={W}x{H}:fps={FPS},format=yuv420p")
        subprocess.run([ff, '-y', '-loop', '1', '-i', png, '-t', f'{dur:.3f}',
                        '-vf', vf, '-r', str(FPS), '-c:v', 'libx264', '-crf', '20',
                        '-preset', 'veryfast', mp4],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        parts.append(mp4)
        if cap:
            srt.append(f"{len(srt)+1}\n{ts(start+0.35)} --> {ts(start+dur-0.25)}\n{cap}\n")

    lst = os.path.join(SEG, 'list.txt')
    with open(lst, 'w', encoding='utf-8') as fp:
        for p in parts:
            fp.write(f"file '{p}'\n")
    silent = os.path.join(SEG, 'video_silent.mp4')
    subprocess.run([ff, '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', silent],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    out_wav = os.path.join(SEG, 'voice_full.wav')
    with wave.open(voice_paths[0], 'rb') as w0:
        params = w0.getparams()
    rate = params.framerate
    with wave.open(out_wav, 'wb') as out:
        out.setnchannels(params.nchannels)
        out.setsampwidth(params.sampwidth)
        out.setframerate(rate)
        for png, dur, vpath, cap, start in plan:
            lead = int((dur - wav_dur(vpath)) * rate * 0.38)
            tail = int(dur * rate) - lead - int(wav_dur(vpath) * rate)
            out.writeframes(b'\x00' * lead * params.nchannels * params.sampwidth)
            with wave.open(vpath, 'rb') as wv:
                out.writeframes(wv.readframes(wv.getnframes()))
            out.writeframes(b'\x00' * max(0, tail) * params.nchannels * params.sampwidth)

    final = os.path.join(OUT_DIR, 'KKQuant-日记体-竖屏v3.mp4')
    subprocess.run([ff, '-y', '-i', silent, '-i', out_wav, '-c:v', 'copy',
                    '-c:a', 'aac', '-b:a', '160k', '-shortest', final],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(os.path.join(OUT_DIR, 'KKQuant-日记体-v3.srt'), 'w', encoding='utf-8') as fp:
        fp.write('\n'.join(srt))
    shutil.copy(cover, os.path.join(OUT_DIR, '封面-日记体-v3.png'))
    print('video:', final, os.path.getsize(final) // 1024, 'KB', f'{t:.1f}s')


if __name__ == '__main__':
    main()











