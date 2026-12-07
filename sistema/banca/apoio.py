"""Apoio da banca de testes (notebook ``banca.ipynb``).

Os casos rodam com os nós em processo, sem HTTP: cada nó é um ``soro.no.No`` com o diário
SQLite numa pasta temporária. A troca de dados é a mesma do sincronizador (vetor de versões),
só que chamada à mão, o que permite controlar quem fala com quem e em que ordem.

Cada caso é uma função decorada com ``@caso(...)``. Ela roda na hora, recebe um
``Laboratorio`` novo (nós limpos) e termina em PASSOU, FALHOU (uma ``assert`` não valeu) ou
ERRO (exceção inesperada). ``resumo()`` imprime a tabela final.
"""
from __future__ import annotations

import itertools
import json
import shutil
import sys
import tempfile
import traceback
import time
from datetime import date, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from soro.config import carregar            # noqa: E402
from soro.invariante import conservacao     # noqa: E402
from soro.no import No                      # noqa: E402

CONFIG = RAIZ / "redes" / "amazonas.json"
HOJE = date(2026, 11, 1)
GESTOR = {"login": "gestor.banca", "tipo": "gestor", "unidade": "fvs"}
HORA = 3600

# Instante em que os casos de relógio da rede começam: 23:59:00 de 01/11/2026 na hora local da máquina.
# Em hora local para o dia não depender do fuso de quem roda o notebook. Um relógio 2 min adiantado já está em 02/11.
BASE = datetime(2026, 11, 1, 23, 59, 0).timestamp()


class Laboratorio:
    """Uma rede de nós em memória e em pasta temporária, descartada ao fim do caso."""

    def __init__(self) -> None:
        self.pasta = tempfile.mkdtemp(prefix="banca-")
        self.rede = carregar(CONFIG)
        self.nos: list[No] = []
        self.t0 = time.time()   # origem comum dos relógios simulados: sem isso, o nó criado depois "atrasa"

    def no(self, uid: str, sufixo: str = "") -> No:
        n = No(self.rede, uid, Path(self.pasta) / (uid + sufixo), hoje=lambda: HOJE)
        self.nos.append(n)
        return n

    def no_relogio(self, uid: str, desvio_s: float = 0.0, sufixo: str = "") -> No:
        """Nó que usa a hora da rede, como em produção (sem ``hoje`` fixo), com o relógio da máquina errado.

        ``desvio_s`` é o erro do relógio da máquina em relação ao tempo verdadeiro (positivo adianta).
        O tempo verdadeiro começa em ``BASE`` e corre junto com o relógio real. A secretaria
        (``fvs``) é a referência da rede, com estrato 0.
        """
        n = No(self.rede, uid, Path(self.pasta) / (uid + sufixo))
        n.relogio._fonte = lambda: BASE + desvio_s + (time.time() - self.t0)
        self.nos.append(n)
        return n

    @staticmethod
    def sincronizar_hora(cliente: No, servidor: No, ida: float = 0.05, volta: float = 0.05, proc: float = 0.01) -> None:
        """Uma troca de hora no estilo Cristian/NTP: ``cliente`` aprende o desvio com ``servidor``.

        É o mesmo cálculo que o ``POST /sync`` faz. Aqui os atrasos da rede (``ida``, ``volta``) e o tempo
        de processamento (``proc``) são escolhidos pelo caso, para o resultado ser repetível.
        """
        t1 = cliente.relogio.local()
        t2 = servidor.relogio.local() + ida
        t3 = t2 + proc
        t4 = t1 + ida + proc + volta
        r = servidor.relogio
        cliente.relogio.observar(servidor.u.id, t1, t2, t3, t4, r.estrato, r.correcao)

    @staticmethod
    def trocar(a: No, b: No) -> None:
        """Uma rodada de sincronização entre dois nós, nos dois sentidos."""
        a.diario.incorporar(b.diario.desde(a.diario.vetor()))
        b.diario.incorporar(a.diario.desde(b.diario.vetor()))

    def convergir(self, *nos: No) -> None:
        """Todos com todos, duas vezes: o que um nó soube por outro chega ao resto."""
        for _ in range(2):
            for x, y in itertools.permutations(nos, 2):
                self.trocar(x, y)

    def limpar(self) -> None:
        for n in self.nos:
            try:
                n.diario.fechar()
            except Exception:
                pass
        shutil.rmtree(self.pasta, ignore_errors=True)


def atrasar(no: No, segundos: float) -> None:
    """Desloca o relógio de parede do nó (positivo adianta, negativo atrasa)."""
    import time
    no.relogio._fonte = lambda: time.time() + segundos


def historico_conta(no: No, login: str) -> list[dict]:
    """Mudanças da conta na ordem em que o sistema as aplica (a ordem de Lamport)."""
    from soro.no import ordem_alteracao
    alts = [a for a in no._visao()["_usuario_alt"].values() if a["login"] == login]
    return sorted(alts, key=ordem_alteracao)


def mostrar_historico(no: No, login: str) -> None:
    print(f"  mudanças de '{login}' vistas por {no.u.id}, na ordem aplicada:")
    for a in historico_conta(no, login):
        mudou = "senha" if "hash" in a else ("ativo" if a["ativo"] else "desativada")
        print(f"    lc={a['lc']}  origem={a['origem']:<9}  {mudou:<10}  hora de parede={a['em']:.0f}")


def mostrar_conservacao(*nos: No) -> None:
    """Imprime a conta da invariante de cada nó, soro a soro."""
    for n in nos:
        r = conservacao(n)
        print(f"  {n.u.id:<10} ok={r['ok']!s:<5} eventos={r['eventos']}")
        for soro, c in r["por_soro"].items():
            print(f"     {soro:>5}: estoque {c['estoque']} + trânsito {c['em_transito']} + divergências "
                  f"{c['divergencias']} = {c['rede']}   |   entradas {c['entradas']} - dispensas "
                  f"{c['dispensas']} - perdas {c['perdas']} = {c['registros']}")
        for v in r["violacoes"]:
            print(f"     violação: {v}")


def mesmos_numeros(*nos: No) -> bool:
    """Se a conta da invariante tem exatamente os mesmos números em todos os nós."""
    return len({json.dumps(conservacao(n)["por_soro"], sort_keys=True) for n in nos}) == 1


# --- execução dos casos --------------------------------------------------------------------
RESULTADOS: list[tuple[str, str, str, str, str]] = []


def caso(codigo: str, grupo: str, titulo: str):
    """Roda a função na hora com um Laboratorio novo e registra o resultado."""
    def decorador(fn):
        print(f"[{codigo}] {titulo}")
        lab = Laboratorio()
        try:
            fn(lab)
            RESULTADOS[:] = [r for r in RESULTADOS if r[0] != codigo] + [(codigo, grupo, titulo, "PASSOU", "")]
            print("  => PASSOU\n")
        except AssertionError as e:
            RESULTADOS[:] = [r for r in RESULTADOS if r[0] != codigo] + [(codigo, grupo, titulo, "FALHOU", str(e))]
            print(f"  => FALHOU: {e}\n")
        except Exception as e:  # noqa: BLE001 - qualquer erro vira linha da tabela
            RESULTADOS[:] = [r for r in RESULTADOS if r[0] != codigo] + [(codigo, grupo, titulo, "ERRO", repr(e))]
            print(f"  => ERRO: {e!r}\n{traceback.format_exc()}")
        finally:
            lab.limpar()
        return fn
    return decorador


GRUPOS = ["Lamport", "Relógio", "Invariante", "Fallback", "Concorrência", "Segurança", "Arquitetura",
          "Replicação", "Reservas", "L + I", "L + R", "R + I", "L + R + I",
          "L + F", "R + F", "I + F", "L + R + I + F"]


def pendente(codigo: str, grupo: str, titulo: str, motivo: str) -> None:
    """Registra algo que ainda não existe no sistema. Não conta como falha, mas aparece na tabela."""
    RESULTADOS[:] = [r for r in RESULTADOS if r[0] != codigo] + [(codigo, grupo, titulo, "PENDENTE", motivo)]
    print(f"[{codigo}] {titulo}\n  => PENDENTE: {motivo}\n")


def resumo() -> bool:
    """Tabela final. Devolve True se todos os casos rodados passaram."""
    print(f"{'caso':<5} {'grupo':<10} {'resultado':<9} título")
    ordem = lambda r: (GRUPOS.index(r[1]) if r[1] in GRUPOS else len(GRUPOS), r[0])
    for codigo, grupo, titulo, resultado, detalhe in sorted(RESULTADOS, key=ordem):
        print(f"{codigo:<5} {grupo:<10} {resultado:<9} {titulo}" + (f"  [{detalhe}]" if detalhe else ""))
    total = len(RESULTADOS)
    passou = sum(1 for r in RESULTADOS if r[3] == "PASSOU")
    pend = sum(1 for r in RESULTADOS if r[3] == "PENDENTE")
    ruins = total - passou - pend
    print(f"\n{passou} passaram, {pend} pendentes (ainda não implementados), {ruins} falharam, de {total}.")
    return ruins == 0
