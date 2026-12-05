# -*- coding: utf-8 -*-
"""把 docs/video-shots 里的客户端实拍拼成一条竖屏口播样片（1080x1920）。

每个镜头按"关键区域"裁切后满幅铺开，保证手机上看得清；字幕烧在画面上，
另出一份 .srt 方便后期改词或配音。无声版：旁白轨需另行录制。
用法：C:\\Python312\\python.exe scripts\\make_promo_video.py
"""
import os
import subprocess
import shutil
from PIL import Image, ImageDraw, ImageFont, ImageFilter

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(REPO, 'docs', 'video-shots')
OUT_DIR = os.path.join(REPO, 'docs', 'video')
SEG_DIR = os.path.join(OUT_DIR, 'segments')
os.makedirs(SEG_DIR, exist_ok=True)

W, H = 1080, 1920
FPS = 25
FONT_BD = r'C:\Windows\Fonts\msyhbd.ttc'
FONT_RG = r'C:\Windows\Fonts\msyh.ttc'

GOLD = (226, 178, 86)
WHITE = (238, 236, 232)
GREY = (150, 148, 144)
BG_TOP = (8, 8, 10)
BG_BOT = (18, 16, 20)


def font(path, size):
    return ImageFont.truetype(path, size)


def bg_canvas():
    img = Image.new('RGB', (W, H), BG_TOP)
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / (H - 1)
        c = tuple(int(BG_TOP[i] + (BG_BOT[i] - BG_TOP[i]) * t) for i in range(3))
        d.line([(0, y), (W, y)], fill=c)
    return img


def text_block(d, top, text, f, fill, spacing=16, shadow=True):
    lines = text.split('\n')
    cur = top
    for line in lines:
        hh = f.getbbox(line)[3] - f.getbbox(line)[1]
        tw = d.textlength(line, font=f)
        x = (W - tw) / 2
        if shadow:
            d.text((x + 2, cur + 2), line, font=f, fill=(0, 0, 0))
        d.text((x, cur), line, font=f, fill=fill)
        cur += hh + spacing
    return cur


def paste_crop(canvas, shot_path, box, top):
    shot = Image.open(shot_path).convert('RGB')
    crop = shot.crop(box)
    tw = W
    th = int(round(crop.height * tw / crop.width))
    crop = crop.resize((tw, th), Image.LANCZOS)
    # 上下边缘渐隐，裁到卡片中间也不会显得"被切断"
    mask = Image.new('L', (tw, th), 255)
    md = ImageDraw.Draw(mask)
    fade = max(28, min(70, th // 8))
    for i in range(fade):
        a = int(255 * i / fade)
        md.line([(0, i), (tw, i)], fill=a)
        md.line([(0, th - 1 - i), (tw, th - 1 - i)], fill=a)
    canvas.paste(crop, (0, top), mask)
    return th


def compose_card(shot_path, out_png):
    base = Image.open(shot_path).convert('RGB')
    scale = max(W / base.width, H / base.height)
    base = base.resize((int(base.width * scale), int(base.height * scale)), Image.LANCZOS)
    left = (base.width - W) // 2
    top = (base.height - H) // 2
    base = base.crop([left, top, left + W, top + H]).filter(ImageFilter.GaussianBlur(24))
    veil = Image.new('RGBA', (W, H), (6, 6, 8, 210))
    base = Image.alpha_composite(base.convert('RGBA'), veil).convert('RGB')
    d = ImageDraw.Draw(base)
    d.text((70, 62), 'KKQuant · 单机免费版', font=font(FONT_RG, 28), fill=(170, 168, 164))
    d.rectangle([70, 148, 70 + 60, 153], fill=GOLD)
    text_block(d, 720, '有人把免费的东西\n卖 199 一个月', font(FONT_BD, 86), WHITE, spacing=26)
    text_block(d, 1080, 'KKQuant · 功能全免费\n没有兑换码', font(FONT_BD, 40), GOLD, spacing=20)
    d.text((70, 1806), '演示数据 · 工具展示，不构成投资建议', font=font(FONT_RG, 24), fill=(120, 118, 114))
    base.save(out_png, 'PNG')


def build_segment(idx, total, title, sub, shot, box, out_png):
    canvas = bg_canvas()
    # 巨大的淡金色序号水印，垫住顶部空白
    overlay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    big = font(FONT_BD, 300)
    num = f'{idx:02d}'
    od.text((W - 70 - od.textlength(num, font=big), 120), num, font=big,
            fill=(226, 178, 86, 14))
    canvas = Image.alpha_composite(canvas.convert('RGBA'), overlay).convert('RGB')

    d = ImageDraw.Draw(canvas)
    d.text((54, 50), 'KKQuant · 单机免费版', font=font(FONT_RG, 26), fill=GREY)
    d.text((W - 54 - d.textlength(num, font=font(FONT_BD, 32)), 46), num,
           font=font(FONT_BD, 32), fill=GOLD)
    d.rectangle([54, 320, 54 + 8, 320 + 64], fill=GOLD)
    d.text((84, 318), title, font=font(FONT_BD, 52), fill=GOLD)

    th = paste_crop(canvas, shot, box, 430)
    bar_y = 430 + th + 40
    d.rounded_rectangle([54, bar_y, W - 54, bar_y + 6], 3, fill=(46, 44, 42))
    d.rounded_rectangle([54, bar_y, 54 + int((W - 108) * idx / total), bar_y + 6], 3, fill=GOLD)

    text_block(d, 1310, sub, font(FONT_BD, 44), WHITE, spacing=18)
    d.text((54, 1806), '演示数据 · 工具展示，不构成投资建议', font=font(FONT_RG, 24), fill=(120, 118, 114))
    canvas.save(out_png, 'PNG')


def main():
    ff = shutil.which('ffmpeg')
    if not ff:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()

    cover_png = os.path.join(SEG_DIR, 'seg00.png')
    compose_card(os.path.join(SHOTS, '01-工作台总览.png'), cover_png)

    # (序号, 截图, 裁切框(x1,y1,x2,y2) 基于 1664x1012, 小标题, 字幕, 秒)
    segs = [
        (0, None, None, '', '', 2.8),
        (1, '01-工作台总览.png', (210, 110, 1595, 800), '开场',
         '先说个不太舒服的事实：\n你花钱买的东西，\n可能有个免费的版本，功能还更多。', 6.5),
        (2, '03-回测结果指标.png', (210, 90, 1595, 700), '① 回测在本机跑',
         '回测在本机跑。\n跑完逐笔明细直接拉出来，\n42 笔成交一笔不落。', 6.5),
        (3, '04-成交明细与成本.png', (210, 100, 1595, 940), '① 成本算清楚',
         '佣金、印花税、滑点拆开算，\n成本占毛利 0.3%，不糊弄。', 6.5),
        (4, '05-月度收益热力图.png', (210, 520, 1595, 980), '① 亏损月也不藏',
         '连亏损的月份都照实标红，\n没给你 P 成一条漂亮的直线。', 6.0),
        (5, '02-模拟盘-转实盘门槛.png', (210, 380, 1595, 980), '② 20 天门槛',
         '模拟盘满 20 个交易日、\n回测胜率达标，才允许转实盘。\n现在 21 天，还剩 0 天。', 8.0),
        (6, '06-复盘台账.png', (210, 160, 1595, 760), '③ 说做对账',
         '说过的和真下单的，一笔一笔对账：\n共 167 条，结清 133 条。', 6.5),
        (7, '11-渠道管理-通道拦截.png', (210, 210, 1595, 760), '③ 通道拦截',
         '通道没就绪，实盘直接拦住。\n四条通道三条不满足，就不让下单。', 7.0),
        (8, '08-设置-单机模式.png', (210, 170, 1595, 760), '④ 单机零出网',
         '单机模式不登录、不联网、不上传，\n策略和账本都留在本机。', 6.5),
        (9, '09-运行大屏.png', (210, 110, 1595, 830), '真在跑',
         '它是真在跑：1 个实例、8 只标的，\n决策流一条条留痕。', 6.0),
        (10, '07-策略列表.png', (210, 280, 1595, 760), '白嫖点',
         '全功能免费，没有兑换码，\n没有 199 一个月。\n评论区置顶有安装包，Windows 直接装。', 8.5),
    ]
    total = max(s[0] for s in segs)

    frames, srt, t = [], [], 0.0
    for idx, shot, box, title, sub, dur in segs:
        png = os.path.join(SEG_DIR, f'seg{idx:02d}.png')
        if idx > 0:
            build_segment(idx, total, title, sub, os.path.join(SHOTS, shot), box, png)
        nframes = int(round(dur * FPS))
        mp4 = os.path.join(SEG_DIR, f'seg{idx:02d}.mp4')
        step = 0.05 / nframes
        vf = (f"zoompan=z='min(1+{step:.6f}*on,1.05)':"
              f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
              f"d={nframes}:s={W}x{H}:fps={FPS},"
              f"fade=t=in:st=0:d=0.25,format=yuv420p")
        subprocess.run([ff, '-y', '-loop', '1', '-i', png, '-t', f'{dur}',
                        '-vf', vf, '-r', str(FPS), '-c:v', 'libx264', '-crf', '18',
                        '-preset', 'medium', mp4],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        frames.append(mp4)
        if idx > 0:
            def ts(x):
                ms = int(round(x * 1000))
                return f'{ms//3600000:02d}:{ms%3600000//60000:02d}:{ms%60000//1000:02d},{ms%1000:03d}'
            srt.append(f"{len(srt)+1}\n{ts(t)} --> {ts(t+dur-0.3)}\n{sub}\n")
        t += dur

    lst = os.path.join(SEG_DIR, 'list.txt')
    with open(lst, 'w', encoding='utf-8') as f:
        for p in frames:
            f.write(f"file '{p}'\n")
    out = os.path.join(OUT_DIR, 'KKQuant-白嫖型口播-竖屏样片.mp4')
    subprocess.run([ff, '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', out],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(os.path.join(OUT_DIR, 'KKQuant-白嫖型口播.srt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(srt))
    shutil.copy(cover_png, os.path.join(OUT_DIR, '封面-竖屏.png'))
    print('video:', out, os.path.getsize(out) // 1024, 'KB', f'{t:.1f}s')


if __name__ == '__main__':
    main()


