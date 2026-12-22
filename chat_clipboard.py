"""Explicit clipboard actions for the chat, including physical Windows shortcuts."""
import tkinter as tk

def action(event):
    """Use physical Windows virtual keys even with a non-Latin keyboard layout."""
    if getattr(event,"state",0)&0x0008:return None  # Alt/AltGr combinations
    sym=str(getattr(event,"keysym","")).lower()
    code=getattr(event,"keycode",None)
    mapping={"a":"select","c":"copy","v":"paste","x":"cut",
             "cyrillic_ef":"select","cyrillic_es":"copy","cyrillic_em":"paste","cyrillic_che":"cut"}
    result=mapping.get(sym)
    if result:return result
    # Tk on Windows reports these Win32 virtual key codes regardless of layout.
    import os
    if os.name=="nt":return {65:"select",67:"copy",86:"paste",88:"cut"}.get(code)
    return None

def selected(widget,readonly):
    try:
        if readonly:return widget.get("sel.first","sel.last")
        if widget.selection_present():return widget.get()[widget.index("sel.first"):widget.index("sel.last")]
    except tk.TclError:pass
    return ""

def perform(widget,operation,readonly=False):
    """Read or write the clipboard only in response to an explicit command."""
    try:
        if operation=="select":
            if readonly:widget.tag_add("sel","1.0","end-1c")
            else:widget.selection_range(0,"end");widget.icursor("end")
        elif operation in ("copy","cut"):
            text=selected(widget,readonly)
            if text:
                widget.clipboard_clear();widget.clipboard_append(text)
                if operation=="cut" and not readonly and not any(widget.instate([flag]) for flag in ("disabled","readonly")):
                    widget.delete("sel.first","sel.last")
        elif operation=="paste" and not readonly and not any(widget.instate([flag]) for flag in ("disabled","readonly")):
            text=widget.clipboard_get()
            if isinstance(text,str) and text:
                if widget.selection_present():widget.delete("sel.first","sel.last")
                # Tk Entry is a single-line composer. Never submit the paste.
                widget.insert("insert",text.replace("\r\n"," ").replace("\r"," ").replace("\n"," "))
    except tk.TclError:
        pass
    return "break"

def install(widget,readonly=False):
    def run(operation):
        return lambda event=None:perform(widget,operation,readonly)
    for sequence,operation in (("<<Copy>>","copy"),("<<Paste>>","paste"),("<<Cut>>","cut"),("<<SelectAll>>","select"),
                               ("<Control-Insert>","copy"),("<Shift-Insert>","paste")):
        widget.bind(sequence,run(operation))
    def shortcut(event):
        operation=action(event)
        return perform(widget,operation,readonly) if operation else None
    widget.bind("<Control-KeyPress>",shortcut)
    menu=tk.Menu(widget,tearoff=False)
    if not readonly:menu.add_command(label="Вырезать",command=run("cut"))
    menu.add_command(label="Копировать",command=run("copy"))
    if not readonly:menu.add_command(label="Вставить",command=run("paste"))
    menu.add_separator();menu.add_command(label="Выделить всё",command=run("select"))
    def popup(event):
        widget.focus_set()
        try:menu.tk_popup(event.x_root,event.y_root)
        finally:menu.grab_release()
        return "break"
    widget.bind("<Button-3>",popup)
    return menu
