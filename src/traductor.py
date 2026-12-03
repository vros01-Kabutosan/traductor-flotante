# -*- coding: utf-8 -*-
"""
traductor.py — Traductor flotante global para Windows
F8: traduce campo completo · F9: traduce selección EN↔ES con reemplazo automático
"""

import os, queue, sys, threading, time, traceback
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturoAgotado

import tkinter as tk
from tkinter import messagebox, ttk

import json
import pyperclip
from deep_translator import GoogleTranslator, MyMemoryTranslator, LibreTranslator
from deep_translator.exceptions import (
    LanguageNotSupportedException, NotValidLength, NotValidPayload,
    RequestError, TooManyRequests, TranslationNotFound,
)
from pynput import keyboard

try:
    import pystray; _PYSTRAY_OK = True
except Exception:
    pystray = None; _PYSTRAY_OK = False

try:
    from PIL import Image, ImageDraw, ImageFont; _PIL_OK = True
except Exception:
    Image = ImageDraw = ImageFont = None; _PIL_OK = False

# Config + persistencia tecla configurable
CONFIG_PATH = os.path.join(os.getcwd(), "traductor_config.json")
def _cargar_config():
    try:
        if os.path.exists(CONFIG_PATH):
            j=json.load(open(CONFIG_PATH,encoding="utf-8"))
            return j.get("hotkey_f9","<f9>"), j.get("hotkey_f8","<f8>")
    except: pass
    return "<f9>","<f8>"
def _guardar_config(f9,f8="<f8>"):
    try: json.dump({"hotkey_f9":f9,"hotkey_f8":f8}, open(CONFIG_PATH,"w",encoding="utf-8"), indent=2)
    except: pass

_cfg_f9, _cfg_f8 = _cargar_config()
HOTKEY_TRADUCIR_ESCRITURA = _cfg_f8
HOTKEY_TRADUCIR_LECTURA   = _cfg_f9
IDIOMA_F9_A, IDIOMA_F9_B = "es", "en"
PASTE_DELAY, KEY_DELAY = 0.06, 0.025
CLIP_RETRIES, CLIP_POLL = 12, 0.02
TRANSLATE_TIMEOUT = 6.0
MAX_TRANSLATE_CHARS, MAX_PASTE_CHARS, MAX_CACHE_ENTRIES = 4000, 4096, 256
IDIOMAS = [
    ("Inglés","en"),("Español","es"),("Francés","fr"),("Alemán","de"),("Italiano","it"),("Portugués","pt"),
    ("Neerlandés","nl"),("Polaco","pl"),("Ucraniano","uk"),("Ruso","ru"),("Turco","tr"),("Árabe","ar"),
    ("Japonés","ja"),("Chino simpl.","zh-CN"),("Chino trad.","zh-TW"),("Coreano","ko"),("Tailandés","th"),("Vietnamita","vi"),
    ("Griego","el"),("Sueco","sv"),("Danés","da"),("Noruego","no"),("Finés","fi"),("Checo","cs"),("Húngaro","hu"),("Rumano","ro"),("Hindi","hi"),("Indonesio","id"),
]
CODIGO_POR_DEFECTO = "en"
FONDO, TEXTO, SUBTEXTO, ACCENTE, CARD, BORDER = "#171a21","#e8eaed","#7a7f8a","#4c8bf5","#252830","#2a2f3a"
FUENTE = ("Segoe UI", 9)
ACCENT2, TRANSPARENT = "#00dfc8", "#000001"

eventos = queue.Queue()
ocupado = threading.Event()
_bloqueo = threading.Lock()
_cache = OrderedDict()
_traductores = {}
ctl = keyboard.Controller()
_mutex = None
_frozen = getattr(sys, 'frozen', False)
_executor = ThreadPoolExecutor(max_workers=6)

def _traducir_con_timeout(tr, texto):
    fut = _executor.submit(tr.translate, texto)
    try:
        return fut.result(timeout=TRANSLATE_TIMEOUT)
    except FuturoAgotado:
        fut.cancel()
        raise TimeoutError("Proveedor no respondió")

def _race_traducir(texto, codigo_destino):
    """Carrera entre 3 proveedores: gana el más rápido. Google principal."""
    def _try_google():
        return GoogleTranslator(source="auto", target=codigo_destino).translate(texto)
    def _try_mymemory():
        src="en-GB" if codigo_destino.startswith("es") else "es-ES" if codigo_destino.startswith("en") else "en-GB"
        return MyMemoryTranslator(source=src, target=_mm_code(codigo_destino)).translate(texto)
    def _try_libre():
        # Libre necesita url pública; usa mirror por defecto
        return LibreTranslator(source="auto", target=codigo_destino).translate(texto)
    futs=[]
    for fn in (_try_google, _try_mymemory, _try_libre):
        futs.append(_executor.submit(fn))
    # espera al primero que tenga éxito, cancela resto
    for _ in range(len(futs)):
        for f in futs:
            if f.done():
                try:
                    r=f.result(timeout=0)
                    if isinstance(r,str) and r.strip():
                        for x in futs: x.cancel()
                        return r
                except: pass
        time.sleep(0.08)
    # fallback secuencial si ninguno ganó rápido
    for f in futs:
        try:
            r=f.result(timeout=TRANSLATE_TIMEOUT)
            if isinstance(r,str) and r.strip(): return r
        except: continue
    raise TimeoutError("Todos los proveedores fallaron")

def _recortar_en_palabra(texto, limite):
    if len(texto) <= limite: return texto, False
    corte = texto[:limite]
    pos = corte.rfind(" ")
    return (corte[:pos], True) if pos > limite*0.6 else (corte, True)

def _limpiar_cache():
    while len(_cache) > MAX_CACHE_ENTRIES: _cache.popitem(last=False)

# Heurística rápida: tildes/ñ decide, si no cuenta palabras
_SPANISH_WORDS = {"hola","mundo","el","la","los","las","de","en","que","se","no","un","una","y","por","con","para","este","son","es","del","como","pero","más","sobre","también"}
_ENGLISH_WORDS = {"the","and","is","are","was","were","of","in","to","for","with","this","that","have","from","you","it","not","but"}
def _obtener_idioma(texto):
    low = texto.lower()
    if any(c in low for c in "áéíóúüñ¿¡"): return "es"
    # conteo rápido sin crear f-string por palabra
    s = sum(1 for w in _SPANISH_WORDS if f" {w} " in f" {low} ")
    e = sum(1 for w in _ENGLISH_WORDS if f" {w} " in f" {low} ")
    return "es" if s > e and s > 0 else "en"

_MM_MAP = {"en":"en-GB","es":"es-ES","pt":"pt-PT","fr":"fr-FR","de":"de-DE","it":"it-IT","nl":"nl-NL","pl":"pl-PL","ru":"ru-RU","tr":"tr-TR","ar":"ar-SA","ja":"ja-JP","ko":"ko-KR","zh-CN":"zh-CN","zh-TW":"zh-TW"}
def _mm_code(c): return _MM_MAP.get(c, c if "-" in c else f"{c}-{c.upper()}")

def traducir(texto, codigo_destino):
    texto = (texto or "").strip()
    if not texto: return ""
    if len(texto) > MAX_TRANSLATE_CHARS: texto,_ = _recortar_en_palabra(texto, MAX_TRANSLATE_CHARS)
    clave = (codigo_destino, texto)
    with _bloqueo:
        if clave in _cache: return _cache[clave]
    # intento rápido: carrera 3 proveedores (casi tiempo real)
    try:
        res = _race_traducir(texto, codigo_destino)
        if isinstance(res,str) and res.strip():
            with _bloqueo: _cache[clave]=res; _limpiar_cache()
            return res
    except Exception as e: err=e
    else: err=None
    # fallback secuencial clásico si carrera falló
    for i in range(2):
        with _bloqueo:
            tr = _traductores.get(codigo_destino)
            if tr is None:
                tr = GoogleTranslator(source="auto", target=codigo_destino)
                _traductores[codigo_destino] = tr
        try:
            res = _traducir_con_timeout(tr, texto)
            if isinstance(res,str) and res.strip():
                with _bloqueo: _cache[clave]=res; _limpiar_cache()
                return res
            err = RuntimeError("Google vacío")
        except TranslationNotFound as e: err=e; time.sleep(0.2) if i==0 else None
        except (TooManyRequests, RequestError) as e: err=e; time.sleep(0.3) if i==0 else None
        except (TimeoutError, ConnectionError, OSError) as e:
            err=e; _traductores.pop(codigo_destino,None); time.sleep(0.4) if i==0 else None
        except (LanguageNotSupportedException, NotValidPayload, NotValidLength) as e: err=e; _traductores.pop(codigo_destino,None); break
        if i==0: continue
    raise err if err else RuntimeError("Fallo traducción — verifica internet")

def leer_portapapeles(anterior=None):
    ultimo=""
    for i in range(CLIP_RETRIES):
        try: t = pyperclip.paste() or ""
        except: t=""
        if t and t.strip():
            if anterior is None or t != anterior: return t
            if i>8: return t
            ultimo=t
        time.sleep(CLIP_POLL)
    if ultimo.strip(): return ultimo
    try:
        t=pyperclip.paste() or ""
        return t if t.strip() else None
    except: return None

def pulsar_combinacion(*teclas):
    try:
        for k in teclas: ctl.press(k)
        time.sleep(KEY_DELAY)
    finally:
        for k in reversed(teclas):
            try: ctl.release(k)
            except: pass

def _worker_f8(codigo_destino):
    try:
        try: anterior = pyperclip.paste() or ""
        except: anterior=""
        pulsar_combinacion(keyboard.Key.ctrl,"a"); time.sleep(KEY_DELAY)
        pulsar_combinacion(keyboard.Key.ctrl,"c")
        texto = leer_portapapeles(anterior)
        if not texto: eventos.put(("estado","No se copió texto (campo vacío)")); return
        if len(texto)>MAX_TRANSLATE_CHARS: texto,_=_recortar_en_palabra(texto,MAX_TRANSLATE_CHARS)
        traducido = traducir(texto, codigo_destino)
        if not isinstance(traducido,str) or not traducido: eventos.put(("estado","Traducción vacía")); return
        if len(traducido)>MAX_PASTE_CHARS: eventos.put(("estado",f"Traducción larga ({len(traducido)} car.)")); return
        pyperclip.copy(traducido); time.sleep(PASTE_DELAY)
        pulsar_combinacion(keyboard.Key.ctrl,"a"); time.sleep(KEY_DELAY)
        pulsar_combinacion(keyboard.Key.ctrl,"v")
        eventos.put(("estado",f"Traducido: {len(texto)}→{len(traducido)} car."))
    except Exception as e: eventos.put(("estado",f"F8: {e}"))
    finally:
        try: pyperclip.copy(anterior or "")
        except: pass
        ocupado.clear()

def _worker_f9():
    try:
        try: anterior = pyperclip.paste() or ""
        except: anterior=""
        pulsar_combinacion(keyboard.Key.ctrl,"c"); time.sleep(0.06)
        texto = leer_portapapeles(anterior)
        if not texto: eventos.put(("estado","No hay texto seleccionado (F9)")); return
        src = _obtener_idioma(texto)
        destino, direccion = (IDIOMA_F9_B,"ES → EN") if src=="es" else (IDIOMA_F9_A,"EN → ES")
        traducido = traducir(texto, destino)
        if not isinstance(traducido,str) or not traducido: eventos.put(("estado","F9: traducción vacía")); return
        # 1) Intenta reemplazo automático donde haya campo editable
        pyperclip.copy(traducido); time.sleep(0.04)
        pulsar_combinacion(keyboard.Key.ctrl,"v"); time.sleep(0.02)
        # 2) Si no hay donde pegar (Discord solo lectura, sin permisos), muestra ventanita minimal premium
        eventos.put(("popup", (traducido, direccion)))
        eventos.put(("estado",f"F9: {direccion} {len(texto)}→{len(traducido)} ✓"))
    except Exception as e: eventos.put(("estado",f"F9: {e}"))
    finally: ocupado.clear()

def _round_rect(c, x1,y1,x2,y2, r, **kw):
    # Canvas helper bordes redondos reales
    pts=[x1+r,y1, x2-r,y1, x2,y1, x2,y1+r, x2,y2-r, x2,y2, x2-r,y2, x1+r,y2, x1,y2, x1,y2-r, x1,y1+r, x1,y1]
    return c.create_polygon(pts, smooth=True, **kw)

class App:
    def __init__(self, root):
        self.root=root; self.listener=None; self.popup=None; self.bandeja=None
        self._worker_actual=None; self._timer_estado=None; self._tick=0; self._saliendo=False; self._dx=self._dy=0
        self._target_codigo=CODIGO_POR_DEFECTO; self._frozen=_frozen
        W,H,R=560,92,16
        root.title("Traductor Flotante"); root.overrideredirect(True); root.attributes("-topmost",True)
        root.configure(bg=TRANSPARENT); root.attributes("-transparentcolor",TRANSPARENT)
        root.geometry(f"{W}x{H}+70+70")
        # Canvas base para sombra + bordes redondos
        self._canvas=tk.Canvas(root,width=W,height=H,bg=TRANSPARENT,highlightthickness=0,bd=0)
        self._canvas.pack(fill="both",expand=True)
        # sombra difusa premium
        _round_rect(self._canvas, 2,6,W-2,H, R, fill="#07080a", outline="")
        _round_rect(self._canvas, 1,4,W-1,H-1, R, fill="#0d0f14", outline="")
        # card principal con borde 2-colores sutil
        _round_rect(self._canvas, 4,2,W-4,H-4, R, fill="#1c212e", outline="#2e3750", width=1)
        _round_rect(self._canvas, 4,2,W-4,H-4, R, fill="", outline="#ffffff", width=0)  # highlight interno
        # franja superior premium 2-colores (azul→teal) con esquinas redondas
        self._canvas.create_rectangle(4+R,2,W-4-R,7, fill=ACCENTE, outline="")
        self._canvas.create_rectangle(W//2,2,W-4-R,7, fill=ACCENT2, outline="")
        # brillo superior sutil
        self._canvas.create_line(4+R,7,W-4-R,7, fill="#ffffff", width=1, stipple="gray25")
        # card interior (evita que el canvas tape los widgets)
        card=tk.Frame(root,bg="#1c212e",bd=0,highlightthickness=0)
        self._canvas.create_window(W//2, H//2+2, window=card, width=W-16, height=H-18, anchor="center")
        # ── header premium ──
        hdr=tk.Frame(card,bg="#1c212e",height=28); hdr.pack(fill="x"); hdr.pack_propagate(False)
        # badge TR con gradiente 2 colores
        badge=tk.Canvas(hdr,width=26,height=26,bg="#1c212e",highlightthickness=0)
        badge.create_oval(2,2,24,24,fill=ACCENTE,outline=""); badge.create_oval(3,3,23,23,fill="#1a1e27",outline="")
        badge.create_oval(5,5,21,21,fill=ACCENTE,outline=""); badge.create_text(13,13,text="TR",fill="white",font=("Segoe UI",7,"bold"))
        badge.pack(side="left",padx=(4,6),pady=2)
        tk.Label(hdr,text="TRADUCTOR",bg="#1c212e",fg="white",font=("Segoe UI",9,"bold")).pack(side="left")
        tk.Label(hdr,text="PRO",bg=ACCENTE,fg="white",font=("Segoe UI",6,"bold"),padx=5,pady=1).pack(side="left",padx=5)
        tk.Label(hdr,text="v1.3",bg="#1c212e",fg="#3d4458",font=("Segoe UI",6)).pack(side="left")
        self._f9_label=tk.Label(hdr,text="AUTO  EN-ES  ↔  ES-EN",bg="#252a36",fg=ACCENT2,font=("Segoe UI",6,"bold"),padx=5,pady=2)
        self._f9_label.pack(side="left",padx=6)
        # controles premium — — pequeño y minimalista
        def _mk_btn(txt, cmd, hover, fs=10):
            b=tk.Label(hdr,text=txt,bg="#1c212e",fg="#8a8fa0",font=("Segoe UI",fs),cursor="hand2",width=2)
            b.pack(side="right",padx=1, fill="y"); b.bind("<Button-1>",lambda e:cmd())
            b.bind("<Enter>",lambda e:b.config(bg=hover,fg="white")); b.bind("<Leave>",lambda e:b.config(bg="#1c212e",fg="#8a8fa0"))
            return b
        btn_close = _mk_btn("×", self._minimizar_tray, "#ff3b30", 10)
        btn_min = _mk_btn("—", self._minimizar_tray, "#2a3350", 10)
        for w in (self._canvas, card, hdr, badge): w.bind("<Button-1>",self._inicio_arrastre); w.bind("<B1-Motion>",self._mover)
        # divider sutil
        tk.Frame(card,bg="#232836",height=1).pack(fill="x",padx=10,pady=(2,0))
        # cuerpo: 2 columnas minimal — Tecla y Destino
        cuerpo=tk.Frame(card,bg="#1c212e"); cuerpo.pack(fill="x",padx=12,pady=(7,3))
        tk.Label(cuerpo,text="Tecla",bg="#1c212e",fg="#7a7f8a",font=("Segoe UI",7)).pack(side="left")
        HOTKEY_OPCIONES = ["F1","F2","F3","F4","F5","F6","F7","F8","F9","F10","F11","F12","Ctrl+Alt+T","Ctrl+Mayús+T","Alt+T","Ctrl+Espacio"]
        self.combo_hotkey=ttk.Combobox(cuerpo,state="readonly",width=11,font=("Segoe UI",8,"bold"),style="Premium.TCombobox")
        self.combo_hotkey["values"]=HOTKEY_OPCIONES
        cur = HOTKEY_TRADUCIR_LECTURA.replace("<","").replace(">","")
        cur_disp = cur.replace("+"," + ").upper() if "+" in cur else cur.upper()
        try: idx_h = [v.upper() for v in HOTKEY_OPCIONES].index(cur_disp.upper())
        except: idx_h = 8
        self.combo_hotkey.current(idx_h); self.combo_hotkey.pack(side="left",padx=(6,10))
        self.combo_hotkey.bind("<<ComboboxSelected>>", self._on_hotkey_cambiado)
        tk.Label(cuerpo,text="Destino",bg="#1c212e",fg="#7a7f8a",font=("Segoe UI",7)).pack(side="left")
        style=ttk.Style(); style.theme_use("clam")
        style.configure("Premium.TCombobox",fieldbackground="#232836",background="#232836",foreground="white",bordercolor="#2a3350",arrowcolor=ACCENTE,padding=3)
        style.map("Premium.TCombobox",fieldbackground=[("readonly","#232836")])
        self.combo=ttk.Combobox(cuerpo,state="readonly",width=15,font=("Segoe UI",8,"bold"),style="Premium.TCombobox")
        self.combo["values"]=[f"{et} ({co})" for et,co in IDIOMAS]
        idx=[i for i,(_,c) in enumerate(IDIOMAS) if c==CODIGO_POR_DEFECTO]
        self.combo.current(idx[0] if idx else 0); self.combo.pack(side="left",padx=8)
        self._display_a_codigo={f"{et} ({co})":co for et,co in IDIOMAS}
        self._target_codigo=self._display_a_codigo.get(self.combo.get(),CODIGO_POR_DEFECTO)
        self.combo.bind("<<ComboboxSelected>>",self._on_idioma_cambiado)
        # puntito + estado Online/Offline al lado de la bolita
        dot_wrap=tk.Frame(cuerpo,bg="#1c212e"); dot_wrap.pack(side="right")
        self._dot=tk.Canvas(dot_wrap,width=8,height=8,bg="#1c212e",highlightthickness=0)
        self._dot.create_oval(2,2,6,6,fill="#2ecc71",outline=""); self._dot.pack(side="left")
        self._online_label=tk.Label(dot_wrap,text="Online",bg="#1c212e",fg="#2ecc71",font=("Segoe UI",6,"bold"))
        self._online_label.pack(side="left",padx=(3,0))
        # footer minimal
        self._texto_ayuda="F8  campo completo   •   F9  selección → reemplaza"
        self.estado=tk.Label(card,text=self._texto_ayuda,bg="#1c212e",fg="#5f6572",font=("Segoe UI",7))
        self.estado.pack(fill="x",padx=12,pady=(0,6))

    def _on_idioma_cambiado(self,e=None): self._target_codigo=self._display_a_codigo.get(self.combo.get(),CODIGO_POR_DEFECTO)
    def _on_hotkey_cambiado(self,e=None):
        sel=self.combo_hotkey.get() or "F9"
        # convertir "Ctrl+Alt+T" -> "<ctrl>+<alt>+t" , "F9" -> "<f9>"
        if "CTRL" in sel.upper() or "ALT" in sel.upper() or "+" in sel:
            parts=[p.strip().lower() for p in sel.replace("Mayús","shift").replace("MAYÚS","shift").replace("Espacio","space").split("+")]
            clave="+".join(f"<{p}>" for p in parts)
        else:
            clave=f"<{sel.lower()}>"
        _guardar_config(clave, HOTKEY_TRADUCIR_ESCRITURA)
        self._set_estado(f"Tecla cambiada a {sel} — reinicia", temporal=False)
        try: messagebox.showinfo("Traductor", f"Atajo cambiado a {sel}\nCierra y abre el programa para que surta efecto.")
        except: pass
        self._f9_label.config(text="AUTO EN↔ES")
    def _actualizar_dot(self, online, provider="Google"):
        try:
            col="#2ecc71" if online else "#e74c3c"
            txt="Online" if online else "Offline"
            txt_col="#2ecc71" if online else "#e74c3c"
            self._dot.delete("all"); self._dot.create_oval(2,2,6,6,fill=col,outline="")
            self._online_label.config(text=txt, fg=txt_col)
        except: pass
    def _inicio_arrastre(self,e): self._dx=e.x_root-self.root.winfo_x(); self._dy=e.y_root-self.root.winfo_y()
    def _mover(self,e): self.root.geometry(f"+{e.x_root-self._dx}+{e.y_root-self._dy}")
    def _mostrar_ventana(self):
        try: self.root.attributes("-alpha",1); self.root.deiconify(); self.root.attributes("-topmost",True); self.root.lift()
        except: pass
    def _minimizar_tray(self):
        try: self.root.iconify(); self.root.update_idletasks()
        except:
            try: self.root.withdraw()
            except: pass
        try: self.root.attributes("-alpha",0)
        except: pass
    def _cerrar(self):
        if self._saliendo: return
        self._saliendo=True
        try:
            if self._timer_estado: self.root.after_cancel(self._timer_estado)
        except: pass
        try: ctl.release(keyboard.Key.ctrl)
        except: pass
        try:
            if self.listener: self.listener.stop()
        except: pass
        self._cerrar_popup()
        try:
            if self.bandeja: self.bandeja.visible=False; self.bandeja.stop()
        except: pass
        try: self.root.quit(); self.root.destroy()
        except: pass
        try: sys.exit(0)
        except: pass
        os._exit(0)

    def on_f8(self):
        if self._saliendo or ocupado.is_set(): return
        try: ocupado.set(); h=threading.Thread(target=_worker_f8,args=(self._target_codigo,),daemon=True); self._worker_actual=h; h.start()
        except Exception as e: ocupado.clear(); eventos.put(("estado",f"F8: {e}"))
    def on_f9(self):
        if self._saliendo or ocupado.is_set(): return
        try: ocupado.set(); h=threading.Thread(target=_worker_f9,daemon=True); self._worker_actual=h; h.start()
        except Exception as e: ocupado.clear(); eventos.put(("estado",f"F9: {e}"))

    def _set_estado(self,texto,temporal=True):
        try:
            self.estado.config(text=texto)
            # puntito verde pulso
            try: self._dot.delete("all"); self._dot.create_oval(2,2,6,6,fill=ACCENT2 if "✓" in texto else ACCENTE,outline="")
            except: pass
        except: return
        if self._timer_estado:
            try: self.root.after_cancel(self._timer_estado)
            except: pass
            self._timer_estado=None
        if temporal:
            try: self._timer_estado=self.root.after(4000,self._restaurar_ayuda)
            except: pass
    def _restaurar_ayuda(self):
        self._timer_estado=None
        try:
            self.estado.config(text=self._texto_ayuda)
            self._dot.delete("all"); self._dot.create_oval(2,2,6,6,fill="#2ecc71",outline="")
        except: pass

    def _poll(self):
        if self._saliendo: return
        try:
            while True:
                tipo,dato=eventos.get_nowait()
                if tipo=="estado": self._set_estado(dato)
                elif tipo=="popup":
                    if isinstance(dato,tuple): self._mostrar_popup(*dato)
                    else: self._mostrar_popup(dato)
                elif tipo=="abrir": self._mostrar_ventana()
                elif tipo=="ocultar":
                    try: self.root.withdraw()
                    except: pass
                elif tipo=="salir": self._cerrar(); return
        except queue.Empty: pass
        if ocupado.is_set() and self._worker_actual and not self._worker_actual.is_alive():
            self._worker_actual=None; ocupado.clear(); self._set_estado("Trabajo interrumpido")
        self._tick+=1
        if self._tick%60==0:
            try: self.root.attributes("-topmost",True)
            except: pass
        self.root.after(20,self._poll)

    def _cerrar_popup(self):
        if self.popup:
            try: self.popup.destroy()
            except: pass
            self.popup=None
    def _mostrar_popup(self,texto,direccion="Auto"):
        self._cerrar_popup()
        # Ventana auxiliar: si el programa está en segundo plano, permanece en segundo plano (no abrir main)
        try: pop=tk.Toplevel()
        except Exception as e: self._set_estado(f"Popup: {e}"); return
        pop.overrideredirect(True); pop.attributes("-topmost",True); pop.configure(bg=TRANSPARENT); pop.attributes("-transparentcolor",TRANSPARENT)
        pop.resizable(True, True)
        # alto autoajustado al contenido (compacto si poco texto, no ventana vacía gigante)
        ancho=min(520,max(320,260+7*min(len(texto),70)))
        lineas = max(1, texto.count("\n")+1 + len(texto)//max(30, ancho//9))
        alto = min(340, max(128, 92 + lineas*18 + 38))
        x,y=self.root.winfo_pointerxy(); sw,sh=self.root.winfo_screenwidth(),self.root.winfo_screenheight()
        px,py=min(x+16,max(0,sw-ancho-12)), min(y+16,max(0,sh-alto-12))
        pop.geometry(f"{ancho}x{alto}+{px}+{py}")
        cv=tk.Canvas(pop,width=ancho,height=alto,bg=TRANSPARENT,highlightthickness=0); cv.pack(fill="both",expand=True)
        _round_rect(cv,2,4,ancho-2,alto-2,14,fill="#0a0c10",outline="")
        _round_rect(cv,4,2,ancho-4,alto-4,14,fill="#1a1e27",outline="#2a3350",width=1)
        cv.create_rectangle(4,2,ancho-4,6,fill=ACCENTE,outline=""); cv.create_rectangle(ancho//2,2,ancho-4,6,fill=ACCENT2,outline="")
        card=tk.Frame(pop,bg="#1a1e27",bd=0); _card_id=cv.create_window(ancho//2,alto//2+2,window=card,width=ancho-16,height=alto-18,anchor="center")
        # Texto se adapta automático al redimensionar
        def _on_pop_resize(e):
            # actualiza card y deja que Text haga wrap="word" automático
            try:
                nw, nh = pop.winfo_width(), pop.winfo_height()
                cv.config(width=nw, height=nh)
                cv.coords(_card_id, nw//2, nh//2+2)
                cv.itemconfig(_card_id, width=nw-16, height=nh-18)
            except: pass
        pop.bind("<Configure>", _on_pop_resize)
        enc=tk.Frame(card,bg="#1a1e27",height=26); enc.pack(fill="x"); enc.pack_propagate(False)
        tk.Label(enc,text="●",bg="#1a1e27",fg=ACCENT2,font=("Segoe UI",7)).pack(side="left",padx=(8,3))
        tk.Label(enc,text=direccion,bg="#1a1e27",fg="white",font=("Segoe UI",8,"bold")).pack(side="left")
        tk.Label(enc,text="reemplazado ✓",bg="#1a1e27",fg="#5f6572",font=("Segoe UI",7)).pack(side="left",padx=6)
        bx=tk.Label(enc,text="×",bg="#1a1e27",fg="#8a8fa0",font=("Segoe UI",11),cursor="hand2",width=3)
        bx.pack(side="right",fill="y"); bx.bind("<Button-1>",lambda e:self._cerrar_popup()); bx.bind("<Enter>",lambda e:bx.config(bg="#2a3350")); bx.bind("<Leave>",lambda e:bx.config(bg="#1a1e27"))
        tk.Frame(card,bg="#232836",height=1).pack(fill="x",padx=10)
        marco=tk.Frame(card,bg="#1a1e27"); marco.pack(fill="both",expand=True,padx=10,pady=(8,4))
        txt=tk.Text(marco,wrap="word",font=("Segoe UI",9),bg="#232836",fg="#eef0f3",relief="flat",padx=10,pady=8,highlightthickness=0,bd=0)
        txt.insert("1.0",texto); txt.config(state="disabled"); txt.pack(fill="both",expand=True)
        pie=tk.Frame(card,bg="#1a1e27"); pie.pack(fill="x",padx=10,pady=(6,6))
        bc=tk.Label(pie,text="  Copiar  ",bg=ACCENTE,fg="white",font=("Segoe UI",8,"bold"),cursor="hand2",padx=12,pady=4)
        bc.pack(side="left"); bc.bind("<Button-1>",lambda e:self._copiar_popup(texto)); bc.bind("<Enter>",lambda e:bc.config(bg="#3a6fd8")); bc.bind("<Leave>",lambda e:bc.config(bg=ACCENTE))
        tk.Label(pie,text="Esc para cerrar",bg="#1a1e27",fg="#5f6572",font=("Segoe UI",7)).pack(side="right")
        # grip redimensionable — esquina inferior derecha bien visible
        grip=tk.Label(card,text=" ◢ ",bg="#1a1e27",fg="#3a4155",font=("Segoe UI",10),cursor="size_nw_se")
        grip.place(relx=1.0, rely=1.0, anchor="se", x=-4, y=-4)
        pop.bind("<Escape>",lambda e:self._cerrar_popup()); pop.protocol("WM_DELETE_WINDOW",self._cerrar_popup); self.popup=pop
        # arrastre flotante
        self._pop_dx = self._pop_dy = 0
        def _p_start(e):
            self._pop_dx = e.x_root - pop.winfo_x()
            self._pop_dy = e.y_root - pop.winfo_y()
        def _p_move(e):
            pop.geometry(f"+{e.x_root - self._pop_dx}+{e.y_root - self._pop_dy}")
        for w in (enc, card, cv):
            w.bind("<Button-1>", _p_start)
            w.bind("<B1-Motion>", _p_move)
        # redimensionado desde grip
        self._g_start_w = self._g_start_h = self._g_start_x = self._g_start_y = 0
        def _g_start(e):
            self._g_start_w = pop.winfo_width(); self._g_start_h = pop.winfo_height()
            self._g_start_x = e.x_root; self._g_start_y = e.y_root
        def _g_move(e):
            nw = max(320, self._g_start_w + (e.x_root - self._g_start_x))
            nh = max(160, self._g_start_h + (e.y_root - self._g_start_y))
            x, y = pop.winfo_x(), pop.winfo_y()
            pop.geometry(f"{nw}x{nh}+{x}+{y}")
            # fuerza actualización inmediata del texto
            try:
                cv.config(width=nw, height=nh)
                cv.coords(_card_id, nw//2, nh//2+2)
                cv.itemconfig(_card_id, width=nw-16, height=nh-18)
            except: pass
            cv.config(width=nw, height=nh)
            # redibuja bordes redondos
            cv.delete("all")
            _round_rect(cv,2,4,nw-2,nh-2,14,fill="#0a0c10",outline="")
            _round_rect(cv,4,2,nw-4,nh-4,14,fill="#1a1e27",outline="#2a3350",width=1)
            cv.create_rectangle(4,2,nw-4,6,fill=ACCENTE,outline=""); cv.create_rectangle(nw//2,2,nw-4,6,fill=ACCENT2,outline="")
            cv.create_window(nw//2,nh//2+2,window=card,width=nw-16,height=nh-18,anchor="center")
        grip.bind("<Button-1>", _g_start); grip.bind("<B1-Motion>", _g_move)
    def _copiar_popup(self,texto):
        try: pyperclip.copy(texto); self._set_estado("Copiado")
        except Exception as e: self._set_estado(f"Copiar: {e}")

def _monitor_conexion(app):
    import socket
    # primer estado: verde mientras comprueba
    try: app.root.after(0, lambda: app._actualizar_dot(True,"Google"))
    except: pass
    while not app._saliendo:
        online=False; prov="Google"
        try:
            # test ligero: solo socket, no gasta cuota de traducción
            socket.create_connection(("1.1.1.1",443),timeout=2).close()
            online=True; prov="Google"
        except:
            try:
                socket.create_connection(("8.8.8.8",53),timeout=2).close()
                online=True; prov="Google"
            except: online=False; prov="offline"
        try: app.root.after(0, lambda o=online,p=prov: app._actualizar_dot(o,p))
        except: pass
        time.sleep(15)

def _crear_icono_bandeja():
    if not (_PYSTRAY_OK and _PIL_OK): return None
    try:
        img=Image.new("RGBA",(64,64),(0,0,0,0)); d=ImageDraw.Draw(img)
        d.ellipse([2,2,62,62],fill=(32,33,36),outline=ACCENTE,width=2)
        d.ellipse([14,10,50,46],fill=(44,130,237),outline=ACCENTE,width=1)
        d.arc([14,10,50,46],0,180,fill=(60,140,240),width=1); d.arc([14,10,50,46],180,360,fill=(60,140,240),width=1)
        d.line([32,10,32,46],fill=(60,140,240),width=1)
        d.polygon([(32,8),(27,18),(30,18),(30,30),(34,30),(34,18),(37,18)],fill=ACCENTE)
        d.polygon([(32,56),(27,46),(30,46),(30,34),(34,34),(34,46),(37,46)],fill=(60,140,240))
        for x,y in [(20,16),(30,22),(24,32),(38,28)]: d.ellipse([x,y,x+2,y+2],fill="white")
        try: f=ImageFont.truetype("arial.ttf",6)
        except:
            try: f=ImageFont.truetype("segoeui.ttf",6)
            except: f=None
        if f: d.text((44,52),"TR",fill="white",font=f)
        else: d.text((44,52),"TR",fill="white")
        return img.convert("RGB")
    except: return None

def _crear_bandeja(app):
    if not _PYSTRAY_OK: return None
    try:
        img=_crear_icono_bandeja()
        if img is None: return None
        def _on_mostrar(icon,item): eventos.put(("abrir",))
        def _on_ocultar(icon,item): eventos.put(("ocultar",))
        def _on_salir(icon,item):
            try: icon.visible=False; icon.stop()
            except: pass
            eventos.put(("salir",))
        return pystray.Icon("TraductorFlotante",img,"Traductor Flotante — F8 campo · F9 EN↔ES (reemplaza)\nClic derecho menú",
            menu=pystray.Menu(pystray.MenuItem("⬤ Mostrar ventana",_on_mostrar),pystray.MenuItem("◌ Ocultar",_on_ocultar),pystray.Menu.SEPARATOR,pystray.MenuItem("✕ Salir",_on_salir)))
    except: return None

def _single_instance():
    global _mutex
    try:
        import ctypes; k=ctypes.windll.kernel32; _mutex=k.CreateMutexW(None,False,"TraductorFlotante_Global_v1")
        if k.GetLastError()==183:
            try: messagebox.showwarning("Traductor Flotante","Ya hay una instancia en ejecución (bandeja).")
            except: pass
            return False
        return True
    except: return True

def _selftest():
    logp=os.path.join(os.getcwd(),"traductor_selftest.log")
    def log(m):
        try: open(logp,"a",encoding="utf-8").write(m+"\n")
        except: pass
    try:
        log("=== SELFTEST "+time.strftime("%Y-%m-%d %H:%M:%S")+" ===")
        for mod in ("pyperclip","deep_translator","pynput","tkinter"):
            try: __import__(mod); log(f"OK import {mod}")
            except Exception as e: log(f"ERROR import {mod}: {e}"); return 1
        root=tk.Tk(); root.withdraw(); app=App(root)
        log(f"OK App {app._target_codigo}")
        if app._target_codigo!=CODIGO_POR_DEFECTO: log("FALLO idioma"); return 1
        try: clip=pyperclip.paste(); log(f"OK clip {len(clip or '')}")
        except Exception as e: log(f"ERROR clip {e}"); return 1
        root.destroy(); log("SELFTEST OK"); return 0
    except Exception: log(traceback.format_exc()); return 1

def main():
    if not _single_instance(): return
    try:
        import ctypes
        try: ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except:
            try: ctypes.windll.user32.SetProcessDPIAware()
            except: pass
    except: pass
    root=tk.Tk(); app=App(root); bandeja=_crear_bandeja(app); app.bandeja=bandeja
    listener=None
    try:
        listener=keyboard.GlobalHotKeys({HOTKEY_TRADUCIR_ESCRITURA:app.on_f8, HOTKEY_TRADUCIR_LECTURA:app.on_f9})
        listener.start(); app.listener=listener
    except Exception as e:
        if _frozen: eventos.put(("estado","⚠ F8/F9 no disponibles. Usa bandeja."))
        else:
            try:
                if listener: listener.stop()
            except: pass
            messagebox.showerror("Traductor Flotante",f"Atajo global no disponible:\n{e}"); app._cerrar(); return
    if bandeja:
        try: threading.Thread(target=bandeja.run,daemon=True).start()
        except:
            try: bandeja.run_detached()
            except: pass
    threading.Thread(target=_monitor_conexion,args=(app,),daemon=True).start()
    try: root.deiconify(); root.attributes("-topmost",True)
    except: pass
    app._poll(); root.mainloop()

if __name__=="__main__":
    if "--selftest" in sys.argv: sys.exit(_selftest())
    try: main()
    except Exception:
        try: open(os.path.join(os.path.expanduser("~"),"traductor_error.log"),"a",encoding="utf-8").write(traceback.format_exc())
        except: pass
        try: messagebox.showerror("Error de inicio",traceback.format_exc())
        except: pass
        sys.exit(1)
