import sys,struct,subprocess,bisect
path=sys.argv[1]; addr=int(sys.argv[2],16); n=int(sys.argv[3])
d=open(path,'rb').read()
ncmds=struct.unpack_from('<I',d,16)[0]; off=32; segs=[]
for _ in range(ncmds):
    cmd,sz=struct.unpack_from('<II',d,off)
    if cmd==0x19:
        vm,vs,fo,fs=struct.unpack_from('<QQQQ',d,off+24); segs.append((vm,fo,fs))
    off+=sz
def fo(va):
    for vm,f,fs in segs:
        if vm<=va<vm+fs: return va-vm+f
syms={}
for l in subprocess.run(['nm','-C',path],capture_output=True,text=True).stdout.splitlines():
    p=l.split(' ',2)
    if len(p)==3 and p[0].strip(): syms.setdefault(int(p[0],16),p[2])
keys=sorted(syms)
for i in range(n):
    raw=struct.unpack_from('<Q',d,fo(addr+8*i))[0]
    t=(raw&0xFFFFFFFFF) if raw>>63==0 and raw else raw
    if raw>>62: t=raw  # bind
    j=bisect.bisect_right(keys,t)-1
    nm=syms.get(t) or (syms[keys[j]]+'+%#x'%(t-keys[j]) if j>=0 else '?')
    print('%3d +%#05x %#x %s'%(i,8*i,t,nm[:110]))
