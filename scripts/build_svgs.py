"""
Builds the README's SVG assets (light + dark) with all text converted to paths,
so GitHub shows the real brand fonts (Fraunces, Inter, JetBrains Mono) with no external requests.

Usage:
  FONT_DIR=/path/to/static/fonts python scripts/build_svgs.py
FONT_DIR needs static instances named: fraunces-400.ttf, fraunces-600.ttf, fraunces-24.ttf,
fraunces-italic-400.ttf, fraunces-italic-24.ttf, inter-400.ttf, inter-600.ttf, mono-400.ttf, mono-700.ttf
(all from Google Fonts, OFL). Requires: fonttools, uharfbuzz, pillow.
"""
import base64, io, os
from pathlib import Path
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'assets'
FONT_DIR = Path(os.environ.get('FONT_DIR', '/workspace/readme-fonts'))

THEMES = {
    'light': dict(bg='#F6F3EE', surface='#FFFDF9', ink='#181612', muted='#5C564D', faint='#8A8377', line='#E0D9CD',
                  ember='#B83D0C', emberbg='#F6DED2', go='#15803D', gobg='#DCEFE2', chip='#F1ECE4', grid='#ECE6DC'),
    'dark': dict(bg='#0F0E0C', surface='#181613', ink='#EDE8DF', muted='#A69E92', faint='#6F685E', line='#2E2B25',
                 ember='#FB8C4E', emberbg='#3A2216', go='#4ADE80', gobg='#16301F', chip='#22201B', grid='#1A1815'),
}


class Font:
    def __init__(self, name):
        path = FONT_DIR / name
        self.tt = TTFont(path)
        self.gs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()
        self.upem = self.tt['head'].unitsPerEm
        blob = hb.Blob.from_file_path(str(path))
        self.hbfont = hb.Font(hb.Face(blob))

    def shape(self, text, size, tracking=0.0):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.hbfont, buf, {'kern': True, 'liga': True})
        s = size / self.upem
        out, x = [], 0.0
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            out.append((self.order[info.codepoint], x + pos.x_offset * s, pos.y_offset * s))
            x += pos.x_advance * s + tracking
        return out, x - (tracking if out else 0)

    def width(self, text, size, tracking=0.0):
        return self.shape(text, size, tracking)[1]

    def uses(self, text, size, x, y, tracking=0.0, anchor='start'):
        glyphs, w = self.shape(text, size, tracking)
        if anchor == 'middle':
            x -= w / 2
        elif anchor == 'end':
            x -= w
        s = size / self.upem
        out = []
        for name, gx, gy in glyphs:
            gid = REG.add(self, name)
            if gid:
                out.append(f'<use href="#{gid}" transform="matrix({s:.5f} 0 0 {-s:.5f} {x+gx:.1f} {y-gy:.1f})"/>')
        return ''.join(out), w

    def path(self, text, size, x, y, tracking=0.0, anchor='start'):
        glyphs, w = self.shape(text, size, tracking)
        if anchor == 'middle':
            x -= w / 2
        elif anchor == 'end':
            x -= w
        s = size / self.upem
        pen = SVGPathPen(self.gs, ntos=lambda v: f'{v:.1f}'.rstrip('0').rstrip('.'))
        for name, gx, gy in glyphs:
            tp = TransformPen(pen, (s, 0, 0, -s, x + gx, y - gy))
            self.gs[name].draw(tp)
        return pen.getCommands(), w


class Registry:
    def __init__(self):
        self.defs = {}
        self.ids = {}

    def add(self, font, name):
        key = (id(font), name)
        if key not in self.ids:
            pen = SVGPathPen(font.gs)
            font.gs[name].draw(pen)
            d = pen.getCommands()
            if not d:
                self.ids[key] = None
                return None
            gid = f'g{len(self.defs)}'
            self.ids[key] = gid
            self.defs[gid] = d
        return self.ids[key]

    def flush(self):
        out = ''.join(f'<path id="{k}" d="{v}"/>' for k, v in self.defs.items())
        self.defs, self.ids = {}, {}
        return out


REG = Registry()

F = {k: Font(f'{k}.ttf') for k in ['fraunces-400', 'fraunces-600', 'fraunces-24', 'fraunces-italic-400',
                                    'fraunces-italic-24', 'inter-400', 'inter-600', 'mono-400', 'mono-700']}


def T(font, text, size, x, y, fill, tracking=0.0, anchor='start', extra=''):
    u, _ = F[font].uses(text, size, x, y, tracking, anchor)
    return f'<g fill="{fill}"{extra}>{u}</g>'


def wrap(font, text, size, maxw):
    words, lines, cur = text.split(), [], ''
    for w in words:
        t = (cur + ' ' + w).strip()
        if F[font].width(t, size) <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def para(font, text, size, x, y, maxw, lh, fill):
    out = []
    lines = wrap(font, text, size, maxw)
    for i, ln in enumerate(lines):
        out.append(T(font, ln, size, x, y + i * lh, fill))
    return ''.join(out), y + (len(lines) - 1) * lh


def chips(items, x, y, c, maxx=None, size=11.5):
    out, cx, cy = [], x, y
    for it in items:
        w = F['mono-400'].width(it, size) + 20
        if maxx and cx + w > maxx:
            cx, cy = x, cy + 30
        out.append(f'<rect x="{cx:.1f}" y="{cy}" width="{w:.1f}" height="22" rx="11" fill="{c["chip"]}" stroke="{c["line"]}"/>')
        out.append(T('mono-400', it, size, cx + 10, cy + 15, c['muted']))
        cx += w + 6
    return ''.join(out), cy


def frame(w, h, c, body, title, desc, extra_defs=''):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
            f'aria-labelledby="t d"><title id="t">{title}</title><desc id="d">{desc}</desc>'
            f'<defs>{REG.flush()}{extra_defs}</defs>{body}</svg>\n')


def card_bg(w, h, c, ticket=True):
    s = (f'<rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="18" fill="{c["surface"]}" stroke="{c["line"]}"/>')
    if ticket:  # perforated kitchen-ticket edge
        s += f'<line x1="22" y1="0.5" x2="{w-22}" y2="0.5" stroke="{c["bg"]}" stroke-width="1.5" stroke-dasharray="4 4"/>'
    return s


def arrow(x, y, col, size=11):
    return (f'<path d="M{x} {y} L{x+size} {y-size} M{x+3} {y-size} L{x+size} {y-size} L{x+size} {y-size+8}" '
            f'stroke="{col}" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')


# ---------------------------------------------------------------- header
LOG = [
    ('14:16:01', 'Planner', 'intends to claim #482', None),
    ('14:16:01', 'Researcher', 'intends to claim #482', None),
    ('14:16:01', 'Scheduler', 'intends to claim #482', None),
    ('14:16:02', 'Scheduler', 'claim #482', 'GOES'),
    ('14:16:02', 'Planner', 'claim #482', 'REFUSED'),
    ('14:16:02', 'Researcher', 'claim #482', 'REFUSED'),
    ('14:16:04', 'Scheduler', 'hand #482 to Writer', 'HANDOVER'),
]
DUR = 11  # seconds per loop


def kt(*pairs):
    return ';'.join(f'{t:.3f}' for t in pairs)


def header(c):
    W, H = 880, 340
    b = [f'<rect width="{W}" height="{H}" rx="22" fill="{c["bg"]}"/>']
    # dot grid
    b.append(f'<rect width="{W}" height="{H}" rx="22" fill="url(#dots)"/>')
    b.append(f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="21.5" fill="none" stroke="{c["line"]}"/>')
    # left column
    b.append(f'<circle cx="46" cy="58" r="4.5" fill="{c["ember"]}"><animate attributeName="opacity" values="1;.35;1" dur="2.4s" repeatCount="indefinite"/></circle>')
    b.append(T('mono-400', 'SOFTWARE ENGINEER · SINGAPORE', 12, 60, 62.5, c['muted'], tracking=2.2))
    b.append(T('fraunces-600', 'Aalhad', 62, 40, 126, c['ink'], tracking=-1.6))
    b.append(T('fraunces-600', 'Rangnekar', 62, 40, 184, c['ink'], tracking=-1.6))
    b.append(T('fraunces-24', 'I build AI-native tools that are', 20, 42, 224, c['ink']))
    b.append(T('fraunces-italic-24', 'easy to set up, easy to use,', 20, 42, 250, c['ember']))
    b.append(T('fraunces-24', 'and built to scale.', 20, 42, 276, c['ink']))
    b.append(f'<line x1="42" y1="294" x2="96" y2="294" stroke="{c["ember"]}" stroke-width="2"/>')
    b.append(T('inter-400', 'AI agents · Postgres · Supabase · Next.js · OutSystems CI/CD', 12.5, 42, 316, c['muted']))

    # right: intent log card
    X, Y, CW, CH = 450, 36, 394, 270
    b.append(f'<g filter="url(#shadow)"><rect x="{X}" y="{Y}" width="{CW}" height="{CH}" rx="14" fill="{c["surface"]}" stroke="{c["line"]}"/></g>')
    b.append(f'<line x1="{X+18}" y1="{Y+0.5}" x2="{X+CW-18}" y2="{Y+0.5}" stroke="{c["bg"]}" stroke-width="1.5" stroke-dasharray="4 4"/>')
    b.append(T('mono-400', 'intent_log · task #482', 11.5, X + 18, Y + 27, c['muted']))
    b.append(f'<circle cx="{X+CW-74}" cy="{Y+23}" r="3.5" fill="{c["go"]}"><animate attributeName="r" values="3.5;5;3.5" dur="1.6s" repeatCount="indefinite"/><animate attributeName="opacity" values="1;.5;1" dur="1.6s" repeatCount="indefinite"/></circle>')
    b.append(T('mono-400', 'realtime', 11, X + CW - 64, Y + 27, c['go']))
    b.append(f'<line x1="{X}" y1="{Y+42}" x2="{X+CW}" y2="{Y+42}" stroke="{c["line"]}"/>')
    defs = []
    start, step, typing = 0.6, 0.85, 0.5
    end = 0.88
    for i, (ts, agent, text, verdict) in enumerate(LOG):
        ly = Y + 70 + i * 23
        t0 = (start + i * step) / DUR
        t1 = t0 + typing / DUR
        full = CW - 36
        defs.append(f'<clipPath id="c{i}"><rect x="{X+18}" y="{ly-14}" width="0" height="20">'
                    f'<animate attributeName="width" values="0;0;{full};{full};0;0" keyTimes="{kt(0, t0, t1, end, end + .04, 1)}" dur="{DUR}s" repeatCount="indefinite"/>'
                    f'</rect></clipPath>')
        line = (T('mono-400', ts, 11, X + 18, ly, c['faint']) + T('mono-700', agent, 11.5, X + 78, ly, c['ink'])
                + T('mono-400', text, 11.5, X + 160, ly, c['muted']))
        b.append(f'<g clip-path="url(#c{i})">{line}</g>')
        if verdict:
            bg, fg = {'GOES': (c['gobg'], c['go']), 'REFUSED': (c['emberbg'], c['ember']), 'HANDOVER': (c['chip'], c['ink'])}[verdict]
            bw = F['mono-700'].width(verdict, 10) + 14
            bx = X + CW - 18 - bw
            v0 = t1 + 0.02
            b.append(f'<g opacity="0"><animate attributeName="opacity" values="0;0;1;1;0;0" keyTimes="{kt(0, v0, v0 + .02, end, end + .04, 1)}" dur="{DUR}s" repeatCount="indefinite"/>'
                     f'<rect x="{bx:.1f}" y="{ly-13}" width="{bw:.1f}" height="18" rx="4" fill="{bg}"/>'
                     + T('mono-700', verdict, 10, bx + bw / 2, ly, fg, anchor='middle') + '</g>')
    # caret after last line
    cy = Y + 70 + len(LOG) * 23
    tc = (start + len(LOG) * step) / DUR
    b.append(f'<rect x="{X+18}" y="{cy-11}" width="7" height="14" fill="{c["ember"]}" opacity="0">'
             f'<animate attributeName="opacity" values="0;0;1;0;1;0;1;0;0" keyTimes="{kt(0, tc, tc+.03, tc+.07, tc+.11, tc+.15, tc+.19, end, 1)}" dur="{DUR}s" repeatCount="indefinite"/></rect>')
    b.append(f'<line x1="{X}" y1="{Y+CH-34}" x2="{X+CW}" y2="{Y+CH-34}" stroke="{c["line"]}"/>')
    b.append(T('inter-400', 'AAL: three agents, one task. Postgres lets exactly one go.', 11.5, X + 18, Y + CH - 13, c['muted']))
    defs.append(f'<pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="1.5" cy="1.5" r="1.1" fill="{c["grid"]}"/></pattern>')
    defs.append('<filter id="shadow" x="-10%" y="-10%" width="120%" height="140%"><feDropShadow dx="0" dy="14" stdDeviation="14" flood-color="#000" flood-opacity="0.12"/></filter>')
    return frame(W, H, c, ''.join(b), 'Aalhad Rangnekar, software engineer in Singapore',
                 'I build AI-native tools that are easy to set up, easy to use, and built to scale. Animated AAL intent log: three agents claim one task and Postgres lets exactly one go.',
                 ''.join(defs))


# ---------------------------------------------------------------- buttons
def button(c, label, primary=False, w=None):
    fs = 13.5
    tw = F['inter-600'].width(label, fs)
    w = w or int(tw + 56)
    H = 44
    if primary:
        body = f'<rect x="0" y="0" width="{w}" height="{H}" rx="22" fill="{c["ink"]}"/>' + T('inter-600', label, fs, 22, 27.5, c['bg']) + arrow(w - 30, 27, c['ember'] if c is THEMES['dark'] else '#FB8C4E', 9)
    else:
        body = f'<rect x="0.5" y="0.5" width="{w-1}" height="{H-1}" rx="21.5" fill="{c["surface"]}" stroke="{c["line"]}"/>' + T('inter-600', label, fs, 22, 27.5, c['ink']) + arrow(w - 30, 27, c['ember'], 9)
    return frame(w, H, c, body, label, label)


# ---------------------------------------------------------------- section label
def label(c, idx, eyebrow, title, italic=''):
    W, H = 880, 92
    b = [T('mono-400', idx, 12, 2, 24, c['ember'], tracking=2.2),
         T('mono-400', '— ' + eyebrow.upper(), 12, 2 + F['mono-400'].width(idx, 12, 2.2) + 8, 24, c['muted'], tracking=2.2)]
    u, w = F['fraunces-400'].uses(title, 34, 0, 72, tracking=-0.6)
    b.append(f'<g fill="{c["ink"]}">{u}</g>')
    if italic:
        b.append(T('fraunces-italic-400', italic, 34, w + 10, 72, c['muted'], tracking=-0.6))
    return frame(W, H, c, ''.join(b), f'{eyebrow}: {title} {italic}'.strip(), f'Section: {eyebrow}')


# ---------------------------------------------------------------- project cards
def aal_card(c):
    W, H = 880, 320
    b = [card_bg(W, H, c)]
    b.append(T('mono-400', '01', 11.5, 32, 44, c['ember'], tracking=2))
    b.append(T('mono-400', '· MULTI-AGENT AI · POSTGRES · FEATURED', 11.5, 56, 44, c['muted'], tracking=2))
    b.append(T('fraunces-400', 'AAL — Agent Activity Log', 36, 30, 94, c['ink'], tracking=-0.7))
    p, yy = para('inter-400', 'Independent AI agents write their intent to one shared log before acting, and Postgres decides who goes. No orchestrator, no agent-to-agent negotiation: the log is the contract.', 14.5, 32, 128, 400, 23, c['muted'])
    b.append(p)
    ch, _ = chips(['Postgres', 'Supabase Auth', 'RLS', 'pg_cron', 'Realtime'], 32, yy + 26, c, maxx=440)
    b.append(ch)
    # CTA
    b.append(f'<rect x="32" y="{H-62}" width="132" height="36" rx="18" fill="{c["ink"]}"/>')
    b.append(T('inter-600', 'Live demo', 13, 50, H - 39.5, c['bg']))
    b.append(arrow(140, H - 38, '#FB8C4E' if c is THEMES['light'] else c['ember'], 8))
    b.append(T('inter-400', 'AI Tinkerers Singapore · 3 Dec 2026', 12, 178, H - 39.5, c['muted']))
    # right: strategies table
    X, Y = 480, 30
    b.append(f'<rect x="{X}" y="{Y}" width="370" height="{H-60}" rx="12" fill="{c["bg"]}" stroke="{c["line"]}"/>')
    b.append(T('mono-400', 'STRATEGY', 10.5, X + 18, Y + 26, c['faint'], tracking=1.6))
    b.append(T('mono-400', 'ENFORCED BY', 10.5, X + 352, Y + 26, c['faint'], tracking=1.6, anchor='end'))
    rows = [('First claim wins', 'row lock'), ('Idempotent create', 'unique index'), ('Clash → human', 'clash check'),
            ('Lease with expiry', 'pg_cron'), ('Identity-scoped ownership', 'Auth + RLS')]
    for i, (a, e) in enumerate(rows):
        ry = Y + 60 + i * 34
        b.append(f'<line x1="{X+18}" y1="{ry-22}" x2="{X+352}" y2="{ry-22}" stroke="{c["line"]}"/>')
        b.append(T('inter-600', a, 13.5, X + 18, ry, c['ink']))
        b.append(T('mono-400', e, 11.5, X + 352, ry, c['ember'], anchor='end'))
    b.append(T('mono-400', '200/200 races → exactly one winner', 11, X + 18, Y + H - 72, c['go']))
    return frame(W, H, c, ''.join(b), 'AAL — Agent Activity Log (live demo)',
                 'Independent AI agents write their intent to one shared log before acting; Postgres decides who goes. Five strategies enforced by the database.')


def small_card(c, n, kicker, name, summary, stack, cta, note=None):
    W, H = 432, 270
    b = [card_bg(W, H, c)]
    b.append(T('mono-400', n, 11.5, 28, 42, c['ember'], tracking=2))
    b.append(T('mono-400', '· ' + kicker.upper(), 11.5, 52, 42, c['muted'], tracking=2))
    b.append(T('fraunces-400', name, 28, 26, 86, c['ink'], tracking=-0.5))
    p, yy = para('inter-400', summary, 14, 28, 118, 372, 22, c['muted'])
    b.append(p)
    ch, _ = chips(stack, 28, yy + 22, c, maxx=W - 28)
    b.append(ch)
    if cta:
        b.append(T('inter-600', cta, 13, 28, H - 30, c['ink']))
        b.append(arrow(28 + F['inter-600'].width(cta, 13) + 8, H - 30, c['ember'], 8))
    if note:
        b.append(T('inter-400', note, 12, W - 28, H - 30, c['faint'], anchor='end'))
    return frame(W, H, c, ''.join(b), name, summary)


# ---------------------------------------------------------------- client cards
def img_data(path, w, h, fit, bg=None):
    im = Image.open(path).convert('RGBA')
    W2, H2 = w * 2, h * 2
    canvas = Image.new('RGB', (W2, H2), bg or '#ffffff')
    if fit == 'contain-full':
        bg = im.convert('RGB').getpixel((4, 4))
        canvas = Image.new('RGB', (W2, H2), bg)
        im.thumbnail((W2, H2), Image.LANCZOS)
        canvas.paste(im, ((W2 - im.width) // 2, (H2 - im.height) // 2), im)
    elif fit == 'contain':
        pad = int(H2 * 0.14)
        im.thumbnail((W2 - pad * 2, H2 - pad * 2), Image.LANCZOS)
        canvas.paste(im, ((W2 - im.width) // 2, (H2 - im.height) // 2), im)
    else:
        r = max(W2 / im.width, H2 / im.height)
        im = im.resize((int(im.width * r + 1), int(im.height * r + 1)), Image.LANCZOS)
        x, y = (im.width - W2) // 2, 0
        im = im.crop((x, y, x + W2, y + H2))
        canvas.paste(im, (0, 0), im)
    buf = io.BytesIO()
    canvas.save(buf, 'JPEG', quality=82, optimize=True, progressive=True)
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode()


CLIENTS = [
    ('learn', 'LEARN', 'Civil Service College', 'Learning platform for Singapore public officers: courses, learning paths and progress tracking.', ['OutSystems', 'REST APIs'], 'civilservicecollege.png', 'contain', '#ffffff'),
    ('npgo', 'NP Go!', 'Ngee Ann Polytechnic', 'One-stop student app: modules, class schedules, exam timetables and notifications.', ['OutSystems', 'iOS', 'Android'], 'npgo.png', 'contain-full', None),
    ('careersense', 'CareerSense', 'Singapore Institute of Management', 'Career app for SIM learners: self-discovery tools, skill resources and job matching.', ['OutSystems', 'Mobile'], 'careersense.jpg', 'cover', None),
]
IMG_DIR = Path(os.environ.get('CLIENT_IMG_DIR', '/workspace/gh-redesign/portfolio/public/projects'))


def client_card(c, name, client, summary, stack, img, fit, bg, data_cache={}):
    W, H, IH = 284, 330, 150
    key = img
    if key not in data_cache:
        data_cache[key] = img_data(IMG_DIR / img, W, IH, fit, bg)
    b = [f'<clipPath id="top"><path d="M18 0.5 H{W-18} A17.5 17.5 0 0 1 {W-0.5} 18 V{IH} H0.5 V18 A17.5 17.5 0 0 1 18 0.5 Z"/></clipPath>']
    b = [f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="18" fill="{c["surface"]}" stroke="{c["line"]}"/>',
         f'<image href="{data_cache[key]}" x="0.5" y="0.5" width="{W-1}" height="{IH}" preserveAspectRatio="xMidYMid slice" clip-path="url(#top)"/>',
         f'<line x1="0.5" y1="{IH+0.5}" x2="{W-0.5}" y2="{IH+0.5}" stroke="{c["line"]}"/>']
    b.append(T('inter-600', name, 18, 22, IH + 38, c['ink']))
    b.append(T('inter-400', client, 12.5, 22, IH + 58, c['muted']))
    p, yy = para('inter-400', summary, 12.5, 22, IH + 86, W - 44, 19, c['muted'])
    b.append(p)
    ch, _ = chips(stack, 22, H - 44, c, size=10.5)
    b.append(ch)
    defs = f'<clipPath id="top"><path d="M18 0.5 H{W-18} A17.5 17.5 0 0 1 {W-0.5} 18 V{IH} H0.5 V18 A17.5 17.5 0 0 1 18 0.5 Z"/></clipPath>'
    return frame(W, H, c, ''.join(b), f'{name} for {client}', summary, defs)


# ---------------------------------------------------------------- stack strip
def stack(c):
    W, H = 880, 150
    b = [card_bg(W, H, c, ticket=False)]
    groups = [('AI & DATA', ['Postgres', 'Supabase', 'pgvector', 'Edge Functions', 'RLS']),
              ('BUILD', ['TypeScript', 'React', 'Next.js', 'SQL', 'C#']),
              ('SHIP', ['Vercel', 'OutSystems', 'CI/CD', 'Playwright', 'AWS SAA · in progress'])]
    y = 30
    for g, items in groups:
        b.append(T('mono-400', g, 11, 30, y + 16, c['ember'], tracking=1.8))
        x = 160
        for it in items:
            w = F['inter-400'].width(it, 13) + 26
            b.append(f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="26" rx="13" fill="{c["bg"]}" stroke="{c["line"]}"/>')
            b.append(T('inter-400', it, 13, x + 13, y + 17.5, c['ink']))
            x += w + 8
        y += 38
    return frame(W, H, c, ''.join(b), 'Toolkit',
                 'Postgres, Supabase, pgvector, Edge Functions, RLS, TypeScript, React, Next.js, SQL, C#, Vercel, OutSystems, CI/CD, Playwright, AWS SAA in progress')


def main():
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob('*.svg'):
        old.unlink()
    for name, c in THEMES.items():
        files = {
            'header': header(c),
            'btn-portfolio': button(c, 'Portfolio', primary=True),
            'btn-linkedin': button(c, 'LinkedIn'),
            'btn-email': button(c, 'Email'),
            'label-work': label(c, '01', 'Selected work', 'Things I’ve built:', 'simple to start, hard to break.'),
            'label-clients': label(c, '02', 'Client work at Temus', 'Shipped with OutSystems,', 'used every day.'),
            'label-toolkit': label(c, '03', 'Toolkit', 'What I ship with.'),
            'card-aal': aal_card(c),
            'card-finance': small_card(c, '02', 'Personal finance', 'Finance Tracker',
                                       'Net-worth dashboard and spending tracker. Free tiers, one SQL migration, two env vars, one deploy.',
                                       ['Next.js', 'Supabase', 'Recharts', 'Vercel'], 'View source'),
            'card-retro': small_card(c, '03', 'AI for teams', 'AI Retro Board',
                                     'Live sprint retros: cards from phones, a big-screen view, and in-database embeddings that group cards into themes.',
                                     ['Edge Functions', 'pgvector', 'Realtime'], None, 'Private · demo on request'),
            'stack': stack(c),
        }
        for key, name_, client, summary, st, img, fit, bg in CLIENTS:
            files[f'client-{key}'] = client_card(c, name_, client, summary, st, img, fit, bg)
        for k, svg in files.items():
            (OUT / f'{k}-{name}.svg').write_text(svg)
    for f in sorted(OUT.glob('*.svg')):
        print(f'{f.name:28s} {f.stat().st_size/1024:6.1f} KB')


if __name__ == '__main__':
    main()
