"""Blender de travail gardés ouverts tant que l'appli l'est (2026-12-05, demandé : « laisse-le ouvert le temps que l'appli est ouverte »).
L'appli lance N Blender en arrière-plan (outils\\scripts\\travailleur_blender.py : N = nombre de Blender en parallèle + 1, 1 en mode jeu ; fixé par app.py) ;
les scripts de lot (lote.py, extraire_objet.py…) leur confient leurs constructions par blender_tache.py au lieu de démarrer un Blender neuf.
Tous occupés, absents ou en panne : le script lance un Blender neuf comme avant. Rien n'est écrit sur le disque.
Les Blender de travail sont liés à l'appli (objet « job » Windows + connexion) : l'appli fermée, ils se ferment."""
import os, socket, threading, subprocess, json, struct, secrets, ctypes

BELOW, SANS_FENETRE = 0x00004000, 0x08000000


def envoyer(s, obj):
    d = json.dumps(obj, ensure_ascii=False).encode("utf-8"); s.sendall(struct.pack(">I", len(d)) + d)


def recevoir(s):
    def lire(n):
        b = b""
        while len(b) < n:
            x = s.recv(n - len(b))
            if not x: raise ConnectionError("connexion fermée")
            b += x
        return b
    return json.loads(lire(struct.unpack(">I", lire(4))[0]).decode("utf-8"))


def _job_windows():
    """objet « job » Windows : ses processus meurent avec l'appli, même si elle est tuée"""
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = ctypes.c_void_p
        k32.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        k32.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        class Base(ctypes.Structure):
            _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", ctypes.c_uint32), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                        ("e", ctypes.c_uint32), ("f", ctypes.c_size_t), ("g", ctypes.c_uint32), ("h", ctypes.c_uint32)]
        class Etendu(ctypes.Structure):
            _fields_ = [("base", Base), ("io", ctypes.c_uint64 * 6), ("i", ctypes.c_size_t), ("j", ctypes.c_size_t), ("k", ctypes.c_size_t), ("l", ctypes.c_size_t)]
        job = k32.CreateJobObjectW(None, None)
        info = Etendu(); info.base.LimitFlags = 0x2000                       # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not job or not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)): return None, None
        return k32, job
    except Exception:
        return None, None


class Service:
    def __init__(self, blender, travailleur, env, combien):
        """blender, travailleur = fonctions -> chemins ; env = fonction -> variables pour Blender ; combien = fonction -> nombre voulu"""
        self.blender, self.travailleur, self.env, self.combien = blender, travailleur, env, combien
        self.jeton = secrets.token_hex(16)
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.bind(("127.0.0.1", 0)); self.srv.listen(32); self.port = self.srv.getsockname()[1]
        self.verrou = threading.Lock()
        self.procs = {}          # pid -> Popen (lancés, connectés ou non)
        self.libres = []         # [(pid, connexion)] prêts
        self.occupes = {}        # pid -> connexion
        self.k32, self.job = _job_windows()
        self.verrou_ajuster = threading.Lock()
        self.connus = set()      # pid des Blender qui se sont annoncés au moins une fois
        self.echecs = 0          # Blender morts sans s'être annoncés : à 3, on n'en relance plus (scripts en repli sur un Blender neuf)

    def adresse(self):
        return "%d:%s" % (self.port, self.jeton)

    def demarrer(self):
        threading.Thread(target=self._accepter, daemon=True).start()
        self.ajuster()

    # ---------------------------------------------------------------- nombre de Blender de travail
    def ajuster(self):
        """lance ou ferme des Blender pour en avoir combien() (appelé au démarrage, aux réglages, après une panne)"""
        with self.verrou_ajuster: self._ajuster()

    def _ajuster(self):
        a_fermer = []
        with self.verrou:
            for pid in [p for p, pr in self.procs.items() if pr.poll() is not None]:
                if pid not in self.connus: self.echecs += 1
                self._oublier(pid)
            voulu = max(0, int(self.combien())) if self.echecs < 3 else 0
            while len(self.procs) - len(a_fermer) > voulu and self.libres:      # en trop : on ferme d'abord les libres
                a_fermer.append(self.libres.pop())
            manque = voulu - (len(self.procs) - len(a_fermer))
        for pid, c in a_fermer: self._fermer(pid, c)
        for _ in range(max(0, manque)): self._lancer()

    def _lancer(self):
        bl, tr = self.blender(), self.travailleur()
        if not (bl and os.path.isfile(bl) and os.path.isfile(tr)): return
        try:
            p = subprocess.Popen([bl, "-b", "--factory-startup", "--python", tr, "--", str(self.port), self.jeton], env=self.env(),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=BELOW | SANS_FENETRE)
        except OSError:
            return
        if self.job:
            try: self.k32.AssignProcessToJobObject(self.job, int(p._handle))
            except Exception: pass
        with self.verrou: self.procs[p.pid] = p

    def _fermer(self, pid, c=None):
        """à appeler SANS le verrou : demande à un Blender libre de se fermer"""
        try:
            if c is not None: envoyer(c, {"fin": True}); c.close()
        except OSError: pass
        with self.verrou: p = self.procs.pop(pid, None)
        if p is not None:
            try: p.wait(5)
            except Exception:
                try: p.kill()
                except Exception: pass

    def _oublier(self, pid):
        self.procs.pop(pid, None); self.occupes.pop(pid, None)
        self.libres = [(p, c) for p, c in self.libres if p != pid]

    def _tuer(self, pid):
        with self.verrou:
            p = self.procs.get(pid); c = self.occupes.get(pid); self._oublier(pid)
        try:
            if c is not None: c.close()
        except OSError: pass
        if p is not None:
            try: p.kill()
            except Exception: pass

    def arreter_taches(self):
        """bouton « Arrêter » : les Blender de travail en pleine tâche sont tués et remplacés (la tâche s'arrête vraiment)"""
        with self.verrou: pids = list(self.occupes)
        for pid in pids: self._tuer(pid)
        self.ajuster()

    def fermer_tout(self):
        """tous fermés (autre Blender choisi dans les réglages, fin de l'appli) ; le compteur d'échecs repart de zéro : le nouveau Blender a sa chance (2026-12-29)"""
        with self.verrou: libres, self.libres = self.libres, []; self.echecs = 0; self.connus.clear()
        for pid, c in libres: self._fermer(pid, c)
        with self.verrou: reste = list(self.procs)
        for pid in reste: self._tuer(pid)

    # ---------------------------------------------------------------- connexions (Blender qui s'annoncent, scripts qui demandent)
    def _accepter(self):
        while True:
            try: c, _ = self.srv.accept()
            except OSError: return
            threading.Thread(target=self._connexion, args=(c,), daemon=True).start()

    def _connexion(self, c):
        try:
            c.settimeout(10); m = recevoir(c); c.settimeout(None)
        except Exception:
            c.close(); return
        if m.get("jeton") != self.jeton: c.close(); return
        if m.get("role") == "blender":
            c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            with self.verrou:
                if m.get("pid") in self.procs: self.libres.append((m["pid"], c)); self.connus.add(m["pid"]); return
            c.close(); return
        if m.get("role") == "tache":
            try: self._tache(c, m)
            finally: c.close()

    def _tache(self, client, m):
        with self.verrou:
            pris = self.libres.pop() if self.libres else None
            if pris: self.occupes[pris[0]] = pris[1]
        if pris is None:
            envoyer(client, {"occupe": True}); self.ajuster(); return
        pid, w = pris
        t = {k: m.get(k) for k in ("script", "args", "blend", "env", "cwd")}
        try:
            w.settimeout(m.get("delai") or None)
            envoyer(w, t); r = recevoir(w); w.settimeout(None)
        except socket.timeout:
            self._tuer(pid); self.ajuster()
            try: envoyer(client, {"delai": True})
            except OSError: pass
            return
        except Exception as e:                                   # Blender planté pendant la tâche : le script la refait dans un Blender neuf
            self._tuer(pid); self.ajuster()
            try: envoyer(client, {"erreur": str(e)})
            except OSError: pass
            return
        trop = False
        with self.verrou:
            if self.occupes.pop(pid, None) is not None:
                trop = len(self.procs) > max(0, int(self.combien()))          # réglage baissé entre-temps (mode jeu)
                if not trop: self.libres.append((pid, w))
        if trop: self._fermer(pid, w)
        try: envoyer(client, r)
        except OSError: pass
