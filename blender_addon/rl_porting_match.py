"""Lecture des replays de match Rocket League (.replay), sans rien d'autre à installer (2026-12-30) : en-tête, puis flux du match (ballon, voitures, volant,
boost, buts). Mis au point sur un replay de la version 868.34, réseau 12 ; un champ inconnu arrête la lecture proprement (ValueError).
Aucune dépendance à Blender : se teste avec un Python ordinaire."""
import math, re, struct

class _L:
    def __init__(s,b): s.b,s.p=b,0
    def i(s): s.p+=4; return struct.unpack_from("<i",s.b,s.p-4)[0]
    def u(s): return s.i()&0xffffffff
    def f(s): s.p+=4; return struct.unpack_from("<f",s.b,s.p-4)[0]
    def q(s): s.p+=8; return struct.unpack_from("<Q",s.b,s.p-8)[0]
    def s(s_):
        n=s_.i()
        if n==0: return ""
        if n<0: r=s_.b[s_.p:s_.p-2*n].decode("utf-16le").rstrip("\0"); s_.p-=2*n; return r
        r=s_.b[s_.p:s_.p+n].decode("latin1").rstrip("\0"); s_.p+=n; return r
    def props(s):
        D={}
        while True:
            n=s.s()
            if n in("None",""): return D
            t=s.s(); z=s.q()
            if t=="IntProperty": v=s.i()
            elif t in("StrProperty","NameProperty"): v=s.s()
            elif t=="FloatProperty": v=s.f()
            elif t=="QWordProperty": v=s.q()
            elif t=="BoolProperty": v=s.b[s.p]; s.p+=1
            elif t=="ByteProperty":
                k=s.s(); v=k if k in("OnlinePlatform_Steam","OnlinePlatform_PS4") else (k,s.s())
            elif t=="ArrayProperty": v=[s.props() for _ in range(s.i())]
            elif t=="StructProperty": v=(s.s(),"…"); s.p+=z
            else: raise ValueError((n,t,z,s.p))
            D[n]=v
def entete(f):
    r=_L(open(f,"rb").read()); H={"taille_entete":r.i(),"crc":r.u(),"ver":(r.i(),r.i())}
    H["net"]=r.i() if H["ver"][0]>=868 and H["ver"][1]>=18 else 0; H["classe"]=r.s(); H["p"]=r.props()
    r.i(); r.u(); H["niveaux"]=[r.s() for _ in range(r.i())]; H["images_cles"]=[(r.f(),r.i(),r.i()) for _ in range(r.i())]; n=r.i(); H["flux"]=r.b[r.p:r.p+n]; r.p+=n
    H["debug"]=[(r.i(),r.s(),r.s()) for _ in range(r.i())]; H["marques"]=[(r.s(),r.i()) for _ in range(r.i())]; H["paquets"]=[r.s() for _ in range(r.i())]; H["objets"]=[r.s() for _ in range(r.i())]; H["noms"]=[r.s() for _ in range(r.i())]
    H["classes"]=[(r.s(),r.i()) for _ in range(r.i())]; H["cache"]=[(r.i(),r.i(),r.i(),[(r.i(),r.i()) for _ in range(r.i())]) for _ in range(r.i())]; H["reste"]=len(r.b)-r.p; return H


class Fin(Exception): pass
class B:
    def __init__(s,b): s.b,s.p,s.n=b,0,len(b)*8
    def r(s,n):
        if s.p+n>s.n: raise Fin("fin du flux")
        i=s.p>>3; v=(int.from_bytes(s.b[i:i+(n>>3)+2],"little")>>(s.p&7))&((1<<n)-1); s.p+=n; return v
    def bit(s): return s.r(1)
    def mx(s,m):                       # entier < m
        n=m.bit_length()-1; v=s.r(n)
        if v+(1<<n)<m: v|=s.r(1)<<n
        return v
    def i(s): v=s.r(32); return v-(1<<32) if v>>31 else v
    def f(s): return struct.unpack("<f",s.r(32).to_bytes(4,"little"))[0]
    def oct(s,n): return bytes(s.r(8) for _ in range(n))
    def t(s):
        n=s.i()
        if abs(n)>2000: raise ValueError("texte de %d"%n)
        return s.oct(-2*n).decode("utf-16le","replace").rstrip("\0") if n<0 else s.oct(n).decode("latin1").rstrip("\0")
    def vi(s): k=s.mx(22); b=1<<(k+1); return tuple(s.r(k+2)-b for _ in range(3))
    def v(s): return tuple(x/100 for x in s.vi())
    def rot(s): return tuple((s.r(8)-(256 if False else 0)) if s.bit() else 0 for _ in range(3))
    def quat(s):
        g=s.r(2); a=[(s.r(18)/((1<<18)-1)-.5)*2*math.sqrt(.5) for _ in range(3)]; e=math.sqrt(max(0,1-sum(x*x for x in a))); a.insert(g,e); return tuple(a)      # x y z w
def acteur(b,H): return (b.bit(),b.i())
def rb(b,H):
    d=b.bit(); p=b.v(); q=b.quat(); return (d,p,q)+((None,None) if d else (b.v(),b.v()))
def uid(b,H,sy=None):
    sy=b.r(8) if sy is None else sy
    x=b.r(24) if sy==0 else b.oct(40) if sy==2 else b.oct(32) if sy==6 else b.t() if sy==11 else b.r(64) if sy in(1,4,5,7) else None
    if x is None: raise ValueError("plateforme %d"%sy)
    b.r(8); return sy
def chef(b,H): sy=b.r(8); return uid(b,H,sy) if sy else None
def tenue1(b):
    v=b.r(8); K=["corps","decal","roues","boost","antenne","topper","x1"]+(["x2"] if v>10 else [])+(["moteur","trainee","explosion"] if v>=16 else [])+(["banniere"] if v>=17 else [])+(["x3"] if v>=19 else [])+(["x4","x5","x6"] if v>=22 else [])
    return dict([("v",v)]+[(k,b.r(32)) for k in K])
def enligne1(b,H):
    L=[]
    for _ in range(b.r(8)):
        A=[]
        for _ in range(b.r(8)):
            b.bit(); o=H["objets"][b.r(32)]
            if "UserColor" in o: A.append(("couleur",b.r(32)))
            elif "TitleID" in o: A.append(("titre",b.t()))
            elif any(k in o for k in("Painted","SpecialEdition","TeamEdition")): A.append((o.split("ProductAttribute_")[-1],b.r(31)))
            else: raise ValueError("attribut "+o)
        L.append(A)
    return L
def resa(b,H):
    n=b.r(3); sy=uid(b,H); nm=b.t() if sy else None; b.r(2); b.r(6); return n
bo=lambda b,H:b.bit(); oc=lambda b,H:b.r(8); en=lambda b,H:b.i(); fl=lambda b,H:b.f(); tx=lambda b,H:b.t(); vf=lambda b,H:b.v()
T={}
def m(f,s):
    for k in s.split(): T[k]=f
m(acteur,"PlayerReplicationInfo GameEvent PRI Vehicle Team ReplicatedOwner GameClass AttachedPickup RumblePickups ReplicatedPhysMatOverride ReplicatedBallMesh SubRulesArchetype MatchTypeClass GameOwner MVP MatchWinner GameWinner PersistentCamera PawnType ReplicatedGameEvent ReplicatedOneShotSound ReplicatedGlobalOneShotSound Owner Base Instigator Controller ViralItemActor ReplacingBotPRI ActivatorCar ReplayDirector DemoFXOverride Winner")
m(lambda b,H:b.r(64),"MatchStartEpoch")
m(rb,"ReplicatedRBState")
m(oc,"HitTeamNum ReplicatedSteer ReplicatedThrottle ReplicatedActive ReplicatedBoostAmount Ping CameraYaw CameraPitch ReplicatedStateIndex ReplicatedScoredOnTeam ReplicatedWorstNetQualityBeyondLatency PlayerStatus TeleportCounter RemoteViewPitch MatchPointTeam")
m(en,"AirActivateCount BotProductName DodgesRefreshedCounter Score Deaths PlayerID GoalScore RemainingTime ElapsedTime RemainingMinute TimeLimit MatchScore MatchGoals MatchAssists MatchSaves MatchShots MatchDemolishes Title TotalXP SecondsRemaining RoundNum MaxScore GameTime SeriesLength MaxTeamSize ReplicatedRoundCountDownNumber ReplicatedGameStateTimeRemaining ReplicatedStateName ReplicatedGameMutatorIndex ReplicatedGamePlaylist TeamIndex Difficulty GameScore UnlimitedBoostRefCount SpectatorShortcut ReplicatedCountDownNumber BotBannerProductID BotAvatarProductID MatchCrossbarHits MatchTimesDemolished MatchFlipResets MatchHighFives MatchLowFives MatchPoolShots MatchFirstTouches MatchJuggleHits MatchBicycleHits MatchAerialHits MatchClears MatchCenters MatchEpicSaves KeepUpPossessions KeepUpClears KeepUpDenials SelfDemolitions BallDemolitions CarDemolitions BallDemolitionSaves PossessionClears PossessionDenials PossessionSteals CarTouches BallTouches PowerUpsUsed Dodges BoostPickups EquippedTitleStatValue MaxNumJumps GameBallIndex TotalGameBalls WaitTimeRemaining MercyGoalDifference BoostRestriction")
m(fl,"DrawScale ReplicatedActivityTime BoostModifier CurrentBoostAmount StartBoostAmount RechargeDelay RechargeRate FlipCarTime AddedBallForceMultiplier AddedCarForceMultiplier ReplicatedCarScale SteeringSensitivity BotSkill ModifiedNoise TotalGameTimePlayed ReplicatedBallScale ReplicatedWorldBounceScale ReplicatedBallGravityScale ReplicatedBallMaxLinearSpeedScale ReplicatedAddedCarBounceScale MaxLinearSpeed MaxAngularSpeed ReplicatedGravityScale ReplicatedCollisionScale MatchTotalSecondsPlayed ReplicatedCarMaxLinearSpeedScale MaxTimeForDodge RespawnDelayScale MagnusMinSpeed BallHitSpinScale AirResistance MinResistanceVelocity TotalIdleTime")
m(tx,"PlayerName RemoteUserData ServerName MatchGUID LanMatchGUID ReplicatedServerRegion CustomTeamName TeamName RichPresenceString CurrentVoiceRoom EpicPUID GameServerID AnonymizedName")
m(vf,"DodgeTorque DoubleJumpImpulse RelativeLocation Velocity Location MagnusCoefficient")
m(lambda b,H:b.r(11),"Role RemoteRole Physics ReplicatedCollisionType")
m(uid,"UniqueId"); m(chef,"PartyLeader"); m(resa,"Reservations")
m(lambda b,H:tuple(b.f() for _ in range(10))+(b.bit(),b.bit()),"ProfileSettings")
m(lambda b,H:tenue1(b),"ClientLoadout"); m(lambda b,H:(tenue1(b),tenue1(b)),"ClientLoadouts")
m(enligne1,"ClientLoadoutOnline"); m(lambda b,H:(enligne1(b,H),enligne1(b,H),b.bit(),b.bit())[:2],"ClientLoadoutsOnline")
m(lambda b,H:tuple(b.r(8) for _ in range(4)),"ReplicatedBoost")
m(lambda b,H:(b.r(8),b.r(8),b.r(8),b.r(32),b.r(32)),"TeamPaint")
m(lambda b,H:(b.bit(),b.i(),b.r(8)),"NewReplicatedPickupData"); m(lambda b,H:(b.r(16),acteur(b,H),b.vi(),acteur(b,H)),"ReplicatedExplosionDataReactive"); m(lambda b,H:(b.i() if b.bit() else None,b.bit()),"ReplicatedPickupData")
m(lambda b,H:(b.bit(),b.i()),"ReplicatedStatEvent"); m(lambda b,H:(b.bit(),b.i(),b.v()),"ReplicatedExplosionData"); m(lambda b,H:(b.bit(),b.i(),b.v(),b.bit(),b.i()),"ReplicatedExplosionDataExtended")
m(lambda b,H:(b.bit(),b.r(8),b.bit(),b.r(8)),"ClubColors"); m(lambda b,H:b.r(14),"PlayerHistoryKey")
m(lambda b,H:(b.t(),b.r(32),b.r(32),b.t(),b.t(),b.bit())[:1],"MatchSettings")
m(lambda b,H:(b.bit(),b.i(),b.bit(),b.i(),b.bit(),b.i(),b.v(),b.v()),"ReplicatedDemolishGoalExplosion")
m(lambda b,H:(acteur(b,H),acteur(b,H),b.bit(),acteur(b,H),acteur(b,H),acteur(b,H),b.v(),b.v()),"ReplicatedDemolishExtended"); m(lambda b,H:(b.bit(),b.i(),b.bit(),b.i(),b.v(),b.v()),"ReplicatedDemolish")
FORCE={"ProjectX.PRI_X":"Engine.PlayerReplicationInfo","TAGame.PRI_TA":"ProjectX.PRI_X"}
def reseau(H):
    O=H["objets"]; R={}; V=[]
    for o,p,c,pr in H["cache"]:
        n=O[o]; d={}
        if n in FORCE: d=dict(R[FORCE[n]])
        else:
            q=p
            while q>=0 and V:
                x=next((k for k,c2 in reversed(V) if c2==q),None)
                if x: d=dict(R[x]); break
                q-=1
        d.update({s:O[x] for x,s in pr}); R[n]=d; V.append((n,c))
    return R
SP={"Archetypes.Teams.Team0":"TAGame.Team_Soccar_TA","Archetypes.Teams.Team1":"TAGame.Team_Soccar_TA"}
def classe(n):
    if n in SP: return SP[n]
    if "GameReplicationInfoArchetype" in n: return "TAGame.GRI_TA"
    if ".TheWorld:" in n: return "TAGame."+re.sub(r"_\d+$","",n.split(".")[-1])
    if "Default__" in n: return n.replace("Default__","")
    if n.startswith("Archetypes.Ball"): return "TAGame.Ball_TA"
    if n.startswith("Archetypes.Car."): return "TAGame.Car_TA"
    if n.startswith("Archetypes.CarComponents."): return "TAGame."+n.split(".")[-1]+"_TA"
    if n.startswith("Archetypes.GameEvent"): return "TAGame.GameEvent_Soccar_TA"
    raise ValueError("classe de "+n)
SANS=("CrowdActor","CrowdManager","VehiclePickup")
def images(H,maxi=None):
    b=B(H["flux"]); R=reseau(H); O=H["objets"]; A={}; F=[]; N=H["p"]["NumFrames"]; mc=H["p"].get("MaxChannels",1023); T1={k:max(d)+1 for k,d in R.items()if d}; der=[]; K={k:t for t,k,_ in H["images_cles"]}
    try:
        for n in range(N):
            t,dt=b.f(),b.f(); im={"t":t,"dt":dt,"n":[],"x":[],"m":[]}
            rep=n in K and abs(K[n]-t)<.01
            if not(0<=t<1e5 and 0<=dt<100) or (F and not rep and not(abs(t-F[-1]["t"]-dt)<.02)): raise ValueError("temps %r %r"%(t,dt))
            while b.bit():
                a=b.mx(mc)
                if not b.bit(): im["x"].append(a); A.pop(a,None); der.append((n,a,"fin")); continue
                if b.bit():
                    nom=b.i(); b.bit(); o=b.i(); c=classe(O[o]); pos=rot=None
                    if not any(k in c for k in SANS): pos=b.vi()
                    if c in("TAGame.Ball_TA","TAGame.Car_TA"): rot=b.rot()
                    A[a]=c; im["n"].append((a,O[o],H["noms"][nom] if 0<=nom<len(H["noms"]) else nom,pos,rot)); der.append((n,a,"neuf",O[o]))
                else:
                    c=A[a]
                    while b.bit():
                        s=b.mx(T1[c]); p=R[c].get(s)
                        if p is None: raise ValueError("propriete %d de %s"%(s,c))
                        k=p.split(":")[-1]; f=T.get(k) or (bo if re.match(r"b[A-Z]",k) else None)
                        if f is None: raise ValueError("type inconnu "+p)
                        v=f(b,H); im["m"].append((a,p,v)); der.append((n,a,k,v))
            F.append(im)
        return F,None,b,der
    except (Fin,ValueError,KeyError,IndexError,OverflowError) as e: return F,"image %d : %r"%(len(F),e),b,der

NOMS_MAPS = {"Park_P": "Beckwith Park - Jour", "Park_Night_P": "Beckwith Park - Nuit", "Park_Rainy_P": "Beckwith Park - Pluie", "Park_Snowy_P": "Beckwith Park - Neige", "Park_Bman_P": "Beckwith Park - Nuit Gotham", "Stadium_P": "DFH Stadium - Crépuscule", "Stadium_Day_P": "DFH Stadium - Jour", "Stadium_Foggy_P": "DFH Stadium - Orage", "Stadium_Race_Day_P": "DFH Stadium - Circuit", "Stadium_Winter_P": "DFH Stadium - Neige", "Stadium_10A_P": "DFH Stadium - Anniversaire", "EuroStadium_P": "Mannfield - Jour", "EuroStadium_Dusk_P": "Mannfield - Crépuscule", "EuroStadium_Night_P": "Mannfield - Nuit", "EuroStadium_Rainy_P": "Mannfield - Orage", "EuroStadium_SnowNight_P": "Mannfield - Neige", "TrainStation_P": "Urban Central - Jour", "TrainStation_Dawn_P": "Urban Central - Aube", "TrainStation_Night_P": "Urban Central - Nuit", "Haunted_TrainStation_P": "Urban Central - Hantée", "UtopiaStadium_P": "Utopia Coliseum - Jour", "UtopiaStadium_Dusk_P": "Utopia Coliseum - Crépuscule", "UtopiaStadium_Snow_P": "Utopia Coliseum - Neige", "UtopiaStadium_Lux_P": "Utopia Coliseum - Dorée", "CS_P": "Champions Field - Nuit", "CS_Day_P": "Champions Field - Jour", "CS_HW_P": "Champions Field - Hot Wheels", "BB_P": "Champions Field - NFL", "Swoosh_P": "Champions Field - Nike FC", "NeoTokyo_Standard_P": "Neo Tokyo - Standard", "NeoTokyo_P": "Neo Tokyo - Originale", "NeoTokyo_Toon_P": "Neo Tokyo - Comics", "NeoTokyo_Arcade_P": "Neo Tokyo - Arcade", "NeoTokyo_Hax_P": "Neo Tokyo - Piratée", "Wasteland_S_P": "Wasteland - Standard", "Wasteland_P": "Wasteland - Originale", "Wasteland_Night_S_P": "Wasteland - Nuit", "Wasteland_Night_P": "Wasteland - Nuit originale", "Wasteland_GRS_P": "Wasteland - Herbe", "Underwater_P": "AquaDome - Standard", "Underwater_GRS_P": "AquaDome - Herbe", "CHN_Stadium_P": "Forbidden Temple - Standard", "CHN_Stadium_Day_P": "Forbidden Temple - Jour", "FNI_Stadium_P": "Forbidden Temple - Feu et glace", "Farm_P": "Farmstead - Jour", "Farm_Night_P": "Farmstead - Nuit", "Farm_HW_P": "Farmstead - Halloween", "Farm_GRS_P": "Farmstead - Herbe", "Outlaw_P": "Deadeye Canyon - Jour", "Outlaw_Oasis_P": "Deadeye Canyon - Oasis", "Beach_P": "Salty Shores - Jour", "Beach_Night_P": "Salty Shores - Nuit", "Beach_Night_GRS_P": "Salty Shores - Nuit herbe", "Woods_P": "Drift Woods - Standard", "Woods_Night_P": "Drift Woods - Nuit", "UF_Day_P": "Futura Garden - Jour", "UF_Night_P": "Futura Garden - Nuit", "FF_Dusk_P": "Estadio Vida - Crépuscule", "Street_P": "Sovereign Heights - Standard", "ThrowbackStadium_P": "Throwback Stadium - Standard", "ThrowbackHockey_P": "Throwback Hockey - Standard", "Mall_Day_P": "Boostfield Mall - Jour", "Paname_Dusk_P": "Parc de Paris - Crépuscule", "ARC_Standard_P": "Starbase ARC - Standard", "ARC_P": "Starbase ARC - Originale", "ARC_Darc_P": "Starbase ARC - Darc", "Labs_Underpass_P": "Rocket Labs - Underpass", "Labs_Corridor_P": "Rocket Labs - Corridor", "Labs_Basin_P": "Rocket Labs - Basin", "Labs_DoubleGoal_V2_P": "Rocket Labs - Double Goal", "Labs_Galleon_P": "Rocket Labs - Galleon", "Labs_Galleon_Mast_P": "Rocket Labs - Galleon Retro", "Labs_Octagon_02_P": "Rocket Labs - Octagon", "Labs_Octagon_Vent_P": "Rocket Labs - Octagon (variante 2)", "Labs_Octagon_B2B_02_P": "Rocket Labs - Octagon (variante 3)", "Labs_Cosmic_V4_P": "Rocket Labs - Cosmic", "Labs_Utopia_P": "Rocket Labs - Utopia Retro", "Labs_CirclePillars_P": "Rocket Labs - Pillars", "Labs_PillarGlass_P": "Rocket Labs - Hourglass", "Labs_PillarHeat_P": "Rocket Labs - Barricade", "Labs_PillarWings_P": "Rocket Labs - Colossus", "Labs_Holyfield_P": "Rocket Labs - Loophole", "Labs_Holyfield_Space_P": "Rocket Labs - Loophole (espace)", "Labs_4v4_Arena15_Retro_P": "Rocket Labs - 4 contre 4 Retro", "Labs_4v4_Arena15_Blackout_P": "Rocket Labs - 4 contre 4 Blackout", "Labs_4v4_Arena15_EuroStadium_Night_P": "Rocket Labs - 4 contre 4 Mannfield Nuit", "KO_Quadron_P": "Knockout - Quadron", "KO_Carbon_P": "Knockout - Carbon", "KO_Calavera_P": "Knockout - Calavera", "HoopsStadium_P": "Dunk House - Standard", "HoopsStreet_P": "The Block - Standard", "ShatterShot_P": "Core 707 - Standard", "Music_P": "Neon Fields - Standard"}
RAYONS = (12.5, 15.0)          # roues avant, arrière


def match(f):
    """-> {"map", "duree", "buts": [{t, nom, equipe}], "joueurs": [{nom, equipe, corps, pts, trous}], "ballon": pts, "ballon_trous"} : secondes depuis le début, unités du jeu.
    trous : intervalles où l'objet n'est pas sur le terrain (voiture démolie, ballon après un but)"""
    H = entete(f); F, err, _, _ = images(H); p = H["p"]
    if not F or (err and len(F) < p["NumFrames"] * .98): raise ValueError(err or "replay vide")
    t0 = F[0]["t"]; J, auto, prop, genre, actif, noms, equipe_de, equipes, corps, volant = {}, {}, {}, {}, {}, {}, {}, {}, {}, {}; ballon, btrous, ballons, but = [], [], set(), None; pri_cam, attente, reglages, bascules = {}, {}, {}, {}
    def joueur(pri): return J.setdefault(noms.get(pri, "Joueur %d" % pri), {"pri": pri, "pts": [], "trous": [], "fin": None})
    for im in F:
        t = im["t"] - t0
        for a in im["x"]:
            if a in auto and auto[a] in noms: joueur(auto[a])["fin"] = t
            for d in (auto, prop, genre, actif, volant): d.pop(a, None)
            ballons.discard(a)
        for a, o, _, _, _ in im["n"]:
            c = genre[a] = classe(o); actif.pop(a, None)
            if c == "TAGame.Ball_TA":
                ballons.add(a)
                if but is not None: btrous.append((but, t)); but = None
            if o.startswith("Archetypes.Teams.Team"): equipes[a] = int(o[-1])
        for a, k, v in im["m"]:
            k = k.split(":")[1]
            if k == "PlayerName": noms[a] = v
            elif k == "Team" and v[0]: equipe_de[a] = v[1]
            elif k == "ClientLoadouts": corps[a] = v
            elif k == "PlayerReplicationInfo" and v[0]: auto[a] = v[1]
            elif k == "Vehicle": prop[a] = v[1] if v[0] else None
            elif k == "ReplicatedSteer": volant[a] = max(-1.0, min(1.0, (v - 128) / 127))
            elif k == "PRI" and v[0] and "CameraSettings" in genre.get(a, ""): pri_cam[a] = v[1]
            elif k in ("ProfileSettings", "bUsingSecondaryCamera"): attente.setdefault(a, {})[k] = v
            elif k == "ReplicatedActive": actif[a] = v % 2
            elif k.startswith("ReplicatedExplosionData") and but is None: but = t
        for a in [a for a in attente if a in pri_cam and pri_cam[a] in noms]:             # réglages de caméra de chaque joueur, et bascules caméra ballon / voiture
            x = attente.pop(a); n = noms[pri_cam[a]]
            if "ProfileSettings" in x: reglages[n] = x["ProfileSettings"][:7]
            if "bUsingSecondaryCamera" in x and (n not in bascules or bascules[n][-1][1] != x["bUsingSecondaryCamera"]): bascules.setdefault(n, []).append((t, x["bUsingSecondaryCamera"]))
        pousse = {prop.get(a) for a, v in actif.items() if v and genre.get(a) == "TAGame.CarComponent_Boost_TA"}
        for a, k, v in im["m"]:
            if not k.endswith(":ReplicatedRBState"): continue
            q = {"t": t, "p": v[1], "q": v[2], "v": v[3] or (0.0, 0.0, 0.0), "a": a}
            if a in ballons:
                if but is None: ballon.append(q)
            elif a in auto:
                j = joueur(auto[a]); q["volant"], q["boost"] = volant.get(a, 0.0), float(a in pousse)
                if j["fin"] is not None:
                    if t - j["fin"] > .3: j["trous"].append((j["fin"], t))
                    j["fin"] = None
                j["pts"].append(q)
    duree = F[-1]["t"] - t0
    if but is not None: btrous.append((but, duree + 1))
    L = []
    for nom, j in J.items():
        if not j["pts"]: continue
        if j["fin"] is not None: j["trous"].append((j["fin"], duree + 1))
        if j["pts"][0]["t"] > .3: j["trous"].insert(0, (-1.0, j["pts"][0]["t"]))
        e = equipes.get(equipe_de.get(j["pri"]), 0); c = corps.get(j["pri"]); L.append({"nom": nom, "equipe": e, "corps": c[min(e, 1)]["corps"] if c else 0, "pts": j["pts"], "trous": j["trous"], "camera": reglages.get(nom), "bascules": bascules.get(nom, [(0.0, 1)])})
    L.sort(key=lambda j: (j["equipe"], j["nom"].lower())); caler_touches(L, ballon, btrous, duree)
    return {"joueur": p.get("PlayerName", ""), "map": p.get("MapName", ""), "duree": duree, "buts": [{"t": F[min(b["frame"], len(F) - 1)]["t"] - t0, "nom": b.get("PlayerName", ""), "equipe": b.get("PlayerTeam", 0)} for b in p.get("Goals", [])], "joueurs": L, "ballon": ballon, "ballon_trous": btrous}


def recaler(pts):
    """Le réseau livre les positions un peu trop tôt ou trop tard : tremblement à la lecture. La distance parcourue et la vitesse donnent le vrai temps écoulé ;
    on le suit, en revenant doucement vers l'heure de l'image (jamais plus de 5 centièmes d'écart)."""
    P = [dict(pts[0])] if pts else []; ec = 0.0
    for a, b in zip(pts, pts[1:]):
        d = b["t"] - a["t"]; q = dict(b); va, vb = math.hypot(*a["v"]), math.hypot(*b["v"]); v = (va + vb) / 2; vrai = d
        if a["a"] != b["a"] or d > .3: ec = 0.0
        elif v > 250:
            x = math.dist(a["p"], b["p"]) / v; droit = sum(m * n for m, n in zip(a["v"], b["v"])) > .8 * va * vb          # pas pendant un choc
            if droit and abs(x - d) < .07: vrai = max(x, .004)
        ec = max(-.05, min(.05, (ec + vrai - d) * .97)); q["t"] = max(b["t"] + ec, P[-1]["t"] + .004); P.append(q)
    return P


def _choc(a, b):
    """choc entre deux nouvelles du ballon : on prolonge sa route d'avant et sa route d'après, elles se croisent au moment du choc -> (secondes après a, écart restant) ou None"""
    d = b["t"] - a["t"]; w = tuple(x - y for x, y in zip(a["v"], b["v"])); n = sum(x * x for x in w)
    if a["a"] != b["a"] or not 1e-4 < d <= .3 or n < 250 ** 2: return None
    D = tuple(x - y + v * d for x, y, v in zip(a["p"], b["p"], b["v"])); s = max(0.0, min(d, -sum(x * y for x, y in zip(D, w)) / n)); e = tuple(-(x + y * s) for x, y in zip(D, w))
    return (s, e) if math.hypot(*e) < 60 else None


def _depart(a, b): return min(b["t"] - a["t"], max(math.dist(a["p"], b["p"]) / max(math.hypot(*b["v"]), 1.0), .034))


def decale(t, avance):
    """heure à lire pour l'instant t : la voiture est un peu avancée (ou retardée) autour de chaque touche"""
    return t + sum(e * (.5 + .5 * math.cos(math.pi * (t - c) / (g if t < c else l))) for c, e, g, l in avance if -g < t - c < l)


BOITES = {403: ((127.9, 83.3, 31.3), (9.0, 15.75)), 22: ((131.5, 80.5, 30.3), (12.5, 11.75))}          # longueur, largeur, hauteur ; décalage avant et haut ; sinon celle de l'Octane


def vide(p, q, c, corps=0):
    """vide entre la carrosserie et le ballon de centre c (unités du jeu), négatif si elle rentre dedans"""
    L, o = BOITES.get(corps, ((118.0, 84.2, 36.2), (13.9, 20.75))); x, y, z, w = q; av = (1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y)); h = (2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y))
    d = (h[1] * av[2] - h[2] * av[1], h[2] * av[0] - h[0] * av[2], h[0] * av[1] - h[1] * av[0]); v = tuple(i - j for i, j in zip(c, p)); f = lambda u: sum(i * j for i, j in zip(v, u))
    return math.sqrt(sum(max(abs(a) - l / 2, 0.0) ** 2 for a, l in zip((f(av) - o[0], f(d), f(h) - o[1]), L))) - 91.25


def caler_touches(joueurs, ballon, trous, duree):
    """Le replay ne note pas la voiture et le ballon au même instant : le ballon partait avant d'être touché. À chaque choc, la voiture la plus proche est
    avancée ou retardée SUR SA ROUTE (0,08 s au plus) pour être contre le ballon à ce moment. -> j["avance"] : [(instant, décalage, raccord avant, raccord après)]"""
    P = recaler(ballon); C = []; pas = 1 / 240
    for j in joueurs: j["avance"] = []
    for a, b in zip(P, P[1:]):
        if a["a"] == b["a"] and b["t"] - a["t"] > .3 and math.hypot(*a["v"]) < 60 and math.dist(a["p"], b["p"]) > 5: C.append((b["t"] - _depart(a, b), a["p"]))
        else:
            c = _choc(a, b)
            if c: C.append((a["t"] + c[0], tuple(x + v * c[0] for x, v in zip(a["p"], a["v"]))))
    routes = [{round(x[0] / pas): x for x in lisse(j["pts"], j["trous"], duree, pas)} for j in joueurs]
    for t, c in C:
        i, mieux = round(t / pas), None
        for j, R in zip(joueurs, routes):
            n = round(decale(t, j["avance"]) / pas) - i
            if i not in R: continue
            g = lambda k: vide(R[k][1], R[k][2]["q"], c, j["corps"]) if k in R else 1e9
            if g(i + n) > 130 or g(i + n) < -60: continue
            E = [(g(i + n + k), k) for k in range(-20, 21)]; bon = [k for e, k in E if -4 <= e <= 1.5]; k = min(bon, key=abs) if bon else min(E, key=lambda x: (abs(x[0]), abs(x[1])))[1]
            if abs(g(i + n + k)) < 12 and (mieux is None or abs(k) < abs(mieux[1])): mieux = (j, k)
        if mieux:
            j, k = mieux; e = k * pas; l = max(.2, 2.5 * abs(e)); g = min(l, t - j["avance"][-1][0]) if j["avance"] else l          # touches d'affilée : la correction ne défait pas la précédente
            if g > 1.8 * abs(e) and g > .02: j["avance"].append((t, e, g, l))


def lisse(pts, trous, duree, pas=1 / 60, avance=()):
    """positions reçues environ 20 fois par seconde -> 60 par seconde, en suivant aussi la vitesse du jeu (courbe de Hermite). Remise en jeu, réapparition : saut net.
    -> [(t, position, point d'avant, point d'après, dosage)], rien pendant les trous"""
    S, j = [], 0; pts = recaler(pts)
    if not pts: return S
    for i in range(int(duree / pas) + 1):
        t0 = i * pas; t = max(0.0, decale(t0, avance)) if avance else t0
        if any(a <= x < b - 1e-6 for a, b in trous for x in (t, t0)): continue
        while j < len(pts) - 1 and pts[j + 1]["t"] <= t: j += 1
        while j and pts[j]["t"] > t: j -= 1
        a, b = pts[j], pts[min(j + 1, len(pts) - 1)]; d = b["t"] - a["t"]; k = (t - a["t"]) / d if d > 1e-6 else 0.0; k = min(max(k, 0.0), 1.0)
        loin = math.dist(a["p"], b["p"]); vite = max(math.hypot(*a["v"]), math.hypot(*b["v"]))
        if d > .3 and math.hypot(*a["v"]) < 60:          # posé et sans nouvelles (décompte) : il ne bouge qu'au tout dernier moment, quand on le touche
            h = _depart(a, b); k = min(max((t - b["t"] + h) / h, 0.0), 1.0)
        if a["a"] != b["a"] or loin > 2 * vite * d + 150: S.append((t0, a["p"], a, a, 0.0)); continue
        c = _choc(a, b) if "volant" not in a else None          # ballon : rebond net au moment du choc, au lieu d'un virage arrondi
        if c: x = t - a["t"]; p = tuple(q + v * x + e * k for q, v, e in zip(a["p"], a["v"], c[1])) if x <= c[0] else tuple(q - v * (d - x) - e * (1 - k) for q, v, e in zip(b["p"], b["v"], c[1]))
        elif d > .3: p = tuple(x + (y - x) * k for x, y in zip(a["p"], b["p"]))          # longtemps sans nouvelle : voiture à l'arrêt
        else: k2, k3 = k * k, k ** 3; p = tuple((2 * k3 - 3 * k2 + 1) * x + (k3 - 2 * k2 + k) * d * u + (3 * k2 - 2 * k3) * y + (k3 - k2) * d * w for x, y, u, w in zip(a["p"], b["p"], a["v"], b["v"]))
        S.append((t0, p, a, b, k))
    return S


# ---------------------------------------------------------------------------------------------------------------- caméra d'un joueur, comme en jeu
CAMERA = (90.0, 100.0, -3.0, 270.0, .5, 2.5, 1.0)          # réglages d'origine du jeu, pour un joueur qui n'en donne pas (bot)
_add = lambda a, b, k=1.0: tuple(x + y * k for x, y in zip(a, b))
_sca = lambda a, b: sum(x * y for x, y in zip(a, b))
_cro = lambda a, b: (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _uni(a, sinon=(1.0, 0.0, 0.0)): n = math.sqrt(_sca(a, a)); return tuple(x / n for x in a) if n > 1e-6 else sinon


def _vers(a, b, k):
    """direction a tournée vers b de la part k (0 à 1), à angle régulier"""
    c = max(-1.0, min(1.0, _sca(a, b))); w = math.acos(c)
    if w < 1e-4: return b
    if w > 3.1: b = _uni(_add(b, (-a[1], a[0], .05), .2)); w = math.acos(max(-1.0, min(1.0, _sca(a, b))))          # demi-tour exact : on passe par le côté
    s = math.sin(w); return _uni(tuple((math.sin((1 - k) * w) * x + math.sin(k * w) * y) / s for x, y in zip(a, b)))


def _axes_jeu(q): x, y, z, w = q; return (1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y)), (2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y))


def _dedans(p, voiture):
    """la caméra reste dans le terrain ; elle entre dans la cage avec la voiture, sans à-coup"""
    x, y, z = p; b = lambda v: max(0.0, min(1.0, v)); x = max(-4060.0, min(4060.0, x))
    m = 5085.0 + 875.0 * b((abs(voiture[1]) - 4800) / 320) * b((960 - abs(voiture[0])) / 100) * b((880 - abs(x)) / 120) * b((660 - z) / 120)
    return (x, max(-m, min(m, y)), max(18.0, min(2020.0, z)))


def camera(m, j, au_sol):
    """vue du joueur j toutes les 1/60 s : [{t, p, avant, droite, haut, fov, saut}]. Ses réglages et ses bascules caméra ballon / voiture viennent du replay ;
    le jeu n'enregistre pas l'image de la caméra : les amortis sont refaits, pas lus."""
    fov, haut, angle, dist, raide, _, trans = j["camera"] or CAMERA; an = math.radians(angle); pas = 1 / 60
    B = {round(x[0] / pas): x[1] for x in lisse(m["ballon"], m["ballon_trous"], m["duree"])}; S, d, up, w, bal, id_, der = [], None, (0.0, 0.0, 1.0), None, None, None, None; bas = j["bascules"]; attend = 0
    for t, p, a, b, k in lisse(j["pts"], j["trous"], m["duree"], avance=j["avance"]):
        i = round(t / pas); attend = i + 20 if i in B and i - 1 not in B and S else attend; attend = 0 if a["a"] != id_ else attend; bal = bal if i < attend else B.get(i, bal); g = 1 if _sca(a["q"], b["q"]) >= 0 else -1; q = tuple(x * (1 - k) + y * k * g for x, y in zip(a["q"], b["q"])); n = math.sqrt(_sca(q, q)); av, h = _axes_jeu(tuple(x / n for x in q))
        v = _add(a["v"], _add(b["v"], a["v"], -1), k); vite = math.sqrt(_sca(v, v)); saut = der is None or i - der > 1 or a["a"] != id_; der, id_ = i, a["a"]; sol = au_sol(p, a["q"])
        ut = h if sol else (0.0, 0.0, 1.0); mode = [x for u, x in bas if u <= t + 1e-6]; mode = float(mode[-1] if mode else bas[0][1])
        up = ut if saut else _vers(up, ut, 1 - math.exp(-6 * pas)); w = mode if saut or w is None else max(0.0, min(1.0, w + math.copysign(pas * 2.5 * trans, mode - w) if abs(mode - w) > pas * 2.5 * trans else mode))
        f = _add(p, up, haut); cv = av if sol or vite < 400 else _uni(v); cb = _uni(_add(bal, f, -1), cv) if bal else cv; x = w * w * (3 - 2 * w); c = cv if x < 1e-3 else cb if x > .999 else _vers(cv, cb, x)
        d = c if saut or d is None else _vers(d, c, 1 - math.exp(-(6 + 8 * x) * pas))
        dr = _uni(_cro(up, d)); hd = _uni(_cro(d, dr)); vue = _uni(tuple(y * math.cos(an) + z * math.sin(an) for y, z in zip(d, hd))); hv = _uni(_cro(vue, dr)); L = dist * (1 + .2 * (1 - raide) * min(vite, 2300) / 2300)
        S.append({"t": t, "p": _dedans(_add(f, vue, -L), p), "avant": vue, "droite": dr, "haut": hv, "fov": fov, "saut": saut and bool(S)})
    return S
