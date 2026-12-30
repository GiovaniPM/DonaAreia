"""Modo digitação: escreve o que foi falado na janela que está em uso.
Nunca aperta Enter sozinho; "nova linha" usa Shift+Enter."""
import ctypes
import re
from ctypes import wintypes

from comandos import normalizar

LIGAR = re.compile(r"((ativar?|ative|iniciar?|inicie|inicia|comecar|comece|entrar?|entre)( no| o| a)? )?"
                   r"modo( de)? (digitacao|ditado)|(ativar?|ative|iniciar?|inicie|comecar|comece)( o| a)? (digitacao|ditado)"
                   r"|(comece|comecar) a digitar|(digite|escreva) o que eu (falar|disser)|digitar|digite")
DESLIGAR = re.compile(r"(parar?|pare|encerrar?|encerre|sair|saia|desativar?|desative|desligar?|desligue|fim|terminar?|termine)"
                      r"( de| do| da| o| a)?( modo)?( de)? (digitacao|digitar|ditado)")
APAGAR = {"apagar isso", "apaga isso", "apague isso"}
FALADOS = [(r"\s*[,.]?\s*\bnovo par[aá]grafo\b[,.]?\s*", "\n\n"), (r"\s*[,.]?\s*\b(?:nova|pr[oó]xima) linha\b[,.]?\s*", "\n"),
           (r"\s*[,.]?\s*\bponto de interroga[cç][aã]o\b[,.?]?", "?"), (r"\s*[,.]?\s*\bponto de exclama[cç][aã]o\b[,.!]?", "!"),
           (r"\s*[,.]?\s*\bponto e v[ií]rgula\b[,.;]?", ";"), (r"\s*[,.]?\s*\bdois pontos\b[,.:]?", ":"),
           (r"\s*[,.]?\s*\bponto final\b[,.]?", "."), (r"\s*[,.]?\s*\bv[ií]rgula\b[,.]?", ",")]


def quer_ligar(pedido):
    return bool(LIGAR.fullmatch(normalizar(pedido)))


def quer_desligar(pedido):
    return bool(DESLIGAR.fullmatch(normalizar(pedido)))


def preparar(texto):
    """Troca a pontuação falada pelos sinais."""
    texto = re.sub(r"\s+", " ", texto).strip()
    # o Whisper às vezes já escreve o "ponto" e sobra a palavra "final"
    texto = re.sub(r"[.,]\s*final\.?$", ".", texto, flags=re.I)
    for padrao, sinal in FALADOS:
        texto = re.sub(padrao, lambda _: sinal, texto, flags=re.I)
    return texto


# ---------- teclado ----------

class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):       # só para a união ter o tamanho que o Windows espera
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _Uniao(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _Uniao)]


SOLTA, UNICODE = 0x0002, 0x0004
SHIFT, ENTER, APAGA = 0x10, 0x0D, 0x08


def _enviar(*teclas):
    """teclas: (código virtual, unidade unicode, opções)."""
    lote = (INPUT * len(teclas))(*[INPUT(type=1, ki=KEYBDINPUT(vk, sc, f, 0, 0)) for vk, sc, f in teclas])
    ctypes.windll.user32.SendInput(len(lote), lote, ctypes.sizeof(INPUT))


def janela_em_uso():
    return ctypes.windll.user32.GetForegroundWindow()


def digitar(texto):
    for c in texto:
        if c == "\n":
            _enviar((SHIFT, 0, 0), (ENTER, 0, 0), (ENTER, 0, SOLTA), (SHIFT, 0, SOLTA))
            continue
        dados = c.encode("utf-16-le")
        for i in range(0, len(dados), 2):
            unidade = int.from_bytes(dados[i:i + 2], "little")
            _enviar((0, unidade, UNICODE), (0, unidade, UNICODE | SOLTA))


def apagar(quantos):
    for _ in range(quantos):
        _enviar((APAGA, 0, 0), (APAGA, 0, SOLTA))
