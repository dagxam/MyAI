"""Coherent, lightweight MyAI desktop theme for the existing Tk interface."""
import tkinter as tk
from tkinter import ttk

BG="#0D1726"; PANEL="#101E30"; CARD="#172A40"; LINE="#29455B"
TEXT="#E8F3FF"; MUTED="#8FAAC3"; ACCENT="#57C9BD"; DARK_ACCENT="#163C44"

def apply(root):
    root.configure(bg=BG)
    style=ttk.Style(root);style.theme_use("clam")
    style.configure(".",font=("Segoe UI",10),background=BG,foreground=TEXT)
    style.configure("TFrame",background=BG)
    style.configure("TLabel",background=BG,foreground=MUTED,font=("Segoe UI",10))
    style.configure("TButton",background=CARD,foreground=TEXT,borderwidth=0,
                    padding=(12,8),font=("Segoe UI",10),focuscolor=LINE)
    style.map("TButton",background=[("active","#25415B"),("disabled","#132337")],foreground=[("disabled","#61778C")])
    style.configure("Accent.TButton",background=ACCENT,foreground="#08252B",font=("Segoe UI",10,"bold"),padding=(13,9))
    style.map("Accent.TButton",background=[("active","#83E2D6"),("disabled","#203943")],foreground=[("disabled","#718A91")])
    style.configure("Sidebar.TButton",background=PANEL,foreground=TEXT,anchor="w",padding=(12,7),font=("Segoe UI",10))
    style.map("Sidebar.TButton",background=[("active",CARD),("disabled",PANEL)],foreground=[("disabled","#637D94")])
    style.configure("TCheckbutton",background=BG,foreground=TEXT,padding=(4,4))
    style.map("TCheckbutton",background=[("active",CARD)],foreground=[("disabled",MUTED)])
    style.configure("Composer.TEntry",fieldbackground=CARD,foreground=TEXT,insertcolor=ACCENT,
                    bordercolor=LINE,lightcolor=LINE,darkcolor=LINE,padding=(12,10),font=("Segoe UI",12))
    style.map("Composer.TEntry",bordercolor=[("focus",ACCENT)])
    style.configure("Horizontal.TProgressbar",troughcolor="#24384E",background=ACCENT,
                    bordercolor="#24384E",lightcolor=ACCENT,darkcolor=ACCENT,thickness=6)
    for orient in ("Vertical","Horizontal"):
        style.configure(orient+".TScrollbar",background="#34516C",troughcolor=PANEL,
                        bordercolor=PANEL,arrowcolor=MUTED,lightcolor="#34516C",darkcolor="#34516C",arrowsize=12)
        style.map(orient+".TScrollbar",background=[("active","#507499")])
    style.configure("TNotebook",background=BG,borderwidth=0)
    style.configure("TNotebook.Tab",background=CARD,foreground=MUTED,padding=(12,8))
    style.map("TNotebook.Tab",background=[("selected",DARK_ACCENT)],foreground=[("selected",ACCENT)])
    style.configure("Treeview",background=CARD,fieldbackground=CARD,foreground=TEXT,rowheight=29,borderwidth=0)
    style.configure("Treeview.Heading",background=PANEL,foreground=TEXT,padding=(6,6),font=("Segoe UI",10,"bold"))
    style.map("Treeview",background=[("selected","#245274")])
    root.option_add("*Menu*Font",("Segoe UI",10))
    root.option_add("*Menu*Background",PANEL)
    root.option_add("*Menu*Foreground",TEXT)
    root.option_add("*Menu*activeBackground","#245274")
    root.option_add("*Menu*activeForeground","white")
    return style

def sidebar(root):
    shell=tk.Frame(root,bg=PANEL,width=258,highlightthickness=0)
    shell.grid(row=0,column=0,sticky="nsew");shell.grid_propagate(False)
    shell.rowconfigure(1,weight=1);shell.columnconfigure(0,weight=1)
    brand=tk.Frame(shell,bg=PANEL)
    brand.grid(row=0,column=0,sticky="ew",padx=20,pady=(23,15))
    tk.Label(brand,text="MyAI",font=("Segoe UI",27,"bold"),bg=PANEL,fg=TEXT).pack(anchor="w")
    tk.Label(brand,text="ЛОКАЛЬНЫЙ ПОМОЩНИК",font=("Segoe UI",9,"bold"),bg=PANEL,fg=ACCENT).pack(anchor="w")
    tk.Frame(shell,bg=LINE,height=1).grid(row=0,column=0,sticky="sew",padx=16)
    canvas=tk.Canvas(shell,bg=PANEL,highlightthickness=0,borderwidth=0)
    canvas.grid(row=1,column=0,sticky="nsew")
    scroll=ttk.Scrollbar(shell,command=canvas.yview,orient="vertical")
    scroll.grid(row=1,column=1,sticky="ns",pady=8)
    canvas.configure(yscrollcommand=scroll.set)
    content=tk.Frame(canvas,bg=PANEL)
    item=canvas.create_window(0,0,anchor="nw",window=content)
    content.bind("<Configure>",lambda e:canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>",lambda e:canvas.itemconfigure(item,width=e.width))
    def wheel(e):
        move=int(-e.delta/120) if e.delta else 0
        if move:canvas.yview_scroll(move,"units")
    content.bind("<MouseWheel>",wheel);canvas.bind("<MouseWheel>",wheel)
    return content,wheel

def section(parent,title):
    return tk.Label(parent,text=title.upper(),bg=PANEL,fg=MUTED,font=("Segoe UI",9,"bold"),
                    anchor="w",padx=0,pady=0)

def style_chat(chat):
    chat.configure(bg=BG,fg=TEXT,font=("Segoe UI",12),padx=20,pady=18,
                   selectbackground="#305D72",selectforeground="white",insertbackground=ACCENT)
    chat.tag_configure("user",foreground="#D9F8F3",background="#174C50",
                       justify="right",lmargin1=64,lmargin2=64,rmargin=12,spacing1=5,spacing3=12)
    chat.tag_configure("assistant",foreground=TEXT,background=CARD,
                       justify="left",lmargin1=12,lmargin2=12,rmargin=64,spacing1=6,spacing3=12)
    chat.tag_configure("status",foreground=MUTED,font=("Segoe UI",10),
                       justify="center",lmargin1=24,lmargin2=24,rmargin=24,spacing3=8)
