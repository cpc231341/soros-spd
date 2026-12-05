"""Sincronização entre vizinhos por anti-entropia (gossip).

A cada intervalo, o nó escolhe um vizinho ao acaso e faz uma troca em duas
etapas (push-pull):

1. envia ``POST /sync`` com o seu vetor de versões e os últimos contatos;
   o vizinho responde com os eventos que faltam ao nó e o vetor dele;
2. o nó grava o que recebeu e envia ``POST /sync/eventos`` com o que falta
   ao vizinho.

Se o vizinho estiver fora do ar, a troca falha e o nó tenta outro na próxima
rodada. Nenhuma operação do usuário espera por isso: a sincronização roda numa
thread separada.

Na primeira etapa a resposta traz também os instantes em que o vizinho recebeu
o pedido e enviou a resposta, com os quais o nó estima o desvio do seu relógio
(ver ``relogio.py``). Com ``segredo``, os pedidos e as respostas são assinados
(ver ``assinatura.py``).
"""
from __future__ import annotations

import json
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from . import assinatura

TEMPO_LIMITE_S = 5.0


@dataclass
class Resposta:
    dados: dict
    t1: float  # relógio local logo antes de enviar o pedido
    t4: float  # relógio local logo depois de receber a resposta


def postar(url: str, corpo: dict, tempo_limite: float = TEMPO_LIMITE_S, *, segredo: bytes | None = None,
           origem: str = "", contagem: dict | None = None, hora=time.time) -> Resposta:
    """POST em JSON. ``contagem`` acumula os bytes dos corpos enviados e recebidos;
    ``hora`` é o relógio (local, sem correção) que mede t1 e t4."""
    dados = json.dumps(corpo, separators=(",", ":")).encode()
    cabecalhos = {"Content-Type": "application/json"}
    ass = ""
    if segredo:
        nonce = assinatura.novo_nonce()
        ass = assinatura.assinar_pedido(segredo, origem, nonce, urllib.parse.urlsplit(url).path, dados)
        cabecalhos.update({assinatura.CAB_ORIGEM: origem, assinatura.CAB_NONCE: nonce,
                           assinatura.CAB_ASSINATURA: ass})
    req = urllib.request.Request(url, data=dados, method="POST", headers=cabecalhos)
    if contagem is not None:
        contagem["enviados"] += len(dados)
    t1 = hora()
    with urllib.request.urlopen(req, timeout=tempo_limite) as resp:
        bruto = resp.read()
        t4 = hora()
        recebida = resp.headers.get(assinatura.CAB_ASSINATURA, "")
    if contagem is not None:
        contagem["recebidos"] += len(bruto)
    if segredo and not assinatura.iguais(recebida, assinatura.assinar_resposta(segredo, ass, bruto)):
        raise ValueError("assinatura da resposta inválida")
    return Resposta(json.loads(bruto or b"{}"), t1, t4)


class Sincronizador:
    def __init__(self, no, intervalo_s: float = 2.0, segredo: bytes | None = None):
        self.no = no
        self.intervalo = intervalo_s
        self.segredo = segredo
        self.vizinhos = list(no.u.vizinhos)
        self.situacao = {v: {"ultimo_ok": None, "ultima_falha": None, "erro": None} for v in self.vizinhos}
        self.metricas = {"trocas_ok": 0, "trocas_falhas": 0, "eventos_recebidos": 0,
                         "eventos_enviados": 0, "bytes": 0, "bytes_enviados": 0, "bytes_recebidos": 0}
        self._trava = threading.Lock()  # as trocas rodam na thread do laço e nas requisições de /api/sincronizar
        self._parar = threading.Event()
        self._thread = threading.Thread(target=self._laco, name=f"sync-{no.u.id}", daemon=True)
        self._rng = random.Random(no.u.id)

    def iniciar(self) -> None:
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()

    def _laco(self) -> None:
        while not self._parar.wait(self.intervalo * self._rng.uniform(0.6, 1.4)):
            self.no.diario.marcar_contato(self.no.u.id)
            if self.vizinhos:
                self.trocar(self._rng.choice(self.vizinhos))

    def trocar(self, vizinho: str) -> bool:
        """Uma rodada de anti-entropia com ``vizinho``. Devolve True se deu certo."""
        diario = self.no.diario
        url = self.no.rede.unidade(vizinho).url
        contagem = {"enviados": 0, "recebidos": 0}
        opcoes = {"segredo": self.segredo, "origem": self.no.u.id, "contagem": contagem,
                  "hora": self.no.relogio.local}
        try:
            r = postar(f"{url}/sync", {"de": self.no.u.id, "vetor": diario.vetor(),
                                       "contatos": diario.contatos()}, **opcoes)
            resposta = r.dados
            rel = resposta.get("relogio")
            if rel:  # vizinho de versão antiga não informa a hora
                self.no.relogio.observar(vizinho, r.t1, rel["t2"], rel["t3"], r.t4,
                                         rel.get("estrato"), rel.get("correcao"))
            novos = diario.incorporar(resposta.get("eventos", []))
            diario.juntar_contatos(resposta.get("contatos", {}))
            faltam = diario.desde(resposta.get("vetor", {}))
            if faltam:
                postar(f"{url}/sync/eventos", {"de": self.no.u.id, "eventos": faltam,
                                                "contatos": diario.contatos()}, **opcoes)
            with self._trava:
                self.metricas["trocas_ok"] += 1
                self.metricas["eventos_recebidos"] += len(novos)
                self.metricas["eventos_enviados"] += len(faltam)
                self.situacao[vizinho].update({"ultimo_ok": time.time(), "erro": None})
            return True
        except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
            with self._trava:
                self.metricas["trocas_falhas"] += 1
                self.situacao[vizinho].update({"ultima_falha": time.time(), "erro": str(getattr(e, "reason", e))})
            return False
        finally:
            # Os bytes contam também nas trocas que falharam no meio: a rede foi usada do mesmo jeito.
            with self._trava:
                self.metricas["bytes_enviados"] += contagem["enviados"]
                self.metricas["bytes_recebidos"] += contagem["recebidos"]
                self.metricas["bytes"] += contagem["enviados"] + contagem["recebidos"]

    def estado(self) -> dict:
        agora = time.time()
        with self._trava:
            metricas = dict(self.metricas)
            vizinhos = [{"id": v, "nome": self.no.rede.unidade(v).nome,
                         "ultimo_ok_ha_s": None if s["ultimo_ok"] is None else round(agora - s["ultimo_ok"], 1),
                         "erro": s["erro"]} for v, s in self.situacao.items()]
        return {"intervalo_s": self.intervalo, "metricas": metricas, "vizinhos": vizinhos,
                "autenticada": self.segredo is not None, "relogio": self.no.relogio.estado()}

    def vizinho_suspeito(self, uid: str, *, janela_s: float = 30.0) -> bool:
        """Se a última troca com ``uid`` falhou há menos de ``janela_s`` e não houve sucesso depois."""
        with self._trava:
            estado = dict(self.situacao.get(uid) or {}) or None
        if estado is None:
            return False

        ultima_falha = estado["ultima_falha"]
        ultimo_ok = estado["ultimo_ok"]

        if ultima_falha is None:
            return False

        idade_falha = time.time() - ultima_falha

        return (
            0 <= idade_falha <= janela_s
            and (ultimo_ok is None or ultima_falha > ultimo_ok)
        )
