"""Run python -m audio.desk path/to/sims_pressure.dll."""
import sys
import tkinter as tk
from tkinter import filedialog, ttk
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
from .practice import save_session, read_session, check_tracks
from .dynamics import Dynamics, LIMITS
from .tone import Tone
from .mix8 import Meters, Strip, play, export


def main(library):
    root = tk.Tk()
    root.title("SIMS Mix 8 • bancada estéreo")
    paths = []
    controls = []
    tones = [Tone() for _ in range(8)]
    panels = {}
    settings = [Dynamics() for _ in range(8)]
    loss_labels = []

    sends = [(tk.DoubleVar(value=-90), tk.DoubleVar(value=-90)) for _ in range(8)]
    listen = tk.IntVar(value=0)
    route = [0]

    def choose_route():
        route[0] = listen.get()

    def edit_sends():
        if not paths:
            status.set("Abra as pistas primeiro.")
            return
        if "aux" in panels:
            panels["aux"].lift()
            return
        panel = panels["aux"] = tk.Toplevel(root)
        panel.title("Retornos • Pré-fader")
        def close():
            panels.pop("aux")
            panel.destroy()
        panel.protocol("WM_DELETE_WINDOW", close)
        for j in range(2):
            ttk.Label(panel, text=f"AUX {j+1} • dB").grid(row=0, column=j+1)
        for i, path in enumerate(paths):
            ttk.Label(panel, text=f"{i+1}  {Path(path).stem[:20]}").grid(
                row=i+1, column=0, sticky="w", padx=8)
            for j, var in enumerate(sends[i]):
                tk.Scale(panel, variable=var, from_=-90, to=0, resolution=.5,
                         orient="horizontal", length=185).grid(row=i+1, column=j+1, padx=6)
        ttk.Label(panel, text="−90 desliga o envio. Mute corta os dois retornos.").grid(
            row=9, columnspan=3, pady=8)

    def dynamics(channel):
        key = ("dyn", channel)
        if key in panels:
            panels[key].lift()
            return
        panel = panels[key] = tk.Toplevel(root)
        panel.title(f"MIC {channel+1:02} • Dinâmica")
        def close():
            panels.pop(key)
            panel.destroy()
        panel.protocol("WM_DELETE_WINDOW", close)
        names = ("Gate", "Limiar (dBFS)", "Abertura (ms)", "Espera (ms)",
                 "Fechamento (ms)", "Atenuação (dB)", "Compressor", "Limiar (dBFS)",
                 "Razão (x:1)", "Ataque (ms)", "Liberação (ms)", "Compensação (dB)")
        controls_dyn = []
        for i, field in enumerate(Dynamics.__dataclass_fields__):
            value = getattr(settings[channel], field)
            if LIMITS[i] is None:
                var = tk.BooleanVar(value=value)
                widget = ttk.Checkbutton(panel, text=names[i], variable=var)
            else:
                lo, hi = LIMITS[i]
                var = tk.DoubleVar(value=value)
                widget = tk.Scale(panel, variable=var, label=names[i], from_=lo,
                                  to=hi, resolution=1 if hi >= 500 else .1,
                                  orient="horizontal", length=245)
            widget.grid(row=i%6, column=i//6, padx=10, pady=2)
            controls_dyn.append(var)

        def apply(*_):
            settings[channel] = Dynamics(*(v.get() for v in controls_dyn))
            update()
        for var in controls_dyn:
            var.trace_add("write", apply)

        def reset():
            settings[channel] = Dynamics()
            update()
            close()
            dynamics(channel)
        ttk.Button(panel, text="Restaurar dinâmica", command=reset).grid(
            row=6, columnspan=2, pady=8)


    def edit(channel):
        if channel in panels:
            panels[channel].lift()
            return
        panel = panels[channel] = tk.Toplevel(root)
        panel.title(f"MIC {channel+1:02} • Filtros e equalizador")
        def close():
            panels.pop(channel)
            panel.destroy()
        panel.protocol("WM_DELETE_WINDOW", close)
        t = tones[channel]
        inv = tk.BooleanVar(value=t.invert)
        hp = tk.BooleanVar(value=bool(t.hpf))
        freq = tk.IntVar(value=t.hpf or 80)
        eq = tk.BooleanVar(value=t.enabled)
        bands = [[tk.DoubleVar(value=v) for v in band] for band in t.bands]

        def apply(*_):
            tones[channel] = Tone(inv.get(), freq.get() if hp.get() else 0, eq.get(),
                                   tuple(tuple(v.get() for v in row) for row in bands))
            update()

        for col, (label, var) in enumerate((("Inverter Ø", inv), ("Passa-altas", hp),
                                             ("EQ ativo", eq))):
            ttk.Checkbutton(panel, text=label, variable=var).grid(row=0,column=col,pady=8)
        tk.Scale(panel, variable=freq, from_=20, to=500, length=195,
                 orient="horizontal", label="Corte HPF (Hz)").grid(row=1,column=1)
        for col, name in enumerate(("Frequência (Hz)", "Ganho (dB)", "Q")):
            ttk.Label(panel,text=name).grid(row=2,column=col,pady=6)
        for i, row in enumerate(bands):
            for col, (var, limits) in enumerate(zip(row, ((20,20000,1),(-15,15,.1),(.3,10,.1)))):
                lo, hi, step = limits
                tk.Scale(panel,variable=var,from_=lo,to=hi,resolution=step,
                         orient="horizontal",length=205).grid(row=i+3,column=col,padx=6)
                var.trace_add("write",apply)
        for var in (inv,hp,freq,eq):
            var.trace_add("write",apply)
        def reset():
            tones[channel] = Tone()
            update()
            close()
            edit(channel)
        ttk.Button(panel,text="Restaurar canal EQ",command=reset).grid(row=7,column=1,pady=10)

    displays = []
    meters = [None]

    def clear():
        if meters[0] is not None:
            meters[0].reset()
        for label in loss_labels:
            label.configure(text="G 0   C 0")
        for bar, text in displays:
            bar["value"] = 0
            text.configure(text="—", foreground="#455264")

    def refresh():
        if meters[0] is not None:
            for label, (gate, comp) in zip(loss_labels, meters[0].reductions()):
                label.configure(text=f"G {gate:.0f}   C {comp:.0f}")
            values, clips = meters[0].read()
            aux, aux_clip = meters[0].read_aux()
            values, clips = (*values, *aux), (*clips, *aux_clip)
            for i, (peak, clip) in enumerate(zip(values, clips)):
                bar, text = displays[i if i < len(paths) else i - len(paths) + 8]
                bar["value"] = min(60, max(0, 60 + peak))
                value = f"{peak:.1f}" if peak > -100 else "—"
                text.configure(text=("CLIP " if clip else "") + value,
                               foreground="#bd2128" if clip else "#455264")

    def meter(frame):
        bar = ttk.Progressbar(frame, maximum=60, length=88)
        bar.pack()
        text = ttk.Label(frame, text="—", anchor="center", width=13)
        text.pack()
        displays.append((bar, text))
    status = tk.StringVar(value="Abra de 1 a 8 pistas WAV mono de 48 kHz.")
    stop = Event()
    results = SimpleQueue()
    master = tk.DoubleVar(value=-12)
    snapshot = [None]

    # Immutable Strip objects are shared safely until the next edit.
    banks = [None, None]
    active = tk.IntVar(value=0)
    restoring = False

    def update(*_):
        if restoring:
            return
        snapshot[0] = (tuple(Strip(*(v.get() for v in row), tone=tones[i], dynamics=settings[i],
                                  aux1=sends[i][0].get(), aux2=sends[i][1].get())
                             for i,row in enumerate(controls[:len(paths)])), master.get())

        banks[active.get()] = snapshot[0]

    def select_bank():
        nonlocal restoring
        target = banks[active.get()]
        if target is None:
            return
        channels, level = target
        restoring = True
        try:
            for panel in panels.values():
                panel.destroy()
            panels.clear()
            for i, strip in enumerate(channels):
                tones[i], settings[i] = strip.tone, strip.dynamics
                sends[i][0].set(strip.aux1)
                sends[i][1].set(strip.aux2)
                values = (strip.db, strip.pan, strip.mute, strip.solo, strip.gain,
                          strip.pad, strip.condenser, strip.phantom, strip.source_db)
                for var, value in zip(controls[i], values):
                    var.set(value)
            master.set(level)
        finally:
            restoring = False
        # The audio thread sees one complete change at a block boundary.
        snapshot[0] = target
        copy_button.configure(text="Copiar B → A" if active.get() else "Copiar A → B")

    def copy_bank():
        from tkinter import messagebox
        other = 1 - active.get()
        if banks[other] != snapshot[0] and not messagebox.askyesno(
                "Copiar mix", f"Substituir os ajustes de {'AB'[other]} pela mix atual?",
                parent=root):
            return
        banks[other] = snapshot[0]

    def load():
        files = filedialog.askopenfilenames(filetypes=[("WAV", "*.wav")])
        if not files:
            return
        if len(files) > 8:
            status.set("Selecione no máximo 8 pistas.")
            return
        install(files)

    def install(files):
        meters[0] = None
        clear()
        for panel in panels.values():
            panel.destroy()
        panels.clear()
        settings[:] = [Dynamics() for _ in range(8)]
        tones[:] = [Tone() for _ in range(8)]
        active.set(0)
        listen.set(0)
        choose_route()
        for pair in sends:
            for var in pair:
                var.set(-90)
        paths[:] = files
        for i, (frame, label) in enumerate(strips):
            label.configure(text=Path(files[i]).stem if i < len(files) else "—")
            for child in frame.winfo_children():
                if isinstance(child, (tk.Scale, ttk.Checkbutton, ttk.Button)):
                    child.configure(state="normal" if i < len(files) else "disabled")
            for v, value in zip(controls[i], (0,0,False,False,40,False,False,False,0)):
                v.set(value)
        master.set(-12)
        update()
        banks[1] = snapshot[0]
        copy_button.configure(text="Copiar A → B")
        for widget in comparison:
            widget.configure(state="normal")
        status.set(f"{len(files)} pistas • 48 kHz • saída estéreo")

    session_types = [("Sessão Mix 8", "*.sims8")]

    def save_practice():
        if not paths:
            status.set("Abra as pistas primeiro.")
            return
        dest = filedialog.asksaveasfilename(defaultextension=".sims8", filetypes=session_types)
        if not dest:
            return
        try:
            check_tracks(paths)
            save_session(dest, paths, banks, active.get())
        except FileExistsError:
            status.set("Use um nome novo para preservar a sessão anterior.")
        except Exception as error:
            status.set(f"Não foi possível salvar a sessão. {error}")
        else:
            status.set(f"Sessão salva em {Path(dest).name}. Mantenha os WAV nas mesmas pastas.")

    def open_practice():
        from tkinter import messagebox
        src = filedialog.askopenfilename(filetypes=session_types)
        if not src:
            return
        try:
            files, mixes, selected = read_session(src)
            if not messagebox.askokcancel(
                    "Abrir sessão", "Carregar estas pistas e substituir as mixagens atuais?",
                    detail="\n".join(files), parent=root):
                return
            check_tracks(files)
        except Exception as error:
            status.set(f"Não foi possível abrir a sessão. {error}")
            return
        install(files)
        banks[:] = mixes
        active.set(selected)
        select_bank()
        status.set(f"{Path(src).name} • {len(files)} pistas • mix {'AB'[selected]}")

    def start(save=False, split=False):
        if not paths:
            status.set("Abra as pistas primeiro.")
            return
        output = filedialog.asksaveasfilename(defaultextension=".wav", filetypes=[("WAV", "*.wav")]) if save else None
        if save and not output:
            return
        if output and Path(output).exists():
            status.set("Escolha um nome novo para preservar o arquivo existente.")
            return
        stop.clear()
        meters[0] = Meters(len(paths))
        clear()
        for button in actions:
            button.configure(state="disabled")
        if save:
            for widget in comparison:
                widget.configure(state="disabled")
        halt.configure(state="disabled" if save else "normal")
        status.set("Exportando os ajustes atuais…" if save else "Reproduzindo…")
        fixed = snapshot[0]

        def work():
            try:
                if save:
                    over = export(library, paths, lambda: fixed, output, meters=meters[0],
                                  monitor=(lambda: 3) if split else None)
                    msg = f"Exportado • {over} amostras acima do limite"
                else:
                    over, gaps = play(library, paths, lambda: snapshot[0], stop, meters=meters[0],
                                      monitor=lambda: route[0])
                    msg = f"Parado • {over} amostras acima do limite • {gaps} falhas de alimentação da saída"
            except Exception as error:
                msg = str(error)
            results.put(msg)
        Thread(target=work).start()
        root.after(80, finish)

    def finish():
        refresh()
        if results.empty():
            root.after(80, finish)
            return
        status.set(results.get())
        for button in [*actions, *comparison]:
            button.configure(state="normal")
        halt.configure(state="disabled")

    bar = ttk.Frame(root, padding=8)
    bar.grid(row=0, columnspan=9, sticky="w")
    actions = [ttk.Button(bar, text=t, command=f) for t, f in
               [("Abrir pistas", load), ("Reproduzir", start), ("Exportar LR", lambda: start(True))]]
    halt = ttk.Button(bar, text="Parar", command=stop.set, state="disabled")
    for button in [*actions, halt]:
        button.pack(side="left", padx=3)
    ttk.Button(bar,text="Limpar CLIP",command=clear).pack(side="left")
    ttk.Label(bar,text="  Picos dBFS • Redução G / C em dB • 48 V simulado").pack(side="left")
    compare_bar = ttk.Frame(root)
    compare_bar.grid(row=2, columnspan=9, sticky="w", padx=8)
    ttk.Label(compare_bar, text="Mix ativa").pack(side="left")
    comparison = [ttk.Radiobutton(compare_bar, text=name, variable=active,
                                  value=i, command=select_bank)
                  for i, name in enumerate("AB")]
    copy_button = ttk.Button(compare_bar, text="Copiar A → B", command=copy_bank)
    comparison.append(copy_button)
    for widget in comparison:
        widget.configure(state="disabled")
        widget.pack(side="left", padx=5)
    for title, callback in (("Salvar sessão", save_practice), ("Abrir sessão", open_practice)):
        button = ttk.Button(compare_bar, text=title, command=callback)
        button.pack(side="left", padx=4)
        actions.append(button)
    for pair in sends:
        for var in pair:
            var.trace_add("write", update)
    ttk.Button(compare_bar, text="Envios AUX", command=edit_sends).pack(side="left", padx=4)
    bounce = ttk.Button(compare_bar, text="Exportar AUX 1/2", command=lambda: start(True, True))
    bounce.pack(side="left", padx=4)
    actions.append(bounce)
    strips = []
    for i in range(9):
        f = ttk.LabelFrame(root, text=f"MIC {i+1:02}" if i<8 else "Master LR", padding=4)
        f.grid(row=1, column=i, padx=2, sticky="ns")
        label = ttk.Label(f, text="—" if i<8 else "Estéreo", width=12, anchor="center")
        label.pack()
        if i < 8:
            source = tk.DoubleVar(value=0)
            tk.Scale(f, variable=source, from_=-24, to=24, orient="horizontal",
                     length=90, label="Fonte dB").pack()
            gain = tk.IntVar(value=40)
            pad, condenser, phantom = (tk.BooleanVar() for _ in range(3))
            tk.Scale(f, variable=gain, from_=5, to=60, orient="horizontal",
                     length=90, label="Ganho dB").pack()
            for title, var in (("PAD −20", pad), ("Condens.", condenser), ("48 V", phantom)):
                ttk.Checkbutton(f, text=title, variable=var).pack(anchor="w")
            meter(f)
        else:
            for side in ("L", "R"):
                ttk.Label(f,text=side).pack()
                meter(f)
        db = tk.DoubleVar(value=0) if i<8 else master
        tk.Scale(f, variable=db, from_=12, to=-90, length=100, resolution=.5, label="dB").pack()
        db.trace_add("write", update)
        if i==8:
            ttk.Label(f, text="Escutar").pack()
            for j, name in enumerate(("LR", "AUX 1", "AUX 2")):
                ttk.Radiobutton(f, text=name, variable=listen, value=j,
                                command=choose_route).pack(anchor="w")
                if j:
                    meter(f)
            break
        pan, mute, solo = tk.DoubleVar(), tk.BooleanVar(), tk.BooleanVar()
        controls.append((db,pan,mute,solo,gain,pad,condenser,phantom,source))
        tk.Scale(f, variable=pan, from_=-1, to=1, resolution=.01, orient="horizontal", length=90, label="L   PAN   R").pack()
        ttk.Checkbutton(f,text="Mute",variable=mute).pack()
        ttk.Checkbutton(f,text="Solo",variable=solo).pack()
        for v in controls[-1][1:]:
            v.trace_add("write",update)
        ttk.Button(f,text="Ø / HPF / EQ",command=lambda c=i: edit(c)).pack()
        ttk.Button(f,text="Gate / Comp",command=lambda c=i: dynamics(c)).pack()
        loss = ttk.Label(f,text="G 0   C 0",anchor="center",width=13)
        loss.pack()
        loss_labels.append(loss)
        strips.append((f,label))
        for child in f.winfo_children():
            if isinstance(child, (tk.Scale, ttk.Checkbutton, ttk.Button)):
                child.configure(state="disabled")
    ttk.Label(root,textvariable=status,padding=8,wraplength=850).grid(row=3,columnspan=9,sticky="w")
    root.protocol("WM_DELETE_WINDOW",lambda: (stop.set(),root.destroy()))
    root.mainloop()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv)>1 else "sims_pressure.dll")
