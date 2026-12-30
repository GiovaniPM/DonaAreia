"""Aprende com os pedidos para acertar mais. Fica tudo em aprendizado.json, neste computador.
Guarda apenas comandos locais; perguntas feitas ao Claude e textos ditados não são guardados."""
import difflib
import json
import os
import re
import threading
import time

import comandos
from comandos import normalizar

ARQUIVO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aprendizado.json")
PARECIDO = 0.85       # quanto um pedido tem de se parecer com um conhecido para ser corrigido
JANELA = 40           # segundos para uma repetição contar como correção do que falhou
VEZES = 2             # repetições para aprender sozinha

ENSINAR = [r"\s*quando eu (?:disser|falar|pedir|digo|falo)[\s,]+(?P<dito>.+?)[\s,]+(?:fa[cç]a|faz|é para|é pra|entenda|quero dizer)[\s,:]+(?P<certo>.+?)\W*$",
           r"\s*(?:aprenda|memorize)(?: que)?[\s,:]+(?P<dito>.+?)[\s,]+(?:significa|quer dizer|é o mesmo que)[\s,:]+(?P<certo>.+?)\W*$"]
CORRIGIR = (r"\s*(?:não,? )?(?:não era isso|não é isso|errado|você errou|entendeu errado)?[\s,.]*"
            r"(?:eu quis dizer|eu disse|eu falei|o certo é|era para|era pra)[\s,:]+(?P<certo>.+?)\W*$")


def executavel(pedido):
    """É um comando que o próprio computador resolve? Só esses podem ser aprendidos."""
    local = comandos.responder_local(pedido)
    return bool(local) and not (local[1] and local[1][0] in ("sair", "pausar"))


VERBO = r"^(abra|abrir|abre|inicie|iniciar|inicia|execute|executar|executa|toque|tocar|toca)( o| a| os| as)? "


def mesmo_pedido(a, b):
    """O que falhou soa como o que deu certo? Com o mesmo tipo de verbo, compara só o nome."""
    if re.match(VERBO, a) and re.match(VERBO, b):
        a, b = re.sub(VERBO, "", a), re.sub(VERBO, "", b)
    a, b = a.replace(" ", ""), b.replace(" ", "")
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.6


class Aprendizado:
    def __init__(self, arquivo=ARQUIVO):
        self.arquivo = arquivo
        self.trava = threading.Lock()
        self.ensinados, self.candidatos, self.usos = {}, {}, {}
        self.falha = None          # (pedido, quando)
        self.ultimo = None         # último pedido ouvido, para "eu quis dizer"
        self.novo = None           # última coisa aprendida, para "esqueça isso"
        try:
            with open(arquivo, encoding="utf-8") as f:
                d = json.load(f)
            self.ensinados, self.candidatos, self.usos = d["ensinados"], d["candidatos"], d["usos"]
        except (OSError, ValueError, KeyError):
            pass

    def salvar(self):
        temporario = self.arquivo + ".tmp"
        with open(temporario, "w", encoding="utf-8") as f:
            json.dump({"ensinados": self.ensinados, "candidatos": self.candidatos, "usos": self.usos},
                      f, ensure_ascii=False, indent=1)
        os.replace(temporario, self.arquivo)

    @staticmethod
    def _proximo(texto, opcoes):
        achado = difflib.get_close_matches(texto, list(opcoes), 1, PARECIDO)
        return achado[0] if achado else None

    def corrigir(self, pedido):
        """Devolve o pedido como ele deve ser entendido."""
        t = normalizar(pedido)
        with self.trava:
            if t in self.ensinados:
                return self.ensinados[t]
            local = comandos.responder_local(pedido)
            if local:
                # nome de artista ou aplicativo ouvido um pouco diferente de um que já deu certo
                acao = local[1]
                if acao and (acao[0] == "app" or acao[:2][-1] == "escolher") and t not in self.usos:
                    mesmos = [k for k, v in self.usos.items() if k.split()[:1] == t.split()[:1] and v[1] >= VEZES]
                    k = self._proximo(t, mesmos)
                    if k:
                        return self.usos[k][0]
                return pedido
            if re.search(r"\d", t):        # "5 minutos" e "15 minutos" se parecem demais
                return pedido
            k = self._proximo(t, self.ensinados)
            if k:
                return self.ensinados[k]
            k = self._proximo(t, [k for k in self.usos if not re.search(r"\d", k)])
            return self.usos[k][0] if k else pedido

    def observar(self, pedido, deu_certo):
        """Chamada depois de cada pedido atendido."""
        t = normalizar(pedido)
        if not t:
            return
        with self.trava:
            self.ultimo = pedido
            if not deu_certo:
                # só pedidos curtos: uma pergunta longa não é um comando mal ouvido
                self.falha = (pedido, time.time()) if len(t.split()) <= 7 else None
                return
            if not executavel(pedido):
                return
            vezes = self.usos.get(t, [pedido, 0])[1]
            self.usos[t] = [pedido, vezes + 1]
            if self.falha and time.time() - self.falha[1] < JANELA:
                antes = normalizar(self.falha[0])
                if antes != t and mesmo_pedido(antes, t):
                    certo, n = self.candidatos.get(antes, [pedido, 0])
                    n = n + 1 if normalizar(certo) == t else 1
                    if n >= VEZES:
                        self.ensinados[antes] = pedido
                        self.candidatos.pop(antes, None)
                        self.novo = antes
                    else:
                        self.candidatos[antes] = [pedido, n]
            self.falha = None
            self.salvar()

    def ensinar(self, dito, certo):
        if not executavel(certo):
            return f"Só consigo aprender comandos que eu mesma faço, e {certo} não é um deles."
        with self.trava:
            self.ensinados[normalizar(dito)] = certo
            self.novo = normalizar(dito)
            self.salvar()
        return f"Anotado. Quando você disser {dito}, eu vou fazer: {certo}."

    def conversa(self, pedido):
        """Pedidos sobre o próprio aprendizado. Devolve (fala, comando a executar) ou None."""
        t = normalizar(pedido)
        for padrao in ENSINAR:
            m = re.match(padrao, pedido, re.I)
            if m:
                return self.ensinar(m.group("dito"), m.group("certo")), None
        if re.fullmatch(r"(o que|quais coisas) voce (ja )?aprendeu", t):
            if not self.ensinados:
                return "Ainda não aprendi nenhum jeito novo de pedir.", None
            exemplos = "; ".join(f"{k} é {v}" for k, v in list(self.ensinados.items())[-3:])
            return f"Aprendi {len(self.ensinados)}. Os mais recentes: {exemplos}.", None
        if re.fullmatch(r"(esqueca|apague) (tudo( (o )?que voce aprendeu)?|o que voce aprendeu)", t):
            with self.trava:
                self.ensinados, self.candidatos, self.usos, self.novo = {}, {}, {}, None
                self.salvar()
            return "Pronto, esqueci tudo o que tinha aprendido.", None
        if re.fullmatch(r"(esqueca|desaprenda) (isso|o ultimo)", t):
            with self.trava:
                if not self.novo or self.ensinados.pop(self.novo, None) is None:
                    return "Não tenho nada recente para esquecer.", None
                self.novo = None
                self.salvar()
            return "Esqueci.", None
        m = re.match(CORRIGIR, pedido, re.I)
        if m and self.ultimo:
            certo = m.group("certo")
            if not executavel(certo):
                return None
            anterior = self.ultimo
            if normalizar(anterior) != normalizar(certo):
                self.ensinar(anterior, certo)
            return "Entendi, vou lembrar.", certo
        if re.fullmatch(r"(nao era isso|nao e isso|entendeu errado|voce errou|errado)", t):
            return "Desculpe. Diga: eu quis dizer, e o pedido certo, que eu aprendo.", None
        return None
