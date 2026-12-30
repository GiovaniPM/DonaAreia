"""Palavra de ativação e pedidos resolvidos no próprio computador, sem chamar o Claude."""
import datetime
import difflib
import os
import re
import unicodedata

DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
         "outubro", "novembro", "dezembro"]
NUMEROS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7,
           "oito": 8, "nove": 9, "dez": 10, "quinze": 15, "vinte": 20, "trinta": 30, "quarenta": 40,
           "cinquenta": 50, "sessenta": 60}

# Atalhos próprios. Os demais aplicativos vêm do Menu Iniciar (aplicativos.py).
PROGRAMAS = {
    "batalha naval": os.path.join(os.path.dirname(__file__), "..", "BatalhaNavalDelphi", "BatalhaNaval.exe"),
}

# "Dona Areia" e as formas como o reconhecedor costuma escrever
ATIVACAO = re.compile(r"\b(dona|don a|donna|dona a)\s*(areia|area|arreia|aria|areia)\b|\bdonareia\b")


def normalizar(texto):
    t = unicodedata.normalize("NFD", texto.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t)).strip()


def separar_ativacao(texto):
    """Devolve (chamou, pedido). O pedido é o texto original depois do nome."""
    palavras = texto.split()
    for fim in range(1, len(palavras) + 1):
        if ATIVACAO.search(normalizar(" ".join(palavras[:fim]))):
            return True, " ".join(palavras[fim:]).strip(" ,.!?:;-")
    # tropeços pequenos no começo da frase: "Do Nareia", "Tona Areia", "Dona Aréias"
    for n in (2, 1):
        inicio = normalizar(" ".join(palavras[:n])).replace(" ", "")
        parecido = difflib.SequenceMatcher(None, inicio, "donaareia").ratio() >= 0.8
        # tem de começar como "dona" e terminar como "areia", senão "Dona Maria" chamaria
        if parecido and inicio.startswith(("do", "to")) and inicio.endswith(("reia", "reias")):
            return True, " ".join(palavras[n:]).strip(" ,.!?:;-")
    return False, texto.strip()


# o que pode vir depois do verbo para continuar falando da música
ALVO = r"( (a|essa|o|de))?( (musica|faixa|som|spotify))?( no spotify)?"


def responder_musica(pedido, t):
    """Comandos do Spotify e de volume. t é o pedido já normalizado."""
    def spotify(acao, busca=""):
        return None, ("spotify", acao, busca)

    if re.fullmatch(r"(abra|abrir|abre)( o)? spotify", t):
        return spotify("abrir")
    if re.fullmatch(r"(toque|tocar|toca|continue|continuar|continua|retome|retomar|solte)" + ALVO + r"|play", t):
        return spotify("tocar")
    if re.fullmatch(r"(pause|pausar|pausa|pare|parar)" + ALVO, t):
        return spotify("pausar")
    if re.fullmatch(r"(proxima|pule|pular|pula|passe|passa|avance)" + ALVO, t):
        return spotify("proxima")
    if re.fullmatch(r"(musica|faixa) anterior|(volte|voltar|volta)( para)?( a)? (musica|faixa)( anterior)?", t):
        return spotify("anterior")
    if re.fullmatch(r"(que|qual)( e)?( a| essa)? musica( e essa| esta tocando| e)?( agora)?|o que esta tocando( agora)?", t):
        return spotify("qual")
    # busca: usa o texto original, para não perder os acentos
    m = re.match(r"\s*(?:procure|procurar|busque|buscar|pesquise)\s+(.+?)\s+no spotify\W*$", pedido, re.I)
    if m:
        return spotify("buscar", m.group(1))
    # "toque Beatles": procura e já toca
    if not re.search(r"\b(alarme|timer|cronometro|lembrete)\b", t):
        m = re.match(r"\s*(?:toque|tocar|toca|coloque|coloca|bota|bote|ponha|põe)\s+"
                     r"(?:(?:a música|a banda|o álbum|o disco|a playlist|músicas?)\s+(?:d[eoa]s?\s+)?)?"
                     r"(?:(?:os|as|o|a)\s+)?(.+?)(?:\s+(?:no spotify|para tocar|pra tocar))?\W*$", pedido, re.I)
        if m:
            return spotify("escolher", m.group(1))
    m = re.fullmatch(r"(aumente|aumentar|aumenta|suba|abaixe|abaixar|abaixa|abaixo|diminua|diminuir|diminui|baixe|baixa|baixar|baixo)( o)? (volume|som)", t)
    if m:
        subir = m.group(1) in ("aumente", "aumentar", "aumenta", "suba")
        return ("Mais alto." if subir else "Mais baixo."), ("volume", subir)
    return None


SEM_NOME = {"o", "a", "os", "as", "um", "uma", "este", "esta", "esse", "essa", "isso", "isto", "aquele", "aquela"}
NAO_ENTENDI = "Não entendi o que abrir. Diga o nome do aplicativo."


def fechado(pedido):
    """Comando curto que não tem continuação: dá para executar na primeira pausa."""
    local = responder_local(pedido)
    if local is None or local[0] == NAO_ENTENDI:
        return False
    acao = local[1]
    if acao is None:                                   # horas e data
        return True
    if acao[0] == "volume":
        return True
    if acao[0] == "spotify":
        if acao[1] == "pausar":
            return normalizar(pedido) not in ("pare", "parar")     # pode virar "pare de ouvir"
        return acao[1] in ("proxima", "anterior", "qual")
    return False


def responder_local(pedido, agora=None):
    """Devolve (fala, ação) ou None quando o pedido deve ir para o Claude.
    ação: None, ("abrir", caminho), ("lembrete", segundos, assunto), ("pausar",), ("sair",),
    ("spotify", ação, busca), ("volume", subir) ou ("app", nome). Nas do Spotify a fala vem depois de executar."""
    t = normalizar(pedido)
    agora = agora or datetime.datetime.now()
    if re.fullmatch(r"(que horas sao|que hora e|me diga as horas|horas)( agora)?", t):
        return f"Agora são {agora.hour} horas e {agora.minute} minutos.", None
    if re.fullmatch(r"(que dia e hoje|que dia e|qual a data( de hoje)?|data de hoje)", t):
        return f"Hoje é {DIAS[agora.weekday()]}, {agora.day} de {MESES[agora.month - 1]} de {agora.year}.", None
    musical = responder_musica(pedido, t)
    if musical:
        return musical
    # usa o texto original, para dizer o nome do aplicativo com os acentos
    m = re.match(r"\s*(?:abra|abrir|abre|inicie|iniciar|inicia|execute|executar|executa)\s+"
                 r"(?:(?:o|a|os|as)\s+)?(?:(?:aplicativo|programa|app|jogo)\s+(?:(?:do|da|de)\s+)?)?(.+?)\W*$", pedido, re.I)
    if m:
        nome = normalizar(m.group(1))
        if nome in SEM_NOME:                        # frase cortada: "abra o"
            return NAO_ENTENDI, None
        if nome in PROGRAMAS:
            return f"Abrindo {m.group(1)}.", ("abrir", PROGRAMAS[nome])
        return None, ("app", m.group(1))
    m = re.search(r"(me lembre|me avise|lembrete|timer|cronometro).*?\b(\d+|" + "|".join(NUMEROS) +
                  r") (segundos?|minutos?|horas?)\b(.*)", t)
    if m:
        n = int(m.group(2)) if m.group(2).isdigit() else NUMEROS[m.group(2)]
        unidade = m.group(3)
        seg = n * (1 if unidade.startswith("segundo") else 60 if unidade.startswith("minuto") else 3600)
        assunto = re.sub(r"^ ?(de|para|que) ", "", m.group(4)).strip()
        return f"Combinado. Aviso em {n} {unidade}.", ("lembrete", seg, assunto)
    if re.fullmatch(r"(pare de ouvir|va dormir|pode dormir|silencio)", t):
        return "Vou cochilar. Clique em mim para me acordar.", ("pausar",)
    if re.fullmatch(r"(encerrar|pode encerrar|desligar|tchau|ate logo)", t):
        return "Até logo, meu bem.", ("sair",)
    return None
