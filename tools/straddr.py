import sys,struct
path=sys.argv[1]; needles=[s.encode() for s in sys.argv[2:]]
d=open(path,'rb').read()
ncmds=struct.unpack_from('<I',d,16)[0]; off=32; segs=[]
for _ in range(ncmds):
    cmd,sz=struct.unpack_from('<II',d,off)
    if cmd==0x19:
        name=d[off+8:off+24].rstrip(b'\0'); vm,vs,fo,fs=struct.unpack_from('<QQQQ',d,off+24); segs.append((name,vm,fo,fs))
    off+=sz
for n in needles:
    i=d.find(n)
    while i!=-1:
        s=d.rfind(b'\0',0,i)+1
        for name,vm,fo,fs in segs:
            if fo<=s<fo+fs and name!=b'__LINKEDIT': print(hex(vm+s-fo), name.decode(), d[s:d.find(b'\0',s)][:70])
        i=d.find(n,i+1)
