"""Diário de eventos replicado, gravado em SQLite.

Todo dado do sistema é um evento imutável: uma entrada de lote, uma saída, um
caso, uma remessa. Cada evento nasce em uma unidade (a ``origem``) e recebe um
número de sequência local (``seq``) 1, 2, 3... O conjunto de eventos que um nó
conhece é resumido por um vetor de versões ``{origem: maior seq}``.

Por que isso converge sem conflito:

* eventos nunca mudam depois de criados, então juntar dois diários é fazer a
  união dos conjuntos (comutativa, associativa e idempotente, como um G-Set);
* o estado (estoque, casos, alertas) é calculado a partir do conjunto, por
  somas e contagens que não dependem da ordem dos eventos;
* cada nó só aceita o evento ``seq`` de uma origem depois de ter o ``seq - 1``.
  Assim todo nó guarda, para cada origem, um prefixo contínuo 1..n, e o vetor
  de versões descreve exatamente o que ele tem. Na sincronização basta pedir
  "tudo de A depois do 37", sem listar evento por evento.

O relógio de parede (``quando``) é guardado só para exibição e estatística;
nenhuma regra de junção depende dele.

Vetor de versões, total e resumo ficam em memória e são atualizados a cada
evento gravado (O(1) por evento). O resumo é uma cadeia de hashes por origem:
como cada origem tem um prefixo contínuo e só cresce, o hash de cada uma é
``H(hash anterior + evento)``, e o resumo do nó combina o último elo de cada origem.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path

FUTURO_TOLERADO_S = 5.0

ESQUEMA = """
CREATE TABLE IF NOT EXISTS eventos (
    origem TEXT NOT NULL,
    seq    INTEGER NOT NULL,
    tipo   TEXT NOT NULL,
    chave  TEXT NOT NULL,
    dados  TEXT NOT NULL,
    quando REAL NOT NULL,
    PRIMARY KEY (origem, seq)
);
CREATE INDEX IF NOT EXISTS eventos_tipo ON eventos (tipo);
CREATE INDEX IF NOT EXISTS eventos_chave ON eventos (tipo, chave);
CREATE TABLE IF NOT EXISTS contato (
    unidade TEXT PRIMARY KEY,
    quando  REAL NOT NULL
);
"""


class Diario:
    """Diário de um nó. Seguro para uso por várias threads."""

    def __init__(self, caminho: str | Path, origem: str, relogio=time.time):
        self.origem = origem
        self._relogio = relogio  # hora da rede (ver relogio.py); padrão: relógio da máquina
        self._trava = threading.RLock()
        Path(caminho).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(caminho), check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript(ESQUEMA)
        self.versao = 0  # muda a cada evento novo; serve para invalidar caches
        self.ouvintes: list = []  # funções chamadas quando entra evento novo (a sincronização se inscreve)
        self._vetor: dict[str, int] = {}
        self._cadeia: dict[str, bytes] = {}
        self._total = 0
        self._carregar()

    def _carregar(self) -> None:
        """Lê o banco uma vez, ao abrir, para montar vetor, total e cadeias de hash."""
        for o, s, t, c, d, q in self._db.execute(
                "SELECT origem, seq, tipo, chave, dados, quando FROM eventos ORDER BY origem, seq"):
            self._cadeia[o] = _elo(self._cadeia.get(o, b""), o, s, t, c, d, q)
            self._vetor[o] = s
            self._total += 1

    # --- escrita local ------------------------------------------------------
    def acrescentar(self, tipo: str, chave: str, dados: dict, quando: float | None = None) -> dict:
        """Cria um evento desta unidade. A gravação é confirmada no disco antes de retornar."""
        quando = self._relogio() if quando is None else quando
        with self._trava:
            seq = self._ultimo_seq(self.origem) + 1
            texto = _json(dados)
            self._db.execute("INSERT INTO eventos VALUES (?,?,?,?,?,?)",
                             (self.origem, seq, tipo, chave, texto, quando))
            self._cadeia[self.origem] = _elo(self._cadeia.get(self.origem, b""),
                                             self.origem, seq, tipo, chave, texto, quando)
            self._vetor[self.origem] = seq
            self._total += 1
            self.versao += 1
        self._avisar()
        return {"origem": self.origem, "seq": seq, "tipo": tipo, "chave": chave, "dados": dados, "quando": quando}

    # --- sincronização ------------------------------------------------------
    def vetor(self) -> dict[str, int]:
        with self._trava:
            return dict(self._vetor)

    def desde(self, vetor_outro: dict[str, int], limite: int = 5000) -> list[dict]:
        """Eventos que o dono de ``vetor_outro`` ainda não tem, em ordem de seq por origem."""
        saida = []
        with self._trava:
            for origem, maximo in self.vetor().items():
                a_partir = int(vetor_outro.get(origem, 0))
                if maximo <= a_partir:
                    continue
                linhas = self._db.execute(
                    "SELECT origem, seq, tipo, chave, dados, quando FROM eventos "
                    "WHERE origem=? AND seq>? ORDER BY seq LIMIT ?", (origem, a_partir, limite))
                saida.extend(_linha_evento(l) for l in linhas)
        return saida

    def incorporar(self, eventos: list[dict]) -> list[dict]:
        """Junta eventos recebidos de outro nó numa única transação.

        Aceita só eventos que continuam o prefixo de cada origem; os demais
        (repetidos ou com buraco antes) são ignorados e voltam numa próxima troca.
        Devolve os eventos que eram novos.
        """
        novos = []
        with self._trava:
            self._db.execute("BEGIN")
            try:
                proximo: dict[str, int] = {}
                cadeia: dict[str, bytes] = {}
                for ev in sorted(eventos, key=lambda e: (e["origem"], int(e["seq"]))):
                    o, s = ev["origem"], int(ev["seq"])
                    if o not in proximo:
                        proximo[o] = self._ultimo_seq(o) + 1
                        cadeia[o] = self._cadeia.get(o, b"")
                    if s != proximo[o]:
                        continue
                    texto, quando = _json(ev["dados"]), float(ev["quando"])
                    self._db.execute("INSERT INTO eventos VALUES (?,?,?,?,?,?)",
                                     (o, s, ev["tipo"], ev["chave"], texto, quando))
                    cadeia[o] = _elo(cadeia[o], o, s, ev["tipo"], ev["chave"], texto, quando)
                    proximo[o] = s + 1
                    novos.append(ev)
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
            # Só depois do COMMIT: se a transação falhar, a memória continua igual ao banco.
            for o, c in cadeia.items():
                if proximo[o] - 1 > self._vetor.get(o, 0):
                    self._vetor[o], self._cadeia[o] = proximo[o] - 1, c
            self._total += len(novos)
            if novos:
                self.versao += 1
        if novos:
            self._avisar()
        return novos

    # --- consulta -----------------------------------------------------------
    def eventos(self, tipo: str | None = None) -> list[dict]:
        with self._trava:
            if tipo is None:
                linhas = self._db.execute("SELECT origem, seq, tipo, chave, dados, quando FROM eventos ORDER BY origem, seq")
            else:
                linhas = self._db.execute("SELECT origem, seq, tipo, chave, dados, quando FROM eventos "
                                          "WHERE tipo=? ORDER BY origem, seq", (tipo,))
            return [_linha_evento(l) for l in linhas]

    def existe(self, tipo: str, chave: str) -> bool:
        with self._trava:
            return self._db.execute("SELECT 1 FROM eventos WHERE tipo=? AND chave=? LIMIT 1",
                                    (tipo, chave)).fetchone() is not None

    def contar_desde(self, desde: float, origens: list[str]) -> int:
        """Quantos eventos destas origens foram criados depois de ``desde`` (relógio da origem)."""
        marcas = ",".join("?" * len(origens))
        with self._trava:
            return self._db.execute(f"SELECT COUNT(*) FROM eventos WHERE quando >= ? AND origem IN ({marcas})",
                                    (desde, *origens)).fetchone()[0]

    def _avisar(self) -> None:
        for ouvinte in self.ouvintes:
            ouvinte()

    def total(self) -> int:
        with self._trava:
            return self._total

    def resumo(self) -> str:
        """Hash do conjunto de eventos. Nós com os mesmos eventos têm o mesmo resumo.

        Custo proporcional ao número de origens, não ao de eventos.
        """
        h = hashlib.sha256()
        with self._trava:
            for o in sorted(self._cadeia):
                h.update(f"{o}\x1f{self._vetor[o]}\x1f".encode())
                h.update(self._cadeia[o])
        return h.hexdigest()[:16]

    # --- último contato (idade da informação) --------------------------------
    def marcar_contato(self, unidade: str, quando: float | None = None) -> None:
        self.juntar_contatos({unidade: self._relogio() if quando is None else quando})

    def juntar_contatos(self, contatos: dict[str, float]) -> None:
        """Registrador de máximo: para cada unidade fica o instante mais recente conhecido.

        Instantes no futuro (de um relógio adiantado ainda não corrigido) são
        reduzidos à hora atual: sem isso, o registro de máximo faria uma unidade
        parecer viva por horas depois de cair.
        """
        teto = self._relogio() + FUTURO_TOLERADO_S
        with self._trava:
            for unidade, quando in contatos.items():
                self._db.execute(
                    "INSERT INTO contato VALUES (?,?) ON CONFLICT(unidade) "
                    "DO UPDATE SET quando=MAX(quando, excluded.quando)", (unidade, min(float(quando), teto)))

    def contatos(self) -> dict[str, float]:
        with self._trava:
            return dict(self._db.execute("SELECT unidade, quando FROM contato"))

    def fechar(self) -> None:
        with self._trava:
            self._db.close()

    def _ultimo_seq(self, origem: str) -> int:
        return self._vetor.get(origem, 0)


def _elo(anterior: bytes, o, s, t, c, d, q) -> bytes:
    """Próximo elo da cadeia de hashes de uma origem."""
    return hashlib.sha256(anterior + f"{o}\x1f{s}\x1f{t}\x1f{c}\x1f{d}\x1f{float(q)!r}\x1e".encode()).digest()


def _json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _linha_evento(l) -> dict:
    o, s, t, c, d, q = l
    return {"origem": o, "seq": s, "tipo": t, "chave": c, "dados": json.loads(d), "quando": q}
