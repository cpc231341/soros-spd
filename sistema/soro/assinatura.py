"""Autenticação da sincronização entre nós (HMAC-SHA256 com segredo compartilhado).

Sem isso, qualquer máquina que alcance a porta de um nó poderia ler todo o diário
(casos, hashes de senha) pelo ``/sync`` e gravar eventos falsos pelo
``/sync/eventos`` (por exemplo, uma conta de gestão). Com o segredo configurado:

* o pedido leva ``X-Soro-Origem``, ``X-Soro-Nonce`` e ``X-Soro-Assinatura``, que é
  o HMAC de (origem, nonce, caminho, corpo); o nó recusa assinatura errada e nonce
  repetido (reenvio de um pedido capturado);
* a resposta leva ``X-Soro-Assinatura`` com o HMAC de (assinatura do pedido, corpo),
  o que amarra a resposta àquele pedido e impede um intermediário de inventar eventos.

O segredo vem da variável de ambiente ``SORO_SEGREDO_REDE`` (``python -m soro rede``
gera um aleatório para os nós que sobe). Não há prazo de validade por horário de
propósito: os relógios das máquinas diferem, e é justamente a troca de ``/sync`` que
os acerta (ver ``relogio.py``).

Limite: isto garante quem fala, não sigilo. Entre máquinas diferentes, o tráfego
continua em HTTP puro; use VPN ou TLS na frente do nó para esconder o conteúdo.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
from collections import OrderedDict

VARIAVEL = "SORO_SEGREDO_REDE"
CAB_ORIGEM = "X-Soro-Origem"
CAB_NONCE = "X-Soro-Nonce"
CAB_ASSINATURA = "X-Soro-Assinatura"


def segredo_da_rede() -> bytes | None:
    valor = os.environ.get(VARIAVEL, "")
    return valor.encode() if valor else None


def novo_nonce() -> str:
    return secrets.token_hex(16)


def assinar_pedido(segredo: bytes, origem: str, nonce: str, caminho: str, corpo: bytes) -> str:
    msg = b"\x1f".join([b"pedido", origem.encode(), nonce.encode(), caminho.encode(), corpo])
    return hmac.new(segredo, msg, hashlib.sha256).hexdigest()


def assinar_resposta(segredo: bytes, assinatura_pedido: str, corpo: bytes) -> str:
    msg = b"\x1f".join([b"resposta", assinatura_pedido.encode(), corpo])
    return hmac.new(segredo, msg, hashlib.sha256).hexdigest()


def iguais(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


class Nonces:
    """Nonces vistos recentemente (tamanho fixo, os mais antigos saem primeiro)."""

    def __init__(self, capacidade: int = 20_000):
        self._vistos: OrderedDict[str, None] = OrderedDict()
        self._capacidade = capacidade
        self._trava = threading.Lock()

    def novo(self, nonce: str) -> bool:
        """True na primeira vez que o nonce aparece."""
        with self._trava:
            if nonce in self._vistos:
                return False
            self._vistos[nonce] = None
            if len(self._vistos) > self._capacidade:
                self._vistos.popitem(last=False)
            return True
