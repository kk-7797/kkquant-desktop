# -*- coding: utf-8 -*-
"""v2：把实拍截图做成"人在讲自己工具"的口播片（1080x1920，带旁白）。

设计上刻意去掉了角标/序号/进度条/金色大标题，截图只当背景和局部证据，
前景只留口语字幕，避免"宣传物料感"。
旁白：Windows 内置中文男声（voice/line*.wav），时长决定分镜长度。
用法：C:\\Python312\\python.exe scripts\\make_promo_video_v2.py
"""
import os
import wave
import shutil
import subprocess
from PIL import Image, ImageDraw, ImageFont, ImageFilter

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(REPO, 'docs', 'video-shots')
OUT_DIR = os.path.join(REPO, 'docs', 'video')
VOICE = os.path.join(OUT_DIR, 'voice')
SEG = os.path.join(OUT_DIR, 'segments_v2')
os.makedirs(SEG, exist_ok=True)

W, H, FPS = 1080, 1920, 25
FONT_BD = r'C:\Windows\Fonts\msyhbd.ttc'
FONT_RG = r'C:\Windows\Fonts\msyh.ttc'
WHITE = (242, 240, 236)

LEAD, TAIL = 0.2, 0.35  # 每段配音前后的留白


def f(cp, size):
    return ImageFont.truetype(cp, size)


def wav_dur(path):
    with wave.open(path, 'rb') as w:
        return w.getnframes() / float(w.getframerate())


def backdrop(shot):
    """干净的深色底：不用虚化截图，避免"色块噪点"和被说像海报。"""
    img = Image.new('RGB', (W, H), (9, 9, 11))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / (H - 1)
        c = tuple(int(9 + 12 * t) for _ in range(3))
        d.line([(0, y), (W, y)], fill=c)
    return img


def vignette(img):
    ov = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(ov)
    for i in range(340):
        a = int(120 * (1 - i / 340))
        d.line([(0, i), (W, i)], fill=a)
        d.line([(0, H - 1 - i), (W, H - 1 - i)], fill=a)
    black = Image.new('RGBA', (W, H), (0, 0, 0, 255))
    return Image.composite(black, img.convert('RGBA'), ov).convert('RGB')


def detail_crop(img, shot, box, top=300):
    shot_img = Image.open(shot).convert('RGB').crop(box)
    tw = 1000
    th = int(round(shot_img.height * tw / shot_img.width))
    shot_img = shot_img.resize((tw, th), Image.LANCZOS)
    x = (W - tw) // 2
    # 上下渐隐，避免"被切断"的硬边
    mask = Image.new('L', (tw, th), 255)
    md = ImageDraw.Draw(mask)
    fade = max(24, min(60, th // 8))
    for i in range(fade):
        a = int(255 * i / fade)
        md.line([(0, i), (tw, i)], fill=a)
        md.line([(0, th - 1 - i), (tw, th - 1 - i)], fill=a)
    canvas = img.convert('RGBA')
    shadow = Image.new('RGBA', (tw + 60, th + 60), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([30, 36, tw + 30, th + 36], 20, fill=(0, 0, 0, 160))
    shadow = shadow.filter(ImageFilter.GaussianBlur(20))
    canvas.paste(shadow, (x - 30, top - 30), shadow)
    canvas.paste(shot_img, (x, top), mask)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([x, top, x + tw, top + th], 16, outline=(70, 68, 64), width=1)
    return canvas.convert('RGB'), th


def caption(img, text, top=None):
    d = ImageDraw.Draw(img)
    ft = f(FONT_BD, 50)
    lines = text.split('\n')
    hs = [ft.getbbox(l)[3] - ft.getbbox(l)[1] for l in lines]
    total = sum(hs) + 20 * (len(lines) - 1)
    y = top if top else 1240 - total // 2
    for line, hh in zip(lines, hs):
        tw = d.textlength(line, font=ft)
        d.text(((W - tw) / 2, y), line, font=ft, fill=WHITE,
               stroke_width=4, stroke_fill=(0, 0, 0))
        y += hh + 20
    return img


def cover_card(shot, out_png):
    img = vignette(backdrop(shot))
    d = ImageDraw.Draw(img)
    d.text((60, 148), '真机实录', font=f(FONT_RG, 30), fill=(158, 156, 152))
    ft = f(FONT_BD, 88)
    y = 700
    for line in ['别再为看 K 线', '付月费了']:
        tw = d.textlength(line, font=ft)
        d.text(((W - tw) / 2, y), line, font=ft, fill=WHITE, stroke_width=5, stroke_fill=(0, 0, 0))
        y += 130
    d.text((60, 1752), '演示数据 · 工具展示，不构成投资建议', font=f(FONT_RG, 24), fill=(120, 118, 114))
    img.save(out_png, 'PNG')


SEGS = [
    # (配音序号, 截图, 裁切框, 字幕)
    (1, '01-工作台总览.png', (210, 100, 1595, 800), '我自己写的\n单机跑，界面长这样'),
    (2, '03-回测结果指标.png', (210, 90, 1595, 700), '跑完能拉到\n每一笔成交'),
    (3, '05-月度收益热力图.png', (210, 500, 1595, 980), '亏的月份\n它也标红'),
    (4, '02-模拟盘-转实盘门槛.png', (210, 300, 1595, 980), '满二十个交易日\n才让你转实盘'),
    (5, '06-复盘台账.png', (210, 160, 1595, 780), '说过什么\n复盘时一笔笔对'),
    (6, '11-渠道管理-通道拦截.png', (210, 210, 1595, 800), '四个通道\n三个不合格'),
    (7, '08-设置-单机模式.png', (210, 170, 1595, 780), '不登录、不联网\n数据在你机器里'),
    (8, '07-策略列表.png', (210, 280, 1595, 800), '界面还是丑\n但它免费'),
    (9, '01-工作台总览.png', (210, 120, 1595, 780), '评论置顶\n自取安装包'),
]


def main():
    ff = shutil.which('ffmpeg')
    if not ff:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()

    cover = os.path.join(SEG, 'seg_cover.png')
    cover_card(os.path.join(SHOTS, '01-工作台总览.png'), cover)

    parts, srt, t = [], [], 0.0
    # 封面段：配音 line00
    voice_paths = [os.path.join(VOICE, f'line{i:02d}.wav') for i in range(10)]
    durs = [wav_dur(p) for p in voice_paths]

    plan = []
    plan.append((cover, durs[0] + 1.0, voice_paths[0], None, t))  # 封面配第一句
    t += durs[0] + 1.0
    for vidx, shot, box, cap in SEGS:
        png = os.path.join(SEG, f'seg{vidx:02d}.png')
        img = vignette(backdrop(os.path.join(SHOTS, shot)))
        th = None
        if box:
            img, th = detail_crop(img, os.path.join(SHOTS, shot), box, top=430)
        if cap:
            caption(img, cap, top=1260)
        img.save(png)
        dur = LEAD + durs[vidx] + TAIL
        plan.append((png, dur, voice_paths[vidx], cap, t))
        t += dur

    # 渲染每段视频
    for i, (png, dur, vpath, cap, start) in enumerate(plan):
        mp4 = os.path.join(SEG, f'v{i:02d}.mp4')
        n = max(2, int(round(dur * FPS)))
        step = 0.035 / n
        vf = (f"zoompan=z='min(1+{step:.6f}*on,1.035)':"
              f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
              f"d={n}:s={W}x{H}:fps={FPS},format=yuv420p")
        subprocess.run([ff, '-y', '-loop', '1', '-i', png, '-t', f'{dur:.3f}',
                        '-vf', vf, '-r', str(FPS), '-c:v', 'libx264', '-crf', '19',
                        '-preset', 'medium', mp4],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        parts.append(mp4)
        if cap:
            def ts(x):
                ms = int(round(x * 1000))
                return f'{ms//3600000:02d}:{ms%3600000//60000:02d}:{ms%60000//1000:02d},{ms%1000:03d}'
            srt.append(f"{len(srt)+1}\n{ts(start+0.2)} --> {ts(start+dur-0.1)}\n{cap}\n")

    lst = os.path.join(SEG, 'list.txt')
    with open(lst, 'w', encoding='utf-8') as fp:
        for p in parts:
            fp.write(f"file '{p}'\n")
    silent = os.path.join(SEG, 'video_silent.mp4')
    subprocess.run([ff, '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', silent],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # 拼旁白：每段 = 前置留白 + 该句 + 后置留白，和视频段等长
    out_wav = os.path.join(SEG, 'voice_full.wav')
    with wave.open(voice_paths[0], 'rb') as w0:
        params = w0.getparams()
    rate = params.framerate
    with wave.open(out_wav, 'wb') as out:
        out.setnchannels(params.nchannels)
        out.setsampwidth(params.sampwidth)
        out.setframerate(rate)
        for png, dur, vpath, cap, start in plan:
            lead = int((dur - wav_dur(vpath)) * rate * 0.42)
            tail = int(dur * rate) - lead - int(wav_dur(vpath) * rate)
            out.writeframes(b'\x00' * lead * params.nchannels * params.sampwidth)
            with wave.open(vpath, 'rb') as wv:
                out.writeframes(wv.readframes(wv.getnframes()))
            out.writeframes(b'\x00' * max(0, tail) * params.nchannels * params.sampwidth)

    final = os.path.join(OUT_DIR, 'KKQuant-口播-竖屏v2-带旁白.mp4')
    subprocess.run([ff, '-y', '-i', silent, '-i', out_wav, '-c:v', 'copy',
                    '-c:a', 'aac', '-b:a', '160k', '-shortest', final],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(os.path.join(OUT_DIR, 'KKQuant-口播-v2.srt'), 'w', encoding='utf-8') as fp:
        fp.write('\n'.join(srt))
    shutil.copy(cover, os.path.join(OUT_DIR, '封面-竖屏v2.png'))
    print('video:', final, os.path.getsize(final) // 1024, 'KB', f'{t:.1f}s')


if __name__ == '__main__':
    main()



