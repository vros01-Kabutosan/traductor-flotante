```python
# -*- coding: utf-8 -*-
"""
traductor.py — Traductor flotante global para Windows
======================================================

Traduce texto en tiempo real sobre cualquier aplicación (Telegram, Unigram,
Discord, WhatsApp Desktop, Slack, etc.) usando Google Translate a través de
la librería gratuita `deep-translator` (sin claves API).

ATAJOS GLOBALES
---------------
  F8 · Traduce lo que ESCRIBES:
        selecciona todo el campo activo (Ctrl+A) -> copia (Ctrl+C) ->
        traduce al idioma elegido -> pega (Ctrl+V) reemplazando el original.
  F9 · Traduce lo que LEES:
        copia el texto que hayas seleccionado en pantalla (Ctrl+C) y
        muestra la traducción al ESPAÑOL en una ventana flotante.

VENTANA
-------
Mini ventana siempre en primer plano (Always on Top) con selector de idioma
destino (por defecto: Inglés). Se arrastra con el ratón sobre el fondo y se
cierra con el botón ✕.

EJECUCIÓN:      python traductor.py
EXE:            pyinstaller --onefile --windowed --name TraductorFlotante \
                    --clean --noconfirm --collect-all deep_translator traductor.py
"""

import os
import queue
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturoAgotado

import tkinter as tk
from tkinter import messagebox, ttk

import pyperclip
from deep_translator import GoogleTranslator
from deep_translator.exceptions import (
    LanguageNotSupportedException,
    NotValidLength,
    NotValidPayload,
    RequestError,
    TooManyRequests,
    TranslationNotFound,
)
from pynput import keyboard

# ======================================================================
# Configuración
# ======================================================================
HOTKEY_TRADUCIR_ESCRITURA = "<f8>"   # F8 -> traducir el campo activo
HOTKEY_TRADUCIR_LECTURA   = "<f9>"   # F9 -> traducir la selección
IDIOMA_F9                 = "es"     # F9 siempre traduce a español

PASTE_DELAY         = 0.25   # pausa antes de Ctrl+V
KEY_DELAY           = 0.06   # pausa entre teclas simuladas
CLIP_RETRIES        = 25     # intentos de lectura del portapapeles
CLIP_POLL           = 0.04   # segundos entre intentos
TRANSLATE_TIMEOUT   = 10.0   # timeout de la llamada a Google Translate
MAX_TRANSLATE_CHARS = 4000   # tope de seguridad (Telegram admite 4096)

IDIOMAS = [
    ("Inglés", "en"), ("Español", "es"), ("Francés", "fr"),
    ("Alemán", "de"), ("Italiano", "it"), ("Portugués", "pt"),
    ("Neerlandés", "nl"), ("Polaco", "pl"), ("Ucraniano", "uk"),
    ("Ruso", "ru"), ("Turco", "tr"), ("Árabe", "ar"),
    ("Japonés", "ja"), ("Chino simpl.", "zh-CN"), ("Chino trad.", "zh-TW"),
    ("Coreano", "ko"), ("Tailandés", "th"), ("Vietnamita", "vi"),
    ("Griego", "el"), ("Sueco", "sv"), ("Danés", "da"),
    ("Noruego", "no"), ("Finés", "fi"), ("Checo", "cs"),
    ("Húngaro", "hu"), ("Rumano", "ro"), ("Hindi", "hi"),
    ("Indonesio", "id"),
]
CODIGO_POR_DEFECTO = "en"

# Colores de la interfaz (tema oscuro)
FONDO    = "#202124"
TEXTO    = "#e8eaed"
SUBTEXTO = "#9aa0a6"
ACCENTE  = "#4c8bf5"
FUENTE   = ("Segoe UI", 9)

# ======================================================================
# Estado global (compartido entre hilos)
# ======================================================================
eventos      = queue.Queue()   # hilo de trabajo -> hilo de Tk
ocupado      = threading.Event()
_bloqueo     = threading.Lock()
_cache       = {}              # (destino, texto) -> traducción
_traductores = {}              # destino -> instancia GoogleTranslator
ctl          = keyboard.Controller()

# ======================================================================
# Traducción (deep-translator / Google Translate, gratis y sin API key)
# ======================================================================
def _traducir_con_timeout(tr, texto):
    """Llama a Google con timeout: deep-translator no fija timeout propio."""
    ex = ThreadPoolExecutor(max_workers=1)
    try:
        futuro = ex.submit(tr.translate, texto)
        try:
            return futuro.result(timeout=TRANSLATE_TIMEOUT)
        except FuturoAgotado:
            raise TimeoutError("Google Translate no respondió a tiempo")
    finally:
        ex.shutdown(wait=False)  # no esperar al hilo colgado

def traducir(texto, codigo_destino):
    """Traduce `texto` al idioma destino, con caché, timeout y 1 reintento."""
    texto = (texto or "").strip()
    if not texto:
        return ""
    if len(texto) > MAX_TRANSLATE_CHARS:
        texto = texto[:MAX_TRANSLATE_CHARS]

    clave = (codigo_destino, texto)
    with _bloqueo:
        if clave in _cache:
            return _cache[clave]
        tr = _traductores.get(codigo_destino)
        if tr is None:                       # reutilizar instancia = más rápido
            tr = GoogleTranslator(source="auto", target=codigo_destino)
            _traductores[codigo_destino] = tr

    ultimo_error = None
    for intento in range(2):                 # Google es scraping: reintenta 1 vez
        try:
            resultado = _traducir_con_timeout(tr, texto)
            with _bloqueo:
                _cache[clave] = resultado
            return resultado
        except TranslationNotFound as e:
            ultimo_error = e
            if intento == 0:
                time.sleep(0.6)
                continue
        except (TooManyRequests, RequestError) as e:
            ultimo_error = e
            if intento == 0:
                time.sleep(1.0)
                continue
        # LanguageNotSupported / NotValidLength / NotValidPayload / Timeout:
        # no tienen sentido reintentarlas, se propagan tal cual.
    raise ultimo_error if ultimo_error else RuntimeError("Fallo de traducción")

# ======================================================================
# Portapapeles y simulación de teclado
# ======================================================================
def leer_portapapeles(anterior=None):
    """Lee el portapapeles con reintentos; `anterior` sirve para detectar
    que el Ctrl+C realmente copió algo nuevo (campo vacío => no cambia)."""
    for _ in range(CLIP_RETRIES):
        try:
            texto = pyperclip.paste()
        except Exception:
            texto = ""
        if texto:
            if anterior is not None and texto == anterior:
                time.sleep(CLIP_POLL)
                continue
            return texto
        time.sleep(CLIP_POLL)
    return None

def pulsar_combinacion(*teclas):
    """Pulsa y suelta una combinación, p. ej. pulsar_combinacion(Key.ctrl, "a")."""
    for tecla in teclas:
        ctl.press(tecla)
    time.sleep(KEY_DELAY)
    for tecla in reversed(teclas):
        ctl.release(tecla)

# ======================================================================
# Trabajadores (se ejecutan en su propio hilo, nunca tocan widgets de Tk)
# ======================================================================
def _worker_f8(codigo_destino):
    try:
        try:
            anterior = pyperclip.paste() or ""
        except Exception:
            anterior = ""

        pulsar_combinacion(keyboard.Key.ctrl, "a")     # seleccionar todo
        time.sleep(KEY_DELAY * 2)
        pulsar_combinacion(keyboard.Key.ctrl, "c")     # copiar

        texto = leer_portapapeles(anterior=anterior)
        if not texto:
            eventos.put(("estado", "No se copió texto (campo vacío)"))
            return

        traducido = traducir(texto, codigo_destino)

        time.sleep(PASTE_DELAY)                        # ~0,25 s antes de pegar
        pulsar_combinacion(keyboard.Key.ctrl, "v")     # pegar reemplazando

        eventos.put(("estado", f"Traducido: {len(texto)} -> {len(traducido)} car."))
    except Exception as exc:
        eventos.put(("estado", f"F8: {exc}"))
    finally:
        ocupado.clear()

def _worker_f9():
    try:
        try:
            anterior = pyperclip.paste() or ""
        except Exception:
            anterior = ""

        pulsar_combinacion(keyboard.Key.ctrl, "c")     # copiar selección actual

        texto = leer_portapapeles(anterior=anterior)
        if not texto:
            eventos.put(("estado", "No hay texto seleccionado (F9)"))
            return

        traducido = traducir(texto, IDIOMA_F9)
        eventos.put(("popup", traducido))
        eventos.put(("estado", f"F9: {len(traducido)} car. en español"))
    except Exception as exc:
        eventos.put(("estado", f"F9: {exc}"))
    finally:
        ocupado.clear()

# ======================================================================
# Interfaz gráfica
# ======================================================================
class App:
    def __init__(self, root):
        self.root = root
        self.listener = None
        self.popup = None
        self._timer_estado = None
        self._tick = 0
        self._saliendo = False

        root.title("Traductor Flotante")
        root.overrideredirect(True)          # sin marco: mini ventana
        root.attributes("-topmost", True)    # Always on Top
        root.configure(bg=FONDO)

        # arrastrar la ventana con el ratón
        root.bind("<Button-1>", self._inicio_arrastre)
        root.bind("<B1-Motion>", self._mover)

        # barra superior
        barra = tk.Frame(root, bg=FONDO)
        barra.pack(fill="x")
        tk.Label(barra, text="TRAD  F8/F9", bg=FONDO, fg=TEXTO,
                 font=("Segoe UI", 8, "bold")).pack(side="left", padx=8, pady=5)
        btn_salir = tk.Label(barra, text="✕", bg=FONDO, fg=TEXTO,
                             font=("Segoe UI", 10), cursor="hand2")
        btn_salir.pack(side="right", padx=8, pady=4)
        btn_salir.bind("<Button-1>", lambda e: self.salir())
        btn_salir.bind("<Enter>", lambda e: btn_salir.config(bg="#3c4043"))
        btn_salir.bind("<Leave>", lambda e: btn_salir.config(bg=FONDO))

        # selector de idioma destino
        cuerpo = tk.Frame(root, bg=FONDO)
        cuerpo.pack(fill="x", padx=8, pady=(0, 2))
        tk.Label(cuerpo, text="Traducir a:", bg=FONDO, fg=TEXTO,
                 font=FUENTE).pack(side="left")
        self.combo = ttk.Combobox(cuerpo, state="readonly", width=14, font=FUENTE)
        self.combo["values"] = [f"{etiqueta} ({codigo})" for etiqueta, codigo in IDIOMAS]
        self.combo.current(1)                    # Inglés por defecto
        self.combo.pack(side="left", padx=(6, 0), pady=4)
        self._display_a_codigo = {f"{etiqueta} ({codigo})": codigo
                                  for etiqueta, codigo in IDIOMAS}

        # línea de estado
        self._texto_ayuda = "F8: traducir campo · F9: traducir selección (-> ES)"
        self.estado = tk.Label(root, text=self._texto_ayuda, bg=FONDO,
                               fg=SUBTEXTO, font=("Segoe UI", 8))
        self.estado.pack(fill="x", padx=8, pady=(0, 5))

    # ---------- ventana ----------
    def _inicio_arrastre(self, event):
        self._dx = event.x_root - self.root.winfo_x()
        self._dy = event.y_root - self.root.winfo_y()

    def _mover(self, event):
        self.root.geometry(f"+{event.x_root - self._dx}+{event.y_root - self._dy}")

    def salir(self):
        if self._saliendo:
            return
        self._saliendo = True
        try:
            if self.listener is not None:
                self.listener.stop()
        except Exception:
            pass
        self.root.destroy()

    # ---------- hotkeys (callback en hilo de pynput -> solo encola) ----------
    def on_f8(self):
        if ocupado.is_set():
            return
        ocupado.set()
        threading.Thread(target=_worker_f8,
                         args=(self._target_actual(),), daemon=True).start()

    def on_f9(self):
        if ocupado.is_set():
            return
        ocupado.set()
        threading.Thread(target=_worker_f9, daemon=True).start()

    def _target_actual(self):
        try:
            return self._display_a_codigo.get(self.combo.get(), CODIGO_POR_DEFECTO)
        except Exception:
            return CODIGO_POR_DEFECTO

    # ---------- estado ----------
    def _set_estado(self, texto, temporal=True):
        self.estado.config(text=texto)
        if self._timer_estado is not None:
            self.root.after_cancel(self._timer_estado)
            self._timer_estado = None
        if temporal:
            self._timer_estado = self.root.after(6000, self._restaurar_ayuda)

    def _restaurar_ayuda(self):
        self._timer_estado = None
        self.estado.config(text=self._texto_ayuda)

    # ---------- bucle de eventos (hilo principal de Tk) ----------
    def _poll(self):
        try:
            while True:
                tipo, dato = eventos.get_nowait()
                if tipo == "estado":
                    self._set_estado(dato)
                elif tipo == "popup":
                    self._mostrar_popup(dato)
        except queue.Empty:
            pass
        self._tick += 1
        if self._tick % 60 == 0:   # reafirmar Always on Top (Windows lo pierde a veces)
            try:
                self.root.attributes("-topmost", True)
            except Exception:
                pass
        self.root.after(30, self._poll)

    # ---------- popup flotante para F9 ----------
    def _cerrar_popup(self):
        if self.popup is not None:
            try:
                self.popup.destroy()
            except Exception:
                pass
            self.popup = None

    def _mostrar_popup(self, texto):
        self._cerrar_popup()
        pop = tk.Toplevel(self.root)
        pop.title("Traducción -> Español")
        pop.attributes("-topmost", True)
        pop.configure(bg=FONDO)

        ancho = min(540, max(320, 240 + 7 * min(len(texto), 70)))
        alto  = min(320, 120 + 13 * min(len(texto) // 45, 16))
        x, y = self.root.winfo_pointerxy()
        pantalla_w, pantalla_h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        pos_x = min(x + 16, max(0, pantalla_w - ancho - 12))
        pos_y = min(y + 16, max(0, pantalla_h - alto - 12))
        pop.geometry(f"{ancho}x{alto}+{pos_x}+{pos_y}")

        marco = tk.Frame(pop, bg=FONDO)
        marco.pack(fill="both", expand=True, padx=6, pady=(6, 2))
        txt = tk.Text(marco, wrap="word", font=("Segoe UI", 10), bg=FONDO,
                      fg=TEXTO, relief="flat", padx=8, pady=6)
        txt.insert("1.0", texto)
        txt.config(state="disabled")             # solo lectura
        txt.pack(side="left", fill="both", expand=True)

        scroll = ttk.Scrollbar(marco, orient="vertical", command=txt.yview)
        scroll.pack(side="right", fill="y")
        txt.config(yscrollcommand=scroll.set)

        # barra inferior: copiar / cerrar
        pie = tk.Frame(pop, bg=FONDO)
        pie.pack(fill="x", padx=8, pady=(0, 6))
        btn_copiar = tk.Label(pie, text="Copiar", bg="#303134", fg=TEXTO,
                              font=("Segoe UI", 8), padx=10, pady=3, cursor="hand2")
        btn_copiar.pack(side="left")
        btn_copiar.bind("<Button-1>", lambda e: self._copiar_popup(texto))
        btn_cerrar = tk.Label(pie, text="Cerrar", bg="#303134", fg=TEXTO,
                              font=("Segoe UI", 8), padx=10, pady=3, cursor="hand2")
        btn_cerrar.pack(side="right")
        btn_cerrar.bind("<Button-1>", lambda e: self._cerrar_popup())

        pop.bind("<Escape>", lambda e: self._cerrar_popup())
        pop.protocol("WM_DELETE_WINDOW", self._cerrar_popup)
        self.popup = pop

    def _copiar_popup(self, texto):
        try:
            pyperclip.copy(texto)
            self._set_estado("Traducción copiada al portapapeles")
        except Exception as exc:
            self._set_estado(f"Copiar: {exc}")

# ======================================================================
# Arranque
# ======================================================================
def main():
    root = tk.Tk()
    app = App(root)

    # Listener global: el callback solo encola eventos (nunca toca Tk)
    try:
        listener = keyboard.GlobalHotKeys({
            HOTKEY_TRADUCIR_ESCRITURA: app.on_f8,
            HOTKEY_TRADUCIR_LECTURA: app.on_f9,
        })
        listener.start()                    # corre en su propio hilo
        app.listener = listener
    except Exception as exc:
        messagebox.showerror(
            "Traductor Flotante",
            f"No se pudo instalar el atajo global (¿falta permiso o está en uso?):\n{exc}")
        root.destroy()
        return

    app._poll()                             # arranca el bucle de eventos
    root.mainloop()

if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Con --windowed no hay consola: guardar el error en un log
        try:
            with open(os.path.join(os.path.expanduser("~"), "traductor_error.log"),
                      "a", encoding="utf-8") as f:
                traceback.print_exc(file=f)
        except Exception:
            pass
        try:
            messagebox.showerror("Error de inicio", traceback.format_exc())
        except Exception:
            pass
        sys.exit(1)
```

---

## Instalación y ejecución

```bash
# 1. Dependencias (solo 3; tkinter ya viene con Python en Windows)
pip install deep-translator pynput pyperclip

# 2. Ejecutar
python traductor.py
```

> **Nota importante**: ejecuta siempre el script (y el .exe) **con permisos de administrador** o, al menos, al mismo nivel de elevación que la aplicación sobre la que quieras traducir (Telegram, Discord…). En Windows, un proceso normal no puede enviar Ctrl+A/Ctrl+C/Ctrl+V a una ventana que corre elevada, y viceversa.

## Convertir en .exe con PyInstaller

```bash
pip install pyinstaller

# Versión final (sin consola, un solo archivo)
pyinstaller --onefile --windowed --name TraductorFlotante --clean --noconfirm \
    --collect-all deep_translator traductor.py

# Para depurar (MUESTRA la consola y los errores; úsala si algo falla)
pyinstaller --onefile --console --name TraductorFlotante_debug \
    --collect-all deep_translator traductor.py
```

El .exe queda en `dist\TraductorFlotante.exe`. Si Tk diera error de "can't find tcl", añade los datos de Tcl/Tk de tu instalación de Python (ajusta la ruta):

```bash
pyinstaller --onefile --windowed --name TraductorFlotante --clean --noconfirm \
    --add-data "C:\Python312\tcl\tcl8.6;tcl" --add-data "C:\Python312\tcl\tk8.6;tk" \
    --collect-all deep_translator traductor.py
```

## Cómo funciona y decisiones de diseño

| Pieza | Qué hace |
|---|---|
| **F8 — traducir lo que escribo** | Ctrl+A → Ctrl+C → lee el portapapeles → `GoogleTranslator` → espera 0,25 s → Ctrl+V (reemplaza el original). |
| **F9 — traducir lo que leo** | Ctrl+C sobre tu selección → traduce **siempre a español** → ventana popup flotante (con botones Copiar / Cerrar y Esc para cerrar). |
| **Selector de idioma** | Combobox desplegable, por defecto **Inglés**; F8 usa el idioma elegido, F9 siempre español. |
| **Ventana** | `overrideredirect` (sin marco) + `-topmost` (Always on Top), arrastrable con el ratón, se reafirma `-topmost` cada ~2 s porque Windows a veces lo pierde. |
| **Hilos** | El callback de `pynput` **solo** mete eventos en una `queue.Queue`; el hilo de Tk los consume con `root.after(30, ...)`. Los trabajadores (simulación de teclas + red) corren en hilos `daemon` y **nunca** tocan widgets. Esto evita los crashes típicos de Tk + hilos. |
| **Portapapeles** | `pyperclip` con reintentos: tras Ctrl+C el contenido llega de forma asíncrona, y se compara contra el valor anterior para no traducir texto viejo. |
| **Traducción** | Instancia `GoogleTranslator` reutilizada por idioma (más rápido), caché por `(destino, texto)`, timeout de 10 s (la librería no lo fija por sí sola), 1 reintento ante errores de red/429. |
| **Límites** | Texto recortado a 4000 caracteres (el límite real de `deep-translator` es 4999; Telegram admite 4096 por mensaje). |
| **Errores** | Sin consola: cualquier excepción de arranque se escribe en `~/traductor_error.log` y muestra un `messagebox`. |

## Limitaciones honestas

- **`deep-translator` hace scraping no oficial de Google Translate**: Google puede cambiar su HTML y romper la traducción temporalmente (la propia librería lanza `TranslationNotFound`). Es el precio de ser 100 % gratis y sin API key.
- **F8 sobreescribe el campo**: asegúrate de que el cursor esté en la caja de chat y el campo contenga el texto a traducir antes de pulsarlo. No es deshacer-able (aunque Ctrl+Z en la app suele recuperar el original).
- **Aplicaciones con campos no estándar** (juegos, consolas embebidas) pueden no responder a Ctrl+A/Ctrl+C/Ctrl+V simulados.
- Un **solo trabajo a la vez**: si pulsas F8/F9 mientras hay una traducción en curso, el atajo se ignora hasta que termine.

Si quieres, puedo añadirle un icono personalizado, cambiar las teclas, o ajustar el tamaño/posición de la ventana popup.