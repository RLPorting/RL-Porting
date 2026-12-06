"""Blender de travail de RL Porting (2026-12-05) : lancé par l'appli (service_blender.py) avec
    blender -b --factory-startup --python travailleur_blender.py -- <port> <jeton>
il reste ouvert tant que l'appli l'est et exécute les scripts de construction l'un après l'autre, au lieu d'un Blender neuf par objet
(2,5 s de démarrage + numpy + compilation des scripts à chaque fois).
Chaque tâche tourne comme dans un Blender neuf : état « usine » (read_factory_settings), sys.argv / variables d'environnement / dossier
courant de la tâche, sortie captée ; ensuite tout est remis à zéro (fichiers relâchés avant le ménage, modules des outils oubliés).
L'appli fermée (connexion coupée), il se ferme tout seul."""
import bpy, sys, os, io, json, socket, struct, traceback, builtins

PORT, JETON = int(sys.argv[sys.argv.index("--") + 1]), sys.argv[sys.argv.index("--") + 2]
OUTILS = os.path.normcase(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))       # dossier « outils » : ses modules sont oubliés après chaque tâche


def envoyer(s, obj):
    d = json.dumps(obj, ensure_ascii=False).encode("utf-8"); s.sendall(struct.pack(">I", len(d)) + d)


def recevoir(s):
    def lire(n):
        b = b""
        while len(b) < n:
            x = s.recv(n - len(b))
            if not x: raise ConnectionError("appli fermée")
            b += x
        return b
    return json.loads(lire(struct.unpack(">I", lire(4))[0]).decode("utf-8"))


# exec(chaîne) des scripts (rl_voiture_auto.py, rig…) : la compilation est gardée en mémoire d'une tâche à l'autre (même code, même résultat)
_EXEC, _COMPILES = builtins.exec, {}
def _exec_garde(src, g=None, l=None, /, *a, **k):
    if isinstance(src, str):
        code = _COMPILES.get(src)
        if code is None:
            if len(_COMPILES) > 64: _COMPILES.clear()
            code = _COMPILES[src] = compile(src, "<string>", "exec")
        src = code
    if g is None:                                          # exec(x) sans dictionnaire : celui de l'appelant, comme le vrai exec
        f = sys._getframe(1); g = f.f_globals
        if l is None: l = dict(f.f_locals) if f.f_code.co_flags & 0x1 else f.f_locals          # dans une fonction : une copie ; au niveau module : le même dict
    return _EXEC(src, g, g if l is None else l, *a, **k)


def executer(t):
    """t = {script, args, blend?, env, cwd?} -> {code, stdout, stderr}"""
    env0, argv0, path0, cwd0 = dict(os.environ), list(sys.argv), list(sys.path), os.getcwd()
    mods0 = set(sys.modules)
    out, err = io.StringIO(), io.StringIO(); so, se = sys.stdout, sys.stderr
    code = 0
    try:
        for k in [k for k in os.environ if k not in t["env"]]: del os.environ[k]
        os.environ.update(t["env"])
        if t.get("cwd"): os.chdir(t["cwd"])
        sys.argv = [bpy.app.binary_path, "-b", "--factory-startup"] + ([t["blend"]] if t.get("blend") else []) + ["--python", t["script"], "--"] + list(t["args"])
        sys.stdout, sys.stderr = out, err
        if t.get("blend"): bpy.ops.wm.open_mainfile(filepath=t["blend"])
        g = {"__name__": "__main__", "__file__": t["script"], "__builtins__": builtins}
        builtins.exec = _exec_garde
        try:
            _EXEC(compile(open(t["script"], encoding="utf-8").read(), t["script"], "exec"), g)
        finally:
            builtins.exec = _EXEC
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        if not isinstance(e.code, (int, type(None))): print(e.code, file=err)
    except BaseException:
        traceback.print_exc(file=err)                      # comme Blender lancé avec --python : la trace s'affiche, code de sortie 0
    finally:
        sys.stdout, sys.stderr = so, se
        for k in [k for k in os.environ if k not in env0]: del os.environ[k]
        os.environ.update(env0); sys.argv = argv0; sys.path[:] = path0
        try: os.chdir(cwd0)
        except OSError: pass
        for m in set(sys.modules) - mods0:                 # modules des outils (png_rapide, rl_calcul, inspecter_upk…) : relus à la tâche suivante
            f = getattr(sys.modules.get(m), "__file__", None) or ""
            if os.path.normcase(os.path.abspath(f)).startswith(OUTILS): sys.modules.pop(m, None)
        try: bpy.ops.wm.read_factory_settings()           # tout est libéré : plus aucun fichier tenu ouvert, état neuf pour la suivante
        except Exception as e: print("remise à zéro : %s" % e, file=err); code = code or 70
    return {"code": code, "stdout": out.getvalue(), "stderr": err.getvalue()}


def main():
    try:
        import numpy                                       # chargés une fois pour toutes (0,3 s chacun dans un Blender neuf)
        import OpenImageIO
    except Exception:
        pass
    s = socket.create_connection(("127.0.0.1", PORT))
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    envoyer(s, {"role": "blender", "jeton": JETON, "pid": os.getpid()})
    while True:
        try: t = recevoir(s)
        except (ConnectionError, OSError): break
        if t.get("fin"): break
        envoyer(s, executer(t))
    os._exit(0)                                            # pas d'enregistrement de préférences ni de nettoyage lent à la fermeture


main()
