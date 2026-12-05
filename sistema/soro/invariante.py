"""Invariante de conservação do soro na rede.

Nenhuma ampola aparece ou some sem registro. Para cada soro, somando todas as
unidades:

    estoque + em trânsito + divergências = entradas - dispensas - perdas

* estoque: saldo dos lotes (movimentos ``mov``), inclusive lotes vencidos;
* em trânsito: remessas (``remessa``) ainda sem recebimento;
* divergências: o que faltou nas remessas recebidas com menos do que foi
  enviado (``receb``). A regra de negócio aceita receber menos, e a diferença
  sai do estoque e do trânsito, ficando só nesse campo;
* entradas: lotes vindos de fora da rede (``mov`` com motivo ``entrada``);
* dispensas: ampolas aplicadas, contadas pelos casos (``caso``);
* perdas: saídas de lote que não são dispensa nem envio (vencimento, quebra...).

Cada termo vem de um tipo de evento diferente. Por isso a conta pega evento
perdido ou repetido na sincronização: um ``mov`` de envio sem a ``remessa``,
um caso sem a baixa do estoque, um recebimento contado duas vezes.

A invariante só vale depois que os nós convergem. Um nó pode ter recebido o
movimento de envio e ainda não a remessa, que vem logo depois no diário da
origem, e nesse intervalo a conta não fecha.

Além da conta, verifica duas regras que não dependem da convergência:
nenhum lote com saldo negativo e, em cada remessa recebida, os movimentos de
recebimento somam o que o recebimento declara.
"""
from __future__ import annotations

from collections import defaultdict

TERMOS = ("estoque", "em_transito", "divergencias", "entradas", "dispensas", "perdas")


def conservacao(no) -> dict:
    """Confere a invariante com os eventos que este nó conhece."""
    eventos = no.diario.eventos()
    contas: dict[str, dict[str, int]] = defaultdict(lambda: dict.fromkeys(TERMOS, 0))
    saldo_lote: dict[tuple[str, str], int] = defaultdict(int)
    mov_receb: dict[str, int] = defaultdict(int)
    remessas: dict[str, dict] = {}
    recebimentos: dict[str, dict] = {}
    casos: dict[str, dict] = {}

    for ev in eventos:
        d, tipo = ev["dados"], ev["tipo"]
        if tipo == "mov":
            c = contas[d["soro"]]
            c["estoque"] += d["qtd"]
            saldo_lote[(d["unidade"], d["lote"])] += d["qtd"]
            if d["motivo"] == "entrada":
                c["entradas"] += d["qtd"]
            elif d["motivo"] == "recebimento":
                mov_receb[d["ref"]] += d["qtd"]
            elif d["qtd"] < 0 and d["motivo"] not in ("dispensa", "envio"):
                c["perdas"] -= d["qtd"]
        # Mesmo critério do nó: vale o primeiro evento de cada chave.
        elif tipo == "remessa":
            remessas.setdefault(ev["chave"], d)
        elif tipo == "receb":
            recebimentos.setdefault(ev["chave"], d)
        elif tipo == "caso":
            casos.setdefault(ev["chave"], d)

    for rid, r in remessas.items():
        receb = recebimentos.get(rid)
        if receb is None:
            contas[r["soro"]]["em_transito"] += r["qtd"]
        else:
            contas[r["soro"]]["divergencias"] += receb.get("divergencia", r["qtd"] - receb["qtd"])
    for caso in casos.values():
        if caso.get("soro"):
            contas[caso["soro"]]["dispensas"] += caso["ampolas"]

    violacoes = []
    por_soro = {}
    for soro, c in sorted(contas.items()):
        lado_rede = c["estoque"] + c["em_transito"] + c["divergencias"]
        lado_registros = c["entradas"] - c["dispensas"] - c["perdas"]
        por_soro[soro] = {**c, "rede": lado_rede, "registros": lado_registros,
                          "diferenca": lado_rede - lado_registros}
        if lado_rede != lado_registros:
            violacoes.append(f"{soro}: estoque + trânsito + divergências = {lado_rede}, "
                             f"entradas - dispensas - perdas = {lado_registros}")
    for (unidade, lote), saldo in sorted(saldo_lote.items()):
        if saldo < 0:
            violacoes.append(f"lote {lote} em {unidade} com saldo {saldo}")
    for rid, receb in sorted(recebimentos.items()):
        if mov_receb.get(rid, 0) != receb["qtd"]:
            violacoes.append(f"remessa {rid}: recebimento declara {receb['qtd']}, "
                             f"movimentos somam {mov_receb.get(rid, 0)}")

    return {"ok": not violacoes, "por_soro": por_soro, "violacoes": violacoes,
            "eventos": len(eventos), "resumo": no.diario.resumo()}
