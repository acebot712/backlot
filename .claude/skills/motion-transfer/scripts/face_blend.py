"""blend.py BODY.mp4 FACE.mp4 OUT.mp4: the close-up pass's face laid over the full-body clip, at 1.5 times its size.
Both follow the same movement, so the face is placed by the eyes, nose and mouth found in each."""
import cv2,numpy as np,subprocess,sys,os
from concurrent.futures import ThreadPoolExecutor
body,face,out=sys.argv[1:4];U=1.5;W,H=1056,1920;os.makedirs('bB',exist_ok=True);os.makedirs('bF',exist_ok=True)
p=[subprocess.Popen(c.split()) for c in (f'ffmpeg -v error -y -i {body} -vf scale=1408:2560:flags=lanczos -q:v 2 bB/%04d.jpg',f'ffmpeg -v error -y -i {face} -q:v 2 bF/%04d.jpg')];[q.wait() for q in p]
def marks(d):
    ps=[subprocess.Popen(['./marks',d,str(m),'4'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True) for m in range(4)];r={}
    for q in ps:
        for l in q.communicate()[0].splitlines():v=l.split();r[int(v[0])]=list(map(float,v[1:]))
    return r
b,f=marks('bB'),marks('bF');cap=cv2.VideoCapture(body);B=[]
while True:
    ok,x=cap.read()
    if not ok:break
    B.append(x)
n=len(B);T=np.full((n,4),np.nan)                      # the face's place in the body clip: a, b, tx, ty
P=lambda v,k:np.float32([[v[0],v[1]],[v[2],v[3]],[v[4],v[5]],[v[6],v[7]]])*k
for i in range(1,n+1):
    if i in b and i in f and b[i][10]>.4 and f[i][10]>.4:
        s,d=P(f[i],1),P(b[i],W/1408);sc,dc=s.mean(0),d.mean(0);s0,d0=s-sc,d-dc
        q=(s0**2).sum();a=(s0*d0).sum()/q;c=(s0[:,0]*d0[:,1]-s0[:,1]*d0[:,0]).sum()/q
        r=np.sqrt((((s0@np.array([[a,c],[-c,a]]))-d0)**2).sum(1).mean())/(b[i][8]*W/1408)
        if r<.09:T[i-1]=[a,c,*(dc-np.array([[a,-c],[c,a]])@sc)]
good=~np.isnan(T[:,0]);print('frames',n,'face placed in',int(good.sum()),'left as drawn',[i for i in range(n) if not good[i]])
def one(i):
    x=cv2.resize(B[i],(W,H),interpolation=cv2.INTER_LANCZOS4)
    if not good[i]:return x
    a,c,tx,ty=T[i];A=np.float32([[a,-c,tx],[c,a,ty]]);im=cv2.imread(f'bF/{i+1:04d}.jpg');v=f[i+1]
    fw=v[8];ey=np.array([(v[0]+v[2])/2,(v[1]+v[3])/2]);mo=np.array(v[6:8]);ctr=ey*.45+mo*.55;ang=np.degrees(np.arctan2(v[3]-v[1],v[2]-v[0]))
    m=np.zeros(im.shape[:2],np.float32);cv2.ellipse(m,(int(ctr[0]),int(ctr[1])),(int(fw*.40),int(fw*.50)),ang,0,360,1,-1);m=cv2.GaussianBlur(m,(0,0),fw*.045)
    near=next((abs(k) for k in sorted(range(-3,4),key=abs) if not (0<=i+k<n and good[i+k]) and 0<=i+k<n),4);m*=min(1,near/3)
    g=cv2.warpAffine(im,A,(W,H),flags=cv2.INTER_AREA).astype(np.float32);M=cv2.warpAffine(m,A,(W,H));x=x.astype(np.float32);k=M>.6
    if k.sum()<50:return x.astype(np.uint8)
    L=cv2.cvtColor(np.uint8(x),cv2.COLOR_BGR2LAB).astype(np.float32);G=cv2.cvtColor(np.uint8(np.clip(g,0,255)),cv2.COLOR_BGR2LAB).astype(np.float32)
    for z in range(3):
        sd=np.clip(L[...,z][k].std()/max(1,G[...,z][k].std()),.85,1.15);G[...,z]=(G[...,z]-G[...,z][k].mean())*sd+L[...,z][k].mean()
    # a hand or an arm over the face sits a little differently in each clip: where the two disagree broadly, keep the body clip
    w=fw*np.hypot(a,c);d=cv2.GaussianBlur(np.abs(cv2.GaussianBlur(G,(0,0),w*.05)-cv2.GaussianBlur(L,(0,0),w*.05)).max(2),(0,0),w*.04)
    low=np.zeros((H,W),np.float32);yy,xx=np.mgrid[0:H,0:W];dn=A[:,:2]@(mo-ey);dn/=np.linalg.norm(dn);q=A[:,:2]@mo+A[:,2]
    low=np.clip(((xx-q[0])*dn[0]+(yy-q[1])*dn[1])/(w*.10)+.2,0,1)      # only from the mouth down, where hands cross
    M=M*(1-low*np.clip((d-16)/14,0,1)).astype(np.float32);M=cv2.GaussianBlur(M,(0,0),w*.02)
    g=cv2.cvtColor(np.uint8(np.clip(G,0,255)),cv2.COLOR_LAB2BGR).astype(np.float32);M=M[...,None];return np.uint8(np.clip(x*(1-M)+g*M,0,255))
e=subprocess.Popen(f'ffmpeg -v error -y -f rawvideo -pix_fmt bgr24 -s {W}x{H} -r 16 -i - -i {body} -map 0:v -map 1:a? -c:v libx264 -crf 14 -preset medium -pix_fmt yuv420p -c:a copy {out}'.split(),stdin=subprocess.PIPE)
with ThreadPoolExecutor(6) as ex:
    for x in ex.map(one,range(n)):e.stdin.write(x.tobytes())
e.stdin.close();e.wait()
