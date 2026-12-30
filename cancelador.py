"""Cancelador de eco: tira do microfone a voz da própria Dona Areia, que o programa conhece.
Filtro adaptativo por blocos no domínio da frequência, cobrindo atrasos de até meio segundo."""
import collections
import threading

import numpy as np

B = 480            # bloco do microfone (30 ms a 16 kHz)
P = 17             # blocos de memória: cerca de 0,5 s de atraso e reverberação


class Cancelador:
    def __init__(self):
        self.fila = collections.deque()      # o que está indo para as caixas, a 16 kHz
        self.trava = threading.Lock()
        self.X = np.zeros((P, B + 1), complex)
        self.W = np.zeros((P, B + 1), complex)
        self.anterior = np.zeros(B)
        self.potencia = np.zeros(B + 1)
        self.tipica = 0.1                    # energia habitual do que ela toca
        self.resto = 0                       # blocos ainda com eco depois de calar
        self.razao, self.blocos = 1.0, 0     # sobra habitual em relação ao que toca

    def tocando(self, amostras, taxa):
        """Recebe, em int16, o trecho que acabou de ser enviado para as caixas."""
        x = amostras.astype(np.float64) / 32768.0
        n = int(round(len(x) * 16000 / taxa))
        with self.trava:
            self.fila.extend(np.interp(np.arange(n) * taxa / 16000, np.arange(len(x)), x))

    def calar(self):
        with self.trava:
            self.fila.clear()                # o que já saiu continua na memória do filtro

    def limpar(self, mic):
        with self.trava:
            n = min(B, len(self.fila))
            ref = np.array([self.fila.popleft() for _ in range(n)] + [0.0] * (B - n))
        self.resto = P if n else max(0, self.resto - 1)
        if not self.resto:
            self.anterior = np.zeros(B)
            self.X[:] = 0
            return mic                       # nada tocando: o microfone passa como está
        self.X = np.roll(self.X, 1, axis=0)
        self.X[0] = np.fft.rfft(np.concatenate((self.anterior, ref)))
        self.anterior = ref
        eco = np.fft.irfft((self.W * self.X).sum(axis=0))[B:]
        erro = mic - eco
        E = np.fft.rfft(np.concatenate((np.zeros(B), erro)))
        atual = (np.abs(self.X) ** 2).sum(axis=0)
        self.potencia = 0.9 * self.potencia + 0.1 * atual
        energia = float(np.dot(ref, ref))
        if energia > 0.02 * self.tipica:        # nas pausas dela não há o que aprender
            self.tipica = 0.98 * self.tipica + 0.02 * energia
            # piso na potência: sem ele, as faixas quase mudas fazem o filtro divergir
            norma = np.maximum(self.potencia, atual) + 0.01 * float(atual.mean()) + 1e-3
            # sobra muito maior que a habitual: é você falando junto, então quase não adapta
            razao = float(np.dot(erro, erro)) / (energia + 1e-9)
            junto = self.blocos > 100 and razao > 6 * self.razao
            self.razao = 0.97 * self.razao + 0.03 * min(razao, 6 * self.razao)
            self.blocos += 1
            for _ in range(1 if junto else 4):
                g = np.fft.irfft((0.05 if junto else 0.5) * np.conj(self.X) * E / norma, axis=1)
                g[:, B:] = 0
                self.W += np.fft.rfft(g, axis=1)
                sobra = mic - np.fft.irfft((self.W * self.X).sum(axis=0))[B:]
                E = np.fft.rfft(np.concatenate((np.zeros(B), sobra)))
        # nunca piora: se a subtração aumentou o som, entrega o microfone como veio
        if float(np.dot(erro, erro)) > float(np.dot(mic, mic)):
            return mic
        return erro.astype(np.float32)
