"""Dona Areia: assistente de voz. Ouve no computador (Whisper), fala com voz neural
e passa as perguntas ao agente dona-areia do Claude Code."""
import collections
import faulthandler
import json
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time

import numpy as np

import aplicativos
import comandos
import ditado
import spotify
from aprendizado import Aprendizado
from cancelador import Cancelador
from eco import Eco, so_parar
from holograma import Janela
from voz import Voz

AQUI = os.path.dirname(os.path.abspath(__file__))
TAXA = 16000
BLOCO = 480                 # 30 ms
SEM_JANELA = 0x08000000     # CREATE_NO_WINDOW
MODELO_PLACA = "large-v3-turbo"   # reconhecimento na placa de vídeo
MODELO_CLAUDE = "haiku"     # o mais rápido; troque por "sonnet" se quiser respostas mais elaboradas
FIM_DE_FRASE = 24           # blocos de silêncio (0,7 s) que encerram o pedido
PRIMEIRA_PAUSA = 12         # com 0,36 s de pausa já transcreve, para ganhar tempo
PAUSA_DITADO = 20           # no modo digitação, escreve a cada 0,6 s de silêncio
DITADO_PARADO = 120         # segundos sem falar para sair sozinho do modo digitação
ESPERA_PEDIDO = 8           # segundos para falar depois de chamar só o nome

# o log não guarda o que foi ouvido nem o que foi respondido
logging.basicConfig(filename=os.path.join(AQUI, "dona-areia.log"), level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")
logging.getLogger("faster_whisper").setLevel(logging.WARNING)


def carregar_modelo():
    """Usa a placa NVIDIA; se não der, o processador."""
    # as bibliotecas instaladas pelo pip não ficam no caminho de busca do Windows
    nvidia = os.path.join(sys.prefix, "Lib", "site-packages", "nvidia")
    for nome in ("cublas", "cudnn", "cuda_nvrtc"):
        pasta = os.path.join(nvidia, nome, "bin")
        if os.path.isdir(pasta):
            os.environ["PATH"] = pasta + os.pathsep + os.environ["PATH"]
    from faster_whisper import WhisperModel
    opcoes = {"download_root": os.path.join(AQUI, "modelos"), "local_files_only": True}
    try:
        modelo = WhisperModel(MODELO_PLACA, device="cuda", compute_type="float16", **opcoes)
        # as bibliotecas só são usadas na primeira transcrição: testa (e aquece) já
        list(modelo.transcribe(np.zeros(TAXA, dtype=np.float32), language="pt")[0])
        logging.info("transcrição na placa de vídeo (%s)", MODELO_PLACA)
        return modelo
    except Exception as erro:
        logging.warning("sem a placa de vídeo, usando o processador: %r", erro)
        return WhisperModel("small", device="cpu", compute_type="int8", **opcoes)


# o que o Whisper costuma "ouvir" quando só há barulho
INVENTADAS = {"obrigado", "obrigada", "e ai", "e ai e ai", "amem", "tchau tchau", "legendas pela comunidade amara org"}


def transcrever(modelo, audio, contexto="Conversa com a assistente Dona Areia.", minimo=-9.0):
    # o contexto tem só o nome dela: frases de exemplo voltam como se você as tivesse dito
    trechos, _ = modelo.transcribe(audio, language="pt", beam_size=5, without_timestamps=True,
                                   temperature=0.0, condition_on_previous_text=False,
                                   initial_prompt=contexto)
    texto = " ".join(s.text.strip() for s in trechos if s.no_speech_prob < 0.6 and s.avg_logprob > minimo).strip()
    return "" if comandos.normalizar(texto) in INVENTADAS else texto


def tem_fala(audio):
    """Detector de voz (Silero, já vem com o faster-whisper): separa fala de barulho e música."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    return bool(get_speech_timestamps(audio, VadOptions(min_speech_duration_ms=100, speech_pad_ms=0)))


def sinal():
    """Dois toques curtos e suaves: "entendi"."""
    import sounddevice as sd
    t = np.arange(int(24000 * 0.07)) / 24000
    envelope = np.sin(np.linspace(0, np.pi, len(t))) ** 2
    som = np.concatenate([np.sin(2 * np.pi * f * t) * envelope for f in (880, 1320)])
    try:
        sd.play((som * 0.12).astype(np.float32), 24000)
    except Exception:
        logging.warning("sem som de aviso")


def discos():
    """Discos fixos do computador, que o agente pode ler."""
    import ctypes
    return [f"{d}:\\" for d in "CDEFGHIJKLMNOPQRSTUVWXYZ" if ctypes.windll.kernel32.GetDriveTypeW(f"{d}:\\") == 3]


def desligar_audio(voz, ouvinte):
    """Fecha saída e microfone antes de o Python encerrar o PortAudio."""
    voz.encerrar()
    try:
        import sounddevice as sd
        sd.stop()                       # o sinal sonoro
        if ouvinte.fluxo:
            ouvinte.fluxo.stop()
            ouvinte.fluxo.close()
            ouvinte.fluxo = None
    except Exception:
        logging.exception("falha ao desligar o áudio")


class Cerebro:
    """Conversa com o Claude Code, só com ferramentas de consulta. O programa fica aberto entre
    os pedidos, para não pagar a inicialização toda vez, e a resposta chega frase por frase."""

    def __init__(self):
        self.proc = None
        self.linhas = None
        self.pedidos = 0
        self.trava = threading.Lock()
        self.respondendo = False
        self.cortado = 0.0          # quando mandaram parar

    def aquecer(self):
        """Abre o Claude antes do primeiro pedido."""
        claude = shutil.which("claude")
        if not claude or (self.proc and self.proc.poll() is None):
            return
        self.proc = subprocess.Popen(
            [claude, "-p", "--agent", "dona-areia", "--model", MODELO_CLAUDE,
             "--tools", "Read,Glob,Grep,WebSearch", "--allowedTools", "WebSearch",
             "--add-dir", *discos(),          # leitura do computador inteiro; nada de escrita ou comandos
             "--permission-mode", "default", "--strict-mcp-config", "--input-format", "stream-json",
             "--output-format", "stream-json", "--verbose", "--include-partial-messages"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", cwd=AQUI, creationflags=SEM_JANELA)
        self.linhas, self.pedidos = queue.Queue(), 0
        threading.Thread(target=self._ler, args=(self.proc, self.linhas), daemon=True).start()

    @staticmethod
    def _ler(proc, fila):
        for linha in proc.stdout:
            fila.put(linha)
        fila.put(None)

    def fechar(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
        self.proc = None

    def frases(self, pedido):
        """Gera a resposta frase por frase."""
        with self.trava:
            self.respondendo, self.cortado = True, 0.0
            try:
                yield from self._frases(pedido)
            finally:
                self.respondendo = False

    def interromper(self):
        """Pede ao Claude para parar a resposta atual, mantendo a conversa."""
        if not (self.respondendo and self.proc and self.proc.poll() is None):
            return
        self.cortado = time.time()
        try:
            self.proc.stdin.write(json.dumps({"type": "control_request", "request_id": f"parar-{self.cortado}",
                                              "request": {"subtype": "interrupt"}}) + "\n")
            self.proc.stdin.flush()
        except OSError:
            self.fechar()

    def _frases(self, pedido):
        if self.pedidos >= 20:          # conversa longa fica lenta: recomeça
            self.fechar()
        self.aquecer()
        if not self.proc:
            yield "Não encontrei o Claude Code neste computador."
            return
        texto, disse, avisou = "", False, False
        try:
            self.proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": pedido}}) + "\n")
            self.proc.stdin.flush()
            self.pedidos += 1
            limite = time.time() + 120        # procurar no disco inteiro demora
            while True:
                try:
                    linha = self.linhas.get(timeout=0.2)
                except queue.Empty:
                    if self.cortado and time.time() - self.cortado > 3:
                        self.fechar()           # não obedeceu: recomeça
                        return
                    if time.time() > limite:
                        raise
                    continue
                limite = time.time() + 120
                if linha is None:
                    raise OSError("o Claude encerrou")
                evento = json.loads(linha)
                if evento.get("type") == "stream_event":
                    bloco = evento["event"].get("content_block", {})
                    if "tool_use" in bloco.get("type", "") and not (disse or avisou):
                        avisou = True
                        yield "Só um instante, vou procurar."
                    delta = evento["event"].get("delta", {})
                    if delta.get("type") == "text_delta":
                        texto += delta["text"]
                        *prontas, texto = re.split(r"(?<=[.!?])\s+", texto)
                        for frase in prontas:
                            disse = True
                            yield frase
                elif evento.get("type") == "result":
                    if evento.get("is_error") and not self.cortado:
                        raise OSError(str(evento.get("result"))[:300])
                    break
        except (OSError, ValueError, AttributeError, queue.Empty) as erro:
            logging.error("claude falhou: %r", erro)
            self.fechar()
            if not disse:
                yield "Não consegui falar com o Claude agora."
            return
        if texto.strip() and not self.cortado:
            yield texto.strip()

    def perguntar(self, pedido):
        return " ".join(self.frases(pedido))


class Ouvinte:
    """Corta o som do microfone em frases, pelo volume."""

    def __init__(self):
        self.frases = queue.Queue()
        self.surdo = False       # não se ouvir enquanto fala ou pensa
        self.ruido = 0.005
        self.antes = collections.deque(maxlen=15)        # guarda o começo da 1ª palavra
        self.atual, self.silencio, self.fluxo = [], 0, None
        self.nivel = 0.0         # volume do microfone, para o holograma
        self.numero = 0          # conta as frases
        self.previa = None       # (número, áudio) na primeira pausa
        self.continuou = False   # voltou a falar depois da prévia
        self.largar = False      # a frase em curso já foi atendida
        self.ditando = False
        self.vigiar = False      # ela está ocupada: mandar trechos para ver se é você
        self.parcial = None      # (número, áudio)
        self.cancelador = None
        self.encurtar = False    # interrompida: joga fora o começo, que só tem a voz dela

    def bloco(self, dados, *_):
        x = dados[:, 0].copy()
        if self.cancelador:
            x = self.cancelador.limpar(x)
        if self.surdo:
            self.atual, self.silencio = [], 0
            self.antes.clear()
            return
        if self.largar:
            self.largar = False
            self.atual, self.silencio = [], 0
        if self.encurtar:
            self.encurtar = False
            self.atual = self.atual[-100:]           # os últimos 3 s, onde está a sua fala
        nivel = float(np.sqrt(np.mean(x * x)))
        self.nivel = min(1.0, nivel * 12)
        limite = max(0.008, self.ruido * 3)
        if not self.atual:
            self.antes.append(x)
            if nivel > limite:
                self.atual = list(self.antes)
                self.numero += 1
                self.continuou = True     # só vale a prévia desta frase
            else:
                self.ruido = 0.95 * self.ruido + 0.05 * nivel
            return
        self.atual.append(x)
        self.silencio = 0 if nivel > limite * 0.7 else self.silencio + 1
        segundos = len(self.atual) * BLOCO / TAXA
        if self.silencio == 0:
            self.continuou = True
        elif self.silencio == PRIMEIRA_PAUSA and segundos > 0.8:
            audio = np.concatenate(self.atual)
            if tem_fala(audio):
                self.previa, self.continuou = (self.numero, audio), False
        if self.vigiar and len(self.atual) % 27 == 0 and self.silencio < 10:       # a cada 0,8 s de fala
            self.parcial = (self.numero, np.concatenate(self.atual[-100:]))
        calou = self.silencio >= (PAUSA_DITADO if self.ditando else FIM_DE_FRASE)
        if not calou and segundos > 1.2 and len(self.atual) % 6 == 0:
            calou = not tem_fala(np.concatenate(self.atual[-30:]))      # 0,9 s sem voz
        if calou or segundos > (20 if self.ditando else 12):
            if segundos - self.silencio * BLOCO / TAXA > 0.4:
                audio = np.concatenate(self.atual)
                if tem_fala(audio):
                    self.frases.put((time.time(), audio, self.numero, not self.continuou))
            if segundos > (20 if self.ditando else 12):  # barulho contínuo: recalibra
                self.ruido = nivel
            self.atual, self.silencio = [], 0

    def iniciar(self):
        import sounddevice as sd
        self.fluxo = sd.InputStream(samplerate=TAXA, channels=1, dtype="float32", blocksize=BLOCO,
                                    callback=self.bloco)
        self.fluxo.start()


class App:
    PRONTA = "Diga \"Dona Areia\" ou clique em mim"

    def __init__(self):
        self.cerebro, self.voz, self.ouvinte = Cerebro(), Voz(), Ouvinte()
        self.atento_ate = 0.0
        self.calado = False
        self.adiantado = None           # (número, texto) da transcrição da primeira pausa
        self.atendida = 0               # frase já executada na prévia
        self.digitado = []              # tamanhos do que foi escrito, para "apagar isso"
        self.ultima_fala = 0.0
        self.retomar_depois = False     # música pausada durante o modo digitação
        self.retomar = False            # música que pausamos para escutar o pedido
        self.falar_fila = queue.Queue()     # lembretes
        self.viva = True
        self.eco = Eco()
        self.aprendizado = Aprendizado()
        self.geracao = 0                # muda a cada interrupção
        self.ativa = None               # geração da tarefa em andamento
        self.local = threading.local()
        self.eco_ate = 0.0              # até quando a voz dela pode estar no microfone
        self.cortou = 0                 # frase que a interrompeu: não precisa do nome
        self.voz.cancelador = self.ouvinte.cancelador = Cancelador()
        self.janela = Janela(self)
        self.janela.volume = lambda: (self.voz.nivel if self.janela.estado == "falando" else
                                      self.ouvinte.nivel if self.janela.estado in ("ouvindo", "digitando") else 0.0)
        threading.Thread(target=self.trabalhar, daemon=True).start()

    def mostrar(self, estado, legenda):
        if not self.cancelado():        # tarefa interrompida não mexe mais na tela
            self.janela.estado, self.janela.legenda = estado, legenda

    # ---------- tarefas em segundo plano, que podem ser interrompidas ----------

    def cancelado(self):
        return getattr(self.local, "g", self.geracao) != self.geracao

    def ocupada(self):
        return self.ativa == self.geracao

    def interromper(self):
        self.geracao += 1
        self.voz.calar()
        self.cerebro.interromper()
        spotify.cancelar()

    def despachar(self, tarefa, *args):
        """Larga o que estiver fazendo e começa a tarefa nova."""
        if self.ocupada():
            self.interromper()
        geracao = self.geracao
        self.ativa = geracao

        def rodar():
            self.local.g = geracao
            try:
                tarefa(*args)
            except Exception:
                logging.exception("erro na tarefa")
                self.repouso()
            finally:
                if self.ativa == geracao:
                    self.ativa = None

        threading.Thread(target=rodar, daemon=True).start()

    def escutar(self):
        """Espera o pedido; baixa a música para o microfone conseguir ouvir."""
        if spotify.musica():
            self.retomar = spotify.pausar()
        self.atento_ate = time.time() + ESPERA_PEDIDO
        self.mostrar("ouvindo", "Pode falar!")

    def voltar_musica(self):
        if self.retomar and not self.cancelado():
            self.retomar = False
            spotify.tocar()

    def repouso(self):
        if self.cancelado():
            return
        self.voltar_musica()
        if self.janela.estado != "dormindo":
            self.mostrar("esperando", self.PRONTA)

    def dizer(self, texto):
        self.dizer_frases([texto])

    def dizer_frases(self, frases):
        """Fala cada frase assim que chega, preparando o áudio da seguinte enquanto isso."""
        prontas = queue.Queue()
        calada = threading.Event()

        def parou():
            return calada.is_set() or getattr(self.local, "g", self.geracao) != self.geracao

        g = getattr(self.local, "g", self.geracao)

        def preparar():
            try:
                for frase in frases:        # lê a resposta até o fim, mesmo se mandarem calar
                    if g == self.geracao and not calada.is_set():
                        prontas.put((frase, self.voz.preparar(frase)))
            except Exception:
                logging.exception("falha ao preparar a fala")
            finally:
                prontas.put(None)

        threading.Thread(target=preparar, daemon=True).start()
        tocava = None
        while not parou():
            try:
                item = prontas.get(timeout=0.1)
            except queue.Empty:
                continue
            if item is None:
                break
            if tocava is None:
                tocava = bool(spotify.musica()) and spotify.pausar()
            self.mostrar("falando", item[0])
            self.eco.registrar(item[0])
            self.eco_ate = float("inf")
            self.voz.tocar(item[0], item[1], parou)
            self.eco_ate = time.time() + 0.6
        if tocava:
            if parou():
                self.retomar = True         # quem interrompeu decide se a música volta
            else:
                spotify.tocar()

    LEGENDA_DITADO = "Digitando o que você falar. Diga \"parar digitação\" ou clique em mim."

    def ligar_ditado(self):
        self.retomar_depois = bool(spotify.musica()) and spotify.pausar()   # senão a letra seria digitada
        self.dizer("Modo digitação. Clique onde quer escrever e pode falar.")
        if self.cancelado():
            return
        self.ouvinte.largar = True
        self.digitado, self.ultima_fala, self.fim_de_linha = [], time.time(), False
        self.ouvinte.ditando = True
        self.mostrar("digitando", self.LEGENDA_DITADO)

    def desligar_ditado(self):
        if not self.ouvinte.ditando:
            return
        self.ouvinte.ditando = False
        self.mostrar("esperando", self.PRONTA)
        self.dizer("Parei de digitar.")
        self.mostrar("esperando", self.PRONTA)
        if self.retomar_depois:
            self.retomar_depois = False
            spotify.tocar()

    def ditar(self, modelo, audio):
        texto = transcrever(modelo, audio, None)
        if texto and time.time() - len(audio) / TAXA < self.eco_ate:
            texto = self.eco.limpar(texto)
        if not texto:
            return
        chamou, sem_nome = comandos.separar_ativacao(texto)
        if ditado.quer_desligar(sem_nome):
            self.despachar(self.desligar_ditado)
            return
        if chamou and sem_nome and comandos.responder_local(sem_nome):
            self.ouvinte.ditando = False        # um comando para ela sai do ditado
            self.despachar(self.atender, sem_nome)
            return
        if not self.ouvinte.ditando:        # desligado por clique enquanto transcrevia
            return
        self.ultima_fala = time.time()
        if comandos.normalizar(texto) in ditado.APAGAR:
            if self.digitado:
                ditado.apagar(self.digitado.pop())
            return
        texto = ditado.preparar(texto)
        if ditado.janela_em_uso() == getattr(self.janela, "hwnd", None):
            self.mostrar("digitando", "Clique na janela onde quer escrever.")
            return
        if self.digitado and not self.fim_de_linha and not texto.startswith(("\n", ",", ".", "?", "!", ";", ":")):
            texto = " " + texto
        ditado.digitar(texto)
        self.digitado.append(len(texto))
        self.fim_de_linha = texto.endswith("\n")
        self.mostrar("digitando", self.LEGENDA_DITADO)

    def clicar(self):
        estado = self.janela.estado
        if estado == "digitando":
            threading.Thread(target=self.desligar_ditado, daemon=True).start()
            return
        if estado in ("falando", "pensando"):
            self.interromper()
            threading.Thread(target=self.repouso, daemon=True).start()
        elif estado == "dormindo":
            self.alternar_sono()
        elif estado in ("esperando", "ouvindo"):
            # em outra thread, para a janela não travar
            threading.Thread(target=self.escutar, daemon=True).start()

    def alternar_sono(self):
        dormir = self.janela.estado != "dormindo"
        self.ouvinte.ditando = False
        self.ouvinte.surdo = dormir
        if dormir and not getattr(self.local, "g", None) == self.geracao:
            self.interromper()
        self.mostrar("dormindo" if dormir else "esperando",
                     "Cochilando (microfone ignorado). Clique para acordar." if dormir else self.PRONTA)

    def sair(self):
        self.viva = False
        self.geracao += 1
        desligar_audio(self.voz, self.ouvinte)
        self.cerebro.fechar()
        self.janela.r.destroy()

    def atender(self, pedido):
        conversa = self.aprendizado.conversa(pedido)      # ensinar, corrigir ou esquecer
        if conversa:
            fala, certo = conversa
            self.dizer(fala)
            if certo and not self.cancelado():
                self.atender(certo)
            else:
                self.repouso()
            return
        pedido = self.aprendizado.corrigir(pedido)
        if ditado.quer_ligar(pedido):
            self.voltar_musica()
            self.ligar_ditado()
            return
        uma = re.match(r"\s*(?:digite|escreva aqui|digita)[\s:,]+(.+)$", pedido, re.I)
        if uma:
            ditado.digitar(ditado.preparar(uma.group(1)))
            self.repouso()
            return
        local = comandos.responder_local(pedido)
        if local is None or (local[1] and local[1][:2] == ("spotify", "escolher")):
            sinal()                     # vai demorar um pouco: avisa na hora que entendeu
        if local is None:
            self.mostrar("pensando", "Deixa eu ver: " + pedido)
            self.aprendizado.observar(pedido, False)
            self.dizer_frases(self.cerebro.frases(pedido))
            self.repouso()
            return
        fala, acao = local
        if acao and acao[0] == "spotify":
            if acao[1] in ("pausar", "escolher"):
                self.retomar = False
            else:
                self.voltar_musica()          # pular ou perguntar o nome parte da música tocando
            self.mostrar("pensando", "Spotify...")
            fala = spotify.executar(acao[1], acao[2])
            if self.cancelado():
                return
            # deu certo e a música está tocando: só mostra, sem interromper para anunciar
            self.aprendizado.observar(pedido, not fala.startswith(("Não", "O Spotify está fechado")))
            if acao[1] in ("tocar", "escolher", "proxima", "anterior") and spotify.musica():
                self.mostrar("esperando", fala)
                return
        elif acao and acao[0] == "app":
            fala = aplicativos.abrir(acao[1])
        elif acao and acao[0] == "volume":
            spotify.volume(acao[1])
        elif acao and acao[0] == "abrir":
            try:
                os.startfile(acao[1])
            except OSError:
                fala = "Não consegui abrir esse programa."
        elif acao and acao[0] == "lembrete":
            aviso = "Está na hora, meu bem! " + (f"Lembrete: {acao[2]}." if acao[2] else "O tempo acabou.")
            t = threading.Timer(acao[1], self.falar_fila.put, [aviso])
            t.daemon = True
            t.start()
        if not (acao and acao[0] == "spotify"):
            self.aprendizado.observar(pedido, not fala.startswith("Não"))
        self.dizer(fala)
        if acao and acao[0] == "sair":
            self.viva = False
            self.janela.r.after(0, self.sair)
        elif acao and acao[0] == "pausar":
            self.alternar_sono()
        else:
            self.repouso()

    def adiantar(self, modelo, numero, audio):
        """Na primeira pausa: transcreve e, se for um comando fechado, já executa."""
        texto = transcrever(modelo, audio)
        self.adiantado = (numero, texto)
        chamou, pedido = comandos.separar_ativacao(texto)
        if not (chamou or time.time() < self.atento_ate):
            return
        if pedido and comandos.fechado(self.aprendizado.corrigir(pedido)):
            self.atendida = numero
            self.ouvinte.largar = True
            self.atento_ate = 0
            self.despachar(self.atender, pedido)
        elif self.janela.estado == "esperando":
            self.mostrar("ouvindo", "Estou ouvindo...")

    def vigiar(self, modelo, numero, audio):
        """Enquanto ela está ocupada: se for você falando, para tudo."""
        # resto de eco costuma sair com pouca confiança: não interrompe
        texto = transcrever(modelo, audio, minimo=-0.45)
        if not texto or not self.eco.e_voce(texto):
            return
        self.interromper()
        if so_parar(self.eco.limpar(texto)):
            self.ouvinte.largar = True          # era só para parar
            self.atendida = numero
            self.atento_ate = 0
            self.repouso()
            return
        self.cortou = numero
        self.ouvinte.encurtar = True
        self.atento_ate = time.time() + ESPERA_PEDIDO
        self.mostrar("ouvindo", "Estou ouvindo...")

    def pois_nao(self):
        self.dizer("Pois não?")
        if not self.cancelado():
            self.escutar()

    def ouvir(self, modelo, audio, texto=None, numero=0):
        chamou_antes = time.time() < self.atento_ate
        if texto is None:
            texto = transcrever(modelo, audio)
        interrompeu = bool(numero) and numero == self.cortou
        # misturado com a voz dela e sem interrupção ainda: só vale se for ouvido com confiança
        if texto and not interrompeu and time.time() - len(audio) / TAXA < self.eco_ate:
            texto = transcrever(modelo, audio, minimo=-0.45)
        if texto and (interrompeu or time.time() - len(audio) / TAXA < self.eco_ate):
            limpo = self.eco.limpar(texto)          # tira a voz dela que entrou junto
            if limpo and self.ocupada():
                interrompeu = True
                self.interromper()
            texto = limpo
        if not texto:
            return
        chamou, pedido = comandos.separar_ativacao(texto)
        if not (chamou or chamou_antes or interrompeu):
            return                          # conversa alheia: descarta sem guardar
        if interrompeu and so_parar(texto):
            self.atento_ate = 0
            self.repouso()
            return
        if not pedido:
            self.despachar(self.pois_nao)
            return
        self.atento_ate = 0
        self.despachar(self.atender, pedido)

    def trabalhar(self):
        try:
            modelo = carregar_modelo()
            tem_fala(np.zeros(TAXA, dtype=np.float32))   # carrega o detector antes do microfone
            self.ouvinte.iniciar()
            self.cerebro.aquecer()
        except Exception:
            logging.exception("falha ao iniciar")
            self.mostrar("dormindo", "Não consegui iniciar. Veja dona-areia.log.")
            return
        threading.Thread(target=aplicativos.carregar, daemon=True).start()
        # frases curtas de sempre ficam prontas, sem esperar a internet na hora
        threading.Thread(target=lambda: [self.voz.preparar(f) for f in
                                         ("Pois não?", "Só um instante, vou procurar.", "Mais alto.", "Mais baixo.", "Pausado.", "Até logo, meu bem.")],
                         daemon=True).start()
        logging.info("pronta")
        self.mostrar("esperando", self.PRONTA)
        self.despachar(lambda: (self.dizer("Olá! Dona Areia a postos."), self.repouso()))
        while self.viva:
            try:
                if not self.falar_fila.empty() and not self.ocupada():
                    aviso = self.falar_fila.get()
                    self.despachar(lambda a=aviso: (self.dizer(a), self.repouso()))
                self.ouvinte.vigiar = self.ocupada() and not self.ouvinte.ditando
                parcial, self.ouvinte.parcial = self.ouvinte.parcial, None
                if self.ouvinte.vigiar and parcial:
                    self.vigiar(modelo, *parcial)
                if self.atento_ate and time.time() > self.atento_ate and not self.ouvinte.atual and not self.ocupada():
                    self.atento_ate = 0
                    self.repouso()
                if self.ouvinte.ditando and time.time() - self.ultima_fala > DITADO_PARADO and not self.ouvinte.atual:
                    self.ultima_fala = time.time()
                    self.despachar(self.desligar_ditado)
                previa, self.ouvinte.previa = self.ouvinte.previa, None
                if previa and not self.ouvinte.ditando and self.janela.estado != "dormindo":
                    if self.ocupada():
                        self.vigiar(modelo, *previa)
                    elif time.time() > self.eco_ate:
                        self.adiantar(modelo, *previa)
                try:
                    quando, audio, numero, igual = self.ouvinte.frases.get(timeout=0.05)
                except queue.Empty:
                    continue
                if numero == self.atendida:
                    continue
                if self.ouvinte.ditando:
                    self.ditar(modelo, audio)
                    continue
                # som antigo que ficou na fila (conversa, TV) não atrasa o pedido novo
                if self.janela.estado != "dormindo" and time.time() - quando < 5:
                    inicio = time.time()
                    # nada foi dito depois da prévia: aproveita a transcrição pronta
                    pronto = self.adiantado[1] if igual and self.adiantado and self.adiantado[0] == numero else None
                    self.ouvir(modelo, audio, pronto, numero)
                    if self.janela.estado == "ouvindo" and not self.atento_ate and not self.ocupada():
                        self.repouso()
                    logging.info("trecho de %.1f s atendido em %.1f s", len(audio) / TAXA, time.time() - inicio)
            except Exception:
                logging.exception("erro no laço")
                self.repouso()


def instancia_unica():
    import ctypes
    ctypes.windll.kernel32.CreateMutexW(None, False, "DonaAreiaAssistente")
    return ctypes.windll.kernel32.GetLastError() != 183     # ERROR_ALREADY_EXISTS


if __name__ == "__main__":
    if instancia_unica():
        # sem console, uma queda não deixaria rastro: registra em falhas.log
        falhas = open(os.path.join(AQUI, "falhas.log"), "a", encoding="utf-8")
        faulthandler.enable(falhas)
        if sys.stderr is None:
            sys.stderr = sys.stdout = falhas
        App().janela.r.mainloop()
        logging.info("janela fechada")
    else:
        sys.exit("A Dona Areia já está aberta.")
