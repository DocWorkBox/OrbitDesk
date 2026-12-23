#!/usr/bin/env python3
"""Build the self-contained glTF dock. Requires Python 3.11+, NumPy and Pillow.

Coordinates below are in design units, with +Z looking at the viewer and +Y up.
A common pivot joins the two polycarbonate ears. The design scale is indicative.
No reference photograph or font file is read by this program.
"""
from __future__ import annotations
import argparse
from io import BytesIO
import json
from math import acos, asin, atan2, cos, pi, sin, sqrt, radians, hypot
from pathlib import Path
import struct

import numpy as np
from PIL import Image, ImageDraw

SCALE = 0.092 / 652
TAU = pi * 2
PIVOT = 428
FINISHES = {
    "yellow": {
        "HelmetPaint": ("#ffcb00", 0.035, 0.227),
        "BodyPaint": ("#505053", 0.54, 0.345),
        "RacingStripe": ("#17171b", 0.18, 0.265),
    },
    "silver": {
        "HelmetPaint": ("#d0d2d5", 0.64, 0.253),
        "BodyPaint": ("#d3d4d6", 0.67, 0.309),
        "RacingStripe": ("#ffcc12", 0.135, 0.244),
    },
}


def linear(css):
    c = np.array(list(bytes.fromhex(css[1:]))) / 255.0
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4).round(7).tolist()


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1.e-16)


def seq(a, b, n, end=True):
    return np.linspace(a, b, n + int(end), endpoint=end).tolist()


def cubic(a, b, c, d, n):
    return [tuple((1-t)**3*x + 3*(1-t)**2*t*y + 3*t*t*(1-t)*z + t**3*w
                  for x,y,z,w in zip(a,b,c,d)) for t in seq(0,1,n)]


def around(rx, ry, power, n):
    # Equal angular steps on a square, projected onto a Lamé curve.
    points = []
    for u,v in square(n):
        q = (abs(u)**power + abs(v)**power)**(-1/power)
        points.append((u*q*rx, v*q*ry))
    return points


def square(nx, ny=None):
    ny = ny or nx
    return ([(u,-1.) for u in seq(-1,1,nx,False)] + [(1.,v) for v in seq(-1,1,ny,False)]
            + [(u,1.) for u in seq(1,-1,nx,False)] + [(-1.,v) for v in seq(1,-1,ny,False)])


def rounded_rect(w, h, radius, n, cx=0, cy=0):
    result = []
    for j,(x,y) in enumerate(((1,1),(-1,1),(-1,-1),(1,-1))):
        for a in seq(j*pi/2,(j+1)*pi/2,n):
            result.append((cx + x*(w-radius)+radius*cos(a), cy + y*(h-radius)+radius*sin(a)))
    return result


def png(a):
    b = BytesIO()
    Image.fromarray(a).save(b, 'PNG', compress_level=9)
    return b.getvalue()


def normal_map(height, strength):
    dy = np.roll(height,1,axis=0) - np.roll(height,-1,axis=0)
    dx = np.roll(height,1,axis=1) - np.roll(height,-1,axis=1)
    vectors = unit(np.stack((dx * strength, -dy * strength, np.ones_like(dx)),axis=-1))
    return png(np.round(127.5 + 127.5 * vectors).astype('uint8'))


def woven_relief(u, v, plies=False):
    """Over/under crossings on a staggered bias, repeated on a 4x4 tile."""
    a,b=4*u+2*v,4*v-2*u
    c=np.cos(pi*a)*np.cos(pi*b)
    plied=[]
    for sign,across,along in ((1.,a,b),(-1.,b,a)):
        lane=np.floor(across+.5)
        lateral=across-lane
        lateral+=.041*np.cos(pi*lane)*np.sin(pi*along)
        width=.308+.034*np.cos(pi*along+pi*lane)
        q=lateral/width
        h=np.sqrt(np.maximum(0.,1.-q*q))
        height=.31 + h*(.383+.13*c*sign)+.202*c*sign
        if plies:
            # Fine, slightly irregular helices travel along each strand.
            twist=TAU*(5.55*lateral + .5*along + .16*np.sin(pi*along))
            height+=h*(.061*np.cos(twist)+.026*np.cos(twist*3.))
        plied.append(np.where(h>0,height,np.maximum(0.,.073-.02*c)))
    return np.maximum(*plied)


def textile(size,rng):
    v,u=np.mgrid[:size,:size] / size
    high=woven_relief(u,v,True)
    fibers=high*(.98+.052*rng.standard_normal(high.shape))
    diffuse=8.0+51.*fibers**1.54
    rgb=np.clip(diffuse[:,:,None]*[.982,.985,1.008],0,255)
    return png(rgb.astype('uint8')),normal_map(fibers,size*.024)



def stainless(size):
    y,x = np.mgrid[:size,:size] / size -.5
    r = np.sqrt(x*x+y*y)*2
    signal = np.cos(2*pi*32*r)*np.minimum(1,r*40)
    return normal_map(signal, size*.00087)


def smile(silver,studio):
    # A removable, self-lit texture. The application supplies the live frames.
    w,h=1536,640
    a=Image.new('RGB',(w,h),(0,0,0))
    draw=ImageDraw.Draw(a)
    for side in (-1,1):
        x=w*.5+side*284
        y=h*.5
        if silver:
            for t in seq(-1.,1.,90):
                u=x-side*28+104*t
                v=y-69-side*t*19+t*t*15
                r=52-6*t*t
                draw.ellipse((u-r,v-r,u+r,v+r),fill='white')
            u=x+side*97
            draw.ellipse((u-77,y+1,u+77,y+76),fill='#ff5370')
        elif side>0:
            draw.ellipse((x-146,y-146,x+146,y+146),fill='white')
        else:
            draw.line((x-105,y-24,x+103,y+25),fill='white',width=101)
            for u,v in [(x-105,y-24),(x+103,y+25)]:
                draw.ellipse((u-50,v-50,u+50,v+50),fill='white')
            p=[(x-255+84*cos(t)**3,y-76+84*sin(t)**3) for t in seq(0,TAU,96)]
            draw.polygon(p,fill='white')
    return png(np.asarray(a.resize((w,h) if studio else (768,320),Image.Resampling.LANCZOS)))



class GLB:
    def __init__(self, studio, finish):
        self.studio = studio
        self.k = 2 if studio else 1
        self.buffer = bytearray()
        self.by_name = {}
        self.mat = {}
        self.doc = {
            "asset":{"version":"2.0","generator":"OrbitDesk parametric product model"},
            "scene":0,"scenes":[{"nodes":[0]}],
            "extensionsUsed":["KHR_materials_clearcoat","KHR_materials_ior"],
            "buffers":[{}],"bufferViews":[],"accessors":[],"materials":[],"meshes":[],
            "nodes":[],"textures":[],"images":[],
            "samplers":[{"magFilter":9729,"minFilter":9987,"wrapS":10497,"wrapT":10497}]}
        self.node('OrbitDesk',None,extras={"approximateScale":True,"finish":finish})
        self.node("Base","OrbitDesk")
        self.node("Head","OrbitDesk",offset=(0,PIVOT,0))
        self.node("VisorPivot","Head",extras={"axis":"X","open":0,"closed":pi/2})
        self.materials(finish)

    def add(self, array, item):
        a=self.doc[array]
        a.append(item)
        return len(a)-1

    def node(self, name, parent, offset=None, extras=None, mesh=None):
        x = {"name":name}
        if offset is not None:
            x["translation"] = [v*SCALE for v in offset]
        if mesh is not None:
            x["mesh"] = mesh
        if extras is not None:
            x["extras"] = extras
        if name in self.by_name:
            raise ValueError(f"Duplicate node {name}")
        idx = self.add("nodes",x)
        self.by_name[name]=idx
        if parent:
            self.doc["nodes"][self.by_name[parent]].setdefault("children",[]).append(idx)
        return idx

    def view(self, data, target=None):
        a = self.buffer
        a.extend(b'\0' * (-len(a) % 4))
        v={"buffer":0,"byteOffset":len(a),"byteLength":len(data)}
        if target is not None:
            v["target"]=target
        idx=self.add("bufferViews",v)
        a.extend(data)
        return idx

    def tex(self, name, src):
        image = self.add("images",{"name":name,"bufferView":self.view(src),"mimeType":"image/png"})
        return self.add("textures",{"sampler":0,"source":image,"name":name})

    def materials(self, finish):
        def make(name, color, metal, rough, coat=0., alpha=1., ior=None, base=None, normal=None,
                 scale=1., light=None, double=False):
            pbr={"baseColorFactor":linear(color)+[alpha],"metallicFactor":metal,"roughnessFactor":rough}
            m={"name":name,"pbrMetallicRoughness":pbr}
            if coat:
                m.setdefault("extensions",{})["KHR_materials_clearcoat"]={
                    "clearcoatFactor":coat,"clearcoatRoughnessFactor":.149}
            if ior:
                m.setdefault("extensions",{})["KHR_materials_ior"]={"ior":ior}
            if base is not None:pbr["baseColorTexture"]={"index":base}
            if normal is not None:m["normalTexture"]={"index":normal,"scale":scale}
            if alpha<1:m["alphaMode"]="BLEND"
            if double:m["doubleSided"]=True
            if light is not None:
                m["emissiveFactor"]=light
                if base is not None:m["emissiveTexture"]={"index":base}
            self.mat[name]=self.add('materials',m)

        rng = np.random.default_rng(117)
        n=128*self.k
        knit, knit_n=textile(n*2,rng)
        flake=rng.normal(size=(n,n))
        grain=self.tex('PearlFlake',normal_map(flake,.057))
        pearl=np.clip(238.+13.*flake,187.,255.).astype('uint8')
        pearl=self.tex('MetalPowder',png(np.repeat(pearl[:,:,None],3,axis=2)))
        make('SpeakerWeave','#ffffff',0.,.823,base=self.tex('BlackKnit',knit),
             normal=self.tex('StitchHeight',knit_n),scale=.42 if self.studio else .81)
        make('HingeMetal','#626367',.91,.281,normal=self.tex('TurningMarks',stainless(256*self.k)))
        for name,args in FINISHES[finish].items():
            make(name,*args,coat={'HelmetPaint':.51,'BodyPaint':.12,'RacingStripe':.31}[name],
                 normal=grain if name=="BodyPaint" else None,scale=.608,
                 base=pearl if name=="BodyPaint" else None)
        make("CrownJoint","#211d1c",.03,.47)
        make("SoftTouch","#202025",.055,.618)
        make("ScreenCradle","#26262c",.15,.394)
        make("GlassBorder","#111117",.08,.204,coat=.54)
        make("Display","#060608",0.,.319,base=self.tex("Standby",smile(finish=='silver',self.studio)),
             light=[1.,1.,1.])
        make("DisplayGlass","#30424d",0.,.124,alpha=.043,ior=1.51)
        make("VisorGlass","#d6edf8",.04,.108,alpha=.056,ior=1.586)
        make("VisorRim","#b9cdd7",.2,.168,alpha=.306,ior=1.586)
        make("Bushing","#bfccdb",.19,.209,alpha=.446,ior=1.586)
        make("SteelEdge","#b5b5b8",.936,.175)
        make("SocketAlloy","#bbbab7",.817,.285)
        make("Tongue","#777d84",.259,.379)
        make("Contacts","#dab377",.781,.265)
        make("PortWell","#0d0d11",.04,.57)
        make("Ink","#141418",.0,.48)
        make("Rubber","#2b2b2e",.01,.686)
        make("StatusLamp","#c9e5f4",.03,.33,light=[.391,.64,.784])

    def acc(self, a, bounds=False, index=False, animation=False):
        if index:
            short=a.max()<65536
            data=a.reshape(-1).astype('<u2' if short else '<u4')
            code=5123 if short else 5125
            kind="SCALAR"
        else:
            data=a.astype('<f4')
            code=5126
            kind='SCALAR' if data.shape[1]==1 else 'VEC'+str(data.shape[1])
        v={"bufferView":self.view(data.tobytes(),None if animation else (34963 if index else 34962)),
           "componentType":code,"count":len(data),"type":kind}
        if bounds:
            v.update(min=data.min(axis=0).tolist(),max=data.max(axis=0).tolist())
        return self.add("accessors",v)

    def visor_animation(self):
        times=np.linspace(0.,3.,91)
        phase=np.clip((np.minimum(times,3.-times)-.19)/.94,0.,1.)
        t=phase**3*(phase*(6.*phase-15.)+10.)*(pi*.25)
        values=np.stack((np.sin(t),np.zeros_like(t),np.zeros_like(t),np.cos(t)),axis=-1)
        inp=self.acc(times[:,None],bounds=True,animation=True)
        out=self.acc(values,animation=True)
        self.doc["animations"]=[{
            "name":"VisorCycle",
            "samplers":[{"input":inp,"output":out,"interpolation":"LINEAR"}],
            "channels":[{"sampler":0,"target":{"node":self.by_name["VisorPivot"],"path":"rotation"}}]}]

    def save(self, path):
        self.buffer.extend(b'\0'*(-len(self.buffer)%4))
        self.doc['buffers'][0]['byteLength']=len(self.buffer)
        data=json.dumps(self.doc,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode()
        data+=b' '*(-len(data)%4)
        total=len(data)+len(self.buffer)+28
        raw=struct.pack("<4sIIII",b'glTF',2,total,len(data),0x4e4f534a)+data
        raw+=struct.pack("<II",len(self.buffer),0x004e4942)+self.buffer
        if path.suffix.lower()!='.glb':
            raise ValueError("Please specify a .glb output")
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(raw)
        count=sum(self.doc['accessors'][p['indices']]['count']//3
                  for m in self.doc['meshes'] for p in m['primitives'])
        print(f"Saved {path.name}, {len(self.doc['nodes'])} nodes, {count:,} triangles, {total:,} bytes.")


class Part:
    """Stitch structured patches and share smooth normals at UV seams."""
    def __init__(self, glb, name, parent, mat):
        self.g=glb
        self.name=name
        self.parent=parent
        self.material=mat
        self.parts=[]

    def grid(self, rows, reverse=False, closed=False, uv=None, exclude=None):
        p=np.asarray(rows,float)
        nr,nc,_=p.shape
        if uv is not None:uv=np.asarray(uv,float)
        j,i=np.meshgrid(np.arange(nc if closed else nc-1),np.arange(nr-1))
        a=(i*nc+j).ravel()
        b=(i*nc+(j+1)%nc).ravel()
        f=np.concatenate((np.stack((a,b,b+nc),axis=1),np.stack((a,b+nc,a+nc),axis=1)))
        if exclude is not None:
            ok=~exclude.ravel()
            f=f[np.concatenate((ok,ok))]
        if reverse:f=f[:,::-1]
        self.parts.append((p.reshape(-1,3),f,uv.reshape(-1,2) if uv is not None else None))
        return self

    def done(self):
        g=self.g
        vs,fs,uv=[],[],[]
        offset=0
        for v,f,t in self.parts:
            vs.append(v)
            fs.append(f+offset)
            if t is not None:uv.append(t)
            offset+=len(v)
        v=np.concatenate(vs)
        f=np.concatenate(fs)
        if uv and sum(len(t) for t in uv)!=len(v):
            raise ValueError(f"{self.name}: incomplete UVs")
        if np.unique(f).size<len(v):
            idx,ix=np.unique(f,return_inverse=True)
            v=v[idx]
            f=ix.reshape(f.shape)
            if uv:uv=[np.concatenate(uv)[idx]]
        v=np.round(v,7)
        # Merge positions for shading, but split texture seams for the GPU.
        v0,unique=np.unique(v,axis=0,return_inverse=True)
        unique=unique.ravel()
        if uv:
            packed,idx,lookup=np.unique(np.hstack((v,np.concatenate(uv))),axis=0,
                                       return_index=True,return_inverse=True)
            w=packed[:,:3]
            tex=packed[:,3:]
            IDs=unique[idx]
        else:
            w,lookup,IDs=v0,unique,np.arange(len(v0))
        f=lookup.ravel()[f]
        tri=w[f]
        face=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
        ok=np.linalg.norm(face,axis=-1) > 1.e-8
        f=f[ok]
        tri=tri[ok]
        face=unit(face[ok])
        normals=np.zeros_like(v0)
        for i in range(3):
            a=tri[:,(i+1)%3]-tri[:,i]
            b=tri[:,(i+2)%3]-tri[:,i]
            angle=np.arccos(np.clip(np.einsum('ij,ij->i',unit(a),unit(b)),-1.,1.))
            np.add.at(normals,IDs[f[:,i]],face*angle[:,None])
        n=unit(normals)[IDs]
        if not np.isfinite(n).all() or np.any(np.linalg.norm(n,axis=-1)<.98):
            raise ValueError(f"{self.name}: check degeneracies")
        attrib={"POSITION":g.acc(w*SCALE,True),"NORMAL":g.acc(n)}
        if uv:attrib["TEXCOORD_0"]=g.acc(tex)
        prim={"attributes":attrib,"indices":g.acc(f,index=True),"material":g.mat[self.material]}
        mesh=g.add("meshes",{"name":self.name,"primitives":[prim]})
        g.node(self.name,self.parent,mesh=mesh)
        return self


def revolve(part, profile, count, transform=None, reverse=False, make_uv=None):
    angles=seq(0,TAU,count)
    transform = transform or (lambda r,h,a:(r*sin(a),h,r*cos(a)))
    points=[[transform(r,h,a) for a in angles] for r,h in profile]
    uv=None
    if make_uv:uv=[[make_uv(r,h,a,i) for a in angles] for i,(r,h) in enumerate(profile)]
    return part.grid(points,reverse=reverse,uv=uv)


def shell_r(y):
    if y>=0:return sqrt(max(0.,205*205-y*y))
    return 205 - .00113*y*y - .00000037*(-y)**3


def shell(a,y,r=None):
    if r is None:r=shell_r(y)
    x,z=r*sin(a),r*cos(a)
    if y<0 and z>0:z*=1-.00000415*y*y
    # Fine mould split between fore and aft halves.
    joint=max(0.,1.-abs(z)/1.9)
    d=(1.-.93/205*joint**2)
    climb=min(1.,max(0.,(-y-79.)/49.))
    y+=11.58*max(0.,cos(a))*climb*climb*(3.-2.*climb)
    return x*d,y*d,z


def front_surf(x,y):
    return shell(asin(x/shell_r(y)),y)


def screen(x,y):
    return (x,y,120.2-.111*(y-8.5)-8.1*(x/147)**6-.44*((y-8.5)/61)**4)


def projection_uv(x,y):
    return (.5+x/292.5,.5-(y-8.5)/121.0)


def build_helmet(g):
    n=g.k*48
    side_n=g.k*28
    a_top,a_bot=176.,-117.
    def bearing(u):
        if abs(u)<1-2.1/n:return u*pi/2
        if abs(u)<.99999:return (1 if u>0 else -1)*(pi/2-.009)
        return u*pi/2
    bearings=[bearing(u) for u in seq(-1,1,n)]
    rear=[a+pi for a in bearings]
    aft=Part(g,'HelmetShell','Head','HelmetPaint')
    aft.grid([[shell(a,y) for a in rear] for y in seq(a_bot,a_top,n)])
    lower=[(174.9,-129.4),(180.1,-129.4),(182.92,-129.1),
           (184.48,-128.49),(185.64,-127.45),(shell_r(-125.6),-125.6),
           (shell_r(-122),-122),(shell_r(a_bot),a_bot)]
    upper=[(205*cos(t),205*sin(t)) for t in seq(asin(a_top/205),pi/2,10*g.k)]
    for angles in [rear,bearings]:
        aft.grid([[shell(a,y,r) for a in angles] for r,y in lower])
        aft.grid([[shell(a,y,r) for a in angles] for r,y in upper])

    # Tapered eye opening. A structured patch joins its rolled edge to the
    # meridian. No disks or opaque billboards cover the front of the shell.
    def opening(u,v,d):
        q=(abs(u)**2.93+abs(v)**2.93)**(-1/2.93)
        x=u*q*(160.45+d)
        y=14.2+v*q*(92.25+d)
        return x,y
    steps=square(n)
    rolled=[]
    roll_profile=[(.38,-14.3),(-1.46,-10.32),(-1.82,-7.68),(-1.65,-5.55),
                  (-.89,-3.51),(.35,-1.83),(1.74,-.81),(3.17,-.26),(5.2,0.),(7.65,0.)]
    for d,depth in roll_profile:
        line=[]
        for u,v in steps:
            x,y=opening(u,v,d)
            x,y,z=front_surf(x,y)
            line.append((x,y,z+depth))
        rolled.append(line)
    for t in seq(0.,1.,side_n)[1:]:
        line=[]
        for u,v in steps:
            x,y=opening(u,v,7.65)
            a=asin(x/shell_r(y))
            end_y=a_bot+(v+1.)/2*(a_top-a_bot)
            # Dense sampling next to the joint avoids a blunt side bevel.
            f=t*(1.0+.87*(1-t))
            line.append(shell(a+(bearing(u)-a)*f,y+(end_y-y)*f))
        rolled.append(line)
    aft.grid(rolled,closed=True,reverse=True).done()

    # Dark gasket curls down into a shallow removable display cradle.
    inn=around(150.0,63.9,3.28,n)
    liner=Part(g,"BandCradle","Head","ScreenCradle")
    rings=[]
    for t in seq(0,1,9*g.k):
        line=[]
        for (x,y,z),(xx,yy) in zip(rolled[0],inn):
            yy+=8.5
            z1=screen(xx,yy)[2]-3.31
            s=t*(.31+.69*t)
            line.append((x*(1-s)+xx*s, y*(1-s)+yy*s, z*(1-t)+z1*t))
        rings.append(line)
    liner.grid(rings,closed=True).done()

    border=Part(g,"BandGasket","Head","GlassBorder")
    rows=[]
    for dr,dz in [(4.72,-5.6),(4.12,-3.14),(3.82,-1.62),(2.97,-.45),
                  (2.14,.13),(1.2,.36),(.62,.39),(-.3,.08),(-1.33,-.48)]:
        pts=[]
        for x,dy in around(146.25+dr,60.5+dr,3.28,n):
            x,y,z=screen(x,dy+8.5)
            pts.append((x,y,z+dz))
        rows.append(pts)
    border.grid(rows,closed=True).done()
    for name,offset,excess in [('Display',.0,.0),('DisplayGlass',.59,1.02)]:
        rows,uv=[],[]
        for q in seq(0.,1.,8*g.k):
            pts=[]; tex=[]
            for x,dy in around(146.25+excess,60.5+excess,3.28,n):
                x,y,z=screen(x*q,dy*q+8.5)
                pts.append((x,y,z+offset))
                tex.append(projection_uv(x,y))
            rows.append(pts)
            uv.append(tex)
        Part(g,name,'Head',name).grid(rows,reverse=True,closed=True,uv=uv if name=='Display' else None).done()

    # Black rubber overmould connecting the helmet to the base seat.
    neck=cubic((88.,-170.),(109.,-166.),(155.,-147.),(174.,-131.),9*g.k)
    neck.extend([(175.1,-129.8),(175.7,-127.6),(175.9,-125.)])
    def collar(r,y,a):
        rise=11.58*max(0.,cos(a))*min(1.,max(0.,(y+170.)/40.))
        return r*sin(a),y+rise,r*cos(a)*(.938 if cos(a)>0 else 1.)
    revolve(Part(g,'NeckCup','Head','SoftTouch'),neck,88*g.k,collar).done()
    revolve(Part(g,"NeckSeal","Head","PortWell"),[(0.,-171.),(97.,-171.),(101.,-168.),(100.,-164.)],
            72*g.k).done()

    stripe=Part(g,"CrownLivery","Head","RacingStripe")
    # A continuous ribbon follows the brow bevel up to the top seam.
    rows=[]
    for delta,dz in roll_profile[:-1]:
        line=[]
        for x in seq(-25.6,25.6,8*g.k):
            y=14.2+(92.25+delta)*(1.-abs(x/(160.45+delta))**2.93)**(1/2.93)
            inset=max(-1.,dz/5.6)
            line.append((x,y+.34*inset,front_surf(x,y)[2]+dz+.34*(1.+inset)))
        rows.append(line)
    for t in seq(0.,1.,23*g.k):
        line=[]
        for x in seq(-25.6,25.6,8*g.k):
            r=sqrt(205**2-x*x)
            y0=14.2+99.9*(1.-abs(x/168.1)**2.93)**(1/2.93)
            a=asin(y0/r)+(pi/2-.009-asin(y0/r))*t
            line.append((x,(r+.326)*sin(a),(r+.326)*cos(a)))
        rows.append(line)
    stripe.grid(rows)


    def band(xa,xb,start,end,na,nb):
        rows=[]
        for s in seq(start,end,nb):
            line=[]
            for x in seq(xa,xb,na):
                if s<=205*pi/2:
                    r=sqrt(205**2-x*x)+.315
                    y,z=r*cos(s/205),-r*sin(s/205)
                else:
                    y=205*pi/2-s
                    z=-sqrt((shell_r(y)+.31)**2-x*x)
                line.append((x,y,z))
            rows.append(line)
        stripe.grid(rows)
    step=18.82
    for j in range(11):
        for i in range(3):
            if (j+i)%2==0:
                band((i-1.5)*step,(i-.5)*step,step*(j+1),step*(j+2),2*g.k,2*g.k)
    band(-28.2,28.2,step*13,205*pi/2,8*g.k,12*g.k)
    band(-28.2,28.2,205*pi/2,205*pi/2+126.45,8*g.k,12*g.k)
    stripe.done()

    split=Part(g,'CrownSplit','Head','CrownJoint')
    rows=[]
    for z in [-.211,.211]:
        line=[]
        for xside in (-1,1):
            if xside<0:
                line += [(-shell_r(y)+.702,y,z) for y in seq(-128.,0.,12*g.k,False)]
                line += [(-(205-.702)*cos(a),(205-.702)*sin(a),z) for a in seq(0.,pi,80*g.k,False)]
            else:
                line += [(shell_r(y)-.702,y,z) for y in seq(0.,-128.,12*g.k)]
        rows.append(line)
    split.grid(rows,reverse=True).done()


def shield_point(k, v, depth):
    # A domed bridge sweeps into two nearly flat flared side panels. Rotation
    # about the local X axis changes the shield from overhead to face covering.
    z=-.6+117.4*v
    stop=24.0-100.0*sqrt(max(0.,1.-v*v))
    crown=sqrt(223.5**2-z*z)
    a=k*acos(stop/crown)
    y=crown*cos(a)
    x=(220.*sin(a) if y>0 else (1 if k>=0 else -1)*(220.+4.58*(y/76.)**2))
    # Offset both optical surfaces along their shared normal.
    if y>0:
        nu=unit(np.array([x/220.**2,y/(crown**2),z*cos(a)**2/(crown**2)]))
    else:
        nu=unit(np.array([1 if k>=0 else -1,-9.16*y/76**2,0.]))
    return np.array([x,y,z])-nu*depth


def build_visor(g):
    nv=26*g.k
    nu=62*g.k
    data=[]
    def boundary(a):
        return np.concatenate([a[0,:-1],a[:-1,-1],a[-1,:0:-1],a[:0:-1,0]])
    visor=Part(g,"Visor","VisorPivot","VisorGlass")
    sockets=Part(g,"AxleBores","VisorPivot","VisorRim")
    walls=[[],[]]
    mask=np.zeros((nv,nu),dtype=bool)
    for d in (0.,6.28):
        sheet=np.asarray([[shield_point(u,sin(b),d) for u in seq(-1.,1.,nu)]
                          for b in seq(pi/2,-pi/2,nv)])
        data.append(sheet)
        for i,side in enumerate([-1,1]):
            # A real through-bore clears each mounting post. The moving
            # sheet turns freely under the stationary pin and outer cap.
            start=(1 if side<0 else 52)*g.k
            end=(10 if side<0 else 61)*g.k
            lo,hi=9*g.k,18*g.k
            mask[lo:hi,start:end]=True
            ring=boundary(sheet[lo:hi+1,start:end+1])
            projected=ring[:,1:]
            inner=unit(projected)*34.86
            rows=[ring]
            for f in seq(0.,1.,3*g.k)[1:]:
                row=[]
                for y,z in projected*(1-f)+inner*f:
                    if y>0:
                        q=sqrt(1.-y*y/(223.5**2-z*z))
                        x=220.*q-d/q
                    else:
                        x=220.+4.58*(y/76)**2-d
                    row.append((side*x,y,z))
                rows.append(row)
            walls[i].append(rows[-1])
            visor.grid(rows,closed=True,reverse=d>0)
        visor.grid(sheet,reverse=d>0,exclude=mask)
    visor.done()
    for section in walls:sockets.grid(section,closed=True)
    sockets.done()
    outer,inner=[boundary(a) for a in data]
    tangent=unit(np.roll(outer,-1,axis=0)-np.roll(outer,1,axis=0))
    outward=unit(np.cross(tangent,outer-inner))
    rows=[outer*(1-t)+inner*t+outward*1.33*sin(t*pi)
          for t in seq(0.,1.,5*g.k)]
    Part(g,"RolledOpticalEdge","VisorPivot","VisorRim").grid(rows,closed=True,reverse=True).done()

    for side,label in [(-1,'L'),(1,'R')]:
        def hinge(r,h,a):return (side*h,r*cos(a),side*r*sin(a))
        def face_uv(r,h,a,i):return (.5+.5*r*cos(a)/30.,.5-.5*r*sin(a)/30.)
        def turn(name,material,profile,parent='Head',uv=None):
            return revolve(Part(g,name+label,parent,material),profile,56*g.k,hinge,
                           make_uv=uv).done()
        turn("CheekBoss","HelmetPaint",
             [(30.,197.),(41.,199.1),(41.,201.),(39.7,203.6),(36.,204.8),
              (34.5,206.8),(34.,209.5),(32.3,210.6),(26.46,210.73),
              (26.4,221.),(25.7,222.5),(19.3,223.),(0.,223.)])
        turn("PivotWasher","Bushing",
             [(33.95,210.94),(33.95,220.85),(39.8,221.3),(41.84,222.),(42.12,223.2),
              (41.7,224.45),(40.85,225.02),(39.,225.25),(32.66,225.21),
              (32.18,224.38),(32.12,221.49),(27.01,221.49),(27.01,210.94),
              (33.95,210.94)],'VisorPivot')
        turn("PivotSeal","PortWell",
             [(0.,222.),(30.9,222.),(31.7,222.8),(31.7,224.),
              (31.1,225.25),(29.,225.6),(0.,225.6)])
        turn("PivotChamfer","SteelEdge",
             [(27.4,224.5),(30.9,224.83),(30.96,227.7),
              (30.48,228.4),(29.,229.35),(28.1,229.45),(27.4,224.5)])
        turn("PivotCap","HingeMetal",
             [(29.77,228.88),(29.55,229.33),(28.96,229.85),(27.3,230.),
              (0.,230.07)],uv=face_uv)


def radius(y):
    if y<=216:
        t=y-68.
        return 180.-.075*t-.00047*t*t
    t=min(1.,(y-216.)/45.)
    return 110.+(radius(216.)-110.-9.42*t)*sqrt(1.-t*t)


def body_pt(a,y,d=0.):
    r=radius(y)+d
    return (r*sin(a),y,r*cos(a))


def body_uv(rows):
    return [[(atan2(x,z)*175./51.,y/51.) if z>=0 or x>=0 else
             ((atan2(x,z)+TAU)*175./51.,y/51.) for x,y,z in row] for row in rows]


def on_body(angle, y, u, v, d=.0):
    return body_pt(angle+u/radius(y+v),y+v,d)


def capsule(u,v,w,h,r):
    x,y=abs(u*w),abs(v*h)
    a,b=w-r,h-r
    if x<=a or y<=b:return u*w,v*h
    q=x*x+y*y
    m=x*a+y*b
    t=(m+sqrt(max(0.,m*m-q*(a*a+b*b-r*r))))/q
    return u*w*t,v*h*t


def build_base(g):
    # All openings are cut into one continuous surface. The front stripe
    # follows the taper and has a genuine microphone bore.
    body=Part(g,"AluminiumHousing","Base","BodyPaint")
    stripe=Part(g,"BaseLivery","Base","RacingStripe")
    cavities=Part(g,"PortCavities","Base","PortWell")
    lip=Part(g,"USBShield","Base","SocketAlloy")
    lamp=Part(g,"IndicatorLens","Base","StatusLamp")
    k=g.k
    def patch(what,rows,reverse=False,closed=False):
        what.grid(rows,reverse=reverse,closed=closed,
                  uv=body_uv(rows) if what.material=='BodyPaint' else None)
    y_grid=(seq(68.,100.,3*k,False)+seq(100.,192.,23*k,False)
            +seq(192.,208.55,2*k,False)+seq(208.55,226.55,8*k,False)
            +[216.+45.*sin(t) for t in seq(asin(10.55/45.),pi/2,12*k)])
    def heights(a,b):
        return [y for y in y_grid if a-.0001<=y<=b+.0001]
    def wheel(label,theta,y,aw,ah,rr,a_pad,y_pad,n):
        # Bounding angles of the rectangular patch.
        a_min=lambda t:theta-asin(a_pad/radius(t if label=="PickUp" else y))
        a_max=lambda t:theta+asin(a_pad/radius(t if label=="PickUp" else y))
        return (label,theta,y,aw,ah,rr,a_min,a_max,y_pad,n*k)
    port=pi
    pin=port-.422
    glow=port+.422
    mic=-radians(54.8)
    power=-mic
    holes=[wheel('Mic',mic,148.,20.85,34.05,20.85,32.,44.,12),
           wheel('PickUp',0.,217.55,4.15,4.15,4.15,25.6,9.,8),
           wheel('Power',power,148.,20.85,34.05,20.85,32.,44.,12),
           wheel('Reset',pin,122.,4.62,4.62,4.62,9.,10.,8),
           wheel('USB',port,122.,35.18,13.22,10.16,46.,22.,16),
           wheel('Indicator',glow,122.,7.44,4.15,4.14,12.,10.,8)]
    def full(what,ang_min,ang_max,ya,yb,nu):
        rows=[[body_pt(ang_min(y)+(ang_max(y)-ang_min(y))*t,y)
               for t in seq(0.,1.,nu)] for y in heights(ya,yb)]
        patch(what,rows)
    last=lambda y:-pi/2
    for label,theta,cy,aw,ah,rr,left,right,y_pad,n in holes:
        what=stripe if label=="PickUp" else body
        span=left(142.)-last(142.)
        full(body,last,left,68.,261.,max(3,round(20*k*span)))
        my,My=cy-y_pad,cy+y_pad
        full(what,left,right,68.,my,n)
        full(what,left,right,My,261.,n)
        last=right
        outline=square(n,len(heights(my,My))-1)
        def loop(expansion=.0,depth=.0):
            return [on_body(theta,cy,*capsule(u,v,aw+expansion,ah+expansion,rr+expansion),depth)
                    for u,v in outline]
        def rings(what,spec):
            patch(what,[loop(*param) for param in spec],closed=True)
        def disk(what,q,depth):
            patch(what,[loop(q,depth),[body_pt(theta,cy,depth)]*len(outline)],closed=True)
        rows=[]
        for t in seq(0,1,4*k):
            ring=[]
            for u,v in outline:
                x,y=capsule(u,v,aw+1.1,ah+1.1,rr+1.1)
                y=cy+y*(1-t)+y_pad*v*t
                a0=theta+x/radius(y)
                a=a0*(1-t)+t*(left(y)+(right(y)-left(y))*(u+1.)*.5)
                ring.append(body_pt(a,y))
            rows.append(ring)
        patch(what,rows,True,True)
        rings(what,[(1.1,.0),(.41,-.061),(.09,-.267),(-.081,-.67),(-.14,-1.02)])
        if label in ('Mic','Power'):
            rings(cavities,[(-.14,-1.02),(-.14,-2.47),(-1.41,-2.47),(-1.41,-1.01)])
            button=Part(g,label+"Key","Base","BodyPaint")
            rings(button,[(-1.41,-1.01),(-1.41,-.52),(-1.62,-.22),(-2.,-.075),(-2.56,-.052)])
            points=[]
            for t in seq(1.,0.,5*k):
                points.append([on_body(theta,cy,x*t,y*t,-.052)
                    for x,y in (capsule(u,v,aw-2.56,ah-2.56,rr-2.56) for u,v in outline)])
            patch(button,points,closed=True)
            button.done()
        if label in ('PickUp','Reset'):
            rings(cavities,[(-.14,-1.02),(-.27,-1.7),(-.27,-7.1)])
            disk(cavities,-.27,-7.1)
        if label=="USB":
            rings(lip,[(-.14,-1.02),(-.21,-1.51),(-.35,-1.9),(-.72,-2.12),(-1.89,-2.25),
                       (-2.45,-2.66),(-2.67,-3.),(-2.68,-5.7)])
            rings(cavities,[(-2.68,-5.7),(-2.79,-18.1)])
            disk(cavities,-2.79,-18.1)
        if label=="Indicator":
            rings(cavities,[(-.14,-1.02),(-.67,-1.31)])
            rings(lamp,[(-.67,-1.31),(-.67,-.34),(-.83,.03),(-1.4,.25),(-2.56,.41)])
            disk(lamp,-2.56,.41)
    full(body,last,lambda y:1.5*pi,68.,261.,20*k)
    body.done()
    stripe.done()
    cavities.done()
    lip.done()
    lamp.done()

    revolve(Part(g,"UpperSeat","Base","SoftTouch"),
            [(110.1,260.92),(109.,261.35),(101.,261.88),(0.,261.88)],80*k).done()
    revolve(Part(g,"GrilleGasket","Base","PortWell"),
            [(0.,66.22),(178.,66.22),(179.7,66.75),(179.84,67.57),(179.49,68.05),(0.,68.05)],98*k).done()

    # USB-C tongue, bevel and two independent banks of recessed contacts.
    tongue=Part(g,'USBTongue','Base','Tongue')
    tongue.grid([[on_body(port,122.,u,v,z)
                  for u,v in rounded_rect(24.+r,3.05+r,1.23+r,5*k)]
                  for r,z in [(0.,-18.),(0.,-5.5),(-.33,-5.03),(-.88,-4.72)]]
                  +[[body_pt(port,122.,-4.72)]*(4*(5*k+1))],closed=True).done()
    contacts=Part(g,"USBCContacts","Base","Contacts")
    for row in (-1,1):
        for u in seq(-19.,19.,11):
            contacts.grid([[on_body(port,122.,u+x,row*3.097,d) for x in [-.852,.852]]
                           for d in [-17.,-7.64]],reverse=row>0)
    contacts.done()

    # Debossed mic and power symbols. Stroke widths follow the metal surface.
    icon=Part(g,"ButtonInk","Base","Ink")
    def mark(mesh,a,cy,pts,width,offset=.13,cap=False):
        refined=[]
        for p,q in zip(pts[:-1],pts[1:]):
            count=max(1,round(hypot(q[0]-p[0],q[1]-p[1])*.51*k))
            refined.extend([(x*(1-t)+a1*t,y*(1-t)+b1*t)
                            for (x,y),(a1,b1) in [(p,q)] for t in seq(0.,1.,count,False)])
        vec=np.asarray(refined+[pts[-1]],float)
        t=unit(np.gradient(vec,axis=0))
        n=np.stack((-t[:,1],t[:,0]),axis=-1)
        rows=[]
        for q in [-.5,.5]:
            rows.append([on_body(a,cy,x,y,offset) for x,y in vec+q*width*n])
        mesh.grid(rows)
        if cap:
            for xx,yy in [pts[0],pts[-1]]:
                verts=[on_body(a,cy,xx+width*.5*cos(q),yy+width*.5*sin(q),offset)
                       for q in seq(0.,TAU,12*k,False)]
                mesh.grid([verts,[on_body(a,cy,xx,yy,offset)]*len(verts)],closed=True)
    def arc(x,y,r,start,end,count=18):
        return [(x+r*cos(t),y+r*sin(t)) for t in seq(start,end,count*k)]
    mark(icon,mic,148.,arc(0.,4.,4.43,0.,pi)+arc(0.,-.8,4.43,pi,TAU)+[(4.43,4.)],1.99)
    mark(icon,mic,148.,arc(0.,-.8,9.22,pi,TAU),2.1,cap=True)
    mark(icon,power,148.,arc(0.,-.77,9.03,radians(116),radians(424),32),2.06,cap=True)
    mark(icon,power,148.,[(0.,.62),(0.,10.21)],2.07,cap=True)
    icon.done()

    # Rear printing is built from short vector strokes. No imported typeface.
    word=Part(g,"RearMark","Base","Ink")
    def ink(p,w=3.64):
        mark(word,port,215.35,p,w,.31)
    ink([(-50.,7.16),(-38.,-7.1)],4.41)
    ink([(-50.,-7.1),(-38.,7.16)],4.41)
    for x in [-30.8,49.91]:ink([(x,-7.2),(x,7.21)],3.96)
    ink([(-22.81,5.97)]+arc(-16.35,1.38,4.59,pi*.5,0.,14)+[(-11.76,-6.35)],3.7)
    ink([(-11.76,1.04),(-18.4,1.04)]+arc(-18.4,-2.42,3.46,pi/2,1.5*pi,12)[1:]
        +[(-14.04,-5.89),(-11.85,-5.06)],3.36)
    letter=[(x+3.2,y) for x,y in around(6.66,6.1,2.44,7*k)]
    ink(letter+[letter[0]],3.64)
    ink([(17.1,-7.15)]+arc(23.,1.04,5.88,pi,0.,15)+[(28.9,-7.15)],3.95)
    ink(arc(34.8,1.04,5.88,pi,0.,15)+[(40.7,-7.15)],3.95)
    word.done()


def build_speaker(g):
    k=g.k
    part=Part(g,'KnittedGrille','Base','SpeakerWeave')
    prof=cubic((133.,10.55),(152.,10.64),(166.18,13.66),(173.5,28.84),9*k)
    prof+=cubic(prof[-1],(179.1,40.59),(179.9,51.96),(179.98,63.8),8*k)[1:]
    prof += [(179.88,65.4),(179.28,66.18),(178.3,66.74),(174.6,67.1)]
    lengths=[0.]
    for (a,b),(x,y) in zip(prof,prof[1:]):
        lengths.append(lengths[-1]+hypot(x-a,y-b))
    repeats=36
    pitch=TAU*179.98/repeats
    if g.studio:
        # Give the fibres physical relief in the master. In the small GLB
        # the same weave is represented by its normal and albedo maps only.
        segs=repeats*42
        u=np.linspace(0.,repeats,segs+1)[None,:]
        a=u*TAU/repeats
        s,c=np.sin(a),np.cos(a)
        x=np.linspace(0.,lengths[-1],113)
        v=-x[:,None]/pitch
        r=np.interp(x,lengths,np.asarray(prof)[:,0])[:,None]
        y=np.interp(x,lengths,np.asarray(prof)[:,1])[:,None]
        dr,dy=np.gradient(r[:,0]),np.gradient(y[:,0])
        nr,ny=unit(np.stack((dy,-dr),axis=-1)).T
        w=np.minimum(1.,np.minimum(x/7.,(lengths[-1]-x)/3.1))
        depth=1.67*(woven_relief(u,v)-.699)*w[:,None]
        r=r+nr[:,None]*depth
        y=y+ny[:,None]*depth
        part.grid(np.stack((r*s,y,r*c),axis=2),
                  uv=np.stack(np.broadcast_arrays(u,v),axis=2))
        bottom=np.linspace(0.,133.,142)[:,None]
        x,z=bottom*s,bottom*c
        u,v=x/pitch,z/pitch
        depth=1.67*(woven_relief(u,v)-.699)*np.minimum(1.,(133.-bottom)/6.5)
        part.grid(np.stack((x,10.55-depth,z),axis=2),uv=np.stack((u,v),axis=2))
    else:
        revolve(part,prof,112,make_uv=lambda r,h,a,i:(a/TAU*repeats,-lengths[i]/pitch))
        revolve(part,[(0.,10.55),(133.,10.55)],112,
                make_uv=lambda r,h,a,i:(r*sin(a)/pitch,r*cos(a)/pitch))
    part.done()
    shoe=Part(g,'FootRails','Base','SoftTouch')
    sole=Part(g,'RubberFeet','Base','Rubber')
    for side in (-1,1):
        def bend(u,v,y):
            return side*(136.4+v)*cos(u/136.4),y,(136.4+v)*sin(u/136.4)
        rows=[]
        for r,y in [(23.74,14.05),(23.97,11.56),(23.58,10.29),(22.76,9.41),
                    (21.9,9.17),(21.6,9.88),(20.78,9.93),(20.1,9.14),
                    (17.6,8.81),(10.3,8.71),(0.,8.71)]:
            rows.append([bend(*capsule(x,z,86.16+r,r,r),y) for x,z in square(24*k)])
        shoe.grid(rows,closed=True,reverse=side>0)
        for pos in [-1.,1.]:
            x,_,z=bend(86.16*pos,0.,0.)
            revolve(sole,[(.0,0.),(11.4,.0),(12.75,.22),(13.48,.92),(13.9,2.15),
                          (14.24,7.9),(15.04,8.53),(16.3,8.69),(17.1,9.45)],
                    34*k,lambda r,y,a:(x+r*sin(a),y,z+r*cos(a)))
    shoe.done()
    sole.done()


def build(path,studio=False,finish='yellow',motion=False):
    g=GLB(studio,finish)
    build_helmet(g)
    build_visor(g)
    build_base(g)
    build_speaker(g)
    if motion:g.visor_animation()
    g.save(Path(path))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--studio",action="store_true",help="twice the linear tessellation and texture sampling")
    parser.add_argument("--finish",choices=list(FINISHES),default='yellow')
    parser.add_argument('--motion',action='store_true',help='include a three-second visor animation')
    parser.add_argument('--out',type=Path)
    args=parser.parse_args()
    default='OrbitDesk'+('-Studio' if args.studio else '')+('-Silver' if args.finish=='silver' else '')
    default+=('-Motion' if args.motion else '')+'.glb'
    build(args.out or Path(__file__).with_name(default),args.studio,args.finish,args.motion)


if __name__=="__main__":
    main()

