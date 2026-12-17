"""RaupenMayo "Wuerdest du eher" Short-Generator.

Aufruf:  python3 tools/make_video.py episodes/<ordner> [stills-sekunden ...]
Der Ordner enthaelt episode.json, q1.mp3..q3.mp3, cta.mp3 und optional Bilder.
episode.json:
{
  "output": "videos/2026-12-15.mp4",
  "questions": [
    {"top": "Wuerdest du eher ... 🍕", "bot": "... 🍔 essen?", "p": 64,
     "top_visual": {"emoji": "🍕", "grad": [[255,196,80],[200,60,20]]}  oder  {"image": "pizza.png"},
     "bot_visual": {...}}
  ]
}
"Oder"-Zeitpunkt wird automatisch aus der laengsten Pause der Sprachaufnahme ermittelt.
"""
import subprocess, math, wave, struct, os, random, json, sys, re
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EP = os.path.abspath(sys.argv[1])
CFG = json.load(open(os.path.join(EP, "episode.json"), encoding="utf-8"))
W, H, FPS = 1080, 1920, 30
FONT = os.path.join(ROOT, "assets", "luckiest-guy-latin-400-normal.woff")
EMOJI = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
AVATAR = os.path.join(ROOT, "assets", "avatar.png")
RED, BLUE = (243, 32, 44), (20, 119, 254)
GREEN = (90, 220, 60)
ORANGE = (248, 139, 23)

QUESTIONS = CFG["questions"]
VO = EP + "/"

def find_split(path):
    """Ende der laengsten Pause (= Moment nach 'oder') in Sekunden."""
    err = subprocess.run(["ffmpeg", "-i", path, "-af", "silencedetect=n=-35dB:d=0.2", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    st = [float(x) for x in re.findall(r"silence_start: ([0-9.]+)", err)]
    en = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", err)]
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                               capture_output=True, text=True).stdout)
    best = None
    for a, b in zip(st, en):
        if 0.15 * dur < b < 0.9 * dur and (best is None or b - a > best[1] - best[0]):
            best = (a, b)
    return best[1] if best else dur * 0.55

SPLITS = [find_split(VO + f"q{i+1}.mp3") for i in range(len(QUESTIONS))]
TIMER, REVEAL, LEAD = 3.5, 1.4, 0.2
STARTS, BOTS, REVS = [], [], []
_t = 0.0
for sp in SPLITS:
    STARTS.append(_t); BOTS.append(_t + LEAD + sp); REVS.append(_t + LEAD + sp + TIMER)
    _t = REVS[-1] + REVEAL
CTA_T = _t
CTA = 3.9
DUR = CTA_T + CTA
N = int(round(DUR * FPS))

font = lambda s: ImageFont.truetype(FONT, s)
efont = ImageFont.truetype(EMOJI, 109)
_ecache = {}

def emoji_img(ch, size):
    k = (ch, size)
    if k not in _ecache:
        im = Image.new("RGBA", (136, 128), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((0, 0), ch, font=efont, embedded_color=True)
        im = im.crop(im.getbbox())
        r = size / max(im.size)
        _ecache[k] = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.LANCZOS)
    return _ecache[k]

def is_emoji(c): return ord(c) > 0x2100

def runs(text):
    out, cur = [], ""
    for c in text:
        if c == "️": continue
        if is_emoji(c):
            if cur: out.append(("t", cur)); cur = ""
            out.append(("e", c))
        else: cur += c
    if cur: out.append(("t", cur))
    return out

def measure(d, text, f):
    w = 0
    for k, v in runs(text):
        w += d.textlength(v, font=f) if k == "t" else f.size * 1.0
    return w

def text_layer(text, size, fill=(255, 255, 255), maxw=820):
    """Caps comic text with black outline, emoji inline; returns RGBA image."""
    text = text.upper().replace("ß", "SS") if False else text.upper()
    f = font(size)
    tmp = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    words, lines, cur = text.split(), [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if measure(tmp, t, f) <= maxw: cur = t
        else: lines.append(cur); cur = wd
    lines.append(cur)
    # kein Einzelwort (ggf. + Emoji) allein in der letzten Zeile
    if len(lines) > 1:
        last = [w for w in lines[-1].split() if any(not is_emoji(c) for c in w)]
        prev = lines[-2].split()
        if len(last) <= 1 and len(prev) >= 3:
            cand = " ".join([prev[-1]] + lines[-1].split())
            if measure(tmp, cand, f) <= maxw:
                lines[-2] = " ".join(prev[:-1]); lines[-1] = cand
    lh = int(size * 1.2)
    im = Image.new("RGBA", (W, lh * len(lines) + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, ln in enumerate(lines):
        x = (W - measure(d, ln, f)) / 2
        y = 10 + i * lh
        for k, v in runs(ln):
            if k == "t":
                d.text((x + 3, y + 5), v, font=f, fill=(0, 0, 0, 160))  # drop shadow
                d.text((x, y), v, font=f, fill=fill, stroke_width=max(3, size // 14), stroke_fill=(0, 0, 0))
                x += d.textlength(v, font=f)
            else:
                e = emoji_img(v, int(size * 0.95))
                im.alpha_composite(e, (int(x + (size - e.width) / 2), int(y + (size * 0.82 - e.height) / 2)))
                x += size
    return im

def card(emo, grad, w=620, h=410):
    a, b = np.array(grad[0], float), np.array(grad[1], float)
    yy, xx = np.mgrid[0:h, 0:w]
    t = np.clip(np.hypot(xx - w * 0.5, yy - h * 0.45) / (0.75 * w), 0, 1)[..., None]
    arr = (a * (1 - t) + b * t).astype(np.uint8)
    im = Image.fromarray(arr, "RGB").convert("RGBA")
    d = ImageDraw.Draw(im)
    rnd = random.Random(emo)
    for _ in range(14):  # soft sparkles
        x, y, r = rnd.randint(0, w), rnd.randint(0, h), rnd.randint(4, 12)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 50))
    big = emoji_img(emo, 300)
    P = 40
    a = Image.new("L", (big.width + 2 * P, big.height + 2 * P), 0)
    a.paste(big.getchannel("A").point(lambda v: int(v * 0.45)), (P, P))
    sh = Image.new("RGBA", a.size, (0, 0, 0, 0)); sh.putalpha(a.filter(ImageFilter.GaussianBlur(10)))
    im.alpha_composite(sh, ((w - big.width) // 2 + 8 - P, (h - big.height) // 2 + 14 - P))
    im.alpha_composite(big, ((w - big.width) // 2, (h - big.height) // 2))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=6, fill=255)
    im.putalpha(mask)
    return im

def paste_scaled(dst, src, cx, cy, s):
    if s <= 0.01: return
    s_im = src if abs(s - 1) < 1e-3 else src.resize((max(1, int(src.width * s)), max(1, int(src.height * s))), Image.BILINEAR)
    dst.alpha_composite(s_im, (int(cx - s_im.width / 2), int(cy - s_im.height / 2)))

def pop(t, d=0.28):
    if t <= 0: return 0
    if t >= d: return 1
    x = t / d
    return 1 + 0.12 * math.sin(math.pi * x) if x > 0.6 else (x / 0.6) * 1.08

# static layers
base = Image.new("RGBA", (W, H), RED + (255,))
bd = ImageDraw.Draw(base)
bd.rectangle([0, 960, W, H], fill=BLUE + (255,))
bd.rectangle([0, 946, W, 973], fill=(0, 0, 0, 255))
avatar = Image.open(AVATAR).convert("RGBA")
base.alpha_composite(avatar, (876, 18))

oder = Image.new("RGBA", (260, 260), (0, 0, 0, 0))
od = ImageDraw.Draw(oder)
od.ellipse([35, 35, 225, 225], fill=(0, 0, 0, 255))
od.text((130, 134), "ODER", font=font(50), fill="white", anchor="mm")

layers = []
for q in QUESTIONS:
    def mk(side):
        v = q[side + "_visual"]
        if v.get("image"):
            im = Image.open(os.path.join(EP, v["image"])).convert("RGBA")
            r = max(620 / im.width, 410 / im.height)   # zuschneiden statt verzerren
            im = im.resize((math.ceil(im.width * r), math.ceil(im.height * r)), Image.LANCZOS)
            x0, y0 = (im.width - 620) // 2, (im.height - 410) // 2
            return im.crop((x0, y0, x0 + 620, y0 + 410))
        return card(v["emoji"], v.get("grad", [[90, 90, 110], [25, 25, 35]]))
    L = dict(top_t=text_layer(q["top"], 62), bot_t=text_layer(q["bot"], 62),
             top_c=mk("top"), bot_c=mk("bot"))
    pt, pb = q["p"], 100 - q["p"]
    L["top_p"] = text_layer(f"{pt}%", 74, GREEN if pt > pb else (255, 255, 255))
    L["bot_p"] = text_layer(f"{pb}%", 74, GREEN if pb > pt else (255, 255, 255))
    layers.append(L)

cta = Image.new("RGBA", (820, 340), (0, 0, 0, 0))
cd = ImageDraw.Draw(cta)
cd.rounded_rectangle([10, 10, 810, 330], radius=34, fill=ORANGE + (255,))
cta_txt = text_layer("Like, folge und abonniere für mehr verrückte Fragen!", 60, maxw=700)
cta.alpha_composite(cta_txt.crop((130, 0, 950, cta_txt.height)), (0, (340 - cta_txt.height) // 2))

# audio
SR = 44100
abuf = np.zeros(int(DUR * SR) + SR)
def add(t0, sig):
    i = int(t0 * SR); abuf[i:i + len(sig)] += sig[:len(abuf) - i]
def tone(freq, dur, vol, decay=18, sweep=0):
    t = np.arange(int(dur * SR)) / SR
    return vol * np.exp(-t * decay) * np.sin(2 * np.pi * (freq * t + sweep * t * t / 2))
def popsnd(): return tone(520, 0.18, 0.5, 22, sweep=2600)
def tick(): return tone(1500, 0.05, 0.25, 60)
def ding(): return sum(tone(f, 0.9, 0.22, 5) for f in (784, 1175, 1568))
def whoosh():
    n = int(0.35 * SR); w = np.random.default_rng(1).normal(0, 1, n)
    env = np.sin(np.linspace(0, np.pi, n)) ** 2
    return 0.18 * np.convolve(w, np.ones(30) / 30, "same") * env

import subprocess as _sp
def load_mp3(p):
    raw = _sp.run(["ffmpeg", "-loglevel", "error", "-i", p, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True).stdout
    return np.frombuffer(raw, "<i2").astype(float) / 32768 * 0.9
for qi in range(len(QUESTIONS)):
    add(STARTS[qi], popsnd() * 0.6); add(BOTS[qi], popsnd() * 0.6)
    add(STARTS[qi] + LEAD, load_mp3(VO + f"q{qi+1}.mp3"))
    k = 0
    while k * 0.5 < TIMER - 0.01:
        add(BOTS[qi] + k * 0.5, tick() * 0.7); k += 1
    add(REVS[qi], ding())
add(CTA_T, whoosh()); add(CTA_T + 0.15, load_mp3(VO + "cta.mp3"))
abuf = np.clip(abuf, -1, 1)
SFX = os.path.join(EP, "_sfx.wav")
with wave.open(SFX, "w") as wv:
    wv.setnchannels(1); wv.setsampwidth(2); wv.setframerate(SR)
    wv.writeframes((abuf * 32000).astype("<i2").tobytes())

def frame(i):
    t = i / FPS
    im = base.copy()
    qi = max([i for i in range(len(STARTS)) if t >= STARTS[i]] or [0])
    if t < CTA_T:
        L, lt = layers[qi], t - STARTS[qi]
        bt, rt = BOTS[qi] - STARTS[qi], REVS[qi] - STARTS[qi]
        paste_scaled(im, L["top_c"], 540, 381, pop(lt))
        reveal = lt >= rt
        if reveal:
            paste_scaled(im, L["top_p"], 540, 720, pop(lt - rt, 0.22))
            paste_scaled(im, L["bot_p"], 540, 1160, pop(lt - rt, 0.22))
        else:
            paste_scaled(im, L["top_t"], 540, 720, min(1, pop(lt)))
        if lt >= bt:
            if not reveal:
                paste_scaled(im, L["bot_t"], 540, 1160, min(1, pop(lt - bt)))
            paste_scaled(im, L["bot_c"], 540, 1465, pop(lt - bt))
        ring = min(1, max(0, (lt - bt) / TIMER))
        o = oder.copy()
        if ring > 0:
            od2 = ImageDraw.Draw(o)
            od2.arc([18, 18, 242, 242], -90, -90 + 360 * ring, fill=RED + (255,), width=20)
            od2.ellipse([35, 35, 225, 225], fill=(0, 0, 0, 255))
            od2.text((130, 134), "ODER", font=font(50), fill="white", anchor="mm")
        im.alpha_composite(o, (540 - 130, 960 - 130))
    else:
        paste_scaled(im, cta, 540, 960, pop(t - CTA_T, 0.3))
    return im.convert("RGB")

if __name__ == "__main__":
    if len(sys.argv) > 2:  # nur Standbilder pruefen
        for s in sys.argv[2:]:
            frame(int(float(s) * FPS)).save(os.path.join(EP, f"_still_{s}.png"))
        sys.exit()
    out = os.path.join(ROOT, CFG["output"])
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out[:-4] + ".tmp.mp4"
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", SFX,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-t", str(DUR), "-movflags", "+faststart", tmp], stdin=subprocess.PIPE)
    for i in range(N):
        p.stdin.write(frame(i).tobytes())
    p.stdin.close(); p.wait(); assert p.returncode == 0
    os.replace(tmp, out)
    os.remove(SFX)
    print(out, round(DUR, 2), "s")
