"""Windows client to a private loopback-only QEMU console, using the existing pinned VM host key."""
import argparse,collections,hashlib,json,os,queue,re,struct,subprocess,sys,threading,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
HEADER=struct.Struct('>IIB32sQQQ')
def read_packet(stream,size):
    out=bytearray()
    while len(out)<size:
        got=stream.read(size-len(out))
        if not got:raise ConnectionError('Display closed')
        out.extend(got)
    return bytes(out)

class Transport:
    def __init__(self,target):
        if not re.fullmatch(r'current|b[0-9]+',target):raise ValueError('Invalid session')
        ssh=Path(os.environ['SystemRoot'])/'System32/OpenSSH/ssh.exe'
        hosts=ROOT/'enuma-vm-hosts'
        key=ROOT/'enuma-vm-key'
        if not (hosts.is_file() and key.is_file()):raise FileNotFoundError()
        self.p=subprocess.Popen([str(ssh),'-T','-a','-x','-p','22857','-i',key.name,
            '-o','UserKnownHostsFile=./'+hosts.name,'-o','StrictHostKeyChecking=yes',
            '-o','IdentitiesOnly=yes','-o','BatchMode=yes','-o','ConnectTimeout=7',
            '-o','ServerAliveInterval=5','-o','ServerAliveCountMax=3','-o','LogLevel=ERROR',
            'ubuntu@127.0.0.1','python3','-Bu','lab/tools/display-stream.py',target,'2'],
            cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW)
        self.digest=None
        self.number=None
        self.target=target

    def exchange(self,values):
        if len(values)>32:raise ValueError()
        self.p.stdin.write(json.dumps(values,separators=(',',':')).encode('ascii')+b'\n')
        self.p.stdin.flush()
        n,vm,accepted,digest,*self.totals=HEADER.unpack(read_packet(self.p.stdout,HEADER.size))
        if self.number not in (None,vm) or self.target not in ('current','b'+str(vm)):raise ValueError('Unexpected session')
        self.number=vm
        if n>12<<20 or accepted not in (0,1):raise ValueError()
        frame=read_packet(self.p.stdout,n)
        if frame:
            if hashlib.sha256(frame).digest()!=digest or frame[:8]!=b'\x89PNG\r\n\x1a\n':raise ValueError()
            width,height=struct.unpack('>II',frame[16:24])
            if not (1<=width<=4096 and 1<=height<=4096):raise ValueError()
            self.digest=digest
        if self.digest!=digest:raise ValueError('Incomplete frame')
        return bool(accepted),frame

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=3)
        except (subprocess.TimeoutExpired,BrokenPipeError):
            self.p.terminate()
            self.p.wait(timeout=3)
        finally:self.p.stdout.close()

def probe(target,test_input):
    stream=Transport(target)
    try:
        for step in range(4):
            actions=[]
            if test_input and step==1:actions=[['move',16300,14300],['key','shift',True]]
            if test_input and step==2:actions=[['move',17100,15100],['release']]
            ok,png=stream.exchange(actions)
            if not ok and actions:raise RuntimeError('Guest paused for sampling')
            print('b%d, received %d bytes, QMP running %s, SHA-256 %s'%(stream.number,len(png),ok,stream.digest.hex()))
            time.sleep(.22)
        print('PASS: authenticated transport, display packets and digest, exercised pointer and Shift:',test_input)
        print('Cumulative system read / Data read / Data written in bytes',*stream.totals)
    finally:stream.close()

class Channel:
    def __init__(self,target):
        self.target=target
        self.actions=collections.deque()
        self.updates=queue.SimpleQueue()
        self.stop=threading.Event()
        self.cv=threading.Condition()
        self.worker=threading.Thread(target=self.loop,daemon=True)
        self.worker.start()
    def send(self,item):
        with self.cv:
            if item==['release']:
                self.actions.clear()
            elif len(self.actions)>=128:
                self.actions.clear()
                self.actions.append(['release'])
            if item[0]=='move' and self.actions and self.actions[-1][0]=='move':
                self.actions[-1]=item
            else:self.actions.append(item)
            self.cv.notify()
    def close(self):
        self.stop.set()
        with self.cv:self.cv.notify()
    def loop(self):
        stream=None
        try:
            stream=Transport(self.target)
            batch=[]
            while not self.stop.is_set():
                with self.cv:
                    while self.actions and len(batch)<24:
                        item=self.actions.popleft()
                        if item==['release']:batch.clear()
                        batch.append(item)
                ok,png=stream.exchange(batch)
                if ok:batch.clear()
                self.updates.put((stream.number,ok,png,stream.totals))
                with self.cv:
                    if not self.actions or not ok:self.cv.wait(.15 if not png else .085)
        except Exception:self.updates.put((None,False,b'',None))
        finally:
            if stream:stream.close()
def arguments():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('target',nargs='?',default='current')
    p.add_argument('--probe',action='store_true')
    p.add_argument('--test-input',action='store_true')
    p.add_argument('--test-layout',action='store_true')
    args=p.parse_args()
    if not re.fullmatch(r'current|b[0-9]+',args.target) or (args.test_input and not args.probe):p.error('Invalid options')
    return args

if __name__=='__main__':
    args=arguments()
    if args.probe:probe(args.target,args.test_input)
    else:
        from enuma_window import run
        run(Channel,args.target,args.test_layout)
