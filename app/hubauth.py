# Sign-in with the hub's own account, for SMHUB apps built on http.server. Python stdlib only.
#
# The app's page and API need a sign-in whenever the hub itself asks for one (Settings > security on
# the hub). Credentials are checked by the hub's own backend on 127.0.0.1:8000 (smhub-services 2.x:
# POST /api/v2/session, 1.x: POST /api/v1/login/access-token); this module never sees a password hash.
# When the hub is open (no sign-in), the app is open too and its page says so.
#
# Use: at the top of do_GET / do_POST:   if hubauth.guard(self): return
import hashlib, http.client, json, os, secrets, threading, time
from urllib.parse import urlencode

HUB_HOST = os.environ.get("HUBAUTH_HOST", "127.0.0.1")
HUB_PORT = int(os.environ.get("HUBAUTH_PORT", "8000"))
APP_NAME = os.environ.get("HUBAUTH_APP", "app")
APP_TITLE = os.environ.get("HUBAUTH_TITLE", APP_NAME)
SESSION_DAYS = 7
OPEN_CACHE_S = 30
MAX_FAILS, FAIL_WINDOW_S, BLOCK_S = 5, 600, 300

_sessions = {}          # sha256(token) -> {"user", "exp"}
_fails = {}             # client ip -> [timestamps]
_lock = threading.Lock()
_check_lock = threading.Lock()   # one password check at a time, as the hub does
_open_cache = {"t": 0.0, "open": False}
COOKIE = "%s_session" % APP_NAME.replace("-", "_")


def configure(name, title):
    """The app's package name (for the cookie) and the title of the sign-in page."""
    global APP_NAME, APP_TITLE, COOKIE
    APP_NAME, APP_TITLE = name, title
    COOKIE = "%s_session" % name.replace("-", "_")


# ---------------------------------------------------------------- the hub's backend

def _hub(method, path, body=None, headers=None, timeout=10):
    """-> (status, headers, body bytes); status 0 when the backend cannot be reached."""
    try:
        c = http.client.HTTPConnection(HUB_HOST, HUB_PORT, timeout=timeout)
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        data = r.read()
        st, hd = r.status, r.getheaders()
        c.close()
        return st, hd, data
    except (OSError, http.client.HTTPException):
        return 0, [], b""


def hub_is_open():
    """True when the hub does not ask for a sign-in. Unknown (backend down) counts as closed."""
    now = time.time()
    if now - _open_cache["t"] < OPEN_CACHE_S:
        return _open_cache["open"]
    st, _, _ = _hub("GET", "/api/v2/session")          # 2.x: 200 when signed in or open, 401 otherwise
    if st in (200, 401):
        is_open = st == 200
    else:
        st, _, data = _hub("GET", "/api/v1/login/security-status")   # 1.x
        try:
            is_open = st == 200 and not json.loads(data or b"{}").get("enabled")
        except ValueError:
            is_open = False
    _open_cache.update(t=now, open=is_open)
    return is_open


def check_password(user, password):
    """-> "ok", "wrong" or "unreachable"."""
    with _check_lock:
        st, hd, _ = _hub("POST", "/api/v2/session", json.dumps({"username": user, "password": password}),
                         {"Content-Type": "application/json"})
        if st == 200:
            # do not leave a hub session behind
            cookie = "; ".join(v.split(";")[0] for k, v in hd if k.lower() == "set-cookie")
            if cookie:
                _hub("DELETE", "/api/v2/session", headers={"Cookie": cookie})
            return "ok"
        if st in (400, 401, 403, 422, 429):
            return "wrong"
        st, _, _ = _hub("POST", "/api/v1/login/access-token", urlencode({"username": user, "password": password}),
                        {"Content-Type": "application/x-www-form-urlencoded"})
        if st == 200:
            return "ok"
        if st in (400, 401, 403, 422):
            return "wrong"
        return "unreachable"


# ---------------------------------------------------------------- sessions

def _h(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _cookie_token(handler):
    for part in (handler.headers.get("Cookie") or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == COOKIE:
            return v
    return None


def session_user(handler):
    tok = _cookie_token(handler)
    if not tok:
        return None
    with _lock:
        s = _sessions.get(_h(tok))
        if s and s["exp"] > time.time():
            return s["user"]
        _sessions.pop(_h(tok), None)
    return None


def _client(handler):
    return handler.client_address[0] if handler.client_address else "?"


def _blocked(ip):
    now = time.time()
    with _lock:
        ts = [t for t in _fails.get(ip, []) if now - t < FAIL_WINDOW_S]
        _fails[ip] = ts
        return len(ts) >= MAX_FAILS and now - ts[-1] < BLOCK_S


def _send(handler, code, body, ctype="application/json", cookie=None):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    handler.send_response(code)
    handler.send_header("Content-Type", ctype)
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(data)))
    if cookie is not None:
        handler.send_header("Set-Cookie", cookie)
    handler.end_headers()
    handler.wfile.write(data)


def _login(handler):
    ip = _client(handler)
    if _blocked(ip):
        return _send(handler, 429, {"error": "auth_blocked"})
    try:
        n = int(handler.headers.get("Content-Length") or 0)
        body = json.loads(handler.rfile.read(min(n, 4096)) or b"{}")
        user, password = str(body.get("username", ""))[:200], str(body.get("password", ""))[:200]
    except (ValueError, TypeError):
        return _send(handler, 400, {"error": "auth_wrong"})
    res = check_password(user, password) if user and password else "wrong"
    if res == "unreachable":
        return _send(handler, 503, {"error": "auth_unreachable"})
    if res != "ok":
        with _lock:
            _fails.setdefault(ip, []).append(time.time())
        time.sleep(1)
        return _send(handler, 401, {"error": "auth_wrong"})
    with _lock:
        _fails.pop(ip, None)
        now = time.time()
        for k in [k for k, s in _sessions.items() if s["exp"] <= now]:
            del _sessions[k]
        tok = secrets.token_urlsafe(32)
        _sessions[_h(tok)] = {"user": user, "exp": now + SESSION_DAYS * 86400}
    cookie = "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Strict" % (COOKIE, tok, SESSION_DAYS * 86400)
    _send(handler, 200, {"ok": True}, cookie=cookie)


def _logout(handler):
    tok = _cookie_token(handler)
    if tok:
        with _lock:
            _sessions.pop(_h(tok), None)
    _send(handler, 200, {"ok": True}, cookie="%s=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict" % COOKIE)


def guard(handler):
    """Call first in do_GET/do_POST. Returns True when the request was answered here."""
    path = handler.path.split("?")[0]
    method = handler.command
    if path == "/api/auth/login" and method == "POST":
        _login(handler)
        return True
    if path == "/api/auth/logout" and method == "POST":
        _logout(handler)
        return True
    if path == "/api/auth/state" and method == "GET":
        is_open = hub_is_open()
        _send(handler, 200, {"open": is_open, "user": None if is_open else session_user(handler)})
        return True
    if path == "/auth.js" and method == "GET":
        _send(handler, 200, AUTH_JS.encode(), "text/javascript; charset=utf-8")
        return True
    if hub_is_open() or session_user(handler):
        return False
    if method == "GET" and path in ("/", "/index.html"):
        _send(handler, 200, LOGIN_HTML.replace("{{TITLE}}", _esc(APP_TITLE)).encode(), "text/html; charset=utf-8")
    else:
        _send(handler, 401, {"error": "auth_required"})
    return True


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


# ---------------------------------------------------------------- page parts

LOGIN_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{TITLE}}</title>
<style>
:root{--bg:#f5f6f8;--card:#fff;--fg:#1d2330;--mut:#6b7385;--line:#e3e6ec;--acc:#2f6fdf;--bad:#d9534f}
@media (prefers-color-scheme:dark){:root{--bg:#1e1f22;--card:#27282c;--fg:#e8eaed;--mut:#9aa0ab;--line:#3a3c42;--acc:#5b8ff0}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;display:flex;min-height:100vh;align-items:center;justify-content:center;padding:16px}
form{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:22px;width:100%;max-width:360px}
h1{font-size:18px;margin:0 0 4px}
p{color:var(--mut);margin:0 0 14px;font-size:13px}
label{display:block;font-size:12px;color:var(--mut);margin:10px 0 3px}
input{width:100%;background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:9px 10px;font:inherit}
button{margin-top:16px;width:100%;background:var(--acc);color:#fff;border:0;border-radius:8px;padding:10px;font-size:14px;cursor:pointer}
button:disabled{opacity:.6}
.err{color:var(--bad);font-size:13px;margin-top:10px;min-height:1em}
</style>
</head>
<body>
<form id="f">
  <h1>{{TITLE}}</h1>
  <p id="sub"></p>
  <label for="u" id="lu"></label><input id="u" autocomplete="username" required>
  <label for="p" id="lp"></label><input id="p" type="password" autocomplete="current-password" required>
  <button id="b"></button>
  <div class="err" id="e"></div>
</form>
<script>
const es = (navigator.language || '').toLowerCase().startsWith('es');
const T = es ? {sub: 'Inicia sesión con la cuenta del hub (la misma que en su panel).', u: 'Usuario (email)', p: 'Contraseña', b: 'Entrar',
    auth_wrong: 'Usuario o contraseña incorrectos.', auth_blocked: 'Demasiados intentos. Espera unos minutos.', auth_unreachable: 'El hub no responde. Inténtalo en unos segundos.'}
  : {sub: "Sign in with the hub's account (the same as in its panel).", u: 'User (email)', p: 'Password', b: 'Sign in',
    auth_wrong: 'Wrong user or password.', auth_blocked: 'Too many attempts. Wait a few minutes.', auth_unreachable: 'The hub does not answer. Try again in a few seconds.'};
document.documentElement.lang = es ? 'es' : 'en';
for (const k of ['sub', 'u', 'p', 'b']) document.getElementById(k === 'u' ? 'lu' : k === 'p' ? 'lp' : k).textContent = T[k];
document.getElementById('f').onsubmit = async ev => {
  ev.preventDefault(); const b = document.getElementById('b'), e = document.getElementById('e'); b.disabled = true; e.textContent = '';
  try {
    const r = await fetch('api/auth/login', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({username: document.getElementById('u').value.trim(), password: document.getElementById('p').value})});
    if (r.ok) { location.reload(); return; }
    const j = await r.json().catch(() => ({})); e.textContent = T[j.error] || T.auth_wrong;
  } catch (x) { e.textContent = T.auth_unreachable; }
  b.disabled = false;
};
</script>
</body>
</html>
"""

# Loaded by the app's page (<script src="auth.js"></script>): reloads the page when the session ends,
# shows a "Sign out" link, and says so when the hub (and so the app) is open to everyone on the network.
AUTH_JS = r"""(function () {
  const es = (navigator.language || '').toLowerCase().startsWith('es');
  const T = es ? {out: 'Cerrar sesión', open: 'El hub no pide inicio de sesión, así que esta app tampoco: cualquiera en tu red puede usarla. Actívalo en los ajustes de seguridad del hub.'}
    : {out: 'Sign out', open: 'The hub does not ask for a sign-in, so neither does this app: anyone on your network can use it. Turn it on in the hub\'s security settings.'};
  const f = window.fetch.bind(window);
  window.fetch = async function () { const r = await f.apply(null, arguments); if (r.status === 401) location.reload(); return r; };
  f('api/auth/state').then(r => r.json()).then(s => {
    const box = document.createElement('div');
    box.style.cssText = 'max-width:1100px;margin:0 auto;padding:8px 16px 0;font:12.5px/1.4 system-ui,sans-serif;display:flex;justify-content:flex-end;gap:12px;align-items:center;color:#8a8f9c';
    if (s.open) {
      const w = document.createElement('div'); w.textContent = T.open;
      w.style.cssText = 'flex:1;padding:8px 12px;border:1px solid #c98a00;border-radius:8px;background:rgba(201,138,0,.1)';
      box.appendChild(w);
    } else if (s.user) {
      const u = document.createElement('span'); u.textContent = s.user; box.appendChild(u);
      const a = document.createElement('a'); a.href = '#'; a.textContent = T.out; a.style.color = 'inherit';
      a.onclick = ev => { ev.preventDefault(); f('api/auth/logout', {method: 'POST'}).then(() => location.reload()); };
      box.appendChild(a);
    } else return;
    document.body.insertBefore(box, document.body.firstChild);
  }).catch(() => {});
})();
"""
