"""RaupenMayo Fakten-Short-Generator ("5 Geheimnisse ...").

Aufruf:  python3 tools/make_facts.py episodes/<ordner> [stills-sekunden ...]
Der Ordner enthaelt facts.json, die Sprachclips (s0.mp3 ...) und Bilder.
facts.json:
{
  "output": "videos/fakten-JJJJ-MM-TT.mp4",
  "header": "MINECRAFT GEHEIMNISSE", "header_emoji": "🤯",
  "title": "...",
  "segments": [
    {"audio": "s0.mp3", "badge": "" | "#1",
     "visual": {"image": "bild.jpg"} | {"emoji": "🏆", "grad": [[r,g,b],[r,g,b]]},
     "words": [{"t": "Wort", "s": 0.0, "e": 0.3}, ...]}   # Zeitstempel aus ElevenLabs
  ]
}
Mit Stills-Sekunden werden nur Standbilder (still_<s>.png) erzeugt, kein Video.
"""
import subprocess, os, sys, json, math
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EP = os.path.abspath(sys.argv[1])
CFG = json.load(open(os.path.join(EP, "facts.json"), encoding="utf-8"))
STILLS = [float(x) for x in sys.argv[2:]]
W, H, FPS = 1080, 1920, 30
FONT = os.path.join(ROOT, "assets", "luckiest-guy-latin-400-normal.woff")
EMOJI = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
AVATAR = os.path.join(ROOT, "assets", "avatar.png")
YELLOW = (255, 214, 0)
GAP = 0.3
TAIL = 0.6

font = lambda s: ImageFont.truetype(FONT, s)
efont = ImageFont.truetype(EMOJI, 109)
_ec = {}

def emoji_img(ch, size):
    k = (ch, size)
    if k not in _ec:
        im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((0, 0), ch, font=efont, embedded_color=True)
        im = im.crop(im.getbbox())
        r = size / max(im.size)
        _ec[k] = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.LANCZOS)
    return _ec[k]

def dur(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout)

SEGS = CFG["segments"]
STARTS, _t = [], 0.0
for s in SEGS:
    s["dur"] = dur(os.path.join(EP, s["audio"]))
    STARTS.append(_t)
    _t += s["dur"] + GAP
TOTAL = _t - GAP + TAIL
N = int(round(TOTAL * FPS))

# --- Hintergruende vorbereiten
def cover(im, w, h):
    r = max(w / im.width, h / im.height)
    im = im.resize((int(im.width * r) + 1, int(im.height * r) + 1), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))

def grad(c1, c2):
    g = Image.new("RGB", (1, 256))
    for y in range(256):
        a = y / 255
        g.putpixel((0, y), tuple(int(c1[i] * (1 - a) + c2[i] * a) for i in range(3)))
    return g.resize((W, H))

BG = []
for s in SEGS:
    v = s["visual"]
    if "image" in v:
        # etwas groesser fuer Ken-Burns-Zoom
        BG.append(("img", cover(Image.open(os.path.join(EP, v["image"])).convert("RGB"), int(W * 1.15), int(H * 1.15))))
    else:
        BG.append(("emo", grad(*v["grad"])))

shade = Image.new("RGBA", (W, H))
sd = ImageDraw.Draw(shade)
for y in range(H):
    a = 0
    if y < 420: a = int(150 * (1 - y / 420))
    if y > 1050: a = int(200 * min(1, (y - 1050) / 500))
    sd.line([(0, y), (W, y)], fill=(0, 0, 0, a))

avatar = None
if os.path.exists(AVATAR):
    av = Image.open(AVATAR).convert("RGBA").resize((120, 120), Image.LANCZOS)
    m = Image.new("L", (120, 120), 0); ImageDraw.Draw(m).ellipse((0, 0, 119, 119), fill=255)
    avatar = Image.new("RGBA", (120, 120)); avatar.paste(av, (0, 0), m)

# --- Untertitel in Haeppchen
def chunks(words):
    out, cur = [], []
    for w in words:
        if cur and (len(" ".join(x["t"] for x in cur + [w])) > 15 or len(cur) >= 3):
            out.append(cur); cur = []
        cur.append(w)
        if w["t"][-1] in ".!?:,":
            out.append(cur); cur = []
    if cur: out.append(cur)
    return out

for s in SEGS:
    s["chunks"] = chunks(s["words"])

def text_stroke(d, xy, txt, f, fill, sw=10):
    d.text(xy, txt, font=f, fill=fill, stroke_width=sw, stroke_fill=(0, 0, 0))

def draw_caption(img, chunk, t):
    d = ImageDraw.Draw(img)
    size = 118
    words = [w["t"].upper() for w in chunk]
    def width(sz):
        f = font(sz)
        return sum(d.textlength(w, font=f) for w in words) + d.textlength(" ", font=f) * (len(words) - 1)
    while width(size) > W - 100 and size > 50:
        size -= 4
    f = font(size)
    # Pop beim Erscheinen
    age = t - chunk[0]["s"]
    x = (W - width(size)) / 2
    y = 1330 - size / 2 - (12 * max(0, 1 - age / 0.12))
    act = max([j for j, wd in enumerate(chunk) if wd["s"] - 0.05 <= t] or [0])
    for j, (w, wd) in enumerate(zip(words, chunk)):
        active = j == act
        text_stroke(d, (x, y), w, f, YELLOW if active else (255, 255, 255), sw=max(6, size // 11))
        x += d.textlength(w + " ", font=f)

def frame(i):
    t = i / FPS
    k = 0
    for j, st in enumerate(STARTS):
        if t >= st: k = j
    s, st = SEGS[k], STARTS[k]
    lt = t - st
    kind, bg = BG[k]
    if kind == "img":
        z = 1.0 + 0.10 * min(1, lt / max(1, s["dur"] + GAP))
        cw, ch = int(W * 1.15 / z), int(H * 1.15 / z)
        x0, y0 = (bg.width - cw) // 2, (bg.height - ch) // 2
        img = bg.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.BILINEAR).convert("RGBA")
    else:
        img = bg.copy().convert("RGBA")
        # Strahlen-Glow hinter dem Emoji
        glow = Image.new("RGBA", (W, H)); gd = ImageDraw.Draw(glow)
        gd.ellipse((W / 2 - 380, 780 - 380, W / 2 + 380, 780 + 380), fill=(255, 255, 255, 70))
        img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(60)))
        pop = min(1, lt / 0.25)
        sc = 0.6 + 0.4 * (1 - (1 - pop) ** 3) + 0.03 * math.sin(lt * 3)
        e = emoji_img(s["visual"]["emoji"], int(520 * sc))
        img.alpha_composite(e, (int(W / 2 - e.width / 2), int(780 - e.height / 2 + 15 * math.sin(lt * 2.2))))
    img.alpha_composite(shade)
    d = ImageDraw.Draw(img)
    # Kopfzeile
    hf = font(66)
    ht = CFG["header"]
    tw = d.textlength(ht, font=hf)
    he = emoji_img(CFG.get("header_emoji", "🤯"), 70) if CFG.get("header_emoji") else None
    full = tw + (90 if he else 0)
    x = (W - full) / 2
    text_stroke(d, (x, 150), ht, hf, (255, 255, 255), sw=7)
    if he: img.alpha_composite(he, (int(x + tw + 20), 142))
    # Nummer
    if s["badge"]:
        pop = min(1, lt / 0.2)
        r = int(95 * (0.5 + 0.5 * pop))
        cx, cy = W // 2, 330
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=YELLOW, outline=(0, 0, 0), width=8)
        bf = font(int(100 * (0.5 + 0.5 * pop)))
        bw = d.textlength(s["badge"], font=bf)
        d.text((cx - bw / 2, cy - bf.size * 0.42), s["badge"], font=bf, fill=(20, 20, 20))
    # Untertitel
    cur = None
    for c in s["chunks"]:
        if lt >= c[0]["s"] - 0.05: cur = c
    if cur is not None and lt <= s["dur"] + 0.1:
        draw_caption(img, cur, lt)
    # Fortschritt
    d.rectangle((0, H - 14, int(W * t / TOTAL), H), fill=YELLOW)
    if avatar is not None:
        img.alpha_composite(avatar, (W // 2 - 60, 1640))
    # kurzer Blitz am Segmentwechsel
    if k > 0 and lt < 0.1:
        img = Image.blend(img, Image.new("RGBA", (W, H), (255, 255, 255, 255)), 0.35 * (1 - lt / 0.1))
    return img.convert("RGB")

if STILLS:
    for s in STILLS:
        frame(int(s * FPS)).save(os.path.join(EP, f"still_{s:g}.png"))
    sys.exit()

# --- Ton
aud = os.path.join(EP, "_audio.wav")
inputs, filt = [], []
for j, s in enumerate(SEGS):
    inputs += ["-i", os.path.join(EP, s["audio"])]
    pad = s["dur"] + (GAP if j < len(SEGS) - 1 else TAIL)
    filt.append(f"[{j}:a]aresample=44100,aformat=channel_layouts=stereo,apad,atrim=0:{pad:.3f}[a{j}]")
filt.append("".join(f"[a{j}]" for j in range(len(SEGS))) + f"concat=n={len(SEGS)}:v=0:a=1[out]")
subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt), "-map", "[out]", aud], check=True)

out = os.path.join(ROOT, CFG["output"])
os.makedirs(os.path.dirname(out), exist_ok=True)
p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                      "-i", "-", "-i", aud, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                      "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
for i in range(N):
    p.stdin.write(frame(i).tobytes())
p.stdin.close(); p.wait()
os.remove(aud)
print(out, f"{TOTAL:.1f}s")
