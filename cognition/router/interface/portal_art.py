"""Drawings of the Portal's model library (`portal_view.py`): one illustration per task, one logo and one colour per maker.

Illustrations are 160 x 100 SVG fragments; `var(--t)` is the colour of the maker whose model serves the task, so a card
changes colour with its model. Logos are the files of `logos/`, embedded once each as CSS classes.
"""
# ruff: noqa: E501, E731 — path data reads better on one line per drawing
from __future__ import annotations

import base64
import html
from pathlib import Path

LOGOS = Path(__file__).resolve().parent / "logos"

# (start of the model id, logo file, colour). First match wins: the specific families come before the maker's own.
MAKERS = [
    ("claude", "claude-color", "#d97757"),
    (("gpt", "realtime-1", "text-embedding"), "openai", "#e8e8e8"),
    (("gemini", "nano-banana", "lyria"), "gemini-color", "#4f8ef7"),
    ("mistral", "mistral-color", "#fa7a1e"),
    ("kimi", "moonshot", "#9aa4ff"),
    ("deepseek", "deepseek-color", "#4d6bfe"),
    ("grok", "grok", "#dddddd"),
    ("musicgen", "meta-color", "#3b82f6"),
    ("muse", "meta-color", "#3b82f6"),
    ("tencent", "hunyuan-color", "#4aa8ff"),
    ("mimo", "xiaomimimo", "#ff8a3d"),
    ("step", "stepfun-color", "#3ad1c8"),
    ("minimax", "minimax-color", "#f0476a"),
    (("qwen", "fun-realtime"), "qwen-color", "#7b6cf6"),
    ("glm", "zhipu-color", "#4f7cff"),
    (("seedance", "seedream"), "bytedance-color", "#4aa3ff"),
    ("pixverse", "pixverse-color", "#b06cff"),
    (("wan", "happywan", "happyhorse"), "alibabacloud-color", "#ff7a1a"),
    ("mai-", "microsoft-color", "#4aa3ff"),
    ("flux", "flux", "#dddddd"),
    ("kling", "kling-color", "#35d07f"),
    ("runway", "runway", "#dddddd"),
    ("stable", "stability-color", "#a06bff"),
    (("eleven", "scribe"), "elevenlabs", "#dddddd"),
    ("fish-audio", "fishaudio", "#dddddd"),
    ("suno", "suno", "#ff9d4d"),
    (("voyage", "rerank-2-5"), "voyage-color", "#3fb6a8"),
    (("rerank", "embed-"), "cohere-color", "#d18ee2"),
    ("jina", "jina", "#dddddd"),
    ("bge", "baai", "#6fa8ff"),
    ("d1", "liquid", "#dddddd"),
    ("mercury", "inception", "#dddddd"),
    ("heygen", None, "#5ec8d8"),
]
PROVIDER_LOGOS = {"Claude": "claude-color", "Codex": "openai", "ChatGPT": "openai", "OpenAI": "openai", "Antigravity": "gemini-color",
                  "Google": "gemini-color", "Gemini": "gemini-color", "Flow": "google-color", "OpenRouter": "openrouter", "Liquid": "liquid"}
_PALE = ("#e8e8e8", "#dddddd")


def maker(model_id: str) -> tuple[str, str | None, str]:
    """(key, logo, colour) of the company behind a model; an unknown one is its own maker, in grey."""
    mid = (model_id or "").replace(".", "-")
    for start, logo_, colour in MAKERS:
        if mid.startswith(start):
            return logo_ or str(start), logo_, colour
    return mid, None, "#8a8a8a"


def _mark(logo_: str | None, name: str) -> str:
    if logo_:
        return f'<i class="lg lg-{logo_}" aria-hidden="true"></i>'
    return f'<i class="lg mono" aria-hidden="true">{html.escape((name or "?")[0].upper())}</i>'


def logo(model_id: str, name: str = "") -> str:
    return _mark(maker(model_id)[1], name or model_id)


def provider_logo(name: str) -> str:
    return _mark(next((v for k, v in PROVIDER_LOGOS.items() if (name or "").startswith(k)), None), name)


def tint(model_id: str) -> str:
    """CSS variables of a card: the maker's colour and how strongly it lights the drawing's corner."""
    colour = maker(model_id)[2]
    return f"--t:{colour};--a:{12 if colour in _PALE else 24}%"


def art(key: str) -> str:
    return f'<svg class="p-art" viewBox="0 0 160 100" aria-hidden="true">{ART.get(key) or ART["default"]}</svg>'


def css() -> str:
    """One class per logo file. White marks (`currentColor`) are painted in the page's ink, Qwen's dark blue is lifted."""
    out = []
    for f in sorted(LOGOS.glob("*.svg")):
        svg = f.read_text().replace("currentColor", "#f2f2f2").replace("#082dff", "#7b86ff").replace('"1em"', '"24"')
        out.append(f".lg-{f.stem}{{background-image:url(data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()})}}")
    return "\n".join(out)


# --- drawing helpers ---------------------------------------------------------------------------------------------------
def L(d,s='#5a5a5a',w=3):
    return f'<path d="{d}" stroke="{s}" stroke-width="{w}" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'


def R(x,y,w,h,f='#3a3a3a',r=4,e=''):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{f}" {e}/>'


def C(x,y,r,f='#3a3a3a',e=''):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{f}" {e}/>'


def P(d,f='#3a3a3a',e=''):
    return f'<path d="{d}" fill="{f}" {e}/>'


t, w, g, m, k = "var(--t)", "#ececec", "#3a3a3a", "#585858", "#2a2a2a"   # --t = the colour of the maker in use
win=R(26,14,108,74,k,8)+C(35,22,2,m)+C(42,22,2,m)+C(49,22,2,m)
ART = {
'coding':win+''.join(R(x,y,l,4,c,2) for x,y,l,c in [(36,34,24,t),(64,34,34,m),(44,44,40,w),(88,44,18,m),(44,54,20,t),(68,54,44,m),(44,64,52,m),(36,74,16,t)]),
'fullstack':P('M80 52 128 70 80 90 32 70Z',g)+P('M80 34 128 52 80 72 32 52Z',m)+P('M80 12 128 32 80 52 32 32Z',t)+C(80,32,6,w),
'mobile_app':R(56,6,48,88,k,10,'stroke="#666" stroke-width="2"')+R(63,18,34,24,t,5)+''.join(R(63+x*12,48+y*12,10,10,w if (x,y)==(1,0) else m,3) for x in range(3) for y in range(2))+R(63,76,34,9,g,4)+R(74,10,12,3,m,1.5),
'frontend':win+R(34,30,92,28,t,4)+R(42,37,38,5,w,2.5)+R(42,46,24,5,'#ffffff80',2.5)+''.join(R(34+x*32,64,28,18,g,4) for x in range(3)),
'ui_component':R(30,14,52,22,t,11)+C(71,25,8,w)+R(92,14,38,22,m,7)+R(102,23,18,4,w,2)+R(30,52,100,5,g,2.5)+R(30,52,62,5,t,2.5)+C(92,54.5,8,w)+R(30,72,26,14,g,5)+R(62,72,26,14,g,5)+R(94,72,36,14,m,5),
'gamedev':''.join(R(x,74,14,14,g if i%2 else m,3) for i,x in enumerate(range(18,140,16)))+R(66,40,16,16,t,3)+R(84,40,16,16,t,3)+R(102,40,16,16,t,3)+R(34,54,16,18,w,4)+C(39,61,1.8,k)+C(45,61,1.8,k)+''.join(C(x,28,4,'#f2c14e') for x in (74,92,110))+L('M44 48C50 24 62 22 66 24','#6b6b6b',2),
'3d':P('M80 8 118 29 80 50 42 29Z',w)+P('M42 29 80 50V92L42 71Z',t)+P('M118 29 80 50V92L118 71Z',t,'opacity=".55"'),
'svg':L('M30 76C48 6 104 100 130 22',t,5)+L('M30 76 52 24M130 22 108 78','#777',1.5)+''.join(R(x-5,y-5,10,10,w,2) for x,y in((30,76),(130,22)))+C(52,24,4,m)+C(108,78,4,m),
'dataviz':''.join(R(30+i*21,88-h,14,h,t if i==3 else g,4) for i,h in enumerate((22,36,30,60,44)))+L('M37 56 58 42 79 48 100 18 121 28',w,3)+C(100,18,5,w),
'cybersecurity':P('M80 6 116 18V48C116 70 100 84 80 92 60 84 44 70 44 48V18Z',t)+P('M80 6 116 18V48C116 70 100 84 80 92Z','#00000030')+C(80,42,8,w)+P('M76 46H84L87 64H73Z',w),
'engineering':C(66,54,22,'none',f'stroke="{t}" stroke-width="12"')+C(66,54,32,'none',f'stroke="{t}" stroke-width="9" stroke-dasharray="12.5 12.6"')+C(112,30,11,'none',f'stroke="{m}" stroke-width="8"')+C(112,30,18,'none',f'stroke="{m}" stroke-width="6" stroke-dasharray="9.4 9.4"'),
'science':''.join(f'<ellipse cx="80" cy="50" rx="44" ry="16" fill="none" stroke="{c}" stroke-width="3" transform="rotate({a} 80 50)"/>' for a,c in((0,m),(60,m),(120,t)))+C(80,50,8,w)+C(58,12,5,t),
'medical':R(62,8,36,84,g,8)+R(38,32,84,36,g,8)+L('M16 50H56L64 34 76 70 88 22 96 50H144',t,4),
'legal':L('M80 14V84M58 86H102',m,5)+L('M42 26H118',t,5)+L('M42 26 30 56M42 26 54 56M118 26 106 56M118 26 130 56','#777',2)+P('M26 56H58C58 74 26 74 26 56Z',w)+P('M102 56H134C134 74 102 74 102 56Z',w)+C(80,16,6,t),
'finance':''.join(L(f'M{x} {a}V{b}','#777',2)+R(x-6,c,12,d,f,2) for x,a,b,c,d,f in((34,44,90,54,26,g),(56,34,80,44,24,m),(78,40,84,50,20,g),(100,18,66,26,30,t),(122,8,50,14,26,t))),
'strategy':P('M20 90 62 34 82 58 102 24 142 90Z',g)+P('M102 24 142 90H64Z',m)+L('M102 24V4',w,3)+P('M103 4H126L119 11 126 18H103Z',t)+L('M34 90C52 74 70 88 84 70 94 58 96 46 100 34',t,2.5)+'',
'writing':''.join(R(28,20+i*15,l,5,c,2.5) for i,(l,c) in enumerate(((92,m),(76,m),(88,m),(44,t),)))+L('M76 72 116 32 128 44 88 84 72 88Z',w,3)+P('M76 72 88 84 72 88Z',t),
'document':P('M48 6H96L116 26V92H48Z',k,'stroke="#666" stroke-width="2"')+P('M96 6V26H116Z',m)+R(57,34,50,20,t,3)+''.join(R(57,62+i*9,l,4,m,2) for i,l in enumerate((50,42,28))),
'long_context':''.join(R(34+i*9,6+i*5,56,66,[k,g,k,g,'#e6e6e6'][i],4,'stroke="#555"') for i in range(5))+''.join(R(78,36+i*9,l,4,c,2) for i,(l,c) in enumerate(((40,t),(34,'#aaa'),(40,'#aaa'),(26,'#aaa')))),
'vision':R(34,14,92,70,k,6)+P('M34 78 64 46 84 66 98 54 126 78V78C126 82 124 84 120 84H40C36 84 34 82 34 78Z',m)+C(104,34,8,'#f2c14e')+L('M50 34V26H60M88 26H98M50 62V72H60M98 72H88',t,3.5),
'voice_assist':P('M26 12H134C140 12 144 16 144 22V66C144 72 140 76 134 76H70L50 92V76H26C20 76 16 72 16 66V22C16 16 20 12 26 12Z',k)+''.join(R(36+i*11,44-h/2,6,h,t if i%3 else w,3) for i,h in enumerate((12,28,44,20,36,48,26,14,8))),
'memory_extraction':P('M36 12H124L92 50V80L68 90V50Z',g)+P('M50 28H110L92 50V58H68V50Z',t)+''.join(C(x,8,3,w) for x in(56,72,90,106)),
'memory_understanding':L('M44 28 80 50 118 24M80 50 52 80M80 50 116 76','#666',2.5)+C(80,50,13,t)+C(44,28,7,w)+C(118,24,8,m)+C(52,80,8,m)+C(116,76,6,w),
'memory_synthesis':L('M20 18C60 18 60 50 92 50M20 50H92M20 82C60 82 60 50 92 50',m,4)+C(110,50,18,t)+C(110,50,7,w),
'memory_vision':R(34,22,62,60,g,5,'transform="rotate(-10 65 52)"')+R(62,16,62,60,w,5,'transform="rotate(6 93 46)"')+f'<g transform="rotate(6 93 46)">{R(67,21,52,40,t,3)}{P("M67 58 84 40 96 52 104 45 119 58V58C119 60 118 61 116 61H70C68 61 67 60 67 58Z","#00000050")}</g>',
'summarization':''.join(R(22,14+i*12,l,5,m,2.5) for i,l in enumerate((56,48,56,40,56,30)))+L('M88 48H102M97 42 103 48 97 54',w,3)+R(114,36,28,7,t,3.5)+R(114,50,18,7,t,3.5),
'devboard_reading':''.join(R(26+i*38,10,32,80,k,5) for i in range(3))+''.join(R(30+x*38,16+y*18,24,13,c,3) for x,y,c in((0,0,m),(0,1,m),(0,2,m),(1,0,t),(1,1,m),(2,0,w))),

'text_to_image':R(30,12,100,76,k,8)+P('M30 74 62 42 84 64 100 50 130 78V80C130 85 127 88 122 88H38C33 88 30 85 30 80Z',t)+C(104,32,9,'#f2c14e')+P('M44 20 47 28 55 31 47 34 44 42 41 34 33 31 41 28Z',w),
'graphic_design':R(48,6,64,88,k,5,'stroke="#666" stroke-width="2"')+C(80,38,20,t)+P('M60 38A20 20 0 0 1 100 38Z',w)+R(58,68,44,6,w,3)+R(58,79,28,4,m,2),
'image_edit':R(26,16,108,68,k,7)+P('M80 16H127C131 16 134 19 134 23V77C134 81 131 84 127 84H80Z',t)+P('M34 76 58 48 80 70V76Z',m)+P('M80 70 100 44 126 76H80Z',w)+L('M80 10V90',w,3)+C(80,50,8,w)+L('M77 47 74 50 77 53M83 47 86 50 83 53','#333',2),
'logo':C(80,50,42,'none','stroke="#4c4c4c" stroke-width="1.5" stroke-dasharray="3 4"')+L('M24 50H136M80 4V96','#444',1.2)+C(66,42,17,t)+C(94,42,17,w,'opacity=".9"')+C(80,64,17,m)+C(80,49,6,k),
'v_default':R(28,16,104,68,k,8)+C(80,50,21,t)+P('M74 40 90 50 74 60Z',w),
'v_draft':''.join(R(26+(i%2)*56,12+(i//2)*40,50,34,k if i else t,5,'stroke="#666" stroke-width="1.5" stroke-dasharray="4 3"') for i in range(4))+L('M34 36 46 24 56 34 66 26',w,2.5)+L('M90 38 104 22 122 38M34 78 50 64 66 78M92 66H122M92 74H112',m,2.5),
'v_action':''.join(L(f'M{x} {y}H{x+l}',m,4) for x,y,l in((18,30,46),(30,46,30),(12,62,52),(34,76,26)))+P('M70 78C70 48 92 30 122 26 116 58 100 78 70 78Z',t)+C(101,47,8,w)+P('M70 78 56 92 78 86Z','#f2c14e'),
'v_ugc':R(52,4,56,92,k,11,'stroke="#666" stroke-width="2"')+C(80,38,13,w)+P('M58 82C58 62 68 56 80 56S102 62 102 82Z',t)+C(118,28,10,t)+P('M118 34 112 28A3.4 3.4 0 0 1 118 25 3.4 3.4 0 0 1 124 28Z',w)+R(68,87,24,3,m,1.5),
'v_premium':R(28,38,104,52,k,6)+P('M27 30 126 8 130 22 31 44Z',w)+''.join(P(f'M{40+i*24} {27.1-i*5.3:.1f} {52+i*24} {24.4-i*5.3:.1f} {60+i*24} {37.6-i*5.3:.1f} {48+i*24} {40.2-i*5.3:.1f}Z','#2a2a2a') for i in range(4))+R(38,54,84,5,t,2.5)+R(38,66,54,5,m,2.5)+R(38,78,34,5,m,2.5),
'video_edit':R(20,24,120,20,k,5)+R(20,52,120,20,k,5)+R(24,28,44,12,t,3)+R(72,28,30,12,m,3)+R(40,56,56,12,w,3)+R(100,56,34,12,m,3)+L('M86 12V88',w,3)+P('M79 8H93V15L86 22 79 15Z',w),
# audio
'speech_to_speech':P('M22 18H92C97 18 100 21 100 26V52C100 57 97 60 92 60H50L36 72V60H22C17 60 14 57 14 52V26C14 21 17 18 22 18Z',t)+''.join(R(28+i*11,39-h/2,6,h,w,3) for i,h in enumerate((10,22,14,26,12,8)))+P('M80 40H138C143 40 146 43 146 48V72C146 77 143 80 138 80H126V92L112 80H80C75 80 72 77 72 72V48C72 43 75 40 80 40Z',g,'stroke="#212121" stroke-width="4"')+''.join(R(85+i*11,60-h/2,6,h,'#9a9a9a',3) for i,h in enumerate((8,16,22,12,8))),
'stt_live':R(62,8,36,54,t,18)+L('M50 44V48A30 30 0 0 0 110 48V44M80 78V90M64 90H96',w,4)+''.join(L(f'M72 {y}H88','#00000050',3) for y in (24,33,42))+L('M34 34V56M22 40V50M126 34V56M138 40V50',m,4),
'tts':''.join(R(16,24+i*15,l,5,c,2.5) for i,(l,c) in enumerate(((52,m),(40,w),(52,m),(30,m))))+P('M84 40H96L112 26V74L96 60H84Z',t)+L('M122 40A14 14 0 0 1 122 60M132 30A28 28 0 0 1 132 70',w,4),
'music':L('M58 72V22L114 12V62',w,5)+P('M56 20 116 9V24L56 35Z',t)+f'<ellipse cx="46" cy="74" rx="14" ry="11" fill="{t}" transform="rotate(-18 46 74)"/><ellipse cx="102" cy="64" rx="14" ry="11" fill="{t}" transform="rotate(-18 102 64)"/>',
'stt':''.join(R(18+i*10,50-h/2,5,h,t if i%2 else w,2.5) for i,h in enumerate((14,34,52,28,40,18)))+L('M82 50H94M89 44 95 50 89 56','#8a8a8a',3)+R(102,18,44,64,k,6,'stroke="#666" stroke-width="2"')+''.join(R(110,29+i*11,l,4,c,2) for i,(l,c) in enumerate(((28,w),(22,m),(28,m),(16,m)))),
# memory and search
'embeddings':''.join(L(f'M80 50 {x} {y}','#4c4c4c',2) for x,y in((38,24),(30,62),(62,84),(118,20),(132,56),(106,82)))+''.join(C(x,y,r,c) for x,y,r,c in((38,24,8,t),(30,62,6,m),(62,84,7,w),(118,20,6,w),(132,56,9,t),(106,82,6,m),(54,46,4,m),(100,38,4,m)))+C(80,50,12,t)+C(80,50,4.5,w),
'rerank':''.join(R(22,y,l,13,c,5) for y,l,c in((14,40,g),(34,62,t),(54,30,m),(74,50,g)))+L('M92 41C104 41 100 21 112 21M92 21C104 21 100 41 112 41','#7a7a7a',2.5)+R(118,14,26,13,t,5)+R(118,34,20,13,m,5)+R(118,54,14,13,g,5)+R(118,74,9,13,g,4),
# decision
'decision':L('M18 50H54',w,4)+L('M80 24C98 24 98 16 118 16M106 50H122M80 76C98 76 98 84 118 84',m,4)+P('M80 20 110 50 80 80 50 50Z',t)+L('M70 50 77 57 91 43',w,4.5)+C(130,16,8,g)+C(134,50,9,w)+C(130,84,8,g)+C(16,50,5,w),
'decision_vision':R(14,22,62,54,k,6)+P('M14 66 34 44 48 58 58 50 76 68V70C76 74 74 76 70 76H20C16 76 14 74 14 70Z',m)+C(60,36,6,'#f2c14e')+L('M80 50H92',w,4)+P('M112 28 134 50 112 72 90 50Z',t)+L('M104 50 110 56 120 45',w,4)+L('M130 40 140 28M130 60 140 72',m,3.5)+C(144,24,5,w)+C(144,76,5,m),
# text tiers: one more layer lit per level
**{lv:''.join(P(f'M80 {y} 128 {y+20} 80 {y+40} 32 {y+20}Z',t if i>=3-n else '#474747','opacity="%s"'%(1,.72,.45)[max(0,i-(3-n))] if i>=3-n else '') for i,y in reversed(list(enumerate((8,30,52))))) for lv,n in (('L1',1),('L2',2),('L3',3))},
# a task without a drawing of its own
'default':C(80,50,40,'none',f'stroke="{g}" stroke-width="3"')+C(80,50,26,'none',f'stroke="{m}" stroke-width="3"')+C(80,50,12,t)+C(108,22,5,w),
}
