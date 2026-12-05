# -*- coding: utf-8 -*-
"""v4：日记体 + 满屏实拍（1080x1920 全幅铺满，字幕压在画面上）。

相对 v3 的改动：
  - 截图按 9:16 铺满整屏（横向裁一条竖切，等于把界面放大到手机可读），不再"浮一张卡片"
  - 字幕叠在画面下三分之一，配底部渐变压暗，保证白字可读
  - 封面换成「别再买量化软件了」，同样是满屏界面 + 压暗 + 大字
旁白沿用 docs/video/voice3/line00..11.wav（不用重新配音）
用法：C:\\Python312\\python.exe scripts\\make_promo_video_v4.py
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
SEG = os.path.join(OUT_DIR, 'segments_v4')
os.makedirs(SEG, exist_ok=True)

W, H, FPS = 1080, 1920, 25
FONT_BD = r'C:\Windows\Fonts\msyhbd.ttc'
FONT_RG = r'C:\Windows\Fonts\msyh.ttc'
WHITE = (244, 242, 238)
GREY = (150, 148, 144)

LEAD, TAIL = 0.30, 0.55
CAP_BOTTOM = 1560          # 字幕块底边
STAMP = '11.30 · 这个仓库的第 11 天'

# 脱敏：股票代码区域柔化
MASK = {
    '02-模拟盘-转实盘门槛.png': [(236, 506, 322, 806)],
}


def f(cp, size):
    return ImageFont.truetype(cp, size)


def wav_dur(path):
    with wave.open(path, 'rb') as w:
        return w.getnframes() / float(w.getframerate())


def load_shot(name):
    img = Image.open(os.path.join(SHOTS, name)).convert('RGB')
    for (x0, y0, x1, y1) in MASK.get(name, []):
        img.paste(img.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(6)), (x0, y0))
    return img


def full_bleed(name, x_center, cursor=None):
    """整屏铺满：源图按高度放大到 1920，横向只取中间一条竖切。"""
    im = load_shot(name)
    scale = H / im.height
    win = int(round(W / scale))
    x0 = max(0, min(im.width - win, int(x_center - win / 2)))
    im = im.crop((x0, 0, x0 + win, im.height)).resize((W, H), Image.LANCZOS)
    if cursor:
        base = [(0, 0), (0, 20), (5, 15), (8, 23), (11, 22), (8, 14), (14, 14)]
        s = 1.9
        pts = [(cursor[0] * W + px * s, cursor[1] * H + py * s) for px, py in base]
        ImageDraw.Draw(im).polygon(pts, fill=(255, 255, 255), outline=(0, 0, 0), width=2)
    return im


def scrim(img):
    """上下渐变压暗，让叠在上面的字能看清。"""
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for y in range(H):
        a = 0
        if y < 300:                       # 顶部（日期戳）
            a = int(130 * (1 - y / 300))
        if y > 1080:                      # 底部（字幕）
            a = max(a, int(215 * min(1, (y - 1080) / 560)))
        if a:
            d.line([(0, y), (W, y)], fill=(0, 0, 0, a))
    # 左右边缘渐隐，避免"半个字"露出来像截断
    for x in range(120):
        a = int(105 * (1 - x / 120))
        d.line([(x, 0), (x, H)], fill=(0, 0, 0, a))
        d.line([(W - 1 - x, 0), (W - 1 - x, H)], fill=(0, 0, 0, a))
    return Image.alpha_composite(img.convert('RGBA'), ov).convert('RGB')


def stamp(img, text=STAMP):
    ImageDraw.Draw(img).text((56, 120), text, font=f(FONT_RG, 28), fill=GREY)
    return img


def caption(img, text):
    d = ImageDraw.Draw(img)
    ft = f(FONT_BD, 54)
    lines = text.split('\n')
    hh = [ft.getbbox(l)[3] - ft.getbbox(l)[1] for l in lines]
    total = sum(hh) + 16 * (len(lines) - 1)
    y = CAP_BOTTOM - total
    for line, h in zip(lines, hh):
        tw = d.textlength(line, font=ft)
        d.text(((W - tw) / 2, y), line, font=ft, fill=WHITE,
               stroke_width=4, stroke_fill=(0, 0, 0))
        y += h + 16
    return img


def cover_card(out_png):
    img = full_bleed('07-策略列表.png', 520)
    img = Image.blend(img, Image.new('RGB', (W, H), (0, 0, 0)), 0.74)
    d = ImageDraw.Draw(img)
    d.text((56, 120), '真机实录 · 第 11 天', font=f(FONT_RG, 28), fill=(168, 166, 162))
    ft = f(FONT_BD, 138)
    y = 640
    for line in ['别再买', '量化软件了']:
        tw = d.textlength(line, font=ft)
        d.text(((W - tw) / 2, y), line, font=ft, fill=WHITE,
               stroke_width=5, stroke_fill=(0, 0, 0))
        y += 176
    ft2 = f(FONT_RG, 42)
    for i, line in enumerate(['单机跑 · 免费 · 没兑换码']):
        tw = d.textlength(line, font=ft2)
        d.text(((W - tw) / 2, y + 28), line, font=ft2, fill=(186, 184, 180))
    d.text((56, 1790), '演示数据 · 不构成投资建议', font=f(FONT_RG, 23), fill=(110, 108, 105))
    img.save(out_png, 'PNG')


SEGS = [
    # (配音序号, 截图, 横切中心 x, 字幕, 光标)
    (1, '03-回测结果指标.png', 900, '今天只干一件事：\n把那根线画出来', (0.62, 0.45)),
    (2, '03-回测结果指标.png', 1120, '二百五十个点\n画了三种，还是白的', (0.34, 0.48)),
    (3, '07-策略列表.png', 520, '朋友说：\n这不像软件，像坏了的', (0.68, 0.52)),
    (4, '03-回测结果指标.png', 640, '他说得对', (0.55, 0.50)),
    (5, '04-成交明细与成本.png', 620, '晚上重造了一遍演示数据\n好看得不像真的', (0.58, 0.55)),
    (6, '07-策略列表.png', 900, '因为它本来就不是真的', (0.30, 0.50)),
    (7, '05-月度收益热力图.png', 700, '都在证明自己赚过钱\n没人给你看亏的几个月', (0.62, 0.42)),
    (8, '02-模拟盘-转实盘门槛.png', 600, '亏的月份标红\n二十个交易日才准转实盘', (0.58, 0.62)),
    (9, '11-渠道管理-通道拦截.png', 640, '拦得住手\n拦不住想发财的心', (0.66, 0.55)),
    (10, '07-策略列表.png', 520, '免费，没兑换码\n点个关注，我私信发你', (0.40, 0.50)),
    (11, '08-设置-单机模式.png', 760, '关注是我改下去的动力\n明天继续修那根线', (0.60, 0.50)),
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

    for vidx, shot, xc, cap, cs in SEGS:
        png = os.path.join(SEG, f'seg{vidx:02d}.png')
        img = stamp(scrim(full_bleed(shot, xc, cs)))
        caption(img, cap)
        img.save(png)
        dur = LEAD + durs[vidx] + TAIL
        plan.append((png, dur, voice_paths[vidx], cap, t))
        t += dur

    parts = []
    for i, (png, dur, vpath, cap, start) in enumerate(plan):
        mp4 = os.path.join(SEG, f'v{i:02d}.mp4')
        n = max(2, int(round(dur * FPS)))
        step = 0.020 / n
        vf = (f"zoompan=z='min(1+{step:.6f}*on,1.020)':"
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

    final = os.path.join(OUT_DIR, 'KKQuant-日记体-竖屏v4.mp4')
    subprocess.run([ff, '-y', '-i', silent, '-i', out_wav, '-c:v', 'copy',
                    '-c:a', 'aac', '-b:a', '160k', '-shortest', final],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(os.path.join(OUT_DIR, 'KKQuant-日记体-v4.srt'), 'w', encoding='utf-8') as fp:
        fp.write('\n'.join(srt))
    shutil.copy(cover, os.path.join(OUT_DIR, '封面-日记体-v4.png'))
    print('video:', final, os.path.getsize(final) // 1024, 'KB', f'{t:.1f}s')


if __name__ == '__main__':
    main()




