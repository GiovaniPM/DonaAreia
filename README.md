# Dona Areia

Assistente de voz em português do Brasil para Windows. É uma ampulheta holográfica que fica no canto da tela, ouve o microfone e atende quando chamada: "Dona Areia, que horas são?".

## O que ela faz

- Responde horas e data e cria lembretes.
- Abre aplicativos do Menu Iniciar.
- Controla o Spotify e o volume do Windows.
- Escreve o que você dita na janela em uso (modo digitação).
- Aprende jeitos novos de pedir comandos que ela mesma executa.
- Responde perguntas pelo Claude, consultando arquivos e a web, sem alterar nada.
- Para de falar quando você a interrompe.

## Como funciona

```mermaid
flowchart TD
    M[Microfone] --> C[Cancelador de eco e corte de frases]
    C --> W[Whisper no próprio computador]
    W --> A{Chamou pelo nome?}
    A -- não --> D[Descarta]
    A -- sim --> L{Comando local?}
    L -- sim --> E[Executa no Windows]
    L -- não --> CL[Claude Code, agente dona-areia]
    E --> V[Voz e holograma]
    CL --> V
```

O nome é dispensado quando você clica na ampulheta, a interrompe ou usa o modo digitação.

1. **Escuta.** O áudio é processado em blocos de 30 ms. A frase começa pelo volume, é confirmada pelo detector de voz Silero e termina após cerca de 0,7 s de silêncio.
2. **Transcrição.** O Whisper `large-v3-turbo` roda na placa NVIDIA. Se a placa falhar, entra o modelo `small` no processador.
3. **Decisão.** Os comandos conhecidos são resolvidos localmente. O restante vai para um processo do Claude Code que fica aberto (modelo Haiku), só com as ferramentas `Read`, `Glob`, `Grep` e `WebSearch`.
4. **Resposta.** A fala é gerada frase por frase com a voz neural `pt-BR-FranciscaNeural`. Sem internet, usa a voz do Windows.
5. **Interrupção.** Ela compara o que ouve com o que está dizendo e cancela o eco do próprio áudio, para não se confundir com a própria voz.

## Tecnologias

| Uso | O que foi utilizado |
|---|---|
| Linguagem | Python 3.13 e PowerShell |
| Reconhecimento de fala | faster-whisper (CTranslate2) e Silero VAD |
| Aceleração | NVIDIA cuBLAS e cuDNN |
| Áudio | sounddevice, NumPy e PyAV |
| Voz | edge-tts, com a voz do Windows como reserva |
| Janela e animação | Tkinter, Pillow, NumPy e API do Windows (`ctypes`) |
| Perguntas | Claude Code (`claude -p` com `stream-json`) |
| Desenvolvimento | Claude Code; [PROMPT.md](PROMPT.md) descreve como recriar o projeto |

As versões estão em [requirements.txt](requirements.txt).

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `assistente.py` | Programa principal: microfone, frases, tarefas e conversa com o Claude |
| `comandos.py` | Palavra de ativação e comandos locais |
| `aplicativos.py` | Abertura de aplicativos |
| `spotify.py`, `tocar.ps1` | Controle do Spotify |
| `ditado.py` | Modo digitação |
| `aprendizado.py` | Comandos ensinados e correções |
| `eco.py`, `cancelador.py` | Interrupção e cancelamento de eco |
| `voz.py`, `voz.ps1` | Voz neural e voz de reserva |
| `holograma.py` | Janela e animação |
| `calibrar.py` | Teste de reconhecimento com a sua voz |
| `testes.py`, `testar_*.py` | Testes |
| `iniciar.cmd`, `iniciar-com-windows.ps1` | Abrir e iniciar junto com o Windows |

## Instalação

Requisitos: Windows, Python 3.13 e, para as perguntas, o Claude Code. A placa NVIDIA é opcional. Os pacotes e o modelo somam alguns gigabytes.

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

O programa não baixa o modelo sozinho. Com placa NVIDIA:

```powershell
.venv\Scripts\python.exe -c "from faster_whisper.utils import download_model; download_model('large-v3-turbo', cache_dir='modelos')"
```

O modelo `small` é a reserva no processador, e o único necessário sem placa NVIDIA:

```powershell
.venv\Scripts\python.exe -c "from faster_whisper.utils import download_model; download_model('small', cache_dir='modelos')"
```

As perguntas usam um agente em `~/.claude/agents/dona-areia.md`, que define a personalidade e **não faz parte deste repositório**.

Ajuste também `SAIDA` em `voz.py`, que aponta para a saída de áudio do computador original.

## Uso

```powershell
.\iniciar.cmd
```

Diga "Dona Areia, ..." ou clique nela e fale. Os comandos, os gestos do mouse e o modo digitação estão no [LEIAME.md](LEIAME.md).

## Privacidade

- O áudio é transcrito no computador e não é gravado.
- Os pedidos não resolvidos localmente vão para a Anthropic. O agente pode **ler todo o computador**, inclusive arquivos com senhas; para limitar, remova o `--add-dir` em `assistente.py`.
- O texto de tudo que ela fala vai para a Microsoft, que gera a voz. O `edge-tts` é um serviço não oficial.
- No modo digitação, tudo que o microfone ouvir é escrito na janela em uso.

## Testes

```powershell
.venv\Scripts\python.exe testes.py
```

Com `--claude`, o teste faz uma pergunta real ao agente.
