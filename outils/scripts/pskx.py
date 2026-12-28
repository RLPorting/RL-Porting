import struct, numpy as np
def lire(f):
    d=open(f,"rb").read(); p=0; C={}
    while p+32<=len(d):
        n=d[p:p+20].split(b"\0")[0].decode("latin1"); _,s,c=struct.unpack_from("<iii",d,p+20); p+=32; C.setdefault(n,(p,s,c)); p+=s*c
    def T(n,ty): 
        if n not in C or not C[n][2]: return None
        o,s,c=C[n]; dt=np.dtype({"names":["f%d"%i for i in range(len(ty))],"formats":[t for t,_ in ty],"offsets":[o_ for _,o_ in ty],"itemsize":s}); return np.frombuffer(d,dt,c,o)
    P=T("PNTS0000",[("<f4",0),("<f4",4),("<f4",8)]); P=np.stack([P["f0"],P["f1"],P["f2"]],1)
    W=T("VTXW0000",[("<i4",0),("<f4",4),("<f4",8)]) if C["VTXW0000"][1]==16 else None
    s=C["VTXW0000"][1]; W=T("VTXW0000",[("<u2" if C["PNTS0000"][2]<65536 and s==16 else "<i4",0),("<f4",4),("<f4",8)]); vi=W["f0"].astype(np.int64); uv=[np.stack([W["f1"],W["f2"]],1)]
    if "FACE0000" in C: F=T("FACE0000",[("<u2",0),("<u2",2),("<u2",4),("u1",6)])
    else: F=T("FACE3200",[("<i4",0),("<i4",4),("<i4",8),("u1",12)])
    fw=np.stack([F["f0"],F["f1"],F["f2"]],1).astype(np.int64); fm=F["f3"].astype(np.int32)
    for k in range(3):
        e=T("EXTRAUVS%d"%k,[("<f4",0),("<f4",4)])
        if e is not None: uv.append(np.stack([e["f0"],e["f1"]],1))
    c=T("VERTEXCOLOR",[("u1",0),("u1",1),("u1",2),("u1",3)]); c=None if c is None else np.stack([c["f0"],c["f1"],c["f2"],c["f3"]],1); n=T("VTXNORMS",[("<f4",0),("<f4",4),("<f4",8)]); n=None if n is None else np.stack([n["f0"],n["f1"],n["f2"]],1)
    m=[]; 
    if "MATT0000" in C: o,s,k=C["MATT0000"]; m=[d[o+i*s:o+i*s+64].split(b"\0")[0].decode("latin1") for i in range(k)]
    return dict(P=P,vi=vi,uv=uv,fw=fw,fm=fm,col=c,nor=n,mats=m,chunks={k:v[1:] for k,v in C.items()})
if __name__=="__main__":
    import sys,glob,os
    for f in sorted(glob.glob("exp/*/StaticMesh3/*.pskx"))[:200]:
        r=lire(f); 
        if any(k in f for k in ("Mountain_B","Grass_1x1","SkySphere","Field_STD_Glass","Terrain","Grass_Base","BoostPad_Large.")): print(os.path.basename(f), len(r["P"]),"pts", len(r["vi"]),"coins", len(r["fw"]),"faces", "uv",len(r["uv"]), "couleurs", None if r["col"] is None else (r["col"].min(0).tolist(), r["col"].max(0).tolist()), "normales", r["nor"] is not None, r["mats"][:3], r["chunks"].get("VTXW0000"), r["P"].min(0).round().tolist(), r["P"].max(0).round().tolist())
