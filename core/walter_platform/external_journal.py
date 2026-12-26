"""Walter Dot audit: keep the owner-visible payload; remove credentials at the source."""
import json
import re
from urllib.parse import urlsplit, urlunsplit

KEY = re.compile(r"[^a-z0-9]+")
# Some containers (headers, auth, credentials, env) can contain opaque credentials under arbitrary names.
SECRET_KEYS = frozenset((
    "authorization", "proxyauthorization", "authorizations", "headers", "cookie", "cookies", "setcookie",
    "password", "passwd", "passphrase", "apikey", "apikeys", "accesstoken", "refreshtoken", "idtoken",
    "token", "privatekey", "sshprivatekey", "clientsecret", "credential", "credentials", "login", "apisecret",
    "secret", "secretkey", "sessiontoken", "otp", "cvv", "auth", "environment", "env", "commandline",
    "iban", "bankaccount", "chainofthought", "privatereasoning", "reasoningcontent", "internalreasoning",
    "systemprompt", "developerprompt", "rawreasoning",
))
SECRET_SUFFIXES = ("password", "accesstoken", "apikey", "privatekey", "clientsecret", "chainofthought",
                   "refreshtoken", "sessiontoken", "authorization")
MASK = "«secret»"
URLS = re.compile(r"""https?://[^\s"'<>]+""", re.I)
URL_SECRETS = re.compile(
    r"([?&#](?:access_?token|refresh_?token|token|api_?key|key|sig|signature|code|session|jwt|password|"
    r"x-amz-credential|x-amz-security-token|x-amz-signature)=)[^&#\s]+", re.I,
)


def clean_url(match):
    raw = match.group(0)
    try:
        p = urlsplit(raw)
        if p.username is not None or p.password is not None:
            raw = urlunsplit((p.scheme, p.netloc.split("@")[-1], p.path, p.query, p.fragment))
    except ValueError:
        # Only the native mask applies to malformed noncredential URLs. If it has userinfo, fail closed.
        if "@" in raw.split("/", 3)[2]:
            return "[redacted-url]"
    return URL_SECRETS.sub(lambda m: m.group(1) + MASK, raw)


def clean_string(value):
    from walter_memory import privacy
    text = URLS.sub(clean_url, value.replace("\x00", ""))
    return privacy.mask_secrets(text) or ""


def secret_key(key):
    norm = KEY.sub("", key.lower())
    return norm in SECRET_KEYS or norm.endswith(SECRET_SUFFIXES)


def clean(value, *, depth=0):
    if depth > 15:
        return "[nesting omitted]"
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            k = str(k)
            safe_key = clean_string(k)
            out[safe_key] = MASK if secret_key(k) else clean(v, depth=depth + 1)
        return out
    if isinstance(value, list):
        return [clean(v, depth=depth + 1) for v in value]
    if isinstance(value, str):
        # Some native MCP tools return JSON text rather than a structured response. Sanitise known keys here,
        # too, including short credentials which the native free-text mask deliberately won't guess.
        if value.lstrip().startswith(("{", "[")):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, (dict, list)):
                    safe = clean(parsed, depth=depth + 1)
                    if safe != parsed:
                        return json.dumps(safe, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            except (ValueError, RecursionError):
                pass
        return clean_string(value)
    if value is None or type(value) in (bool, int, float):
        return value
    return "[unsupported value]"


def payload(value):
    # The door checks the wire frame before dispatch/after response. No second, audit-only truncation.
    # Keep the body in Writer.text (masked/classified), never in unclassified structured metadata.
    return json.dumps(clean(value), ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def display(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("invalid visible text")
    return clean_string(value)
