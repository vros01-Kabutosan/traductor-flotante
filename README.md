# Traductor Flotante — Traductor a Tiempo Real

![version](https://img.shields.io/badge/version-1.2.0-blue) ![platform](https://img.shields.io/badge/platform-Windows%2010%2F11-lightgrey) ![python](https://img.shields.io/badge/python-3.12-green)

Traductor flotante global para Windows. Traduce lo que escribes y lo que lees en cualquier app (Telegram, Discord, WhatsApp, Slack...) sin salir de la ventana. 100% gratis, sin API key.

## ✨ Características

- **F8** — Traduce lo que *escribes*: selecciona todo el campo (Ctrl+A) → traduce al idioma del desplegable → pega reemplazando.
- **F9** — Traduce lo que *lees*: copia la selección (Ctrl+C) → detecta idioma automáticamente **EN ↔ ES** → muestra popup flotante con botón Copiar/Cerrar.
- **Ventana Always-on-Top** arrastrable, tema oscuro.
- **Bandeja del sistema**: ✕ minimiza a segundo plano (no cierra), icono con globo + flechas, menú Mostrar / Ocultar / Salir.
- **Single instance** — solo una copia en ejecución.

## 📦 Producto comercial — estructura

```
traductor a tiempo real/
├── dist/TraductorFlotante.exe   ← ejecutable listo (doble clic)
├── assets/icono_traductor.ico   ← icono 256/64/32/16
├── src/traductor.py             ← código fuente
├── TraductorFlotante.spec       ← recipe PyInstaller
├── README.md
├── LICENSE.txt
└── docs/
```

## 🚀 Uso rápido

1. Doble clic en `dist/TraductorFlotante.exe` (o `python src/traductor.py`).
2. Elige idioma destino en el desplegable (por defecto Inglés).
3. Escribe en Telegram/Discord → **F8** para traducir el campo.
4. Selecciona texto en cualquier app → **F9** para ver traducción EN↔ES en popup.

> Ejecuta al mismo nivel de elevación que la app destino (si Telegram está como Admin, lanza el traductor también como Admin) o los Ctrl+A/C/V simulados no llegarán.

## 🛠️ Build desde fuente

```bash
pip install deep-translator pynput pyperclip pystray pillow pyinstaller
pyinstaller TraductorFlotante.spec --noconfirm  # genera dist/TraductorFlotante.exe
python src/traductor.py --selftest              # verifica
```

## 🔧 Troubleshooting

| Síntoma | Solución |
|---|---|
| F8/F9 no hace nada | Lanza como Administrador; añade excepción al antivirus |
| `Ya hay una instancia` | Busca el icono en la bandeja (▲ junto al reloj) → Mostrar ventana |
| Ventana no aparece al dar ✕ | Está en segundo plano: clic derecho en icono bandeja → Mostrar ventana |

## 📄 Licencia

MIT — ver `LICENSE.txt`
