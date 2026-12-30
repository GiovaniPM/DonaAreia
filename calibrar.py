"""Teste de reconhecimento com a sua voz. O áudio fica só na memória e não é gravado em disco.
Uso: .venv\\Scripts\\python.exe calibrar.py   (feche a Dona Areia antes)."""
import os
import sys
import threading
import time
import tkinter as tk

import numpy as np
import sounddevice as sd

import assistente
import comandos

AQUI = os.path.dirname(os.path.abspath(__file__))
RELATORIO = os.path.join(AQUI, "calibracao.txt")
TAXA = assistente.TAXA
FRASES = ["Dona Areia, que horas são?",
          "Dona Areia, toque Engenheiros do Hawaii.",
          "Dona Areia, próxima música.",
          "Dona Areia, me lembre em quinze minutos de tirar o bolo do forno.",
          "Dona Areia, abra o bloco de notas.",
          "Dona Areia, toque Pink Floyd no Spotify.",
          "Dona Areia, qual é a previsão do tempo para amanhã?",
          "Dona Areia, abaixe o volume."]


class Coleta:
    def __init__(self):
        self.audios, self.blocos, self.gravando = [], [], False
        self.pico = 0.0
        self.r = tk.Tk()
        self.r.title("Teste de voz da Dona Areia")
        self.r.geometry("680x300")
        self.r.configure(bg="#08131f")
        self.r.attributes("-topmost", True)

        def rotulo(tam, cor):
            l = tk.Label(self.r, bg="#08131f", fg=cor, font=("Segoe UI", tam), wraplength=640)
            l.pack(pady=8)
            return l

        self.passo = rotulo(11, "#7fd8ff")
        self.frase = rotulo(19, "#ffffff")
        self.aviso = rotulo(11, "#ffd27f")
        self.barra = tk.Canvas(self.r, width=400, height=10, bg="#12283c", highlightthickness=0)
        self.barra.pack(pady=6)
        self.botao = tk.Button(self.r, font=("Segoe UI", 13, "bold"), width=18, command=self.alternar)
        self.botao.pack(pady=8)
        self.r.bind("<space>", lambda e: self.alternar())
        self.fluxo = sd.InputStream(samplerate=TAXA, channels=1, dtype="float32", blocksize=480,
                                    callback=self.bloco)
        self.fluxo.start()
        self.mostrar()
        self.atualizar()

    def bloco(self, dados, *_):
        x = dados[:, 0].copy()
        self.pico = float(np.sqrt(np.mean(x * x)))
        if self.gravando:
            self.blocos.append(x)

    def mostrar(self):
        i = len(self.audios)
        self.passo["text"] = f"Frase {i + 1} de {len(FRASES)}. Fale do seu lugar de costume, no tom de costume."
        self.frase["text"] = FRASES[i]
        self.aviso["text"] = "Clique em Gravar (ou aperte Espaço) e leia a frase."
        self.botao["text"] = "Gravar"

    def alternar(self):
        if not self.gravando:
            self.blocos, self.gravando = [], True
            self.aviso["text"], self.botao["text"] = "Gravando... para sozinho quando você calar.", "Parar"
        else:
            self.terminar()

    def terminar(self):
        self.gravando = False
        if len(self.blocos) < 30:
            self.aviso["text"], self.botao["text"] = "Muito curto. Tente de novo.", "Gravar"
            return
        self.audios.append(np.concatenate(self.blocos))
        if len(self.audios) == len(FRASES):
            self.fluxo.stop()
            self.r.destroy()
        else:
            self.mostrar()

    def atualizar(self):
        if len(self.audios) == len(FRASES):
            return
        self.barra.delete("all")
        self.barra.create_rectangle(0, 0, min(400, self.pico * 3000), 10, fill="#2de1ff", width=0)
        # para depois de 1,5 s calado, se já houve fala
        if self.gravando and len(self.blocos) > 80:
            ultimo = np.concatenate(self.blocos[-50:])
            if not assistente.tem_fala(ultimo) and assistente.tem_fala(np.concatenate(self.blocos)):
                self.terminar()
            elif len(self.blocos) > 500:
                self.terminar()
        if len(self.audios) == len(FRASES):
            return
        try:
            self.r.after(100, self.atualizar)
        except tk.TclError:          # a janela fechou na última frase
            pass


def palavras_erradas(ref, hip):
    r, h = comandos.normalizar(ref).split(), comandos.normalizar(hip).split()
    d = list(range(len(h) + 1))
    for i, x in enumerate(r, 1):
        ant, d[0] = d[0], i
        for j, y in enumerate(h, 1):
            ant, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, ant + (x != y))
    return d[-1], len(r)


def cortar(audio):
    """Passa o áudio pelo mesmo cortador de frases que a assistente usa."""
    o = assistente.Ouvinte()
    sinal = np.concatenate([audio, np.zeros(TAXA * 2, np.float32)])
    for i in range(0, len(sinal) - 480, 480):
        o.bloco(sinal[i:i + 480].reshape(-1, 1))
    partes = []
    while not o.frases.empty():
        partes.append(o.frases.get()[1])
    return partes


def normalizar_volume(a):
    pico = float(np.percentile(np.abs(a), 99.5))
    return np.clip(a * min(12.0, 0.6 / max(pico, 1e-4)), -1, 1).astype(np.float32)


def comparar(audios):
    from faster_whisper import WhisperModel
    atual = assistente.carregar_modelo()
    o = {"download_root": os.path.join(AQUI, "modelos"), "local_files_only": True}
    pequeno = WhisperModel("small", device="cuda", compute_type="int8_float16", **o)

    def com(modelo, prompt, prep=lambda a: a):
        def f(a):
            s, _ = modelo.transcribe(prep(a), language="pt", beam_size=5, without_timestamps=True,
                                     temperature=0.0, condition_on_previous_text=False, initial_prompt=prompt)
            return " ".join(x.text.strip() for x in s if x.no_speech_prob < 0.6).strip()
        return f

    nome = "Conversa com a assistente Dona Areia."
    opcoes = {
        "como está hoje": lambda a: assistente.transcrever(atual, a),
        "com o cortador": lambda a: " ".join(assistente.transcrever(atual, p) for p in cortar(a)),
        "volume ajustado": com(atual, nome, normalizar_volume),
        "sem contexto": com(atual, None),
        "modelo pequeno": com(pequeno, nome),
    }
    linhas = []
    for i, a in enumerate(audios):
        nivel = np.sqrt(np.convolve(a * a, np.ones(480) / 480, "same"))
        linhas.append(f"audio {i + 1}: {len(a) / TAXA:.1f}s voz={np.percentile(nivel, 90):.4f} "
                      f"fundo={np.percentile(nivel, 10):.4f} pico={np.abs(a).max():.2f} cortes={len(cortar(a))}")
    for rotulo, fn in opcoes.items():
        erros = total = ativou = 0
        falhas = []
        for frase, a in zip(FRASES, audios):
            texto = fn(a)
            e, n = palavras_erradas(frase, texto)
            erros, total = erros + e, total + n
            ativou += comandos.separar_ativacao(texto)[0]
            if e:
                falhas.append(f"    pedido: {frase}\n    ouviu:  {texto}")
        linhas.append(f"\n{rotulo}: {erros / total * 100:.1f}% de palavras erradas, chamou {ativou}/{len(FRASES)}")
        linhas += falhas
    return "\n".join(linhas)


if __name__ == "__main__":
    assistente.carregar_modelo()          # prepara o detector de voz e a placa antes da janela
    assistente.tem_fala(np.zeros(TAXA, np.float32))
    coleta = Coleta()
    coleta.r.mainloop()
    if len(coleta.audios) < len(FRASES):
        texto = f"Teste interrompido com {len(coleta.audios)} de {len(FRASES)} frases."
    else:
        texto = comparar(coleta.audios)
    with open(RELATORIO, "w", encoding="utf-8") as f:
        f.write(texto + "\n")
    print(texto)
