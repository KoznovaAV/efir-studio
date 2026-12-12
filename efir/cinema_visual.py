"""Local 3D corridor and illustrated foreground for generated EFIR films."""

import math

import numpy as np

W, H, FPS = 360, 640, 25
py, px = np.mgrid[-1:1:complex(H), -1:1:complex(W)].astype("float32")
px *= .44
py *= -.78
VIGNETTE = np.clip(1.14 - .68 * (px**2 + py**2), .56, 1)
RNG = np.random.default_rng(333)
COARSE = RNG.random((512, 512), dtype="float32")
FINE = RNG.random((1024, 1024), dtype="float32")


def texture(array, u, v, scale):
    edge = array.shape[0]
    uu, vv = u * scale, v * scale
    i, j = np.floor(uu).astype("int32"), np.floor(vv).astype("int32")
    a, b = (uu-i).astype("float32"), (vv-j).astype("float32")
    return ((1-a)*(1-b)*array[j%edge, i%edge] + a*(1-b)*array[j%edge,(i+1)%edge]
            + (1-a)*b*array[(j+1)%edge,i%edge] + a*b*array[(j+1)%edge,(i+1)%edge])


def camera(shot, t, duration):
    fraction = t / duration
    if shot == 0:
        return -.46, 1.56, 2.0+1.1*fraction, -.39+.025*fraction, .035
    if shot == 1:
        gait = 2*math.pi*1.65*t
        return .057*math.sin(gait/2), 1.61+.035*math.cos(gait), 5.2+6.4*fraction, .045*math.sin(gait/2), -.055
    if shot == 2:
        rest = 1-math.exp(-5*t)
        return .18+.018*math.sin(t*2.5),1.57-.026*rest,11.7+.62*rest,.019,-.022
    u = min(1, max(0,(t-.75)/.85))
    return .19+.10*u,1.54+.064*math.sin(u*math.pi),12.32,.05+(math.pi+.11)*u*u*(3-2*u),.025*u


def figure(shot, t, ox, oy, oz, dx, dy, dz, distance):
    if shot < 2:
        return distance, np.zeros_like(distance, dtype=bool)
    z = (23.0-.46*t) if shot == 2 else (7.3+.56*t)
    x = -.15 if shot == 2 else .33
    bend = .028*math.sin(t*3.8)
    gait = .19*math.sin(t*5.4)
    parts = [(x+bend,1.66,z,.145,.185,.14), (x,1.27,z,.28,.38,.18),
             (x,1.02,z,.22,.16,.16),
             (x-.14,.49,z+gait,.104,.49,.11),(x+.14,.49,z-gait,.104,.49,.11),
             (x-.27,1.03,z-gait*.4,.085,.28,.10),(x+.27,1.03,z+gait*.4,.085,.28,.10)]
    closest = distance.copy()
    for xx,yy,zz,rx,ry,rz in parts:
        a=(dx/rx)**2+(dy/ry)**2+(dz/rz)**2
        b=dx*(ox-xx)/rx**2+dy*(oy-yy)/ry**2+dz*(oz-zz)/rz**2
        c=((ox-xx)/rx)**2+((oy-yy)/ry)**2+((oz-zz)/rz)**2-1
        score=b*b-a*c
        hit=(-b-np.sqrt(np.maximum(0,score)))/a
        closest=np.where((score>=0)&(hit>.05)&(hit<closest),hit,closest)
    return closest, closest < distance


def frame(shot, t, duration, *, camera_state=None, signal=None):
    ox,oy,oz,yaw,pitch=camera(shot,t,duration) if camera_state is None else camera_state
    roll = .013*math.sin(t*4+shot) + (.07*math.sin(t*3) if shot==3 and .75<t<1.6 else 0)
    local_x, local_y=px+roll*py,py-roll*px
    cp,sp,cy,sy=math.cos(pitch),math.sin(pitch),math.cos(yaw),math.sin(yaw)
    depth=cp-local_y*sp
    dx=(local_x*cy+depth*sy).astype("float32")
    dy=(local_y*cp+sp).astype("float32")
    dz=(depth*cy-local_x*sy).astype("float32")
    xx=np.where(dx>=0, (1.68-ox)/np.maximum(dx,.0001),(-1.68-ox)/np.minimum(dx,-.0001))
    yy=np.where(dy>=0, (3.05-oy)/np.maximum(dy,.0001),-oy/np.minimum(dy,-.0001))
    zz=np.where(dz>=0, (28-oz)/np.maximum(dz,.0001),-.9-oz)
    zz=np.where(dz>=0,zz,zz/np.minimum(dz,-.0001))
    d=np.minimum(xx,np.minimum(yy,zz))
    wall=d==xx
    floor=(d==yy)&(dy<0)
    ceiling=(d==yy)&(dy>0)
    end=d==zz
    d, silhouette=figure(shot,t,ox,oy,oz,dx,dy,dz,d)
    x,y,z=ox+dx*d,oy+dy*d,oz+dz*d
    u=np.where(wall,z,x+.35*np.where(x<0,1,-1))
    v=np.where(wall|end,y,z)
    mottled=texture(COARSE,u,v,1.8)
    grain=texture(FINE,u,v,19)
    pores=texture(FINE,u+.31,v+.8,57)
    stains=texture(COARSE,u*4,v*.55,3)
    shade=(.79+.43*mottled+.15*grain+.12*pores-.33*np.maximum(0,stains-.48)).astype("float32")
    shade*=np.where(wall,.84+.10*np.clip(y,0,3),np.where(floor,.64,.76))
    along=np.abs((z-.2+.5)%1-.5)
    grout_floor=(along<.019)|(np.abs((x+.26)% .68-.34)<.012)
    pores_floor=(stains>.71)&(grain>.47)
    shade*=np.where(floor&grout_floor,.52,1)
    shade*=np.where(wall&(y<.24),.52,1)
    shade*=np.where(wall&(np.abs((z-1.3)%4.8-2.4)<.16),.63,1)
    shade*=np.where(wall&(abs(y-.73)<.012),1.14,1)
    door_center=6.65+4.8*np.floor((z-4.25)/4.8)
    door_delta=abs(z-door_center)
    recess=wall&(door_delta<.49)&(y<2.25)
    jamb=wall&(door_delta<.54)&(y<2.30)&(~recess)
    shade*=np.where(recess,.36+.12*grain,np.where(jamb,1.24,1))
    handle=recess&(abs(y-1.01)<.037)&(abs(z-door_center-.35)<.084)
    inset_end=end&(abs(x)<.85)&(y<2.37)
    shade*=np.where(inset_end,.26,1)
    panel=wall&(x<0)&(abs(z-5.12)<.31)&(abs(y-1.52)<.38)
    panel_face=panel&(abs(z-5.12)<.28)&(abs(y-1.52)<.344)
    shade*=np.where(panel,np.where(panel_face,.38,1.32),1)
    panel_louvers=panel_face&(y>1.52)&(y<1.745)&(abs(z-5.12)<.23)&(((y-1.52)*65)%1<.31)
    shade*=np.where(panel_louvers,.29,1)
    led=panel_face&(abs(y-1.33)<.022)&(abs(z-5.09)<.024)

    lamp_z=2.15+3.8*np.round((z-2.15)/3.8)
    room_light=.20*np.exp(-((z-lamp_z)*.72)**2)/(1 + .16*x*x + .07*(y-2.98)**2)
    fl=1 if shot<2 else (.32 if math.sin(39*t)> .75 and t>1.35 else .86+.09*math.sin(t*5.3))
    lamp_active=np.where(np.rint(lamp_z/3.8)%3==1,.43,1)*fl
    room_light*=lamp_active
    spot_x=.10*math.sin(t*2.35)
    beam=np.exp(-((local_x-spot_x)**2*8.5+(local_y+.10)**2*4.3))
    beam*= (.74 if shot in (1,2) else .42)
    flashlight=beam/(1+.043*d*d)
    shade*=room_light+flashlight+.053
    shade*=np.where(ceiling&(abs(x)>.85),.80,1)
    reflected=floor*np.exp(-3.0*x*x)*np.exp(-5.5*((z-lamp_z)*.40)**2)
    reflected *= np.where(pores_floor,.061,.034)*lamp_active
    tube=ceiling&(abs(x)<.167)&(abs(z-lamp_z)<.36)
    fixture=ceiling&(abs(x)<.28)&(abs(z-lamp_z)<.46)
    shade=np.where(fixture,shade*.45,shade)
    shade*=np.where(silhouette,.092,1)
    haze=np.minimum(.28,.010*d) * np.exp(-.21*abs(x))
    rgb=(shade[:,:,None]*np.array([.71,.83,.79])
         +reflected[:,:,None]*np.array([.65,.86,.82])
         +haze[:,:,None]*np.array([.16,.28,.25]))
    rgb += tube[:,:,None]*lamp_active[:,:,None]*np.array([.92,.93,.75])
    rgb += handle[:,:,None]*.14
    pulse = .72+.28*math.sin(t*8) if signal is None else signal
    rgb += led[:,:,None]*np.array([1.0,.30,.055])*pulse
    rgb *= VIGNETTE[:,:,None]
    rgb = np.sqrt(np.clip(rgb,0,1))*.92
    rgb += (RNG.random((H,W,1),dtype="float32")-.5)*.039
    rgb[::3]*=.94
    if shot==3 and duration-t<.25:
        rgb*=max(0,(duration-t-.055)/.195)
    return np.clip(rgb*255,0,255).astype("uint8")


Y, X = np.ogrid[:H, :W]


def illustrated(image, t, speaker, emotion, *, close, amplitude):
    """Composite an original animated character with lip movement from the speech envelope."""
    result = ((image // 17) * 17).copy()
    center = (181 if close else 221) + 4 * math.sin(t * 2.15)
    top = (332 if close else 380) + 3 * math.sin(t * 3.2)
    scale = 1.11 if close else .83
    x, y = (X - center) / scale, (Y - top) / scale
    ink = (23, 27, 33)
    coat = (112, 69, 57) if speaker == "operator" else (68, 83, 113)
    skin = (205, 153, 119) if speaker == "operator" else (175, 145, 133)

    def ellipse(cx, cy, rx, ry, color):
        result[((x-cx)/rx)**2 + ((y-cy)/ry)**2 <= 1] = color

    ellipse(0, 144, 126, 94, ink)
    ellipse(0, 151, 121, 94, coat)
    ellipse(0, 90, 32, 30, ink)
    ellipse(0, 93, 27, 28, skin)
    ellipse(-56, 14, 15, 24, ink)
    ellipse(56, 14, 15, 24, ink)
    ellipse(-55, 14, 10, 18, skin)
    ellipse(55, 14, 10, 18, skin)
    ellipse(0, 2, 62, 78, ink)
    ellipse(0, 8, 56, 69, skin)
    ellipse(-11, -44, 46, 25, (41, 35, 39))
    if speaker == "operator":
        ellipse(0, -56, 60, 27, ink)
        ellipse(0, -45, 62, 12, (60, 67, 68))
        ellipse(-52, 18, 9, 22, (51, 63, 70))
    else:
        ellipse(45, -37, 15, 24, (47, 40, 48))
    gaze = 3.2 * math.sin(t * 2.9)
    blink = (t + .16) % 3.1 < .12
    eyebrow = {"calm": 0, "uneasy": -3, "urgent": -7}[emotion]
    for side in (-1, 1):
        ellipse(side*24, -10+eyebrow, 15, 3.3, ink)
        ellipse(side*24, 3, 14, 1.4 if blink else 6.8, ink)
        if not blink:
            ellipse(side*24, 2.4, 11, 4.5, (221, 208, 185))
            ellipse(side*24+gaze, 2.4, 3.6, 4.1, ink)
    ellipse(6, 23, 7, 3.0, (147, 100, 83))
    ellipse(0, 47, 16, 2.6 + min(17, amplitude * 108), ink)
    ellipse(-70, 129, 28, 9, (169, 118, 88))
    return result
