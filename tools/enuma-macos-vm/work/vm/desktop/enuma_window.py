"""Native Windows viewer. Letterbox the unmodified guest display; never synthesize guest UI."""
from io import BytesIO
import time
from time import monotonic
import ctypes,queue,tkinter as tk
from PIL import Image,ImageTk

BG='#111318'; BAR='#1A1D24'; FG='#E5E7EB'; SOFT='#B7C5DA'; ACTION='#38BDF8'
INK='#0F172A'; MUTED='#2E3847'; HOVER='#3E4B60'; ERROR='#FCA5A5'
KEYS={8:'backspace',9:'tab',13:'ret',16:'shift',17:'meta_l',18:'alt',20:'caps_lock',
      27:'esc',32:'spc',33:'pgup',34:'pgdn',35:'end',36:'home',37:'left',38:'up',39:'right',
      40:'down',45:'insert',46:'delete',186:'semicolon',187:'equal',188:'comma',189:'minus',
      190:'dot',191:'slash',192:'grave_accent',219:'bracket_left',220:'backslash',221:'bracket_right',222:'apostrophe'}
KEYS.update((n,chr(n).lower()) for n in (*range(48,58),*range(65,91)))
KEYS.update((111+n,'f'+str(n)) for n in range(1,11))
RIGHT={'Control_R':'ctrl_r','Alt_R':'alt_r','Shift_R':'shift_r'}
BUTTONS={1:'left',2:'middle',3:'right'}

def fit(box,image):
    w,h=box
    ratio=min(w/image[0],h/image[1])
    tw,th=[max(1,round(n*ratio)) for n in image]
    return ((w-tw)//2,(h-th)//2,tw,th)
def absolute(rect,x,y,clamp=False):
    left,top,w,h=rect
    if not clamp and not (left<=x<left+w and top<=y<top+h):return None
    return ['move',*[round(32767*max(0,min(a-1,b))/max(1,a-1)) for a,b in ((w,x-left),(h,y-top))]]

class Console:
    def __init__(self,root,channel,target):
        self.root=root
        self.make_channel=channel
        self.target=target
        self.conn=None
        self.frame=self.photo=self.rect=None
        self.enabled=self.full=self.connected=self.compact=False
        self.drag=set()
        self.last=0
        self.current=None
        root.title('Enuma  ·  虚拟机控制台')
        root.configure(bg=BG)
        root.minsize(480,340)
        width=min(1016,max(640,root.winfo_screenwidth()-100))
        height=min(848,max(480,root.winfo_screenheight()-125))
        root.geometry(f'{width}x{height}')
        root.protocol('WM_DELETE_WINDOW',self.close)
        font=('Microsoft YaHei UI',10)
        self.bar=tk.Frame(root,bg=BAR)
        self.bar.pack(fill='x')
        self.title=tk.Label(self.bar,text='Enuma',bg=BAR,fg=FG,font=('Segoe UI Semibold',14))
        self.title.pack(side='left',padx=(16,8))
        self.status=tk.Label(self.bar,text='正在连接',font=font,bg=BAR,fg=SOFT,anchor='w')
        self.fullbtn=self.button('全屏  F11',self.toggle_full)
        self.mode=self.button('接管键鼠  F12',self.switch)
        self.status.pack(side='left',padx=6,fill='x',expand=True)
        self.footer=tk.Label(root,text='正在连接本机虚拟机',font=font,bg=BAR,fg=SOFT,anchor='w',padx=14,pady=8)
        self.footer.pack(side='bottom',fill='x')
        self.meter=tk.Label(root,text='',font=('Microsoft YaHei UI',9),bg=BG,fg=SOFT,anchor='w',padx=14,pady=6)
        self.meter.pack(side='bottom',fill='x')
        self.surface=tk.Canvas(root,bg=BG,highlightthickness=2,highlightbackground=BG,highlightcolor=ACTION,
                               bd=0,takefocus=True,cursor='arrow')
        self.surface.pack(fill='both',expand=True)
        self.bitmap=self.surface.create_image(0,0,anchor='nw')
        self.surface.bind('<Configure>',self.resize)
        self.surface.bind('<FocusOut>',lambda _e:self.release())
        self.surface.bind('<Motion>',self.motion)
        self.surface.bind('<MouseWheel>',self.wheel)
        for b in BUTTONS:
            self.surface.bind(f'<ButtonPress-{b}>',lambda e:self.button_event(e,True))
            self.surface.bind(f'<ButtonRelease-{b}>',lambda e:self.button_event(e,False))
        self.surface.bind('<KeyPress>',lambda e:self.keyboard(e,True))
        self.surface.bind('<KeyRelease>',lambda e:self.keyboard(e,False))
        root.bind('<F11>',lambda _e:self.toggle_full())
        root.bind('<F12>',lambda _e:self.switch())
        root.bind('<Escape>',lambda _e:self.toggle_full() if self.full else None)
        self.open()
        root.after(30,self.poll)
    def button(self,text,fn):
        b=tk.Button(self.bar,text=text,command=fn,bg=MUTED,fg=FG,activebackground=HOVER,activeforeground=FG,
                    disabledforeground=SOFT,font=('Microsoft YaHei UI',10),cursor='hand2',bd=0,
                    relief='flat',overrelief='flat',highlightthickness=2,highlightbackground=BAR,
                    highlightcolor=ACTION,padx=12,pady=10,takefocus=True)
        b.pack(side='right',padx=(0,8),pady=8)
        b.bind('<Return>',lambda _e:b.invoke())
        return b
    def open(self):
        if self.conn:self.conn.close()
        self.conn=self.make_channel(self.target)
        self.status.config(text='正在连接',fg=SOFT)
        self.mode.config(text='连接中',state='disabled')
        self.footer.config(text='等待虚拟机返回画面')
        self.last=monotonic()
    def toggle_full(self):
        self.full=not self.full
        self.root.attributes('-fullscreen',self.full)
        self.refresh()
        return 'break'
    def refresh(self):
        self.fullbtn.config(text=('还原' if self.full else '全屏')+('' if self.compact else '  F11'))
        if not self.connected:return
        self.mode.config(state='normal',bg=ACTION if self.enabled else MUTED,fg=INK if self.enabled else FG,
                         text=('释放键鼠' if self.enabled else '接管键鼠')+('' if self.compact else '  F12'))
        if self.enabled:
            helptext='F12 释放键鼠    左 Ctrl 对应 Command    右 Ctrl 对应 Control    Alt 对应 Option'
            if self.compact:helptext='F12 释放键鼠   左 Ctrl 对应 Command'
        else:
            helptext='仅查看    单击画面或按 F12 接管键鼠    F11 切换全屏'
            if self.compact:helptext='仅查看    F12 接管键鼠    F11 全屏'
        self.footer.config(text=helptext,fg=FG if self.enabled else SOFT)
    def switch(self):
        if not self.connected:
            if self.conn is None:self.open()
        elif self.enabled:self.release()
        else:
            self.enabled=True
            self.surface.focus_set()
            self.refresh()
        return 'break'
    def release(self):
        if not self.enabled:return
        self.enabled=False
        self.drag.clear()
        if self.conn:self.conn.send(['release'])
        self.refresh()
    def resize(self,event):
        self.compact=event.width<776
        self.refresh()
        self.render()
    def render(self,box=None):
        if not self.frame:return
        w,h=box or (self.surface.winfo_width()-4,self.surface.winfo_height()-4)
        if min(w,h)<4:return
        x,y,tw,th=fit((w,h),self.frame.size)
        self.rect=x+2,y+2,tw,th
        method=Image.Resampling.LANCZOS if tw<self.frame.width else Image.Resampling.BILINEAR
        bitmap=self.frame if (tw,th)==self.frame.size else self.frame.resize((tw,th),method)
        self.photo=ImageTk.PhotoImage(bitmap,master=self.root)
        self.surface.coords(self.bitmap,*self.rect[:2])
        self.surface.itemconfigure(self.bitmap,image=self.photo)
    def motion(self,e):
        if not self.enabled or not self.rect:return
        pos=absolute(self.rect,e.x,e.y,bool(self.drag))
        if pos:self.conn.send(pos)
    def button_event(self,e,down):
        if not self.connected or not self.rect:return
        if down and not absolute(self.rect,e.x,e.y):return
        if not self.enabled:
            if down:self.switch()
            return
        if not down and e.num not in self.drag:return
        self.motion(e)
        if down:self.drag.add(e.num)
        else:self.drag.discard(e.num)
        self.conn.send(['btn',BUTTONS[e.num],down])
    def wheel(self,e):
        if not self.enabled or not e.delta or not self.rect or not absolute(self.rect,e.x,e.y):return
        self.motion(e)
        name='wheel-up' if e.delta>0 else 'wheel-down'
        for _ in range(min(4,max(1,abs(e.delta)//120))):
            for down in (True,False):self.conn.send(['btn',name,down])
    def keyboard(self,e,down):
        if e.keycode in (122,123):return
        if not self.enabled:return
        name=RIGHT.get(e.keysym) or KEYS.get(e.keycode)
        if name:self.conn.send(['key',name,down])
        return 'break'
    def disconnected(self):
        self.release()
        self.connected=False
        self.conn.close()
        self.conn=None
        self.status.config(text='已断开',fg=ERROR)
        self.mode.config(text='重新连接',state='normal',bg=MUTED,fg=FG)
        self.footer.config(text='请确认虚拟机还在运行，再重新连接。',fg=ERROR)
        self.meter.config(text='')
        self.surface.itemconfigure(self.bitmap,image='')
        self.rect=self.photo=self.frame=None
    def poll(self):
        while self.conn:
            try:vm,ok,frame,totals=self.conn.updates.get_nowait()
            except queue.Empty:break
            if vm is None:
                self.disconnected()
                break
            self.current=vm
            self.last=monotonic()
            if frame:
                with Image.open(BytesIO(frame)) as im:self.frame=im.convert('RGB')
                self.render()
            self.connected=True
            text=f'B{vm}   '+('实时画面' if ok else '采样暂停')
            if self.frame and not self.compact:text+=f'    {self.frame.width} × {self.frame.height}'
            self.status.config(text=text,fg=ACTION if ok else SOFT)
            a,b,c=[v/(1<<20) for v in totals]
            self.meter.config(text=f'系统读取 {a:,.1f} MiB    Data 读取 {b:,.1f} MiB    写入 {c:,.1f} MiB')
            self.refresh()
        if self.conn and monotonic()-self.last>18:self.disconnected()
        self.root.after(35,self.poll)
    def close(self):
        self.release()
        if self.conn:self.conn.close()
        self.root.destroy()

def check_layout(app):
    for box in ((480,230),(640,510),(804,604),(1024,768),(1920,1080)):
        rect=fit(box,(800,600))
        x,y,w,h=rect
        assert x>=0 and y>=0 and x+w<=box[0] and y+h<=box[1] and abs(w*3-h*4)<=4
        assert absolute(rect,x,y)==['move',0,0] and absolute(rect,x+w-1,y+h-1)==['move',32767,32767]
        assert absolute(rect,x-1,y)==None and absolute(rect,x-1,y,True)==['move',0,0]
    limit=monotonic()+12
    root=app.root
    while not app.frame and monotonic()<limit:
        root.update()
        time.sleep(.02)
    assert app.frame and app.connected
    app.render(app.frame.size)
    assert ImageTk.getimage(app.photo).convert('RGB').tobytes()==app.frame.tobytes()
    print('PASS: actual QEMU pixels equal the native Tk photo at 1:1')
    for width,height in ((480,360),(804,685),(1280,810)):
        app.surface.configure(width=width-4,height=height-110)
        app.surface.event_generate('<Configure>',width=width,height=height-110)
        root.update_idletasks()
        app.compact=width<776
        app.refresh()
        app.render((width-4,height-110))
        assert app.photo.width()<=width-4 and app.photo.height()<=height-110
        root.update_idletasks()
        assert app.mode.winfo_reqheight()>=40
        assert app.mode.winfo_reqwidth()+app.fullbtn.winfo_reqwidth()+app.title.winfo_reqwidth()+168<width
        assert app.footer.winfo_reqwidth()<width
        assert 0<app.meter.winfo_reqwidth()<width and 'MiB' in app.meter.cget('text')
        print('PASS: controls, labels and scale',width,height,app.frame.size,app.current)
    app.switch()
    assert app.enabled
    app.release()
    assert not app.enabled
    print('PASS: focus state and keyboard release')

def run(channel,target,test=False):
    ctypes.windll.user32.SetProcessDPIAware()
    root=tk.Tk()
    if test:root.withdraw()
    app=Console(root,channel,target)
    try:
        if test:check_layout(app)
        else:root.mainloop()
    finally:
        if test:app.close()
        if app.conn:app.conn.worker.join(3)
