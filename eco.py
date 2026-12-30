"""Separa a sua fala da voz da própria Dona Areia que volta pelas caixas de som:
o que foi ouvido é comparado com o que ela acabou de dizer."""
import difflib
import time

from comandos import normalizar

# sozinhas, bastam para mandá-la parar
PARAR = {"pare", "para", "chega", "silencio", "cancela", "cancele", "cancelar", "espera", "calada", "stop", "psiu"}


# palavrinhas que o reconhecedor inventa fácil: não contam como fala sua
MIUDAS = {"a", "o", "e", "as", "os", "um", "uma", "de", "do", "da", "no", "na", "em", "que", "se", "ne", "ai", "eh"}


class Eco:
    MEMORIA = 25        # segundos

    def __init__(self):
        self.falas = []     # (quando, palavras)

    def registrar(self, frase):
        agora = time.time()
        self.falas = [f for f in self.falas if agora - f[0] < self.MEMORIA]
        self.falas.append((agora, normalizar(frase).split()))

    def _dela(self):
        agora = time.time()
        return {p for quando, palavras in self.falas if agora - quando < self.MEMORIA for p in palavras}

    def _e_eco(self, palavra, dela):
        # tolera o que o microfone entende um pouco diferente
        return palavra in dela or bool(difflib.get_close_matches(palavra, dela, 1, 0.75))

    def novas(self, texto):
        """Palavras ouvidas que ela não disse."""
        dela = self._dela()
        return [p for p in normalizar(texto).split() if not self._e_eco(p, dela)]

    def e_voce(self, texto):
        """O trecho ouvido tem fala sua, a ponto de interrompê-la?"""
        novas = self.novas(texto)
        if "dona" in novas and "areia" in normalizar(texto).split():
            return True                             # chamou pelo nome
        if any(p in PARAR for p in novas):
            return True
        # pelo menos duas palavras suas, e elas têm de ser metade do trecho: resto de eco mal
        # entendido costuma ser uma frase dela com uma ou outra palavra trocada
        cheias = [p for p in normalizar(texto).split() if p not in MIUDAS]
        minhas = [p for p in novas if p not in MIUDAS]
        return len(minhas) >= 2 and 2 * len(minhas) >= len(cheias)

    def limpar(self, texto):
        """Tira o eco do começo e do fim. Devolve "" se sobrou só a voz dela."""
        # aqui já se sabe que há fala sua: basta haver palavras que ela não disse
        novas = self.novas(texto)
        if len(novas) < 2 and not any(p in PARAR or p == "dona" for p in novas):
            return ""
        dela = self._dela()
        palavras = texto.split()

        def sobra(p):
            n = normalizar(p)
            return n and (n in PARAR or n in ("dona", "areia") or not self._e_eco(n, dela))

        while palavras and not sobra(palavras[0]):
            palavras.pop(0)
        while palavras and not sobra(palavras[-1]):
            palavras.pop()
        return " ".join(palavras)


def so_parar(texto):
    """"pare", "chega", "Dona Areia, silêncio"..."""
    palavras = [p for p in normalizar(texto).split() if p not in ("dona", "areia", "ai", "agora", "por", "favor")]
    return bool(palavras) and len(palavras) <= 2 and all(p in PARAR for p in palavras)
