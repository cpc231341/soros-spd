"""Relógio da rede: estima o desvio do relógio local em relação à secretaria.

Cada máquina tem o seu relógio, e eles não batem. Regras como "validade", "data
futura" e "vigência de alerta" dependem do dia de hoje; se cada nó usar o relógio
da própria máquina, dois nós podem discordar do mesmo lote (vencido num, válido
noutro). Aqui cada nó estima quanto o seu relógio está adiantado ou atrasado em
relação a uma referência (a secretaria estadual) e soma essa correção ao relógio
local. A estimativa usa o próprio ``POST /sync``, no estilo de Cristian e do NTP:

    t1  o nó envia o pedido            (relógio do nó)
    t2  o vizinho recebe o pedido      (relógio do vizinho)
    t3  o vizinho envia a resposta     (relógio do vizinho)
    t4  o nó recebe a resposta         (relógio do nó)

    desvio do vizinho em relação ao nó = ((t2 - t1) + (t3 - t4)) / 2
    tempo de ida e volta na rede       = (t4 - t1) - (t3 - t2)

O erro da estimativa nunca passa da metade do tempo de ida e volta; por isso,
entre as últimas amostras de cada vizinho vale a de menor atraso (o filtro do
NTP). O vizinho informa também a sua própria correção em relação à referência,
então o desvio se propaga pela árvore: o nó da referência tem estrato 0, o que
aprende com ele tem estrato 1, e assim por diante. Um nó só aceita amostras de
estrato menor que o seu, para que a correção não volte a si mesma.

Limite: sem contato com nenhum nó de estrato menor, o nó segue usando a última
correção que calculou (o relógio da máquina vai se afastando devagar).
"""
from __future__ import annotations

import threading
import time
from collections import deque


class Relogio:
    JANELA = 8  # amostras guardadas por vizinho

    def __init__(self, referencia: bool = False, fonte=time.time):
        self._fonte = fonte
        self.referencia = referencia
        self._correcao = 0.0
        self._estrato: int | None = 0 if referencia else None
        self._atraso: float | None = 0.0 if referencia else None
        self._amostras: dict[str, deque] = {}
        self._trava = threading.Lock()

    # --- leitura ------------------------------------------------------------
    def local(self) -> float:
        """Relógio da máquina, sem correção."""
        return self._fonte()

    def agora(self) -> float:
        """Hora da rede: relógio da máquina mais a correção estimada."""
        return self._fonte() + self._correcao

    @property
    def correcao(self) -> float:
        return self._correcao

    @property
    def estrato(self) -> int | None:
        return self._estrato

    def estado(self) -> dict:
        return {"referencia": self.referencia, "estrato": self._estrato,
                "correcao_s": round(self._correcao, 4),
                "erro_max_s": None if self._atraso is None else round(self._atraso / 2, 4)}

    # --- estimativa ---------------------------------------------------------
    def observar(self, vizinho: str, t1: float, t2: float, t3: float, t4: float,
                 estrato_vizinho: int | None, correcao_vizinho: float | None) -> None:
        """Registra uma troca com ``vizinho`` e reavalia a correção."""
        if self.referencia or estrato_vizinho is None or correcao_vizinho is None:
            return  # a referência não se corrige; vizinho sem hora confiável não serve
        desvio = ((t2 - t1) + (t3 - t4)) / 2
        atraso = max(0.0, (t4 - t1) - (t3 - t2))
        amostra = (atraso, desvio + correcao_vizinho, int(estrato_vizinho))
        with self._trava:
            if self._estrato is not None and amostra[2] >= self._estrato:
                return  # vizinho de estrato igual ou maior pode ter aprendido a hora conosco
            fila = self._amostras.setdefault(vizinho, deque(maxlen=self.JANELA))
            fila.append(amostra)
            candidatas = [a for f in self._amostras.values() for a in f]
            melhor_estrato = min(a[2] for a in candidatas)
            atraso, correcao, _ = min((a for a in candidatas if a[2] == melhor_estrato), key=lambda a: a[0])
            self._correcao, self._atraso, self._estrato = correcao, atraso, melhor_estrato + 1
