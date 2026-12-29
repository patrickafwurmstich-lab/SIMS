"""Run python -m audio.desk path/to/sims_pressure.dll."""
import sys
import tkinter as tk
from tkinter import filedialog, ttk
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
from .mix8 import Strip, play, export


def main(library):
    root = tk.Tk()
    root.title("SIMS Mix 8 • bancada estéreo")
    paths = []
    controls = []
    status = tk.StringVar(value="Abra de 1 a 8 pistas WAV mono de 48 kHz.")
    stop = Event()
    results = SimpleQueue()
    master = tk.DoubleVar(value=-12)
    snapshot = [None]

    def update(*_):
        snapshot[0] = (tuple(Strip(db.get(), pan.get(), mute.get(), solo.get())
                             for db, pan, mute, solo in controls[:len(paths)]), master.get())

    def load():
        files = filedialog.askopenfilenames(filetypes=[("WAV", "*.wav")])
        if not files:
            return
        if len(files) > 8:
            status.set("Selecione no máximo 8 pistas.")
            return
        paths[:] = files
        for i, (frame, label) in enumerate(strips):
            label.configure(text=Path(files[i]).stem if i < len(files) else "—")
            for child in frame.winfo_children():
                if child is not label:
                    child.configure(state="normal" if i < len(files) else "disabled")
            for v in controls[i]:
                v.set(0)
        master.set(-12)
        update()
        status.set(f"{len(files)} pistas • 48 kHz • saída estéreo")

    def start(save=False):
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
        for button in actions:
            button.configure(state="disabled")
        halt.configure(state="disabled" if save else "normal")
        status.set("Exportando os ajustes atuais…" if save else "Reproduzindo…")
        fixed = snapshot[0]

        def work():
            try:
                if save:
                    over = export(library, paths, lambda: fixed, output)
                    msg = f"Exportado • {over} amostras acima do limite"
                else:
                    over, gaps = play(library, paths, lambda: snapshot[0], stop)
                    msg = f"Parado • {over} amostras acima do limite • {gaps} falhas de alimentação da saída"
            except Exception as error:
                msg = str(error)
            results.put(msg)
        Thread(target=work).start()
        root.after(80, finish)

    def finish():
        if results.empty():
            root.after(80, finish)
            return
        status.set(results.get())
        for button in actions:
            button.configure(state="normal")
        halt.configure(state="disabled")

    bar = ttk.Frame(root, padding=8)
    bar.grid(row=0, columnspan=9, sticky="w")
    actions = [ttk.Button(bar, text=t, command=f) for t, f in
               [("Abrir pistas", load), ("Reproduzir", start), ("Exportar LR", lambda: start(True))]]
    halt = ttk.Button(bar, text="Parar", command=stop.set, state="disabled")
    for button in [*actions, halt]:
        button.pack(side="left", padx=3)
    strips = []
    for i in range(9):
        f = ttk.LabelFrame(root, text=f"MIC {i+1:02}" if i<8 else "Master LR", padding=4)
        f.grid(row=1, column=i, padx=2, sticky="ns")
        label = ttk.Label(f, text="—" if i<8 else "Estéreo", width=12, anchor="center")
        label.pack()
        db = tk.DoubleVar(value=0) if i<8 else master
        tk.Scale(f, variable=db, from_=12, to=-90, length=190, resolution=.5, label="dB").pack()
        db.trace_add("write", update)
        if i==8:
            break
        pan, mute, solo = tk.DoubleVar(), tk.BooleanVar(), tk.BooleanVar()
        controls.append((db,pan,mute,solo))
        tk.Scale(f, variable=pan, from_=-1, to=1, resolution=.01, orient="horizontal", length=90, label="L   PAN   R").pack()
        ttk.Checkbutton(f,text="Mute",variable=mute).pack()
        ttk.Checkbutton(f,text="Solo",variable=solo).pack()
        for v in (pan,mute,solo):
            v.trace_add("write",update)
        strips.append((f,label))
    ttk.Label(root,textvariable=status,padding=8,wraplength=850).grid(row=2,columnspan=9,sticky="w")
    root.protocol("WM_DELETE_WINDOW",lambda: (stop.set(),root.destroy()))
    root.mainloop()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv)>1 else "sims_pressure.dll")
