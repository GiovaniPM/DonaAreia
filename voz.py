"""Fala com a voz neural da Microsoft (online). Sem internet, usa a voz do Windows.
Guarda o volume do que está tocando, para o holograma mexer a boca no ritmo."""
import asyncio
import base64
import io
import logging
import os
import re
import socket
import subprocess
import threading

import numpy as np

VOZ = "pt-BR-FranciscaNeural"
RITMO, TOM = "+6%", "+3Hz"
# Saída só da voz dela, sem passar pelo FxSound (que distorce e atrapalha o cancelamento de eco).
# Se não existir um dispositivo com este nome, usa a saída padrão. Vazio: sempre a padrão.
SAIDA = "LG ULTRAWIDE"
AQUI = os.path.dirname(os.path.abspath(__file__))
SEM_JANELA = 0x08000000


def limpar(texto):
    """Tira marcas que não se leem em voz alta."""
    texto = re.sub(r"https?://\S+", "", texto)
    return re.sub(r"[*_`#|]+", "", texto).strip()


class Voz:
    def __init__(self):
        self.nivel = 0.0            # volume atual, de 0 a 1
        self.parar = False
        self.proc = None
        self._curtas = {}
        self.som = threading.Lock()      # um áudio por vez; fechar o programa espera por ele
        self.encerrada = False
        self.cancelador = None      # recebe o que está tocando, para tirar o eco do microfone

    def preparar(self, texto):
        """Transforma o texto em áudio. Devolve (amostras, taxa) ou None se a voz online falhar."""
        texto = limpar(texto)
        if not texto:
            return None
        if texto in self._curtas:
            return self._curtas[texto]
        for tentativa in (1, 2):         # a conexão às vezes é derrubada e a segunda passa
            try:
                audio = self._decodificar(asyncio.run(asyncio.wait_for(self._baixar(texto), 6)))
                break
            except Exception as erro:
                # só o tipo e o motivo da rede: o texto falado não vai para o log
                logging.warning("voz online falhou (tentativa %d): %s %s", tentativa, type(erro).__name__,
                                getattr(erro, "os_error", ""))
        else:
            return None
        if len(texto) < 40 and len(self._curtas) < 40:
            self._curtas[texto] = audio
        return audio

    @staticmethod
    async def _baixar(texto):
        import aiohttp
        import edge_tts
        mp3 = bytearray()
        # só IPv4: nesta rede o servidor da voz derruba as conexões IPv6
        rede = aiohttp.TCPConnector(family=socket.AF_INET)
        async for parte in edge_tts.Communicate(texto, VOZ, rate=RITMO, pitch=TOM, connector=rede).stream():
            if parte["type"] == "audio":
                mp3 += parte["data"]
        return bytes(mp3)

    @staticmethod
    def _decodificar(mp3):
        import av              # já vem com o faster-whisper
        with av.open(io.BytesIO(mp3)) as arquivo:
            conversor = av.AudioResampler(format="s16", layout="mono", rate=24000)
            partes = [r.to_ndarray().reshape(-1) for quadro in arquivo.decode(audio=0)
                      for r in conversor.resample(quadro)]
        return np.concatenate(partes), 24000

    def tocar(self, texto, audio=None, cancelado=lambda: False):
        """Bloqueia até terminar (ou até calar)."""
        self.parar = False
        audio = audio or self.preparar(texto)
        with self.som:
            if not self.encerrada:
                self._reproduzir(texto, audio, cancelado)

    def encerrar(self):
        """Cala e espera o áudio ser fechado. Fechar o programa no meio corrompia a memória."""
        self.encerrada = True
        self.calar()
        if self.som.acquire(timeout=3):
            self.som.release()

    def _reproduzir(self, texto, audio, cancelado):
        if audio is None:
            self._windows(limpar(texto))
            return
        import sounddevice as sd
        amostras, taxa = audio
        try:
            with sd.OutputStream(samplerate=taxa, channels=1, dtype="int16", device=self._saida(sd)) as saida:
                for i in range(0, len(amostras), 960):
                    if self.parar or cancelado():
                        break
                    bloco = amostras[i:i + 960]
                    self.nivel = min(1.0, float(np.sqrt(np.mean((bloco / 32768.0) ** 2))) * 3.5)
                    if self.cancelador:
                        self.cancelador.tocando(bloco, taxa)
                    saida.write(bloco.reshape(-1, 1))
        finally:
            self.nivel = 0.0
            if self.cancelador and (self.parar or cancelado()):
                self.cancelador.calar()

    @staticmethod
    def _saida(sd):
        if not SAIDA:
            return None
        for i, d in enumerate(sd.query_devices()):
            if d["max_output_channels"] and SAIDA in d["name"] and sd.query_hostapis(d["hostapi"])["name"] == "MME":
                return i
        return None

    def _windows(self, texto):
        if not texto:
            return
        if self.proc is None or self.proc.poll() is not None:
            self.proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(AQUI, "voz.ps1")],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=SEM_JANELA)
        p = self.proc
        try:
            self.nivel = 0.4
            p.stdin.write(base64.b64encode(texto.encode("utf-8")) + b"\n")
            p.stdin.flush()
            p.stdout.readline()
        except OSError:
            logging.warning("voz interrompida")
        finally:
            self.nivel = 0.0

    def calar(self):
        self.parar = True
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
