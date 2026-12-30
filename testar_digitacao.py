"""Digita numa janela de teste própria; só digita se ela estiver em primeiro plano."""
import ctypes, sys, tkinter as tk
import ditado
sys.stdout.reconfigure(encoding="utf-8")
r = tk.Tk(); r.title("Teste de digitação"); r.geometry("500x200"); r.attributes("-topmost", True)
t = tk.Text(r); t.pack(fill="both", expand=True)
def passo():
    alvo = int(r.wm_frame(), 16)
    r.lift(); r.focus_force(); t.focus_set()
    ctypes.windll.user32.SetForegroundWindow(alvo); r.update()
    def escrever():
        if ditado.janela_em_uso() != alvo:
            print("NÃO TESTADO: a janela de teste não ficou em primeiro plano; nada foi digitado")
            r.destroy(); return
        esperado = "Olá, ação é 100% \U0001F600?\nsegunda linha."
        ditado.digitar(esperado)
        r.after(600, conferir, esperado)
    def conferir(esperado):
        obtido = t.get("1.0", "end-1c")
        print("digitação:", "ok" if obtido == esperado else f"FALHOU {obtido!r}")
        ditado.apagar(len(" linha."))
        r.after(400, lambda: (print("apagar:", "ok" if t.get("1.0", "end-1c").endswith("segunda") else "FALHOU"), r.destroy()))
    r.after(500, escrever)
r.after(500, passo); r.mainloop()
