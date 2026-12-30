"""Testa sem microfone: comandos, e a fala do Windows transcrita pelo Whisper.
Com --claude, faz também uma pergunta real ao agente."""
import datetime
import os
import subprocess
import sys
import tempfile
import time
import wave

import numpy as np

import assistente
import comandos

falhas = 0


def conferir(ok, nome):
    global falhas
    falhas += not ok
    print(("ok     " if ok else "FALHOU ") + nome)


agora = datetime.datetime(2026, 12, 26, 14, 5)
conferir(comandos.separar_ativacao("Dona Areia, que horas são?") == (True, "que horas são"), "nome + pedido")
conferir(comandos.separar_ativacao("donareia abra a calculadora")[0], "nome junto")
conferir(not comandos.separar_ativacao("a praia tem muita areia")[0], "areia sozinha não ativa")
for dito in ("Do Nareia, próxima música", "Tona Areia, pause", "Dona Aréias, que horas são"):
    conferir(comandos.separar_ativacao(dito)[0], f"tropeço no nome: {dito}")
for dito in ("Dona Maria chegou", "do nada ela saiu", "uma areia fina", "na areia da praia"):
    conferir(not comandos.separar_ativacao(dito)[0], f"não ativa: {dito}")
conferir("14 horas e 5 minutos" in comandos.responder_local("Que horas são?", agora)[0], "horas")
conferir("sábado, 26 de dezembro" in comandos.responder_local("que dia é hoje", agora)[0], "data")
conferir(comandos.responder_local("abra a calculadora")[1] == ("app", "calculadora"), "pedido de aplicativo")
conferir(comandos.responder_local("inicie o programa Bloco de Notas.")[1] == ("app", "Bloco de Notas"), "outras formas de pedir")
import aplicativos
total = aplicativos.carregar()
conferir(total > 50, f"{total} aplicativos no Menu Iniciar")
for dito in ("calculadora", "bloco de notas", "delphi", "word", "excel", "explorador de arquivos", "navegador", "git bash",
             "gimp", "vs code", "obs studio", "discord"):
    r = aplicativos.procurar(dito)
    print("      ", dito, "->", r[0] if r else "não instalado ou não achado")
conferir(aplicativos.procurar("desinstalar launchbox") is None or "Desinstal" not in aplicativos.procurar("desinstalar launchbox")[0], "desinstalador fica de fora")
conferir(aplicativos.procurar("economizar energia") is None, "atalho de energia fica de fora")
conferir(aplicativos.procurar("xyzzy inexistente") is None, "nome inexistente não abre nada")
conferir(comandos.responder_local("me lembre em cinco minutos de beber água")[1][:2] == ("lembrete", 300), "lembrete")
conferir(comandos.responder_local("explique o que é recursão") is None, "pergunta vai para o Claude")

for frase, acao in [("toque a música", "tocar"), ("continue", "tocar"), ("pause a música", "pausar"),
                    ("pare", "pausar"), ("próxima música", "proxima"), ("pula essa música", "proxima"),
                    ("música anterior", "anterior"), ("que música é essa?", "qual"), ("abra o Spotify", "abrir")]:
    r = comandos.responder_local(frase)
    conferir(r is not None and r[1][:2] == ("spotify", acao), f"spotify: {frase}")
conferir(comandos.responder_local("procure Legião Urbana no Spotify")[1] == ("spotify", "buscar", "Legião Urbana"), "busca com acento")
for frase, busca in [("toque Beatles", "Beatles"), ("toque os Beatles no Spotify", "Beatles"),
                     ("coloque a música Yesterday", "Yesterday"), ("toque músicas do Legião Urbana", "Legião Urbana")]:
    conferir(comandos.responder_local(frase)[1] == ("spotify", "escolher", busca), f"escolher: {frase}")
conferir(comandos.responder_local("coloque um timer de cinco minutos")[1][0] == "lembrete", "timer não vira música")
conferir(comandos.responder_local("abaixe o volume")[1] == ("volume", False), "volume")
conferir(comandos.responder_local("baixo volume")[1] == ("volume", False), "volume como o microfone entende")
conferir(all(comandos.fechado(p) for p in ("próxima música", "abaixe o volume", "que horas são", "pause a música")), "comandos fechados")
conferir(not any(comandos.fechado(p) for p in ("pare", "toque Beatles", "toque", "me lembre em cinco minutos",
                                               "qual a capital do Peru", "abra a calculadora")), "esses esperam o fim da frase")
import ditado
conferir(all(ditado.quer_ligar(p) for p in ("modo digitação", "ativar modo de digitação", "inicie o ditado",
                                            "comece a digitar", "digite o que eu falar")), "pedidos para ligar o ditado")
conferir(all(ditado.quer_desligar(p) for p in ("parar digitação", "sair do modo de digitação", "pare de digitar",
                                               "encerrar ditado")), "pedidos para desligar")
conferir(not ditado.quer_desligar("vou parar de digitar amanhã"), "frase comum não desliga")
conferir(ditado.preparar("Olá vírgula tudo bem ponto de interrogação nova linha Até mais ponto final")
         == "Olá, tudo bem?\nAté mais.", "pontuação falada")
conferir(ditado.preparar("Comprei pão, leite e café. Final.") == "Comprei pão, leite e café.", "ponto final já escrito")
from eco import Eco, so_parar
e = Eco()
e.registrar("A capital do Peru é Lima, meu bem. Uma cidade grande, à beira do Oceano Pacífico.")
conferir(not e.e_voce("a capital do peru é lima meu bem"), "a própria voz não interrompe")
conferir(not e.e_voce("uma cidade grande a beira do oceano pacifico"), "eco com acento trocado não interrompe")
conferir(e.e_voce("cidade grande, toque Beatles"), "sua fala no meio do eco interrompe")
conferir(not e.e_voce("uma cidade grande a beira do oceano ferramentas fritas"), "eco mal entendido não interrompe")
conferir(not e.e_voce("a capital segue no Peru"), "palavrinhas não contam")
conferir(e.e_voce("pare"), "pare interrompe")
conferir(e.limpar("Lima meu bem toque Beatles") == "toque Beatles", "eco é retirado do pedido")
conferir(all(so_parar(p) for p in ("pare", "chega", "Dona Areia, silêncio")), "só mandar parar")
conferir(not so_parar("pare de ouvir") and not so_parar("para quando é a reunião"), "pedido com 'para' não é só parar")
from aprendizado import Aprendizado
arq = os.path.join(tempfile.gettempdir(), "da-aprendizado.json")
if os.path.exists(arq):
    os.remove(arq)
ap = Aprendizado(arq)
ap.conversa("quando eu disser modo festa, faça toque Beatles")
conferir(ap.corrigir("Modo festa.") == "toque Beatles", "ensino direto")
conferir("não é um deles" in ap.conversa("quando eu disser oi, faça qual a capital do Peru")[0], "não aprende o que não faz")
ap.observar("soltar o som", False)
conferir(ap.conversa("não era isso, eu quis dizer toque a música") == ("Entendi, vou lembrar.", "toque a música"), "correção")
conferir(ap.corrigir("soltar o som") == "toque a música", "corrigido depois")
for _ in range(2):
    ap.observar("passa de fase", False)
    ap.observar("passa a faixa", True)
conferir(ap.corrigir("passa de fase") == "passa a faixa", "aprende sozinha na segunda repetição")
ap.observar("próxima música", True)
conferir(ap.corrigir("próxima musga") == "próxima música", "parecido com um conhecido é corrigido")
for _ in range(2):
    ap.observar("toque Engenheiros do Havaí", True)
conferir(ap.corrigir("toque Engenheiros do Avaí") == "toque Engenheiros do Havaí", "nome de artista conhecido")
conferir(ap.corrigir("que horas são em Tóquio") == "que horas são em Tóquio", "pergunta não vira comando")
conferir(Aprendizado(arq).corrigir("modo festa") == "toque Beatles", "fica guardado")
for falhou, certo in (("abra a pasta downloads", "abra o Word"), ("abra o drive C", "abra o explorador de arquivos"),
                     ("abra este", "abra painel de controle")):
    for _ in range(3):
        ap.observar(falhou, False)
        ap.observar(certo, True)
    conferir(ap.corrigir(falhou) == falhou, f"não liga pedidos sem relação: {falhou}")
for _ in range(2):
    ap.observar("abre o verscode", False)
    ap.observar("abra o VS Code", True)
conferir(ap.corrigir("abre o verscode") == "abra o VS Code", "nome mal ouvido ainda é aprendido")
conferir(comandos.responder_local("Abra o")[0].startswith("Não entendi") and not comandos.fechado("abra o"), "frase cortada não abre nada")
ap.conversa("esqueça tudo que você aprendeu")
conferir(ap.corrigir("modo festa") == "modo festa", "esquece tudo")
os.remove(arq)
conferir(comandos.responder_local("pare de ouvir")[1] == ("pausar",), "parar de ouvir não vira pausa da música")
conferir(comandos.responder_local("qual a capital do Peru") is None, "pergunta comum não é comando de música")

modelo = assistente.carregar_modelo()
for frase in ["Dona Areia, que horas são?", "Dona Areia, abra a calculadora.", "Dona Areia, toque Beatles.", "Dona Areia."]:
    wav = os.path.join(tempfile.gettempdir(), "dona-areia-teste.wav")
    ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
          "$s.SelectVoice('Microsoft Maria Desktop'); $f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo("
          "16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono);"
          f"$s.SetOutputToWaveFile('{wav}', $f); $s.Speak('{frase}'); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
    with wave.open(wav) as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    os.remove(wav)
    t = time.time()
    texto = assistente.transcrever(modelo, audio)
    chamou, pedido = comandos.separar_ativacao(texto)
    conferir(chamou, f"Whisper ouviu '{texto}' em {time.time() - t:.1f} s")
    # o mesmo áudio passando pelo cortador de frases
    o = assistente.Ouvinte()
    sinal = np.concatenate([np.zeros(8000), audio, np.zeros(24000)]).astype(np.float32)
    for i in range(0, len(sinal) - assistente.BLOCO, assistente.BLOCO):
        o.bloco(sinal[i:i + assistente.BLOCO].reshape(-1, 1))
    conferir(o.frases.qsize() == 1, f"cortador gerou {o.frases.qsize()} frase")

if "--claude" in sys.argv:
    t = time.time()
    r = assistente.Cerebro().perguntar("Quanto é doze vezes doze?")
    conferir("144" in r or "quarenta e quatro" in r.lower(), f"agente respondeu em {time.time() - t:.1f} s: {r}")

print(falhas, "falha(s)")
sys.exit(1 if falhas else 0)
