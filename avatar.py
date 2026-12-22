"""Small animated desktop companion. The core stays in the existing app.

Renderers are pluggable skins; the first release provides only the robot.
All animation is local and based on actual application state.
"""
import math
import time
import tkinter as tk

W,H=184,155
TRANSPARENT="#ff00ff"
INK="#152643"
READY_GREEN="#71E6A2"
STATE_LABELS={
    "idle":"Готов", "walk":"Гуляю", "think":"Думаю…",
    "opening":"Открываю папку…", "opening_app":"Запускаю…", "book":"Читаю книгу…", "folder":"Изучаю папку", "search":"Ищу ответ…", "learn":"Учусь…", "web":"Изучаю в сети",
    "listen":"Слушаю…", "speak":"Говорю…", "happy":"Готово!",
    "conflict":"Нужна проверка", "error":"Ошибка", "presence":"Кто здесь?"
}

def classify(status,busy=False,training=False,listening=False,speaking=False,notice=""):
    text=str(status).casefold()
    if listening:return "listen"
    if speaking:return "speak"
    if busy:
        if "открываю папку" in text:return "opening"
        if "запускаю приложение" in text:return "opening_app"
        if "читаю книгу" in text:return "book"
        if "в сети" in text or "в интернете" in text:return "web"
        if any(s in text for s in ("папк","сканир","документ","материал")) and not any(s in text for s in ("обучаю нейросет","нейронное ядро","словесная модель","ранжирование")):return "folder"
        if "ищу" in text or "поиск" in text:return "search"
        if training or "обуч" in text or "тренир" in text:return "learn"
        return "think"
    if text.startswith("ошибка") or notice=="error":return "error"
    if notice=="conflict":return "conflict"
    if notice=="happy":return "happy"
    if notice=="presence":return "presence"
    return "idle"

def clamp(x,y,width,height):
    return int(max(0,min(max(0,width-W),x))),int(max(0,min(max(0,height-H-30),y)))

def walk_offset(elapsed):
    # A gentle excursion and return, only once every twenty seconds.
    phase=elapsed%20
    if 13<=phase<17:return round(34*math.sin(math.pi*(phase-13)/4))
    return 0

def rounded(c,x1,y1,x2,y2,r=14,**kw):
    return c.create_polygon(x1+r,y1,x2-r,y1,x2,y1,x2,y1+r,x2,y2-r,x2,y2,
        x2-r,y2,x1+r,y2,x1,y2,x1,y2-r,x1,y1+r,x1,y1,smooth=True,splinesteps=12,**kw)

def folder(c,x=100,y=66,front=False):
    if not front:
        rounded(c,x,y,x+62,y+48,8,fill="#A97128",outline=INK,width=2)
        rounded(c,x+3,y-9,x+27,y+9,4,fill="#F4B955",outline=INK,width=2)
        rounded(c,x+5,y,x+60,y+44,6,fill="#F6C96D",outline=INK,width=2)
    else:
        c.create_polygon(x+1,y+17,x+67,y+11,x+60,y+49,x+5,y+49,fill="#FFD47A",outline=INK,width=2)
        c.create_line(x+19,y+26,x+49,y+23,fill="#D49B3D",width=2)

def robot(c,x,y,phase,state,scale=1.0,mirror=False):
    """Vector artwork, no raster images or external graphics dependencies."""
    def X(v):return x+((-v if mirror else v)*scale)
    def Y(v):return y+v*scale
    def box(a,b,d,e):
        return min(X(a),X(d)),Y(b),max(X(a),X(d)),Y(e)
    def oval(a,b,d,e,**kw):return c.create_oval(*box(a,b,d,e),**kw)
    def rr(a,b,d,e,r=9,**kw):return rounded(c,*box(a,b,d,e),r*scale,**kw)
    def line(points,**kw):return c.create_line(*(v for a,b in points for v in (X(a),Y(b))),**kw)
    def text(a,b,t,**kw):return c.create_text(X(a),Y(b),text=t,**kw)
    bob=math.sin(phase*3)*1.5
    foot=math.sin(phase*15)*5 if state in ("walk","folder") else 0
    angry=state in ("conflict","error")
    accent="#F66D75" if angry else READY_GREEN if state in ("idle","happy") else "#73E1D2" if state in ("listen","speak") else "#A9BBFF"
    shell="#F6A2A7" if angry else "#E7EFFC"
    # shadow, feet, body
    oval(-44,47,44,55,fill="#5B7896",outline="")
    rr(-31,34+foot,-8,50+foot,7,fill="#6487BE",outline=INK,width=2)
    rr(8,34-foot,31,50-foot,7,fill="#6487BE",outline=INK,width=2)
    rr(-28,11,28,40,9,fill="#A4BCE9",outline=INK,width=2)
    oval(-8,21,8,34,fill=accent,outline=INK,width=1)
    # arms, with thinking gesture
    if state=="think":
        line([(27,18),(43,7),(34,-17)],fill=INK,width=7,capstyle="round",joinstyle="round")
        line([(27,18),(43,7),(34,-17)],fill=shell,width=4,capstyle="round",joinstyle="round")
        oval(30,-23,38,-15,fill=shell,outline=INK,width=1)
    else:
        line([(27,17),(39,25+foot/2)],fill=INK,width=7,capstyle="round")
        line([(27,17),(39,25+foot/2)],fill=shell,width=4,capstyle="round")
    line([(-27,17),(-39,24-foot/2)],fill=INK,width=7,capstyle="round")
    line([(-27,17),(-39,24-foot/2)],fill=shell,width=4,capstyle="round")
    # head and antenna
    rr(-37,-34+bob,37,14+bob,14,fill=shell,outline=INK,width=2)
    rr(-29,-26+bob,29,6+bob,10,fill="#203554",outline=INK,width=1)
    line([(0,-35+bob),(0,-45+bob)],fill=INK,width=3,capstyle="round")
    oval(-5,-52+bob,5,-42+bob,fill=accent,outline=INK,width=1)
    blink=state=="idle" and phase%5<.19
    ey= -11+bob
    if angry:
        line([(-20,ey-7),(-8,ey-2)],fill=accent,width=3,capstyle="round")
        line([(8,ey-2),(20,ey-7)],fill=accent,width=3,capstyle="round")
    elif blink:
        line([(-20,ey),(-8,ey)],fill=accent,width=3,capstyle="round")
        line([(8,ey),(20,ey)],fill=accent,width=3,capstyle="round")
    elif state=="happy":
        c.create_arc(*box(-22,ey-6,-6,ey+7),start=0,extent=180,style="arc",outline=accent,width=3)
        c.create_arc(*box(6,ey-6,22,ey+7),start=0,extent=180,style="arc",outline=accent,width=3)
    else:
        oval(-20,ey-6,-8,ey+5,fill=accent,outline="")
        oval(8,ey-6,20,ey+5,fill=accent,outline="")
    if state=="speak":
        span=2+3*abs(math.sin(phase*12))
        oval(-5,-1-span+bob,5,-1+span+bob,fill=accent,outline="")
    elif angry:
        c.create_arc(*box(-7,-3+bob,7,6+bob),start=0,extent=180,style="arc",outline=accent,width=2)
    else:
        c.create_arc(*box(-7,-5+bob,7,4+bob),start=180,extent=180,style="arc",outline=accent,width=2)

# New skin renderers can follow the same signature in later versions.
SKINS={"robot":("Робот",robot)}

def draw_frame(c,skin,state,phase,progress=0,network=False,auto=False,caption=""):
    c.delete("all")
    renderer=SKINS.get(skin,SKINS["robot"])[1]
    if state=="book":
        renderer(c,91,64,phase,"learn",.95)
        page=math.sin(phase*4)
        c.create_polygon(45,76,88,84,92,111,45,103,fill="#E9F1FF",outline=INK,width=2)
        c.create_polygon(92,84,139,76,139,103,92,111,fill="#C7D9F6",outline=INK,width=2)
        c.create_line(92,84,92,111,fill=INK,width=2)
        c.create_polygon(92,84,92+36*page,75,92+34*page,104,92,111,fill="#F8FAFF",outline="#7895B8",width=1)
    elif state in ("opening","opening_app"):
        step=min(1.,phase/1.1)
        x=42+42*step
        renderer(c,x,64,phase,"walk" if step<1 else "think",.80)
        if state=="opening":
            folder(c,100,66)
        else:
            rounded(c,103,63,164,111,8,fill="#AFC6F8",outline=INK,width=2)
            rounded(c,108,68,159,106,5,fill="#F3F8FF",outline=INK,width=1)
            c.create_line(108,79,159,79,fill="#6487BE",width=2)
            c.create_oval(125,84,143,102,fill="#73E1D2",outline=INK,width=1)
        if phase>1.05:
            pulse=int((phase-1.05)*7)%2
            if pulse==0:c.create_oval(132-13,81-13,132+13,81+13,outline="#FBD978",width=3)
            c.create_text(140,46,text="••" if phase>1.4 else "•",font=("Segoe UI",15,"bold"),fill="#FBD978")
    elif state=="search":
        renderer(c,71,64+4*math.sin(phase*6),phase,"folder",.85)
        rounded(c,97,76,165,113,6,fill="#A4754A",outline=INK,width=2)
        for i in range(3):
            dy=6*math.sin(phase*5+i)
            c.create_polygon(105+i*14,81+dy,118+i*14,61+dy,131+i*14,79+dy,119+i*14,97+dy,fill="#E7EFFC",outline=INK,width=1)
        c.create_polygon(97,89,165,89,159,115,103,115,fill="#C99563",outline=INK,width=2)
    elif state=="folder":
        p=(phase%3.2)/3.2
        if p<.44:
            x=43+42*p/.44;y=58;scale=.83
        else:
            x=85+24*min(1,(p-.44)/.28);y=58+18*min(1,(p-.44)/.28);scale=.83-.22*min(1,(p-.44)/.28)
        folder(c)
        renderer(c,x,y,phase,state,scale)
        folder(c,front=True)
    else:
        renderer(c,92,65,phase,state)
        if state in ("think","presence"):
            c.create_text(137,20,text="?" if int(phase*2)%2 else "? ·",font=("Segoe UI",18,"bold"),fill="#EFD47B")
        elif state in ("learn","web"):
            c.create_text(145,25,text="✦" if int(phase*3)%2 else "✧",font=("Segoe UI",18,"bold"),fill="#FBD978")
            c.create_text(38,33,text="●" if state=="web" else "▤",font=("Segoe UI",14,"bold"),fill="#89DCE8")
        elif state in ("listen","speak"):
            for i in range(2):
                r=7+i*6+(int(phase*4)%2)
                c.create_arc(138-r,52-r,138+r,52+r,start=-65,extent=130,style="arc",outline="#73E1D2",width=2)
        elif state in ("idle","happy"):
            c.create_oval(136,9,161,34,fill="#183A37",outline=READY_GREEN,width=2)
            c.create_line(142,21,147,26,155,16,fill=READY_GREEN,width=3,capstyle="round",joinstyle="round")
        elif state in ("conflict","error"):
            c.create_text(145,20,text="!",font=("Segoe UI",19,"bold"),fill="#F66D75")
    # An idle companion uses its green eyes and check badge instead of a
    # permanent button-like "Готов" status bar. Tasks keep a readable label.
    ready=state in ("idle","happy")
    if not ready:
        rounded(c,9,119,175,149,10,fill="#233B59",outline="#6487BE",width=1)
        label=caption if state=="presence" and caption else STATE_LABELS[state]
        c.create_text(92,133,text=label,font=("Segoe UI",8 if len(label)>16 else 10,"bold"),width=140,justify="center",fill="white")
    if network:c.create_oval(15,127,23,135,fill="#6BE8BC",outline=INK if ready else "")
    if auto:c.create_oval(161,127,169,135,fill="#FBD978",outline=INK if ready else "")
    if state in ("folder","learn","web","book"):
        value=max(0,min(100,float(progress)))
        c.create_line(31,143,153,143,fill="#526A88",width=2)
        if value:c.create_line(31,143,31+122*value/100,143,fill="#73E1D2",width=3)

class DesktopPet:
    """Drag and context menu for a single existing MyAI installation."""
    def __init__(self,root,state,menu_items,on_chat,on_settings=lambda **kw:None,settings=None):
        self.root=root;self.state=state;self.menu_items=menu_items
        self.on_chat=on_chat;self.on_settings=on_settings
        settings=settings or {}
        self.skin=settings.get("skin","robot")
        if self.skin not in SKINS:self.skin="robot"
        self.walk=bool(settings.get("walk",True))
        self.top=bool(settings.get("top",True))
        self.start=time.monotonic();self.mode_start=self.start;self.last_mode="";self.notice="";self.notice_until=0
        self.visible=False;self.drag=None;self.moved=False;self.popup_open=False;self.notice_caption=""
        self.win=tk.Toplevel(root);self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.wm_attributes("-topmost",self.top)
        self.win.title("MyAI — помощник")
        bg=TRANSPARENT
        try:self.win.wm_attributes("-transparentcolor",TRANSPARENT)
        except tk.TclError:bg="#172A49"
        self.win.configure(bg=bg)
        self.canvas=tk.Canvas(self.win,width=W,height=H,bg=bg,highlightthickness=0,borderwidth=0)
        self.canvas.pack()
        sw,sh=root.winfo_screenwidth(),root.winfo_screenheight()
        try:x,y=int(settings["x"]),int(settings["y"])
        except (KeyError,ValueError,TypeError):x,y=sw-W-40,sh-H-90
        self.anchor=clamp(x,y,sw,sh)
        self.position=None;self.menu=None
        self.place(*self.anchor)
        self.canvas.bind("<ButtonPress-1>",self.press)
        self.canvas.bind("<B1-Motion>",self.motion)
        self.canvas.bind("<ButtonRelease-1>",self.release)
        self.canvas.bind("<Button-3>",self.context)
        self.win.bind("<Escape>",lambda event:self.on_chat())
        self.animation_id=None
        self.tick()
    def place(self,x,y):
        x,y=clamp(x,y,self.root.winfo_screenwidth(),self.root.winfo_screenheight())
        if self.position!=(x,y):
            self.win.geometry(f"{W}x{H}+{x}+{y}")
            self.position=(x,y)
    def show(self):
        self.visible=True;self.win.deiconify();self.win.lift()
    def hide(self):
        self.visible=False;self.win.withdraw()
    def notify(self,text,kind="happy"):
        self.notice=kind;self.notice_until=time.monotonic()+(15 if kind=="presence" else 4)
        self.notice_caption=(str(text).partition("?")[0][:55]+"?") if kind=="presence" and text else ""
    def set_skin(self,skin):
        if skin in SKINS:
            self.skin=skin;self.on_settings(skin=skin)
    def toggle_walk(self):
        self.walk=not self.walk;self.on_settings(walk=self.walk);self.place(*self.anchor)
    def toggle_top(self):
        self.top=not self.top;self.win.wm_attributes("-topmost",self.top);self.on_settings(top=self.top)
    def press(self,event):
        self.drag=(event.x_root,event.y_root,self.win.winfo_x(),self.win.winfo_y());self.moved=False
    def motion(self,event):
        if self.drag is None:return
        x,y,wx,wy=self.drag
        dx,dy=event.x_root-x,event.y_root-y
        if abs(dx)+abs(dy)>4:self.moved=True
        if self.moved:
            self.anchor=clamp(wx+dx,wy+dy,self.root.winfo_screenwidth(),self.root.winfo_screenheight())
            self.place(*self.anchor)
    def release(self,event):
        if self.drag is None or self.popup_open:
            self.drag=None;self.moved=False
            return
        moved=self.moved;self.drag=None;self.moved=False
        if moved:self.on_settings(x=self.anchor[0],y=self.anchor[1])
        else:self.on_chat()
    def context(self,event):
        self.drag=None;self.moved=False
        if self.menu is not None:
            try:self.menu.destroy()
            except tk.TclError:pass
        self.popup_open=True
        menu=tk.Menu(self.win,tearoff=False,font=("Segoe UI",10))
        self.menu=menu
        menu.bind("<Unmap>",lambda event:setattr(self,"popup_open",False))
        try:
            def fill(target,items):
                for label,action,enabled in items:
                    if label is None:target.add_separator()
                    elif isinstance(action,list):
                        nested=tk.Menu(target,tearoff=False,font=("Segoe UI",10))
                        fill(nested,action)
                        target.add_cascade(label=label,menu=nested,state="normal" if enabled else "disabled")
                    else:target.add_command(label=label,command=action,state="normal" if enabled else "disabled")
            fill(menu,self.menu_items())
            skins=tk.Menu(menu,tearoff=False)
            for key,(title,_) in SKINS.items():
                skins.add_command(label=("✓ " if key==self.skin else "")+title,command=lambda k=key:self.set_skin(k))
            menu.add_cascade(label="Облик",menu=skins)
            menu.add_command(label=("✓ " if self.walk else "")+"Гулять по рабочему столу",command=self.toggle_walk)
            menu.add_command(label=("✓ " if self.top else "")+"Поверх окон",command=self.toggle_top)
            menu.tk_popup(event.x_root,event.y_root)
        finally:
            menu.grab_release()
    def tick(self):
        try:
            if self.visible:
                elapsed=time.monotonic()-self.start
                snap=self.state()
                notice=self.notice if time.monotonic()<self.notice_until else ""
                mode=classify(snap["status"],snap["busy"],snap["training"],snap["listening"],snap["speaking"],notice)
                if self.drag is None and not self.popup_open:
                    offset=walk_offset(elapsed) if self.walk and mode=="idle" else 0
                    if offset:mode="walk"
                    self.place(self.anchor[0]+offset,self.anchor[1])
                if mode!=self.last_mode:
                    self.last_mode=mode;self.mode_start=time.monotonic()
                frame_time=time.monotonic()-self.mode_start if mode.startswith("opening") else elapsed
                draw_frame(self.canvas,self.skin,mode,frame_time,snap.get("progress",0),snap.get("network",False),snap.get("auto",False),self.notice_caption if notice=="presence" else "")
            self.animation_id=self.root.after(125,self.tick)
        except tk.TclError:
            pass
