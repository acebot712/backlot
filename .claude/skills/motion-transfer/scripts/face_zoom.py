import numpy as np,cv2,subprocess,json
N=1167;K=np.full((N,3),np.nan)
for l in open('mk.txt'):
    v=l.split();p=list(map(float,v[1:]))
    if p[10]>.4:K[int(v[0])-1]=[(p[0]+p[2])/2*.4+p[4]*.6,(p[1]+p[3])/2*.4+p[5]*.6,p[8]]
for c in range(3):
    ok=~np.isnan(K[:,c]);K[:,c]=np.interp(np.arange(N),np.where(ok)[0],K[ok,c])
def g(a,s):
    r=int(s*3);k=np.exp(-.5*(np.arange(-r,r+1)/s)**2);k/=k.sum();return np.convolve(np.pad(a,r,'edge'),k,'valid')
X,Y,W=g(K[:,0],2.5),g(K[:,1],2.5),g(K[:,2],7)
Z=W*3.0/2                                     # half the window, in the 1440 wide frame
json.dump([X.tolist(),Y.tolist(),Z.tolist()],open('zoom.json','w'))
T=960;e=subprocess.Popen(f'ffmpeg -v error -y -f rawvideo -pix_fmt bgr24 -s {T}x{T} -r 30 -i - -i dance.mp4 -map 0:v -map 1:a -c:v libx264 -crf 12 -pix_fmt yuv420p -c:a copy zoom.mp4'.split(),stdin=subprocess.PIPE)
for i in range(N):
    f=cv2.imread(f'dfr/{i+1:04d}.jpg');s=T/(2*Z[i]);A=np.float32([[s,0,T/2-s*X[i]],[0,s,T/2-s*(Y[i]+Z[i]*.12)]])
    e.stdin.write(cv2.warpAffine(f,A,(T,T),flags=cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE).tobytes())
e.stdin.close();e.wait();off=np.hypot(K[:,0]-X,K[:,1]-Y)/W;print('head off centre, in face widths: max',off.max().round(2))
