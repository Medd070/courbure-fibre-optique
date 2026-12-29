"""Interface Tkinter et traitement OpenCV : webcam, image ou vidéo. Exécuter avec Python, hors notebook."""

import argparse
import math
import sys
import tkinter as tk
from PIL import Image, ImageTk
from functools import partial
from pathlib import Path
from collections import deque
from threading import Event, Thread
from time import perf_counter
import cv2
import numpy as np


COLORS = {
    "OK": (40, 190, 40),
    "CRITICAL": (0, 0, 255),
    "UNKNOWN": (0, 170, 255),
    "NO_CABLE": (0, 170, 255),
    "UNCALIBRATED": (0, 170, 255),
}
MAIN = "Fibre optique - analyse"


def foreground(name):
    """Afficher la fenêtre active sur le bureau Windows sans la bloquer au premier plan."""
    if sys.platform != "win32":
        return
    import ctypes

    user = ctypes.windll.user32
    hwnd = user.FindWindowW(None, name)
    if hwnd:
        user.ShowWindow(hwnd, 9)
        user.SetWindowPos(
            hwnd,
            -1,
            40,
            40,
            min(1480, user.GetSystemMetrics(0) - 80),
            min(775, user.GetSystemMetrics(1) - 100),
            64,
        )
        user.SetForegroundWindow(hwnd)
        user.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 3)


def fmt(radius):
    return "--" if np.isnan(radius) else "rectiligne" if np.isinf(radius) else f"{radius:.1f} mm"


def text(img, msg, pos, color=(255, 255, 255), scale=0.55):
    cv2.putText(img, msg, pos, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(img, msg, pos, cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def render(frame, result):
    canvas = frame.copy()
    if result["scale"] is None:
        return canvas

    for i, cable in enumerate(result["cables"], 1):
        points = np.rint(cable["points"]).astype(int)
        radii = cable["radii"]
        # Ligne médiane en vert, puis points critiques en rouge.
        cv2.polylines(canvas, [points.astype(np.int32)], False, COLORS["OK"], 3, cv2.LINE_AA)
        for point in cable["critical_points"]:
            pixel = tuple(np.rint(point).astype(int))
            cv2.circle(canvas, pixel, 2, COLORS["CRITICAL"], -1, cv2.LINE_AA)
        if len(points):
            index = int(np.nanargmin(radii)) if np.any(np.isfinite(radii)) else len(points) // 2
            x, y = map(int, points[index])
            h, w = frame.shape[:2]
            if np.isfinite(cable["minimum"]):
                # Cercle neutre : le minimum peut être une mesure isolée.
                cv2.circle(canvas, (x, y), 8, (100, 100, 100), 2)
            text(
                canvas,
                f"C{i}: {fmt(cable['minimum'])}",
                (max(2, min(x + 10, w - 165)), max(20, min(y - 10, h - 5))),
                COLORS[cable["status"]],
            )
    return canvas


def history_plot(history, limit, now):
    """Courbe glissante des rayons finis, sans inventer les valeurs absentes."""
    img = np.full((260, 640, 3), 28, np.uint8)
    left, right, top, bottom = 60, 620, 32, 220
    finite = [r for t, r, *_ in history if np.isfinite(r) and t >= now - 15]
    ymax = max(1.5 * limit, max(finite, default=0) * 1.10, 1.0)

    def pos(t, r):
        return (
            int(np.clip(left + (right - left) * (t - now + 15) / 15, left, right)),
            int(np.clip(bottom - (bottom - top) * r / ymax, top, bottom)),
        )

    for frac in (0, 0.25, 0.5, 0.75, 1):
        y = int(bottom - (bottom - top) * frac)
        cv2.line(img, (left, y), (right, y), (60, 60, 60), 1)
        text(img, f"{frac * ymax:.0f}", (5, y + 5), (200, 200, 200), 0.40)
    y = pos(now, limit)[1]
    cv2.line(img, (left, y), (right, y), (0, 0, 255), 1)
    text(img, f"Seuil {limit:g} mm", (right - 140, max(top + 12, y - 5)), (0, 110, 255), 0.45)
    prev = None
    for t, r, *status in history:
        if t < now - 15 or not np.isfinite(r):
            prev = None
            continue
        pt = pos(t, r)
        color = (0, 0, 255) if r < limit else (40, 220, 40)
        if status:
            color = COLORS[status[0]]
        if prev is not None and t - prev[0] < 1:
            cv2.line(img, prev[1], pt, color, 2, cv2.LINE_AA)
        cv2.circle(img, pt, 2, color, -1)
        prev = (t, pt)
    for t in (-15, -10, -5, 0):
        text(img, f"{t}s", (pos(now + t, 0)[0] - 12, 244), (200, 200, 200), 0.43)
    return img


def parse():
    parser = argparse.ArgumentParser(description=__doc__)
    src = parser.add_mutually_exclusive_group()
    src.add_argument("--image", type=Path)
    src.add_argument("--video", type=Path)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--height", type=int, default=540)
    parser.add_argument("--diameter-mm", type=float, default=3)
    parser.add_argument("--factor", type=float, default=10)
    parser.add_argument("--limit-mm", type=float, default=None)
    parser.add_argument("--reference-mm", type=float, default=100.0)
    args = parser.parse_args()
    for name in ["diameter_mm", "factor", "limit_mm", "reference_mm"]:
        val = getattr(args, name)
        if val is not None and (not math.isfinite(val) or val <= 0):
            parser.error(f"{name} doit etre positif")
    if (args.limit_mm or args.diameter_mm * args.factor) > 500 or args.reference_mm > 500:
        parser.error("Limites interface : rayon/reference <=500 mm")
    return args


def read_camera(cap, latest, stop):
    """Garder uniquement la dernière image, même pendant la calibration."""
    try:
        while not stop.is_set():
            ok, frame = cap.read()
            latest.append((ok, frame))
            if not ok:
                break
    finally:
        cap.release()


def get_frame(dashboard):
    return dashboard["frame"]


def get_settings(dashboard):
    return dashboard["settings"].copy()


def get_clicks(dashboard):
    """Lire les deux clics une seule fois."""
    clicks = dashboard["clicks"]
    dashboard["clicks"] = None
    return clicks


def display(dashboard, result):
    dashboard["show"](result)


def frames():
    """Rendre la main à main.py dès qu'une image est prête à traiter."""
    args = parse()
    settings = dict(
        threshold=9,
        reference=args.reference_mm,
        min_area=180,
        morph=3,
        window_mm=30.0,
        limit_mm=args.limit_mm or args.diameter_mm * args.factor,
    )
    cap = None
    if args.image:
        frame = cv2.imread(str(args.image))
        if frame is None:
            raise SystemExit(f"Image illisible : {args.image}")
    else:
        cap = cv2.VideoCapture(str(args.video) if args.video else args.camera)
        if not cap.isOpened() and not args.video:
            cap.release()
            cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
        if not cap.isOpened():
            raise SystemExit(
                "Source inaccessible. Verifier permissions webcam, index --camera, et autres applications."
            )
        if not args.video:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
        ok, frame = cap.read()
        if not ok:
            cap.release()
            raise SystemExit("Impossible de lire la premiere image.")
    worker = None
    root = None
    latest = None
    stop = Event()
    try:
        if cap is not None and not args.video:
            latest = deque(maxlen=1)
            worker = Thread(target=read_camera, args=(cap, latest, stop), daemon=True)
            worker.start()
        root = tk.Tk()
        root.withdraw()
        dashboard = build_dashboard(root, frame, cap, settings, args, latest)
        root.deiconify()
        root.after(100, lambda: foreground(MAIN))
        while not dashboard["closed"]:
            root.after(1, dashboard["tick"])
            root.mainloop()
            if not dashboard["closed"]:
                yield dashboard
    finally:
        if root is not None:
            root.destroy()
        if worker is not None:
            stop.set()
            worker.join(timeout=1)
        elif cap is not None:
            cap.release()


BG, PANEL, FG, MUTED, ACCENT = "#e7e9e9", "#ffffff", "#202526", "#505a5a", "#006c60"
VIEWS = ["Analyse", "Original", "Masque", "", "Rayon (mm) · 15 s"]
STATES = {
    "OK": "Conforme",
    "CRITICAL": "ALERTE",
    "UNKNOWN": "Mesure incertaine",
    "NO_CABLE": "Aucun câble",
    "UNCALIBRATED": "À calibrer",
}


def build_controls(parent, settings, action):
    panel = tk.Frame(parent, bg=PANEL)
    panel.pack(fill="both", expand=True)
    ui = {"busy": False}

    def assign(key, v):
        value = int(v) if key in ("threshold", "min_area", "morph") else v
        sliders[key].set((value - 1) // 2 if key == "morph" else value)
        values[key].set(f"{value:g}")
        settings[key] = value

    def change(key, position):
        if ui["busy"]:
            return
        value = float(position)
        if key == "morph":
            value = 2 * int(position) + 1

        current = settings[key]
        if current == value:
            return

        assign(key, value)
        if key == "reference":
            tip.configure(text="Recalibrer avec C")
        else:
            action("apply")

    def apply():
        if ui["busy"]:
            return False
        edits = {}
        for key, (var, lo, hi, step, entry) in fields.items():
            try:
                v = float(var.get().replace(",", "."))
                if not lo <= v <= hi or (step >= 1 and (v - lo) % step):
                    raise ValueError
            except ValueError:
                tip.configure(text=f"Valeur de {lo} à {hi}" + (" (impaire)" if step == 2 else ""))
                entry.focus_set()
                return False
            edits[key] = v
        for k, v in edits.items():
            assign(k, v)
        tip.configure(text="")
        panel.focus_set()
        action("apply")
        return True

    def start(key):
        if apply():
            action(key)

    def restore():
        for k, v in defaults.items():
            assign(k, v)
        apply()

    def set_busy(busy):
        ui["busy"] = busy
        for w in widgets:
            w.configure(state="disabled" if busy else "normal")

    ui["busy"] = False
    widgets = []
    sliders = {}
    values = {}
    defaults = {}
    fields = {}

    def row():
        f = tk.Frame(panel, bg=PANEL)
        f.pack(fill="x", expand=True, padx=14)
        return f

    def title(f, text):
        tk.Label(f, text=text, bg=PANEL, fg=FG, font=("Segoe UI", -14, "bold")).pack(side="left")

    def button(f, text, cmd):
        b = tk.Button(
            f,
            text=text,
            command=cmd,
            bg="#e9eded",
            fg=FG,
            bd=0,
            activebackground=ACCENT,
            activeforeground=PANEL,
            cursor="hand2",
            font=("Segoe UI", -13),
            pady=5,
        )
        b.pack(side="left", expand=True, fill="x", padx=2)
        widgets.append(b)

    f = row()
    title(f, "Réglages")
    button(f, "Réinitialiser", restore)
    for key, label, lo, hi, step, value in [
        ("reference", "Référence (mm)", 0.1, 500, 0.1, settings["reference"]),
        ("limit_mm", "Rayon limite (mm)", 0.1, 500, 0.1, settings["limit_mm"]),
        ("threshold", "Marge adaptative", 0, 255, 1, settings["threshold"]),
        ("min_area", "Aire minimale (px²)", 1, 5000, 1, settings["min_area"]),
        ("morph", "Morphologie (px)", 1, 15, 2, settings["morph"]),
        ("window_mm", "Fenêtre (mm)", 0.1, 150, 0.1, settings["window_mm"]),
    ]:
        f = row()
        line = tk.Frame(f, bg=PANEL)
        line.pack(fill="x")
        title(line, label)
        var = tk.StringVar(panel)
        values[key] = var
        defaults[key] = value
        entry = tk.Entry(
            line,
            textvariable=var,
            width=8,
            bg="#eef2f1",
            fg=ACCENT,
            bd=0,
            insertbackground=FG,
            justify="center",
            font=("Segoe UI", -14, "bold"),
        )
        entry.pack(side="right", ipady=2)
        entry.bind("<Return>", lambda e: apply())
        fields[key] = (var, lo, hi, step, entry)
        widgets.append(entry)
        if key == "morph":
            lo, hi, step = 0, 7, 1  # positions pour les tailles 1, 3, ..., 15
        slider = tk.Scale(
            f,
            from_=lo,
            to=hi,
            resolution=step,
            orient="horizontal",
            showvalue=False,
            bg=ACCENT,
            troughcolor="#ccd4d2",
            activebackground="#3c9687",
            highlightthickness=0,
            bd=0,
            width=12,
            sliderlength=19,
            cursor="hand2",
        )
        slider.pack(fill="x", pady=(5, 2))
        sliders[key] = slider
        widgets.append(slider)
        assign(key, value)
        slider.configure(command=partial(change, key))
    f = row()
    button(f, "Calibrer  ·  C", lambda: start("c"))
    tip = tk.Label(row(), bg=PANEL, fg=MUTED, font=("Segoe UI", -12), text="")
    tip.pack()

    return apply, set_busy


def build_dashboard(root, frame, cap, settings, args, latest=None):
    ui = {"frame": frame, "settings": settings, "closed": False}

    def close():
        ui["closed"] = True
        root.quit()

    root.protocol("WM_DELETE_WINDOW", close)

    def on_key(event):
        key = event.keysym
        if key == "Escape":
            action(key)
        elif event.widget.winfo_class() not in (
            "Entry",
            "TEntry",
            "Spinbox",
            "TSpinbox",
            "TCombobox",
        ):
            if key.lower() == "c" and not ui["tool"] and not apply():
                return
            action(key.lower())

    def notify(message):
        ui["notice"] = message
        ui["notice_until"] = perf_counter() + 4
        paint()
        root.after(4050, paint)

    def action(key):
        if key == "q":
            close()
            return
        if ui["tool"]:
            if key in ("Escape", ui["tool"]):
                finish()
            return
        if key == "c":
            ui["tool"] = key
            ui["anchor"] = None
            ui["reference"] = settings["reference"]
            ticks.clear()
            ui["notice_until"] = 0
            set_busy(True)
            cancel.pack(side="left")
            primary.configure(cursor="crosshair")
            paint()
        elif key == "apply":
            reset()

    def reset():
        ui["dirty"] = True
        history.clear()
        ticks.clear()

    def finish():
        ui["tool"] = ui["anchor"] = None
        set_busy(False)
        cancel.pack_forget()
        primary.configure(cursor="")
        # Le prochain passage de tick traite la nouvelle calibration.
        paint()

    def point(event):
        if not ui["transform"]:
            return None
        x, y, w, h = ui["transform"]
        if not (x <= event.x < x + w and y <= event.y < y + h):
            return None
        fh, fw = ui["frame"].shape[:2]
        return int((event.x - x) * fw / w), int((event.y - y) * fh / h)

    def click(event):
        root.focus_set()
        pos = point(event)
        if not ui["tool"] or pos is None:
            return
        ui["notice_until"] = 0
        if ui["anchor"] is None:
            ui["anchor"] = pos
            paint()
        else:
            distance = math.dist(pos, ui["anchor"])
            if distance < 30:
                notify("Trop proche. Cliquez plus loin du premier point (30 pixels minimum).")
                return
            ui["clicks"] = (ui["anchor"], pos)
            reset()
            finish()
            notify("Calibré. Retirez la référence.")

    def project():
        x, y, w, h = ui["transform"]
        fh, fw = ui["frame"].shape[:2]
        return x + ui["anchor"][0] * w / fw, y + ui["anchor"][1] * h / fh

    def paint():
        if "result" not in ui:
            return
        cw, ch = primary.winfo_width(), primary.winfo_height()
        if min(cw, ch) < 4:
            return
        hint.configure(wraplength=hint.winfo_width() - 4)
        result = ui["result"]
        if ui["tool"] == "c":
            n = 1 if ui["anchor"] is None else 2
            msg = f"Repère {n}/2   •   {ui['reference']:g} mm"
        else:
            msg = "C pour calibrer" if result["scale"] is None else result["note"] or ""
        hint.configure(text=ui["notice"] if perf_counter() < ui["notice_until"] else msg)
        main_heading.configure(text={"c": "Calibration"}.get(ui["tool"], "Analyse"))
        images = [
            ui["frame"] if ui["tool"] else ui["overlay"],
            ui["frame"],
            result["mask"],
            None,  # Panneau laissé vide
        ]
        images.append(history_plot(history, settings["limit_mm"], history[-1][0] if history else 0))
        for i, (canvas, img) in enumerate(zip(tiles, images)):
            if img is None:
                continue
            cw, ch = canvas.winfo_width(), canvas.winfo_height()
            if min(cw, ch) < 4:
                continue
            h, w = img.shape[:2]
            ratio = min(cw / w, ch / h)
            nw, nh = (cw, ch) if i == 4 else (max(1, round(w * ratio)), max(1, round(h * ratio)))
            x, y = (cw - nw) // 2, (ch - nh) // 2
            if i == 0:
                ui["transform"] = x, y, nw, nh
            shown = cv2.resize(
                img, (nw, nh), interpolation=cv2.INTER_AREA if ratio < 1 else cv2.INTER_LINEAR
            )
            if shown.ndim == 3:
                shown = cv2.cvtColor(shown, cv2.COLOR_BGR2RGB)
            canvas.image = ImageTk.PhotoImage(Image.fromarray(shown), master=root)
            canvas.delete("all")
            canvas.create_image(x, y, image=canvas.image, anchor="nw")
        if ui["anchor"]:
            a, b = project()
            primary.create_oval(a - 6, b - 6, a + 6, b + 6, outline=ACCENT, width=3)

    def show(result):
        t = perf_counter()
        ui["result"] = result
        if not ui["static"]:
            ticks.append(t)
        live = (len(ticks) - 1) / (t - ticks[0]) if len(ticks) > 1 else None
        now = perf_counter() - start
        history.append((now, result["minimum"], result["status"]))
        while history[0][0] < now - 15:
            history.popleft()
        ui["overlay"] = render(ui["frame"], result)
        color = {"OK": ACCENT, "CRITICAL": "#b41c28"}.get(result["status"], "#935100")
        status_label.configure(text=STATES[result["status"]], fg=color)
        radius_label.configure(
            text=f"Rayon min.  {fmt(result['minimum'])}     /     Limite  {settings['limit_mm']:g} mm"
        )
        speed = f"{live:.1f} images/s" if live else "Image fixe" if ui["static"] else "Démarrage"
        scale = f"{result['scale']:.4f} mm/px" if result["scale"] else "Sans échelle"
        stats.configure(text=f"{scale}     •     {speed}     •     Câbles : {len(result['cables'])}")
        ui["dirty"] = False
        paint()

    def tick():
        if not ui["tool"]:
            if not ui["dirty"] and not ui["static"]:
                if latest is None:
                    ok, next_frame = cap.read()  # Vidéo : lire chaque image.
                elif latest:
                    ok, next_frame = latest.popleft()
                else:
                    root.after(5, tick)  # Webcam : laisser Tkinter répondre.
                    return
                if ok:
                    if next_frame.shape != ui["frame"].shape:
                        reset()
                    ui["frame"] = next_frame
                    ui["dirty"] = True
                else:
                    ui["static"] = True
                    notify("Fin de lecture. Dernière image affichée.")
            if ui["dirty"]:
                root.quit()  # Sortir de la boucle Tk sans fermer la fenêtre.
                return
        root.after(25 if ui["static"] or ui["tool"] else 1, tick)

    ui["clicks"] = None
    ui["static"] = cap is None
    ui["dirty"] = True
    ui["tool"] = None
    ui["anchor"] = None
    ui["transform"] = None
    ticks = deque(maxlen=31)
    history = deque(maxlen=3000)
    start = perf_counter()
    ui["notice_until"] = 0
    root.title(MAIN)
    root.configure(bg=BG)
    root.geometry(
        f"{min(1480, root.winfo_screenwidth() - 80)}x{min(730, root.winfo_screenheight() - 130)}+40+40"
    )
    root.minsize(880, 565)
    header = tk.Frame(root, bg=PANEL)
    header.pack(fill="x", pady=(0, 8))

    def label(parent, size, color, **opts):
        return tk.Label(parent, bg=parent["bg"], fg=color, font=("Segoe UI", -size, "bold"), **opts)

    def button(parent, title, cmd):
        return tk.Button(
            parent,
            text=title,
            command=cmd,
            relief="flat",
            bd=0,
            bg="#e9eded",
            fg=FG,
            activebackground=ACCENT,
            activeforeground=BG,
            font=("Segoe UI", -14),
            cursor="hand2",
            padx=11,
            pady=6,
        )

    status_label = label(header, 18, ACCENT)
    status_label.pack(side="left", padx=14, pady=14)
    radius_label = label(header, 17, FG)
    radius_label.pack(side="left")
    right = tk.Frame(root, width=315, bg=PANEL)
    right.pack(side="right", fill="y", padx=(8, 0))
    right.pack_propagate(False)
    apply, set_busy = build_controls(right, settings, action)

    left = tk.Frame(root, bg=BG)
    left.pack(fill="both", expand=True, padx=(10, 0))
    cancel = button(header, "Annuler  ·  Échap", lambda: action("Escape"))
    stats = label(left, 13, MUTED, anchor="w")
    stats.pack(side="bottom", fill="x", pady=7)
    hint = label(left, 15, FG, anchor="w", justify="left", height=1)
    hint.pack(side="bottom", fill="x")
    board = tk.Frame(left, bg=BG)
    board.pack(fill="both", expand=True)
    board.columnconfigure(0, weight=7, uniform="col")
    board.columnconfigure(1, weight=3, uniform="col")
    for i in range(3):
        board.rowconfigure(i, weight=1, uniform="row")
    tiles = []
    for title, (row, col, span) in zip(
        VIEWS, [(0, 0, 2), (0, 1, 1), (1, 1, 1), (2, 1, 1), (2, 0, 1)]
    ):
        tile = tk.Frame(board, bg=PANEL)
        tile.grid(row=row, column=col, rowspan=span, sticky="nsew", padx=3, pady=3)
        tile.pack_propagate(False)
        heading = label(tile, 13, ACCENT if col == 0 else MUTED, text=title, anchor="w")
        heading.pack(fill="x", padx=8, pady=2)
        if not tiles:
            main_heading = heading
        canvas = tk.Canvas(tile, bg="#ededed", highlightthickness=0, width=1, height=1)
        canvas.pack(fill="both", expand=True)
        tiles.append(canvas)
        canvas.bind("<Configure>", lambda e: paint())
    primary = tiles[0]
    primary.bind("<Button-1>", click)
    root.bind("<KeyPress>", on_key)
    paint()

    ui["tick"] = tick
    ui["show"] = show
    return ui
