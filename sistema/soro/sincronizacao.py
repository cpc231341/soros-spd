"""Sincronização entre vizinhos, com frequência ajustada ao movimento de cada nó.

Cada troca é anti-entropia em duas etapas (push-pull):

1. envia ``POST /sync`` com o seu vetor de versões e os últimos contatos;
   o vizinho responde com os eventos que faltam ao nó e o vetor dele;
2. o nó grava o que recebeu e envia ``POST /sync/eventos`` com o que falta
   ao vizinho.

Quando trocar
-------------

O nó não troca em intervalo fixo. Há três motivos para uma troca:

* mudança: o nó gravou um evento ou recebeu eventos novos de um vizinho.
  Ele espera ``sync_espera_s`` (para juntar gravações seguidas numa troca só)
  e troca com todos os vizinhos. Assim a novidade anda pela rede logo, de
  vizinho em vizinho, e para sozinha quando ninguém tem mais nada novo;
* reenvio: a troca com um vizinho falhou. O nó tenta de novo só com ele,
  esperando o dobro a cada falha, até ``sync_reenvio_max_s``;
* verificação: sem mudança, o nó troca com um vizinho ao acaso de tempos em
  tempos, para pegar o que tenha escapado e atualizar a idade dos dados. Esse
  intervalo começa em ``sync_teto_min_s`` e dobra a cada verificação que não
  traz nada, até o teto do nó.

O teto é calculado para cada nó: o tempo médio entre eventos das últimas 24 h
gravados por ele e pelos vizinhos, limitado entre ``sync_teto_min_s`` e
``sync_teto_max_s``. Um polo com muitos casos verifica com mais frequência que
um posto com poucos.

Nenhuma operação do usuário espera pela sincronização: ela roda numa thread
separada.
"""
from __future__ import annotations

import json
import random
import threading
import time
import urllib.error
import urllib.request

TEMPO_LIMITE_S = 5.0
DIA_S = 86400.0


def postar(url: str, corpo: dict, tempo_limite: float = TEMPO_LIMITE_S) -> dict:
    dados = json.dumps(corpo, separators=(",", ":")).encode()
    req = urllib.request.Request(url, data=dados, method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=tempo_limite) as resp:
        return json.loads(resp.read() or b"{}")


class Sincronizador:
    def __init__(self, no, espera_s: float | None = None):
        self.no = no
        p = no.rede.param
        self.espera = float(espera_s if espera_s is not None else p("sync_espera_s", 2.0))
        self.teto_min = float(p("sync_teto_min_s", 60.0))
        self.teto_max = float(p("sync_teto_max_s", 1800.0))
        self.reenvio_max = float(p("sync_reenvio_max_s", 120.0))
        self.vizinhos = list(no.u.vizinhos)
        self.situacao = {v: {"ultimo_ok": None, "ultima_falha": None, "erro": None} for v in self.vizinhos}
        self.metricas = {"trocas_ok": 0, "trocas_falhas": 0, "eventos_recebidos": 0,
                         "eventos_enviados": 0, "trocas_mudanca": 0, "trocas_reenvio": 0,
                         "trocas_verificacao": 0}
        self.verificacao = self.teto_min   # intervalo atual entre verificações
        self.pendentes: dict[str, int] = {}  # vizinho -> falhas seguidas
        self.proxima: float | None = None
        self._acordar = threading.Event()
        self._parar = threading.Event()
        self._thread = threading.Thread(target=self._laco, name=f"sync-{no.u.id}", daemon=True)
        self._rng = random.Random(no.u.id)
        no.diario.ouvintes.append(self._acordar.set)

    # --- controle -----------------------------------------------------------
    def iniciar(self) -> None:
        self._acordar.set()  # ao subir, troca com todos para pegar o que perdeu fora do ar
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()
        self._acordar.set()

    def teto(self) -> float:
        """Tempo médio entre eventos das últimas 24 h na vizinhança, entre o mínimo e o máximo."""
        n = self.no.diario.contar_desde(time.time() - DIA_S, [self.no.u.id, *self.vizinhos])
        return min(self.teto_max, max(self.teto_min, DIA_S / n if n else self.teto_max))

    def _espera_reenvio(self) -> float | None:
        if not self.pendentes:
            return None
        return min(self.reenvio_max, self.espera * 2 ** max(self.pendentes.values()))

    # --- laço ----------------------------------------------------------------
    def _laco(self) -> None:
        while not self._parar.is_set():
            reenvio = self._espera_reenvio()
            espera = self.verificacao * self._rng.uniform(0.8, 1.2)
            if reenvio is not None:
                espera = min(espera, reenvio)
            self.proxima = time.time() + espera
            mudou = self._acordar.wait(espera)
            if self._parar.is_set():
                return
            if mudou:
                # Junta as gravações que chegam em sequência numa troca só.
                self._parar.wait(self.espera)
                self._acordar.clear()
                motivo, alvos = "mudanca", list(self.vizinhos)
            elif self.pendentes:
                motivo, alvos = "reenvio", list(self.pendentes)
            else:
                motivo, alvos = "verificacao", [self._rng.choice(self.vizinhos)] if self.vizinhos else []
            self.no.diario.marcar_contato(self.no.u.id)
            trouxe = False
            for v in alvos:
                ok, recebidos, enviados = self._trocar(v)
                self.metricas[f"trocas_{motivo}"] += 1
                trouxe = trouxe or recebidos > 0 or enviados > 0
            if motivo == "verificacao":
                # Verificação que achou diferença indica que algo escapou: volta a verificar com frequência.
                self.verificacao = self.teto_min if trouxe else min(self.verificacao * 2, self.teto())
            # Eventos novos recebidos nesta rodada acendem o aviso de mudança pelo diário, e a
            # próxima volta do laço os repassa aos outros vizinhos. Sem novidade, o aviso fica apagado.

    # --- troca ----------------------------------------------------------------
    def trocar(self, vizinho: str) -> bool:
        """Uma troca com ``vizinho`` agora. Devolve True se deu certo."""
        return self._trocar(vizinho)[0]

    def _trocar(self, vizinho: str) -> tuple[bool, int, int]:
        diario = self.no.diario
        url = self.no.rede.unidade(vizinho).url
        try:
            resposta = postar(f"{url}/sync", {"de": self.no.u.id, "vetor": diario.vetor(),
                                              "contatos": diario.contatos()})
            novos = diario.incorporar(resposta.get("eventos", []))
            diario.juntar_contatos(resposta.get("contatos", {}))
            faltam = diario.desde(resposta.get("vetor", {}))
            if faltam:
                postar(f"{url}/sync/eventos", {"de": self.no.u.id, "eventos": faltam,
                                                "contatos": diario.contatos()})
            self.metricas["trocas_ok"] += 1
            self.metricas["eventos_recebidos"] += len(novos)
            self.metricas["eventos_enviados"] += len(faltam)
            self.situacao[vizinho].update({"ultimo_ok": time.time(), "erro": None})
            self.pendentes.pop(vizinho, None)
            return True, len(novos), len(faltam)
        except (urllib.error.URLError, OSError, ValueError) as e:
            self.metricas["trocas_falhas"] += 1
            self.situacao[vizinho].update({"ultima_falha": time.time(), "erro": str(getattr(e, "reason", e))})
            self.pendentes[vizinho] = self.pendentes.get(vizinho, 0) + 1
            return False, 0, 0

    def estado(self) -> dict:
        agora = time.time()
        return {"intervalo_s": round(self.verificacao, 1),  # nome antigo, mantido para o front
                "espera_s": self.espera, "verificacao_s": round(self.verificacao, 1),
                "teto_s": round(self.teto(), 1),
                "proxima_em_s": None if self.proxima is None else round(max(0.0, self.proxima - agora), 1),
                "metricas": dict(self.metricas),
                "vizinhos": [{"id": v, "nome": self.no.rede.unidade(v).nome,
                              "ultimo_ok_ha_s": None if s["ultimo_ok"] is None else round(agora - s["ultimo_ok"], 1),
                              "falhas_seguidas": self.pendentes.get(v, 0),
                              "erro": s["erro"]} for v, s in self.situacao.items()]}
