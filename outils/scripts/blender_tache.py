"""Construction Blender par un Blender de travail déjà ouvert par l'appli (service_blender.py, 2026-12-05), sinon par un Blender neuf comme avant.
    run([blender, "-b", "--factory-startup", (fichier.blend,) "--python", script, "--", args...], env=None, timeout=None, creationflags=0)
    -> subprocess.CompletedProcess (stdout / stderr en texte), comme subprocess.run(..., capture_output=True, text=True).
Adresse du service : variable RL_BLENDER_SERVICE (« port:jeton »), donnée par l'appli à ses scripts."""
import os, socket, json, struct, subprocess


def _envoyer(s, obj):
    d = json.dumps(obj, ensure_ascii=False).encode("utf-8"); s.sendall(struct.pack(">I", len(d)) + d)


def _recevoir(s):
    def lire(n):
        b = b""
        while len(b) < n:
            x = s.recv(n - len(b))
            if not x: raise ConnectionError("service fermé")
            b += x
        return b
    return json.loads(lire(struct.unpack(">I", lire(4))[0]).decode("utf-8"))


def _decouper(cmd):
    """-> (fichier .blend ou None, script, arguments) pour la forme connue, sinon None (lancée telle quelle)"""
    c = [str(x) for x in cmd]
    if len(c) < 6 or c[1:3] != ["-b", "--factory-startup"]: return None
    i, blend = 3, None
    if c[i] != "--python": blend, i = c[i], i + 1
    if len(c) < i + 3 or c[i] != "--python" or c[i + 2] != "--": return None
    return blend, c[i + 1], c[i + 3:]


def _par_service(adr, d, env, timeout, cwd, cmd):
    try:
        port, jeton = adr.split(":", 1)
        s = socket.create_connection(("127.0.0.1", int(port)), timeout=5)
    except (OSError, ValueError):
        return None
    try:
        s.settimeout(None)
        _envoyer(s, {"role": "tache", "jeton": jeton, "blend": d[0], "script": d[1], "args": d[2],
                     "env": dict(os.environ if env is None else env), "cwd": cwd or os.getcwd(), "delai": timeout})
        r = _recevoir(s)
    except (OSError, ValueError):
        return None
    finally:
        s.close()
    if r.get("delai"): raise subprocess.TimeoutExpired(cmd, timeout)
    if "code" not in r: return None                       # tous occupés / Blender planté : Blender neuf
    return subprocess.CompletedProcess(cmd, r["code"], r["stdout"], r["stderr"])


def run(cmd, env=None, timeout=None, creationflags=0, cwd=None):
    adr = (os.environ if env is None else env).get("RL_BLENDER_SERVICE")
    d = _decouper(cmd) if adr else None
    if d:
        r = _par_service(adr, d, env, timeout, cwd, cmd)
        if r is not None: return r
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=timeout, creationflags=creationflags, cwd=cwd)
