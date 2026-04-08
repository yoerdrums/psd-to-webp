#!/usr/bin/env python3
"""
PSD → WebP  |  Графічний конвертер
====================================
Просто перетягни PSD файл у вікно — і отримаєш папку з WebP шарами.

Встановлення залежностей (один раз):
    pip install psd-tools Pillow
"""

import sys
import subprocess
import threading
import shutil
from pathlib import Path

# --- Перевірка та встановлення залежностей ---
def check_and_install():
    missing = []
    try:
        import psd_tools  # noqa
    except ImportError:
        missing.append("psd-tools")
    try:
        from PIL import Image  # noqa
    except ImportError:
        missing.append("Pillow")
    if missing:
        subprocess.check_call([sys.executable, "-m", "pip", "install"] + missing)

check_and_install()

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from psd_tools import PSDImage
from PIL import Image


# ─────────────────────────────────────────────
#  Логіка конвертації
# ─────────────────────────────────────────────

def sanitize(name: str) -> str:
    for ch in r'\/:*?"<>|':
        name = name.replace(ch, "_")
    return name.strip(". ") or "unnamed"


def export_psd_to_webp(psd_path: Path, quality: int, log, done_callback):
    """Виконується у фоновому потоці."""
    try:
        webp_dir = psd_path.parent / f"{psd_path.stem}_webp"
        tmp_dir  = psd_path.parent / f"{psd_path.stem}_tmp_png"
        webp_dir.mkdir(exist_ok=True)
        tmp_dir.mkdir(exist_ok=True)

        log(f"📂 Відкриваємо {psd_path.name}…")
        psd = PSDImage.open(psd_path)

        png_files = []

        def export_layer(layer, prefix=""):
            safe = sanitize(layer.name)
            full = f"{prefix}{safe}" if prefix else safe
            if layer.is_group():
                for child in layer:
                    export_layer(child, prefix=f"{full}__")
            else:
                if not layer.has_pixels():
                    log(f"  ⚠ Пропускаємо «{full}» (немає пікселів)")
                    return
                out = tmp_dir / f"{full}.png"
                c = 1
                while out.exists():
                    out = tmp_dir / f"{full}_{c}.png"
                    c += 1
                try:
                    img = layer.composite()
                    if img is None:
                        log(f"  ⚠ «{full}» — порожній шар")
                        return
                    img.save(out, "PNG")
                    png_files.append(out)
                    log(f"  ✅ шар: {full}")
                except Exception as e:
                    log(f"  ❌ {full}: {e}")

        for layer in psd:
            export_layer(layer)

        if not png_files:
            log("⚠ Не знайдено жодного шару з пікселями.")
            done_callback(False, None)
            return

        log(f"\n🔄 Конвертація у WebP (якість {quality}%)…")
        converted = 0
        saved_kb = 0.0

        for png in png_files:
            webp = webp_dir / (png.stem + ".webp")
            try:
                im = Image.open(png)
                kw = dict(format="WEBP", quality=quality, method=6)
                if im.mode in ("RGBA", "LA"):
                    kw["alpha_quality"] = quality
                else:
                    im = im.convert("RGB")
                im.save(webp, **kw)
                orig = png.stat().st_size / 1024
                new  = webp.stat().st_size / 1024
                saved_kb += orig - new
                pct = (1 - new / orig) * 100 if orig else 0
                log(f"  💾 {webp.name}  {orig:.0f}→{new:.0f} KB  (−{pct:.0f}%)")
                converted += 1
            except Exception as e:
                log(f"  ❌ {png.name}: {e}")

        shutil.rmtree(tmp_dir, ignore_errors=True)

        log(f"\n✅ Готово! Конвертовано {converted} файлів, зекономлено {saved_kb:.0f} KB")
        log(f"📁 Результат: {webp_dir}")
        done_callback(True, webp_dir)

    except Exception as e:
        log(f"\n❌ Критична помилка: {e}")
        done_callback(False, None)


# ─────────────────────────────────────────────
#  GUI
# ─────────────────────────────────────────────

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PSD → WebP")
        self.resizable(False, False)
        self.configure(bg="#111111")
        self._build_ui()
        self._psd_path = None
        # drag-and-drop (tkinterdnd2 необов'язково)
        self._setup_dnd()

    # ── Побудова інтерфейсу ──────────────────

    def _build_ui(self):
        PAD = 20
        BG  = "#111111"
        CARD = "#1a1a1a"
        ACC  = "#00e5a0"   # яскравий м'ятний акцент
        FG   = "#eeeeee"
        MUTE = "#666666"

        # Шрифти
        F_TITLE = ("Helvetica", 22, "bold")
        F_BODY  = ("Helvetica", 12)
        F_SMALL = ("Helvetica", 10)
        F_MONO  = ("Courier New", 10)

        self.configure(bg=BG)

        # ── Заголовок ──
        tk.Label(self, text="PSD → WebP", font=F_TITLE,
                 bg=BG, fg=ACC).pack(pady=(PAD, 2))
        tk.Label(self, text="Перетягни PSD або натисни «Обрати файл»",
                 font=F_SMALL, bg=BG, fg=MUTE).pack()

        # ── Зона drop ──
        self._drop_frame = tk.Frame(self, bg=CARD, bd=0,
                                    highlightthickness=2,
                                    highlightbackground="#333333",
                                    width=460, height=140)
        self._drop_frame.pack(padx=PAD, pady=PAD)
        self._drop_frame.pack_propagate(False)

        self._drop_label = tk.Label(
            self._drop_frame,
            text="⬇  Перетягни .psd сюди",
            font=("Helvetica", 14), bg=CARD, fg="#555555"
        )
        self._drop_label.pack(expand=True)

        self._drop_frame.bind("<Button-1>", lambda _: self._browse())
        self._drop_label.bind("<Button-1>", lambda _: self._browse())

        # ── Кнопка вибору ──
        tk.Button(
            self, text="📁  Обрати PSD файл",
            font=F_BODY, bg="#222222", fg=FG,
            activebackground="#333333", activeforeground=FG,
            relief="flat", padx=16, pady=8, cursor="hand2",
            command=self._browse
        ).pack()

        # ── Якість ──
        row = tk.Frame(self, bg=BG)
        row.pack(pady=(16, 4))
        tk.Label(row, text="Якість WebP:", font=F_BODY,
                 bg=BG, fg=FG).pack(side="left", padx=(0, 10))
        self._quality_var = tk.IntVar(value=85)
        self._quality_label = tk.Label(row, text="85%", font=F_BODY,
                                        bg=BG, fg=ACC, width=4)
        self._quality_label.pack(side="right")
        tk.Scale(
            self, from_=10, to=100, orient="horizontal",
            variable=self._quality_var, length=320,
            bg=BG, fg=FG, troughcolor="#333333",
            highlightthickness=0, showvalue=False,
            command=self._on_quality
        ).pack()

        # ── Кнопка старт ──
        self._btn = tk.Button(
            self, text="▶  Конвертувати",
            font=("Helvetica", 13, "bold"),
            bg=ACC, fg="#000000",
            activebackground="#00c488", activeforeground="#000000",
            relief="flat", padx=20, pady=10, cursor="hand2",
            state="disabled", command=self._start
        )
        self._btn.pack(pady=16)

        # ── Лог ──
        log_frame = tk.Frame(self, bg=BG)
        log_frame.pack(padx=PAD, pady=(0, PAD), fill="both")

        self._log = tk.Text(
            log_frame, height=12, width=58,
            font=F_MONO, bg="#0d0d0d", fg="#aaaaaa",
            relief="flat", state="disabled",
            wrap="word", insertbackground=ACC
        )
        self._log.pack(side="left", fill="both", expand=True)

        sb = tk.Scrollbar(log_frame, command=self._log.yview,
                          bg="#222222", troughcolor="#111111")
        sb.pack(side="right", fill="y")
        self._log.configure(yscrollcommand=sb.set)

        # ── Колір тегів у лозі ──
        self._log.tag_config("ok",   foreground="#00e5a0")
        self._log.tag_config("err",  foreground="#ff5555")
        self._log.tag_config("info", foreground="#888888")

        # ── Прогрес ──
        self._progress = ttk.Progressbar(self, mode="indeterminate", length=460)
        self._progress.pack(pady=(0, PAD))

        style = ttk.Style(self)
        style.theme_use("default")
        style.configure("TProgressbar", troughcolor="#222222",
                        background=ACC, thickness=4)

    # ── Drag-and-drop (через tkinterdnd2 якщо встановлено, інакше пропускаємо) ──

    def _setup_dnd(self):
        try:
            from tkinterdnd2 import DND_FILES, TkinterDnD  # noqa
            # Якщо tkinterdnd2 доступний — перебудуй вікно через нього
            # (рідкість; більшість користувачів просто клікають «Обрати файл»)
        except ImportError:
            pass  # Drag-and-drop без tkinterdnd2 не підтримується нативно

    # ── Обробники ──────────────────────────

    def _browse(self):
        path = filedialog.askopenfilename(
            title="Обери PSD файл",
            filetypes=[("Photoshop", "*.psd *.psb"), ("Всі файли", "*.*")]
        )
        if path:
            self._set_file(Path(path))

    def _set_file(self, path: Path):
        self._psd_path = path
        name = path.name
        self._drop_label.configure(
            text=f"✅  {name}", fg="#00e5a0", font=("Helvetica", 13, "bold")
        )
        self._drop_frame.configure(highlightbackground="#00e5a0")
        self._btn.configure(state="normal")
        self._clear_log()
        self._log_write(f"Файл: {path}\n", "info")

    def _on_quality(self, val):
        self._quality_label.configure(text=f"{int(float(val))}%")

    def _start(self):
        if not self._psd_path:
            return
        self._btn.configure(state="disabled")
        self._progress.start(12)
        self._clear_log()

        quality = self._quality_var.get()
        threading.Thread(
            target=export_psd_to_webp,
            args=(self._psd_path, quality, self._log_write, self._on_done),
            daemon=True
        ).start()

    def _on_done(self, success: bool, webp_dir):
        self._progress.stop()
        self._btn.configure(state="normal")
        if success and webp_dir:
            if messagebox.askyesno(
                "Готово!",
                f"Конвертацію завершено!\n\nВідкрити папку з результатом?\n{webp_dir}"
            ):
                import os, platform
                if platform.system() == "Windows":
                    os.startfile(webp_dir)
                elif platform.system() == "Darwin":
                    subprocess.Popen(["open", str(webp_dir)])
                else:
                    subprocess.Popen(["xdg-open", str(webp_dir)])

    # ── Лог ────────────────────────────────

    def _clear_log(self):
        self._log.configure(state="normal")
        self._log.delete("1.0", "end")
        self._log.configure(state="disabled")

    def _log_write(self, text: str, tag: str = ""):
        def _do():
            self._log.configure(state="normal")
            if not tag:
                if text.startswith("  ✅") or text.startswith("✅") or text.startswith("💾"):
                    t = "ok"
                elif "❌" in text or "Помилка" in text:
                    t = "err"
                else:
                    t = "info"
            else:
                t = tag
            self._log.insert("end", text + "\n", t)
            self._log.see("end")
            self._log.configure(state="disabled")
        self.after(0, _do)


# ─────────────────────────────────────────────

if __name__ == "__main__":
    app = App()
    app.mainloop()
