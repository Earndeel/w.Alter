"""Sanitise external payloads before they can reach any native log record."""
from urllib.parse import urlsplit,urlunsplit
import json
import re

KEY=re.compile(r"[^a-z0-9]+")
SECRET_KEYS=frozenset(("authorization","proxyauthorization","authorizations","headers","cookie","cookies","setcookie",
                       "password","passwd","passphrase","apikey","apikeys","accesstoken","refreshtoken","idtoken","token",
                       "privatekey","sshprivatekey","clientsecret","credential","credentials","login","username","apisecret",
                       "secret","secretkey","sessiontoken","otp","cvv","auth","environment","env","commandline",
                       "chainofthought","privatereasoning","reasoningcontent","internalreasoning","systemprompt",
                       "developerprompt","rawreasoning"))
IDENT_KEYS=frozenset(("email","emails","phone","phones","handles","handle","account","sourceaccount","contactemail",
                      "contactphone","iban","bankaccount"))
MAX_VISIBLE=12_000
MAX_TEXT=512_000
MARKERS=re.compile(r"AGENTS[.]md|(?:system|developer)\s+prompt|chain[ -]of[ -]thought|BEGIN .* PRIVATE KEY",re.I)
URLS=re.compile(r'''https?://[^\s"'<>]+''',re.I)

def clean_url(match):
    raw=match.group(0)
    try:
        p=urlsplit(raw)
        if p.username is not None or p.password is not None or p.query or p.fragment:
            # Query args/fragment are not needed to retain a source URL's origin/path.
            return urlunsplit((p.scheme,p.netloc.split("@")[-1],p.path,"",""))
    except ValueError:
        return "[redacted-url]"
    return raw

def clean_string(value,*,identifiers=False):
    from walter_memory import logs,privacy
    text=logs.mask(privacy.mask_secrets(value.replace("\x00",""))) or ""
    if identifiers:
        if MARKERS.search(text):
            return "[protected-text]"
        text=URLS.sub(clean_url,text)
        text,_=privacy.redact(text)
    return text

def clean(value,*,identifiers=False,depth=0):
    if depth>15:
        return "[nesting omitted]"
    if isinstance(value,dict):
        out={}
        for k,v in value.items():
            k=str(k); norm=KEY.sub("",k.lower())
            if (norm in SECRET_KEYS or any(norm.endswith(x) for x in
                ("password","accesstoken","apikey","privatekey","clientsecret","chainofthought")) or
                (identifiers and norm in IDENT_KEYS)):
                out[k if k.isascii() and len(k)<90 else "[redacted-key]"]="[redacted]"
            else:
                out[clean_string(k,identifiers=identifiers)]=clean(v,identifiers=identifiers,depth=depth+1)
        return out
    if isinstance(value,list):
        return [clean(v,identifiers=identifiers,depth=depth+1) for v in value]
    if isinstance(value,str):
        return clean_string(value,identifiers=identifiers)
    if value is None or type(value) in (bool,int,float):
        return value
    return "[unsupported value]"

def payload(value):
    text=json.dumps(clean(value,identifiers=True),ensure_ascii=False,separators=(",",":"),allow_nan=False)
    if len(text.encode())>MAX_TEXT:
        return json.dumps({"body_mode":"bounded_omitted","chars":len(text)})
    return text

def display(value):
    if not isinstance(value,str) or not value.strip() or len(value)>MAX_VISIBLE:
        raise ValueError("invalid visible text")
    return clean_string(value,identifiers=True)
