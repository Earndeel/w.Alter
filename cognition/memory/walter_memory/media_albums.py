"""Media assimilation by album (07/12/2026, Monsieur: « Je valide l'analyse des médias disponibles … L'objectif n'est
pas de décrire systématiquement les médias, mais d'en extraire ce qui enrichit réellement Memory »).

Part of media derivation (media.py): same objects, same write path (objects.set_derived), same knowledge door
(correction.learn). What it adds is discernment and grouping, so that one model call does the whole job:

  triage (code, no model)   every image with its message: who sent it, in which conversation, the words around it,
                            its size and shape. Obvious noise (stickers, GIFs, icons, newsletter images) is left as
                            it is: accessible, catalogued, analysable later (`--tier all`), never described now.
                            The rest is ordered: Monsieur's own photos, the people Memory already understands (a view)
                            and his family, a message that points at it (« regarde », « voici »…), screenshots.
  album (code)              the photos one person sent in one conversation within ALBUM_GAP and at most ALBUM_MAX
                            of them: a trip, an evening, a purchase is read as one experience, not photo by photo.
  one call per album        the Router's model for memory_extraction on Monsieur's ChatGPT subscription (exact
                            model@provider, never a paid fallback: media.vision_route), within its own pace
                            ([media] subscription/ceiling/margin). It answers in one pass: per image the text it
                            carries and a caption in context, its value (faible / utile), one sentence for the series,
                            and the durable knowledge the images and the conversation together show.
  write                     each object's derived text (search, attachments, extraction read it like a transcript);
                            each piece of knowledge through correction.learn with its proof = the image messages and
                            the cited messages, `acquisition` « analyse multimodale », `objects` = the photos, and the
                            subject it is about (Monsieur, the sender, or a named person when the name is unambiguous).

Decision is not called per image: the code settles the evident cases and the album call judges value as part of
reading (« Si un modèle économique peut directement identifier le contenu et en extraire les connaissances utiles en
une seule opération, cela peut être préférable »). Rules given to the model: what a photo shows is dated to the photo;
a person is named only when the conversation says who it is (never from a face); no measurement is estimated from a
photo; a meme or a forwarded joke stays « faible » unless the conversation gives it a meaning (an aspiration, a taste,
a project). Credentials read on an image are masked (set_derived, llm.chat).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import logging
import re
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

from . import media, privacy, processing
from .db import connection

log = logging.getLogger("walter.media.albums")
VERSION = "media/v2-album"
PROCESSOR = "media.vision"
ALBUM_GAP = timedelta(hours=8)       # one conversation's photos this close → one album (whoever sent them)
ALBUM_MAX = 6
MAX_SIDE = 1280                       # images are reduced before leaving (tokens), never stored reduced
CONTEXT_BEFORE, CONTEXT_AFTER, CONTEXT_CHARS = 10, 6, 280
CUE = re.compile(r"(?i)\b(regarde|regardez|voici|voilà|voila|photo|photos|pic|pics|look|check|this is|here is|"
                 r"ma nouvelle|mon nouveau|ma new|my new|j'ai acheté|jai acheté|acheté|bought|reçu|livré|tenue|outfit|"
                 r"chez moi|appart|maison|vue|voyage|trip|vacances|holiday|concert|resto|restaurant|plat|cadeau|gift)\b")
NOISE_MIME = ("image/gif", "image/webp", "image/vnd.microsoft.icon", "image/x-icon")
PROMO = ("CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_UPDATES", "CATEGORY_FORUMS", "SPAM")
ENTERTAINMENT = re.compile(r"(?i)(instagram\.com/(reels?|p|tv)/|tiktok\.com/|youtube\.com/shorts/|youtu\.be/|"
                           r"facebook\.com/(reel|watch)|fb\.watch/|(x|twitter)\.com/\w+/status/)")
KINDS = ("fact", "preference", "goal", "commitment", "decision", "constraint")

PROMPT = """Tu lis des images pour la mémoire personnelle de Monsieur (Lucas). Elles ont été échangées dans une
conversation ; le contexte ci-dessous dit qui les a envoyées, à qui, quand, et ce qui s'est dit autour.

Ton but n'est pas de décrire chaque image, mais d'en tirer ce qui enrichit durablement sa mémoire : personnes,
possessions, lieux, activités, expériences, goûts, projets, apparence à une date, documents et informations pratiques.

Règles :
- Ne nomme une personne visible que si la conversation dit qui c'est ; sinon « une femme », « un homme »… Jamais
  d'identification par le visage.
- L'apparence vaut pour la date de la photo. N'estime aucune mesure (taille, poids, pointure, mensurations) à partir
  d'une image ; recopie seulement une mesure écrite sur l'image ou dite dans la conversation.
- Mème, sticker, blague transférée, publicité, capture sans rapport : valeur « faible », une légende courte, aucune
  connaissance — sauf si la conversation lui donne un sens (une envie, un goût, un projet, un souvenir).
- Codes, mots de passe, numéros de carte ou de compte lus sur une image : écris [masqué].
- Une connaissance = une phrase autonome (qui, quoi, quand), vraie d'après les images et les messages cités,
  durable et utile plus tard. Jamais une connaissance sur le simple fait d'envoyer, d'aimer ou de réagir à une
  image. Un avis temporaire (fermeture, promotion, livraison) n'en est une que s'il touche sa vie (rendez-vous,
  échéance, facture), avec sa date limite. Dis ce que montre l'image, pas ce que tu supposes ; une supposition
  explicite commence par « probablement ».
- Les messages autour sont déjà lus et mémorisés par ailleurs : ils servent à comprendre les images. N'en tire
  une connaissance que si une image y apporte quelque chose (ce qu'elle montre, ou le sens qu'elle donne au
  message) ; chaque connaissance cite au moins une image.
- Capture d'une conversation : ce qu'elle dit est attribué à qui le dit, avec sa date si elle est visible.
- Le propriétaire s'appelle « Monsieur » dans tes phrases.
- Une vidéo t'est donnée par trois images extraites (début, milieu, fin) sans le son : dis ce qu'elle montre et
  si c'est une vidéo personnelle (filmée par quelqu'un de la conversation) ou un contenu transféré (reel, extrait) ;
  "son_utile": true seulement si c'est une vidéo personnelle où la parole compte probablement.

Réponds en JSON strict :
{"images": [{"n": 1, "texte": "texte lisible tel quel, vide s'il n'y en a pas", "legende": "une ou deux phrases
factuelles, dans le contexte", "valeur": "faible|utile", "son_utile": false}],
 "ensemble": "une phrase si les images forment une même expérience, sinon vide",
 "connaissances": [{"enonce": "...", "type": "fact|preference|goal|commitment|decision|constraint",
   "concerne": "Monsieur | nom exact d'un participant | nom donné dans la conversation",
   "images": [1], "messages": [3]}]}
"""


# ───────────────────────────── selection and triage (no model) ─────────────────────────────
KINDS_OF = {"image": ("image", "screenshot"), "video": ("video",), "all": ("image", "screenshot", "video")}


def _rows(conn, *, only_pending: bool = True, object_ids: list[str] | None = None,
          thread: tuple[str, str] | None = None, kind: str = "image") -> list[dict]:
    from . import events as E
    return conn.execute(f"""
        select distinct on (o.id) o.id::text id, o.kind, o.mime, o.size_bytes, o.privacy_class,
               (o.meta->>'width')::int w, (o.meta->>'height')::int h,
               e.event_id::text ev, e.source, e.event_type et, e.thread_id, e.occurred_at,
               e.payload->'chat'->>'type' ct, coalesce(e.content, '') txt, e.payload->'labels' labels,
               e.payload->'attachments' att,
               coalesce(e.payload->>'sender_name', e.payload->>'from') sender_name,
               e.actor_identity_id::text actor, il.entity_id::text who
        from core.objects o
        join core.object_links l on l.object_id = o.id
        join core.events e on ({E.link_sql('e')})
        left join core.identity_links il on il.identity_id = e.actor_identity_id and il.status = 'confirmed'
        where o.kind = any(%(kinds)s) and o.purged_at is null
          {'and o.derived_at is null' if only_pending else ''}
          {'and o.id = any(%(ids)s::uuid[])' if object_ids else ''}
          {'and e.source = %(src)s and e.thread_id = %(th)s' if thread else ''}
        order by o.id, e.occurred_at""", {"ids": object_ids, "kinds": list(KINDS_OF[kind]), "src": (thread or ("", ""))[0],
                                         "th": (thread or ("", ""))[1]}).fetchall()


def _close(conn) -> set[str]:
    """People Memory already understands (a view of their own) and Monsieur's family."""
    from . import entities
    me = entities.owner_id(conn)
    ids = {r["id"] for r in conn.execute(
        """select substr(v.view_key, 8) id from views.view v join core.entities n on n.entity_id::text = substr(v.view_key, 8)
           where v.view_key like 'entity:%%' and v.status = 'active' and n.entity_type = 'person'""").fetchall()}
    if me:
        ids |= {r["id"] for r in conn.execute(
            """select case when subject_id::text = %s then object_id::text else subject_id::text end id
               from core.relationships where predicate = 'family_of' and %s in (subject_id::text, object_id::text)""",
            (me, me)).fetchall()}
    return ids


def _words(txt: str) -> str:
    """What the sender wrote besides links and markup."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>|https?://\S+", " ", txt or "")).strip()


def triage(r: dict, close: set[str]) -> tuple[str, str]:
    """(tier, why): noise | low | normal | priority. Deterministic, from metadata and the message only.
    `low` = forwarded entertainment (a GIF, a reel or short shared as a bare link): never read by the priority or
    normal runs, still catalogued and readable with `--tier all` (07/12/2026, Monsieur: « 72 % de vidéos
    prioritaires me paraît beaucoup … ne pas gaspiller des ressources pour analyser systématiquement les Reels
    humoristiques, memes et contenus de divertissement ordinaires »). On the 486 videos already read, these two
    signals were « faible » 173 times out of 193; a reel that comes with the sender's own words keeps the usual rules."""
    w, h, size = r.get("w") or 0, r.get("h") or 0, r.get("size_bytes") or 0
    att = [a for a in (r.get("att") or []) if isinstance(a, dict)]
    if any(a.get("isGif") or a.get("isSticker") for a in att):
        return "low", "GIF ou autocollant animé"
    if ENTERTAINMENT.search(r.get("txt") or "") and not _words(r.get("txt") or ""):
        return "low", "reel ou extrait transféré sans commentaire"
    if (r.get("mime") or "") in NOISE_MIME:
        return "noise", "animation ou autocollant"
    if w and h and w == h and w <= 512:
        return "noise", "autocollant (carré ≤ 512 px)"
    if size and size < 12_000:
        return "noise", "icône ou logo (< 12 Ko)"
    if r["source"] == "gmail" and any(x in (r.get("labels") or []) for x in PROMO):
        return "noise", "image d'un e-mail promotionnel ou automatique"
    if r["source"] == "gmail" and size < 40_000 and (r.get("mime") or "").endswith("png"):
        return "noise", "image intégrée d'un e-mail (signature, logo)"
    if (r.get("et") or "").endswith(".sent"):
        return "priority", "envoyée par Monsieur"
    if r.get("who") and r["who"] in close:
        return "priority", "personne proche ou déjà comprise"
    if CUE.search(r.get("txt") or ""):
        return "priority", "le message la désigne"
    if (r.get("mime") or "").endswith("png") and r["source"] != "gmail":
        return "priority", "capture d'écran (texte à lire)"
    return "normal", "conversation ordinaire"


def albums(rows: list[dict]) -> list[list[dict]]:
    """Photos of one conversation close in time → one album (at most ALBUM_MAX), whoever sent each: an exchange of
    photos is one moment, and one call reads it with its conversation once."""
    rows = sorted(rows, key=lambda r: (r["source"], r["thread_id"] or "", r["occurred_at"], r["id"]))
    out: list[list[dict]] = []
    for r in rows:
        last = out[-1][-1] if out else None
        if last and last["source"] == r["source"] and last["thread_id"] == r["thread_id"] and \
                r["occurred_at"] - last["occurred_at"] <= ALBUM_GAP and \
                len(out[-1]) < ALBUM_MAX:
            out[-1].append(r)
        else:
            out.append([r])
    return out


def plan(tier: str = "priority", kind: str = "image") -> dict:
    """What the next runs would do: counts by tier and reason, albums to read (no names, no texts)."""
    from collections import Counter
    with connection() as conn:
        rows, close = _rows(conn, kind=kind), _close(conn)
    tiers, why = Counter(), Counter()
    keep = []
    for r in rows:
        t, y = triage(r, close)
        tiers[t] += 1
        why[f"{t}: {y}"] += 1
        if _wanted(t, tier):
            keep.append(r)
    al = albums(keep)
    return {"pending_images": len(rows), "tiers": dict(tiers), "reasons": dict(why.most_common()),
            "selected": len(keep), "albums": len(al), "images_per_album": round(len(keep) / max(1, len(al)), 2)}


def _wanted(t: str, tier: str) -> bool:
    return {"priority": t == "priority", "normal": t in ("priority", "normal"), "low": t != "noise",
            "all": True}.get(tier, False)


# ───────────────────────────── one album, one call ─────────────────────────────
def vision_route() -> dict:
    """The Router's model for memory_extraction on the ChatGPT subscription only (exact model@provider: never a paid
    fallback), within the media pace of [media] (its own ceiling, its margin may run ahead of the linear pace: the
    history is a one-off read of a few million tokens). Otherwise quota.Waiting."""
    import subprocess
    from . import quota
    s = media.settings()
    sub = s.get("subscription", "openai-plus")
    g = quota.background({"subscription": sub, "ceiling": s.get("ceiling", 60), "margin": s.get("margin", -15)})
    if not g["ok"]:
        raise quota.Waiting({"reason": g.get("reason") or "abonnement au-delà du rythme des médias",
                             "until": (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()})
    d = json.loads(subprocess.run(["walter-router", "route", "memory_extraction"], capture_output=True, text=True,
                                  timeout=60).stdout or "{}")
    ex = next((e for e in d.get("execution") or [] if e.get("access") == "subscription"
               and e.get("provider") == "codex"), None)
    if not ex or not d.get("model_id"):
        raise quota.Waiting({"reason": "aucune route ChatGPT sur abonnement pour les médias",
                             "until": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()})
    return {"model": f"{d['model_id']}@codex", "reasoning_effort": s.get("effort", "low")}


def _image_part(path, mime: str | None) -> dict | None:
    from PIL import Image
    try:
        im = Image.open(path)
        im.seek(0)
        im = im.convert("RGB")
    except Exception:  # noqa: BLE001 - unreadable or unsupported (HEIC without plugin): the object stays pending
        return None
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=80)
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()}}


def _video_part(path, tmp: str) -> tuple[dict | None, float | None]:
    """A video → three frames (10 %, 50 %, 90 %) side by side in one image: what it shows, for the price of one image.
    Its sound is not read here (a later, paid transcription only for the videos worth it)."""
    import os
    import subprocess
    from PIL import Image
    try:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                                   capture_output=True, text=True, timeout=60).stdout.strip() or 0)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None, None
    frames = []
    for i, f in enumerate((0.1, 0.5, 0.9)):
        out = os.path.join(tmp, f"{os.path.basename(str(path))}.{i}.jpg")
        try:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, dur * f):.2f}", "-i", str(path), "-frames:v", "1",
                            "-vf", "scale=640:-2", out], capture_output=True, timeout=60)
            frames.append(Image.open(out).convert("RGB"))
        except Exception:  # noqa: BLE001 - a frame that cannot be read is left out
            continue
    if not frames:
        return None, dur
    h = max(f.height for f in frames)
    sheet = Image.new("RGB", (sum(f.width for f in frames), h), "black")
    x = 0
    for f in frames:
        sheet.paste(f, (x, 0))
        x += f.width
    sheet.thumbnail((MAX_SIDE * 2, MAX_SIDE))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=80)
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()}}, dur


def _context(conn, album: list[dict]) -> tuple[list[dict], str]:
    """The conversation around the album: numbered messages (M1…), who spoke, their words (bounded), cloud-safe only."""
    a, z = album[0]["occurred_at"], album[-1]["occurred_at"]
    ids = {r["ev"] for r in album}
    q = """select e.event_id::text ev, e.event_type et, e.occurred_at, coalesce(e.content, '') txt, e.privacy_class,
                  coalesce(n.canonical_name, e.payload->>'sender_name', e.payload->>'from') who
           from core.events e
           left join core.identity_links il on il.identity_id = e.actor_identity_id and il.status = 'confirmed'
           left join core.entities n on n.entity_id = il.entity_id
           where e.source = %s and e.thread_id = %s and e.occurred_at {op} %s and e.occurred_at {op2} %s
             and e.event_type in ('message.sent', 'message.received', 'email.sent', 'email.received')
           order by e.occurred_at {order} limit %s"""
    before = conn.execute(q.format(op=">=", op2="<", order="desc"),
                          (album[0]["source"], album[0]["thread_id"], a - timedelta(hours=6), a, CONTEXT_BEFORE)).fetchall()[::-1]
    after = conn.execute(q.format(op=">=", op2="<=", order="asc"),
                         (album[0]["source"], album[0]["thread_id"], a, z + timedelta(hours=2),
                          CONTEXT_AFTER + len(album))).fetchall()
    seen, msgs = set(), []
    for m in before + after:
        if m["ev"] in seen or not privacy.model_may_receive(m["privacy_class"] or "cloud_allowed"):
            continue
        seen.add(m["ev"])
        msgs.append(m)
    lines = []
    for i, m in enumerate(msgs, 1):
        who = "Monsieur" if m["et"].endswith(".sent") else (m["who"] or "l'interlocuteur")
        mark = " [contient une image de l'album]" if m["ev"] in ids else ""
        lines.append(f"M{i}. [{who} · {m['occurred_at']:%Y-%m-%d %H:%M}]{mark} {' '.join(m['txt'].split())[:CONTEXT_CHARS]}")
    return msgs, "\n".join(lines)


def _subject(conn, name: str, album: list[dict]) -> list[str] | None:
    from . import entities
    n = entities.norm(name or "")
    if not n:
        return None
    if n in ("monsieur", "lucas", "moi", "owner"):
        me = entities.owner_id(conn)
        return [me] if me else None
    for r in album:                     # a participant, by the name the album gave it
        if r.get("who") and entities.norm(r.get("sender") or "") == n:
            return [r["who"]]
    pid = entities.resolve_person(name)
    return [pid] if pid else None


def read_album(album: list[dict], *, route: dict | None = None, chat=None, dry: bool = False) -> dict:
    """One call for one album → derived texts + knowledge. Returns counts (no texts)."""
    from . import correction, llm, objects
    chat = chat or llm.chat
    cls = privacy.strictest(*(r["privacy_class"] or "cloud_allowed" for r in album))
    if not privacy.model_may_receive(cls):
        return {"status": "refused", "images": len(album)}
    route = route or vision_route()
    with connection() as conn:
        msgs, ctx = _context(conn, album)
        names = {r["who"]: r2["canonical_name"] for r in album if r.get("who") for r2 in [conn.execute(
            "select canonical_name from core.entities where entity_id = %s::uuid", (r["who"],)).fetchone()] if r2}
    for r in album:
        r["sender"] = "Monsieur" if r["et"].endswith(".sent") else names.get(r.get("who")) or r.get("sender_name") or "l'interlocuteur"
    parts, kept = [], []
    with tempfile.TemporaryDirectory(prefix="walter-album-", dir="/var/tmp") as d:
        for r in album:
            try:
                path = media._fetch(r["id"], d)
            except Exception as e:  # noqa: BLE001 - a missing file: the object stays pending, counted
                log.warning("album: %s not fetched: %s", r["id"], type(e).__name__)
                continue
            p, dur = (_video_part(path, d) if r["kind"] == "video" else (_image_part(path, r.get("mime")), None))
            if p:
                kept.append(r)
                what = (f"Vidéo {len(kept)} ({dur:.0f} s ; trois images extraites au début, au milieu et à la fin, de gauche à droite ; "
                        "le son n'est pas fourni)") if r["kind"] == "video" else f"Image {len(kept)}"
                parts += [{"type": "text", "text": f"{what} (envoyée par {r['sender']} le {r['occurred_at']:%Y-%m-%d %H:%M}) :"}, p]
    if not kept:
        return {"status": "unreadable", "images": len(album)}
    head = (f"Conversation : {'groupe' if album[0].get('ct') == 'group' else 'à deux'} ({album[0]['source']}). "
            f"Participants qui envoient ces images : {', '.join(dict.fromkeys(r['sender'] for r in kept))}.\n\n"
            f"Messages autour (M = numéro à citer) :\n{ctx or '(aucun message texte)'}")
    if dry:
        return {"status": "dry", "images": len(kept), "context_messages": len(msgs), "prompt_chars": len(head)}
    t = time.time()
    res = chat([{"role": "system", "content": PROMPT}, {"role": "user", "content": [{"type": "text", "text": head}, *parts]}],
               **route, processor=PROCESSOR, processor_version=VERSION, privacy_class=cls, budget="backfill",
               purpose=f"album {len(kept)} images", response_format={"type": "json_object"}, max_tokens=4000, timeout=300)
    processing.count(media.PROCESSOR, calls=1)
    try:
        data = json.loads(re.sub(r"^```(json)?|```$", "", (res.get("content") or "").strip()))
    except ValueError:
        raise RuntimeError("album answer is not JSON")
    album_id = hashlib.sha1("|".join(r["id"] for r in kept).encode()).hexdigest()[:12]
    ens = " ".join(str(data.get("ensemble") or "").split())
    out = {"status": "read", "images": len(kept), "derived": 0, "useful": 0, "knowledge": 0, "refused": 0,
           "seconds": round(time.time() - t, 1), "model": res.get("model"), "usage": res.get("usage")}
    by_n = {int(x.get("n")): x for x in data.get("images") or [] if isinstance(x, dict) and str(x.get("n", "")).isdigit()}
    for i, r in enumerate(kept, 1):
        x = by_n.get(i) or {}
        texte = " ".join(str(x.get("texte") or "").split())
        texte = "" if texte.strip("<>[]. ").lower() in ("", "vide", "aucun", "none") else texte
        leg = " ".join(str(x.get("legende") or "").split())
        val = "utile" if str(x.get("valeur") or "").lower().startswith("u") else "faible"
        text = "\n".join(s for s in (texte, leg, f"Série : {ens}" if ens and len(kept) > 1 else "") if s)
        dk = "caption" if r["kind"] == "video" else ("ocr" if texte else "caption")
        objects.set_derived(r["id"], text, dk, model=res.get("model"), processor=VERSION,
                            meta={"result": dk, "value": val, "album": album_id,
                                  **({"speech_worth": bool(x.get("son_utile"))} if r["kind"] == "video" else {}),
                                  "album_size": len(kept), "provider": res.get("provider")})
        out["derived"] += 1
        out["useful"] += val == "utile"
    ev_of = {i: r["ev"] for i, r in enumerate(kept, 1)}
    with connection() as conn:
        for k in data.get("connaissances") or []:
            if not isinstance(k, dict) or not str(k.get("enonce") or "").strip():
                continue
            imgs = [int(n) for n in k.get("images") or [] if str(n).isdigit() and int(n) in ev_of]
            if not imgs:              # the conversation alone is the extraction's business, already done
                out["refused"] += 1
                continue
            cited = [msgs[int(n) - 1]["ev"] for n in (str(m).lstrip("Mm") for m in k.get("messages") or [])
                     if n.isdigit() and 0 < int(n) <= len(msgs)]
            proof = list(dict.fromkeys([ev_of[n] for n in imgs] + cited)) or [kept[0]["ev"]]
            objs = [kept[n - 1]["id"] for n in imgs] or [r["id"] for r in kept]
            r = correction.learn(str(k["enonce"]), proof, kind=k.get("type") if k.get("type") in KINDS else "fact",
                                 caller="media.vision", note=f"analyse multimodale de l'album {album_id}",
                                 subjects=_subject(conn, str(k.get("concerne") or ""), kept),
                                 acquisition="analyse multimodale" + (" et conversation" if cited else ""), objects=objs)
            if r.get("status") == "recorded":
                out["knowledge"] += 1
            else:
                out["refused"] += 1
    return out


def derive_live(object_id: str) -> dict:
    """A new image (bus memory.object → media.derive): its album = the pending images of its conversation within
    ALBUM_GAP before it (the burst it arrived in, settle of the queue). Noise is left pending and accessible, never
    described; a `normal` image is read too when live (the present is cheap and it may matter); quota.Waiting
    parks the key until the media pace allows it."""
    with connection() as conn:
        me = _rows(conn, object_ids=[str(object_id)])
        if not me:
            return {"object_id": str(object_id), "status": "done"}
        r = me[0]
        close = _close(conn)
        tier, why = triage(r, close)
        if tier == "noise":
            return {"object_id": r["id"], "status": "skipped", "reason": why}
        near = [x for x in _rows(conn, thread=(r["source"], r["thread_id"]))
                and timedelta(0) <= r["occurred_at"] - x["occurred_at"] <= ALBUM_GAP and x["id"] != r["id"]
                and triage(x, close)[0] != "noise"] if r.get("thread_id") else []
    album = sorted(near, key=lambda x: x["occurred_at"])[-(ALBUM_MAX - 1):] + [r]
    out = read_album(album)
    return {"object_id": r["id"], **out, "status": "derived" if out.get("derived") else out.get("status")}


def run(tier: str = "priority", *, kind: str = "image", limit_albums: int = 20, workers: int = 2, dry: bool = False,
        newest_first: bool = True) -> dict:
    """Read the next albums of a tier (priority first; newest first: the present matters most). Stops on the media
    pace (quota.Waiting) or after 5 failures in a row; resumable (a derived object is never read again)."""
    from concurrent.futures import ThreadPoolExecutor
    from . import quota
    with connection() as conn:
        rows, close = _rows(conn, kind=kind), _close(conn)
    keep = [r for r in rows if _wanted(triage(r, close)[0], tier)]
    prio = {r["id"]: triage(r, close)[0] == "priority" for r in keep}
    al = albums(keep)
    al.sort(key=lambda a: (not any(prio[r["id"]] for r in a), -a[-1]["occurred_at"].timestamp() if newest_first
                           else a[0]["occurred_at"].timestamp()))
    al = al[:limit_albums]
    tot = {"albums": 0, "images": 0, "derived": 0, "useful": 0, "knowledge": 0, "refused": 0, "errors": 0,
           "stopped": None, "tier": tier, "left_albums": max(0, len(albums(keep)) - limit_albums)}
    if dry:
        return {**tot, "planned_albums": len(al), "planned_images": sum(map(len, al))}
    try:
        route = vision_route()
    except quota.Waiting as w:
        return {**tot, "stopped": "waiting", "why": w.args[0] if w.args else None}
    fails = 0

    def one(a):
        try:
            return read_album(a, route=route)
        except quota.Waiting as w:
            return {"status": "waiting", "why": w.args[0] if w.args else None}
        except Exception as e:  # noqa: BLE001 - counted; the objects stay pending and are read by a later run
            log.warning("album failed: %s", f"{type(e).__name__}: {e}"[:200])
            return {"status": "error", "error": type(e).__name__}

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for i in range(0, len(al), max(1, workers)):
            for r in ex.map(one, al[i:i + workers]):
                if r.get("status") == "waiting":
                    tot["stopped"] = "waiting"
                elif r.get("status") == "error":
                    tot["errors"] += 1
                    fails += 1
                else:
                    fails = 0
                    tot["albums"] += 1
                    for k in ("images", "derived", "useful", "knowledge", "refused"):
                        tot[k] += int(r.get(k) or 0)
            if tot["stopped"] or fails >= 5:
                tot["stopped"] = tot["stopped"] or "errors"
                break
            try:
                route = vision_route()           # the pace is checked again between groups
            except quota.Waiting as w:
                tot["stopped"], tot["why"] = "waiting", w.args[0] if w.args else None
                break
    return tot


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="walter-memory media-albums", description="media assimilation by album")
    sub = p.add_subparsers(dest="action", required=True)
    pl = sub.add_parser("plan", help="tiers and albums (counts only, no model)")
    pl.add_argument("--tier", default="priority", choices=["priority", "normal", "low", "all"])
    pl.add_argument("--kind", default="image", choices=list(KINDS_OF))
    r = sub.add_parser("run", help="read the next albums")
    r.add_argument("--tier", default="priority", choices=["priority", "normal", "low", "all"])
    r.add_argument("--kind", default="image", choices=list(KINDS_OF))
    r.add_argument("--albums", type=int, default=20); r.add_argument("--workers", type=int, default=2)
    r.add_argument("--dry", action="store_true"); r.add_argument("--oldest-first", action="store_true")
    a = p.parse_args(argv)
    out = plan(a.tier, a.kind) if a.action == "plan" else run(a.tier, kind=a.kind, limit_albums=a.albums, workers=a.workers, dry=a.dry,
                                                       newest_first=not a.oldest_first)
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main(sys.argv[1:]))
