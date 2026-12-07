"""Testes do núcleo: diário, regras de estoque, remessas, surto, rotas, contas e sincronização HTTP."""
import itertools
import json
import random
import shutil
import tempfile
import time
import unittest
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from soro import surto
from soro.cliente import Cliente, ErroApi
from soro.config import carregar
from soro.diario import Diario
from soro.invariante import conservacao
from soro.no import LC_MAXIMO, ErroNegocio, No, chave_lamport, lc_de, ordem_alteracao
from soro.relogio import Relogio
from soro.rotas import postos_criticos
from soro.sincronizacao import Sincronizador

CONFIG = Path(__file__).resolve().parent.parent / "redes" / "amazonas.json"
HOJE = date(2026, 11, 1)


class Base(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp()
        self.rede = carregar(CONFIG)

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)

    def no(self, uid, subpasta=None):
        return No(self.rede, uid, Path(self.pasta) / (subpasta or uid), hoje=lambda: HOJE)


def trocar(a: No, b: No):
    """Uma rodada de sincronização entre dois nós, sem rede (mesma lógica do HTTP)."""
    a.diario.incorporar(b.diario.desde(a.diario.vetor()))
    b.diario.incorporar(a.diario.desde(b.diario.vetor()))


class TestDiario(Base):
    def test_so_aceita_prefixo_continuo(self):
        d = Diario(Path(self.pasta) / "x.db", "x")
        evs = [{"origem": "a", "seq": s, "tipo": "t", "chave": str(s), "dados": {}, "quando": 1.0} for s in (1, 2, 3)]
        self.assertEqual(len(d.incorporar([evs[0], evs[2]])), 1)   # o 3 tem buraco antes
        self.assertEqual(d.vetor(), {"a": 1})
        self.assertEqual(len(d.incorporar(evs)), 2)                 # repetido é ignorado
        self.assertEqual(d.vetor(), {"a": 3})

    def test_qualquer_ordem_de_troca_converge(self):
        for semente in range(5):
            rng = random.Random(semente)
            nos = [Diario(Path(self.pasta) / f"{semente}-{i}.db", f"n{i}") for i in range(4)]
            for _ in range(60):
                n = rng.choice(nos)
                n.acrescentar("t", str(rng.random()), {"v": rng.randint(1, 9)})
                if rng.random() < 0.3:
                    a, b = rng.sample(nos, 2)
                    a.incorporar(b.desde(a.vetor()))
            for a, b in itertools.permutations(nos, 2):
                a.incorporar(b.desde(a.vetor()))
            for a, b in itertools.permutations(nos, 2):
                a.incorporar(b.desde(a.vetor()))
            self.assertEqual(len({n.resumo() for n in nos}), 1)


class TestEstoque(Base):
    def test_saida_pelo_lote_que_vence_antes_e_vencido_bloqueado(self):
        n = self.no("benjamin")
        n.registrar_entrada("SAB", "VENCIDO", (HOJE - timedelta(days=1)).isoformat(), 5)
        n.registrar_entrada("SAB", "NOVO", "2027-12-31", 20)
        n.registrar_entrada("SAB", "VELHO", "2027-01-31", 6)
        self.assertEqual(n.disponivel("benjamin", "SAB"), 26)
        caso = n.atender("botropico", "moderado", 8)
        self.assertEqual(caso["soro"], "SAB")
        saldos = {l["lote"]: l["qtd"] for l in n.lotes("benjamin")}
        self.assertEqual(saldos, {"VENCIDO": 5, "NOVO": 18})

    def test_sem_soro_suficiente_sugere_destino(self):
        n = self.no("atalaia")
        n.registrar_entrada("SAB", "L1", "2027-12-31", 3)
        caso = n.atender("botropico", "grave", 12)
        self.assertFalse(caso["atendido"])
        self.assertEqual(n.disponivel("atalaia", "SAB"), 3)

    def test_caso_repetido_nao_duplica(self):
        n = self.no("benjamin")
        n.atender("escorpionico", "leve", 0, caso_id="abc")
        self.assertTrue(n.atender("escorpionico", "leve", 0, caso_id="abc")["repetido"])
        self.assertEqual(len(n.casos()), 1)

    def test_capacidade_da_geladeira(self):
        n = self.no("benjamin")
        with self.assertRaises(ErroNegocio):
            n.registrar_entrada("SAB", "L1", "2027-12-31", 121)


class TestRemessas(Base):
    def test_em_transito_conta_e_capacidade_limita(self):
        polo, posto = self.no("tabatinga"), self.no("atalaia")
        polo.registrar_entrada("SAB", "P1", "2027-12-31", 150)
        r = polo.enviar_remessa("atalaia", "SAB", 30)
        sug = {s["soro"]: s for s in polo.sugestoes() if s["unidade"] == "atalaia"}
        self.assertEqual(sug["SAB"]["a_caminho"], 30)
        self.assertEqual(sug["SAB"]["sugestao"], 0)
        with self.assertRaises(ErroNegocio):
            polo.enviar_remessa("atalaia", "SAB", 100)   # não cabe: 120 - 30 a caminho
        trocar(polo, posto)
        posto.receber_remessa(r["id"])
        self.assertEqual(posto.disponivel("atalaia", "SAB"), 30)
        trocar(polo, posto)
        self.assertEqual(polo.em_transito("atalaia"), [])
        self.assertEqual(polo.disponivel("atalaia", "SAB"), 30)


class TestSurto(Base):
    def test_c2(self):
        contagens = Counter({HOJE - timedelta(days=i): 1 for i in range(1, 15)})
        contagens[HOJE] = 6
        r = surto.c2(contagens, HOJE)
        self.assertTrue(r["alarme"])
        self.assertAlmostEqual(r["limiar"], 4.0)
        contagens[HOJE] = 3
        self.assertFalse(surto.c2(contagens, HOJE)["alarme"])

    def test_sem_historico_nao_alarma(self):
        self.assertFalse(surto.c2(Counter({HOJE: 10}), HOJE)["alarme"])

    def test_polo_e_secretaria_geram_o_mesmo_alerta(self):
        polo, fvs = self.no("tabatinga"), self.no("fvs")
        for i in range(1, 15):
            polo.atender("escorpionico", "leve", 0, data=(HOJE - timedelta(days=i)).isoformat())
        for _ in range(7):
            polo.atender("escorpionico", "leve", 0)
        trocar(polo, fvs)
        a1, a2 = polo.vigiar(), fvs.vigiar()
        self.assertEqual(a1[0]["id"], a2[0]["id"])
        trocar(polo, fvs)
        self.assertEqual(len(fvs.alertas_ativos("Alto Solimões")), 1)


class TestRotas(Base):
    def test_onde_tem_soro_ordena_por_tempo(self):
        n = self.no("fvs")
        n.registrar_entrada("SAB", "F1", "2027-12-31", 50)
        destinos = n.onde_tem_soro("itaquai", ["SAB"])
        self.assertEqual(destinos[0]["unidade"], "fvs")
        self.assertGreater(destinos[0]["horas"], 6)
        self.assertTrue(destinos[0]["acima_do_limite"])

    def test_criticos_paralelo_igual_sequencial(self):
        adj = {"a": [("p1", 1, "x")], "p1": [("a", 1, "x"), ("p2", 2, "x")],
               "p2": [("p1", 2, "x"), ("b", 5, "x")], "b": [("p2", 5, "x")]}
        r1, _ = postos_criticos(adj, ["a", "b"], ["p1", "p2"], 5.5, 1)
        r2, _ = postos_criticos(adj, ["a", "b"], ["p1", "p2"], 5.5, 2)
        self.assertEqual(r1, r2)
        self.assertEqual(r1, {"p1": 0, "p2": 1})


class TestGraficos(Base):
    def test_uso_casos_e_vencimento(self):
        n = self.no("benjamin")
        n.registrar_entrada("SAB", "CEDO", "2026-12-15", 10)
        n.registrar_entrada("SAB", "TARDE", "2027-12-31", 20)
        n.atender("botropico", "moderado", 8)
        g = n.graficos(30)
        self.assertEqual(g["dias"][-1], HOJE.isoformat())
        self.assertEqual(g["uso_diario"]["SAB"][-1], 8)
        self.assertEqual(g["casos_por_regiao"][0]["agravos"]["botropico"], 1)
        vence = {m["mes"]: m["soros"]["SAB"] for m in g["vencimento_mensal"]}
        self.assertEqual((vence["2026-12"], vence["2027-12"]), (2, 20))


class TestCnes(Base):
    def test_dados_do_cnes_chegam_a_rota(self):
        pasta = Path(self.pasta)
        shutil.copy(CONFIG, pasta / "rede.json")
        (pasta / "rede.cnes.json").write_text(json.dumps({"2016125": {
            "cnes": "2016125", "nome": "Hospital de Guarnicao de Tabatinga", "endereco": "Avenida da Amizade 887",
            "telefone": "(97) 34122403", "lat": -4.25, "lon": -69.94}}), encoding="utf-8")
        self.rede = carregar(pasta / "rede.json")
        self.assertEqual(self.rede.unidade("tabatinga").estabelecimento["telefone"], "(97) 34122403")
        n = self.no("tabatinga")
        n.registrar_entrada("SAB", "T1", "2027-12-31", 30)
        d = n.onde_tem_soro("benjamin", ["SAB"])[0]
        self.assertEqual((d["estabelecimento"]["nome"], d["lat"], d["lon"]), ("Hospital de Guarnicao de Tabatinga", -4.25, -69.94))


class TestInvariante(Base):
    """estoque + em trânsito + divergências = entradas - dispensas - perdas, depois da convergência."""

    def movimentar(self):
        polo, a, b = self.no("tabatinga"), self.no("benjamin"), self.no("atalaia")
        polo.registrar_entrada("SAB", "P1", "2027-12-31", 80)
        a.registrar_entrada("SAB", "A1", "2027-06-30", 10)
        r1 = polo.enviar_remessa("benjamin", "SAB", 20)
        r2 = polo.enviar_remessa("atalaia", "SAB", 15)
        polo.enviar_remessa("atalaia", "SAB", 5)  # fica a caminho
        trocar(polo, a)
        trocar(polo, b)
        a.receber_remessa(r1["id"])
        b.receber_remessa(r2["id"], 11)  # chegaram 4 a menos
        a.atender("botropico", "moderado", 8)
        b.atender("botropico", "leve", 3)
        a.registrar_perda("P1", 2, "ampola quebrada")
        polo.registrar_perda("P1", 1, "vencimento")
        return polo, a, b

    def convergir(self, *nos):
        for _ in range(2):
            for x, y in itertools.permutations(nos, 2):
                trocar(x, y)

    def test_conta_fecha_em_todos_os_nos(self):
        nos = self.movimentar()
        self.convergir(*nos)
        contas = [conservacao(n) for n in nos]
        for c in contas:
            self.assertTrue(c["ok"], c["violacoes"])
        sab = contas[0]["por_soro"]["SAB"]
        self.assertEqual((sab["entradas"], sab["dispensas"], sab["perdas"]), (90, 11, 3))
        self.assertEqual((sab["em_transito"], sab["divergencias"]), (5, 4))
        self.assertEqual(sab["estoque"], 90 - 11 - 3 - 5 - 4)
        self.assertEqual(len({json.dumps(c["por_soro"], sort_keys=True) for c in contas}), 1)

    def test_sem_contar_divergencia_a_conta_nao_fecharia(self):
        nos = self.movimentar()
        self.convergir(*nos)
        sab = conservacao(nos[0])["por_soro"]["SAB"]
        self.assertNotEqual(sab["estoque"] + sab["em_transito"], sab["registros"])

    def test_antes_da_convergencia_pode_nao_fechar(self):
        polo, a = self.no("tabatinga"), self.no("benjamin")
        polo.registrar_entrada("SAB", "P1", "2027-12-31", 30)
        polo.enviar_remessa("benjamin", "SAB", 10)
        # O vizinho recebe só o prefixo até o movimento de envio, sem a remessa que vem depois.
        eventos = polo.diario.desde({})
        a.diario.incorporar([e for e in eventos if e["tipo"] != "remessa"])
        self.assertFalse(conservacao(a)["ok"])
        trocar(polo, a)
        self.assertTrue(conservacao(a)["ok"])

    def test_detecta_evento_perdido_ou_inventado(self):
        n = self.no("benjamin")
        n.registrar_entrada("SAB", "B1", "2027-12-31", 10)
        n.atender("botropico", "leve", 2)
        self.assertTrue(conservacao(n)["ok"])
        # Uma baixa de estoque sem o caso correspondente, como se o caso tivesse se perdido.
        n.diario.acrescentar("mov", "benjamin|B1", {"unidade": "benjamin", "soro": "SAB", "lote": "B1",
                                                    "validade": "2027-12-31", "qtd": -3, "motivo": "dispensa",
                                                    "ref": "sumiu", "data": HOJE.isoformat()})
        r = conservacao(n)
        self.assertFalse(r["ok"])
        self.assertEqual(r["por_soro"]["SAB"]["diferenca"], -3)


class TestSincronizacaoAdaptativa(Base):
    """A troca acontece quando há mudança; parada, a rede quase não conversa."""

    def subir(self, *uids, **parametros):
        from soro.servidor import ServidorNo
        self.rede.parametros.update({"sync_espera_s": 0.2, "sync_teto_min_s": 1.0, "sync_teto_max_s": 30.0,
                                     "sync_reenvio_max_s": 0.8, **parametros})
        for i, u in enumerate(self.rede.unidades.values()):
            u.porta = 19200 + i
        servidores = {}
        for uid in uids:
            servidores[uid] = ServidorNo(self.no(uid), intervalo_sync=None)
            servidores[uid].iniciar(bloquear=False)
        self.addCleanup(lambda: [s.parar() for s in servidores.values()])
        return servidores

    def esperar(self, condicao, limite=5.0):
        fim = time.time() + limite
        while time.time() < fim:
            if condicao():
                return time.time()
            time.sleep(0.02)
        self.fail("condição não foi atingida no tempo")

    def test_teto_depende_do_movimento_do_no(self):
        from soro.sincronizacao import Sincronizador
        self.rede.parametros.update({"sync_teto_min_s": 60, "sync_teto_max_s": 1800})
        calmo, agitado = self.no("uarini"), self.no("benjamin")
        agitado.registrar_entrada("SAB", "B1", "2027-12-31", 100)
        for _ in range(95):
            agitado.atender("escorpionico", "leve", 0)
        self.assertEqual(Sincronizador(calmo).teto(), 1800)     # sem eventos: teto máximo
        self.assertEqual(Sincronizador(agitado).teto(), 86400 / 96)  # 95 casos sem soro + 1 entrada: 15 min

    def test_mudanca_chega_logo_e_rede_parada_quase_nao_troca(self):
        # O tabatinga também sobe: é o primeiro vizinho do benjamin, e no Windows conectar a uma
        # porta sem ninguém ouvindo leva ~2 s, o que atrasaria a troca com o atalaia.
        s = self.subir("benjamin", "atalaia", "tabatinga")
        a, b = s["benjamin"], s["atalaia"]
        time.sleep(1.0)  # passa a troca inicial
        antes = a.sync.metricas["trocas_ok"] + b.sync.metricas["trocas_ok"]
        time.sleep(3.0)
        ociosas = a.sync.metricas["trocas_ok"] + b.sync.metricas["trocas_ok"] - antes
        self.assertLessEqual(ociosas, 4)  # verificação dobra: 1 s, 2 s, 4 s...; com intervalo fixo de 0,2 s seriam 30
        inicio = time.time()
        a.no.atender("escorpionico", "leve", 0, caso_id="c1")
        chegou = self.esperar(lambda: b.no.casos())
        self.assertLess(chegou - inicio, 1.5)

    def test_mudanca_atravessa_varios_nos(self):
        s = self.subir("umariacu", "tabatinga", "tefe")
        s["umariacu"].no.atender("escorpionico", "leve", 0, caso_id="longe")
        self.esperar(lambda: s["tefe"].no.casos(), limite=4.0)

    def test_vizinho_fora_do_ar_recebe_quando_volta(self):
        s = self.subir("umariacu")
        s["umariacu"].no.atender("escorpionico", "leve", 0, caso_id="pendente")
        self.esperar(lambda: s["umariacu"].sync.pendentes.get("tabatinga", 0) >= 1)
        polo = self.subir("tabatinga")["tabatinga"]
        self.esperar(lambda: polo.no.casos(), limite=4.0)
        self.esperar(lambda: not s["umariacu"].sync.pendentes)


GESTOR = {"login": "teste", "tipo": "gestor", "unidade": "fvs"}


class TestContas(Base):
    def test_primeira_conta_so_na_secretaria_e_uma_vez(self):
        posto, fvs = self.no("atalaia"), self.no("fvs")
        self.assertFalse(posto.primeiro_acesso())
        with self.assertRaises(ErroNegocio):
            posto.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", None)
        fvs.cadastrar("gestor", "Gestão", "gestor", "fvs", "senha-123", None)
        with self.assertRaises(ErroNegocio):
            fvs.cadastrar("outro", "Outro", "gestor", "fvs", "senha-123", None)
        evento = fvs.diario.eventos("usuario")[0]["dados"]
        self.assertNotIn("senha", evento)
        self.assertNotIn("senha-123", json.dumps(evento))

    def test_coordenacao_cadastra_so_profissionais_da_sua_regiao(self):
        polo = self.no("tabatinga")
        coord = polo.cadastrar("coord", "Coord", "coordenador", "tabatinga", "senha-123", GESTOR)
        coord = polo.usuario(coord["login"])
        polo.cadastrar("prof.atalaia", "Prof", "profissional", "atalaia", "senha-123", coord)
        with self.assertRaises(ErroNegocio):
            polo.cadastrar("prof.tefe", "Prof", "profissional", "tefe", "senha-123", coord)
        with self.assertRaises(ErroNegocio):
            polo.cadastrar("coord2", "Coord", "coordenador", "tabatinga", "senha-123", coord)
        with self.assertRaises(ErroNegocio):  # gestão só existe na secretaria
            polo.cadastrar("g2", "G", "gestor", "tabatinga", "senha-123", GESTOR)

    def test_conta_chega_ao_no_e_desativacao_tambem(self):
        fvs, posto = self.no("fvs"), self.no("atalaia")
        fvs.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", GESTOR)
        with self.assertRaises(ErroNegocio):
            posto.autenticar("ana", "senha-123")  # ainda não chegou
        trocar(fvs, posto)
        self.assertEqual(posto.autenticar("ana", "senha-123")["unidade"], "atalaia")
        with self.assertRaises(ErroNegocio):
            fvs.autenticar("ana", "senha-123")  # conta de outra unidade
        with self.assertRaises(ErroNegocio):
            posto.autenticar("ana", "errada-123")
        posto.trocar_senha("ana", "senha-123", "nova-senha-1")
        self.assertTrue(posto.autenticar("ana", "nova-senha-1"))
        fvs.mudar_situacao("ana", False, GESTOR)
        trocar(fvs, posto)
        with self.assertRaises(ErroNegocio):
            posto.autenticar("ana", "nova-senha-1")


class TestDiarioIncremental(Base):
    def test_resumo_e_vetor_sobrevivem_a_reabrir_o_banco(self):
        caminho = Path(self.pasta) / "r.db"
        d = Diario(caminho, "a")
        for i in range(5):
            d.acrescentar("t", str(i), {"i": i}, quando=float(i))
        antes = (d.resumo(), d.vetor(), d.total())
        d.fechar()
        d2 = Diario(caminho, "a")
        self.assertEqual((d2.resumo(), d2.vetor(), d2.total()), antes)

    def test_resumo_muda_com_cada_evento_e_igual_entre_nos(self):
        a, b = (Diario(Path(self.pasta) / f"{n}.db", n) for n in "ab")
        vazio = a.resumo()
        a.acrescentar("t", "1", {"v": 1})
        self.assertNotEqual(a.resumo(), vazio)
        b.incorporar(a.desde(b.vetor()))
        self.assertEqual(a.resumo(), b.resumo())
        self.assertEqual(b.total(), 1)

    def test_transacao_que_falha_nao_suja_a_memoria(self):
        d = Diario(Path(self.pasta) / "f.db", "x")
        ruim = [{"origem": "a", "seq": 1, "tipo": "t", "chave": "1", "dados": {}, "quando": 1.0},
                {"origem": "a", "seq": 2, "tipo": "t", "chave": "2", "dados": {}, "quando": "não é número"}]
        with self.assertRaises(ValueError):
            d.incorporar(ruim)
        self.assertEqual((d.vetor(), d.total()), ({}, 0))
        self.assertEqual(len(d.incorporar(ruim[:1])), 1)

    def test_visao_incremental_igual_a_visao_refeita_do_zero(self):
        polo, posto = self.no("tabatinga"), self.no("atalaia")
        polo.registrar_entrada("SAB", "P1", "2027-12-31", 100)
        polo.enviar_remessa("atalaia", "SAB", 20)
        trocar(polo, posto)
        posto.receber_remessa(posto.em_transito("atalaia")[0]["id"])
        posto.atender("botropico", "moderado", 5)
        trocar(polo, posto)
        polo.atender("escorpionico", "leve", 0)
        trocar(polo, posto)
        for n in (polo, posto):
            do_zero = No(self.rede, n.u.id, Path(self.pasta) / n.u.id, hoje=lambda: HOJE)
            a, b = n._visao(), do_zero._visao()
            for chave in ("lotes", "casos", "remessas", "recebimentos", "pedidos", "alertas", "usuarios"):
                self.assertEqual(a[chave], b[chave], chave)
            self.assertEqual(sorted(a["dispensas"]), sorted(b["dispensas"]))


class TestOrdemDeMudancas(Base):
    def test_mudanca_posterior_vence_mesmo_com_relogio_de_parede_atrasado(self):
        fvs, posto = self.no("fvs"), self.no("atalaia")
        fvs.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", GESTOR)
        trocar(fvs, posto)
        fvs.mudar_situacao("ana", False, GESTOR)
        trocar(fvs, posto)
        posto.relogio._fonte = lambda: time.time() - 3600   # relógio do posto 1 h atrás
        posto.mudar_situacao("ana", True, GESTOR)            # reativa, depois de ver a desativação
        trocar(fvs, posto)
        self.assertTrue(fvs.usuario("ana")["ativo"])
        self.assertTrue(posto.usuario("ana")["ativo"])
        alts = sorted(fvs._visao()["_usuario_alt"].values(), key=lambda a: a["lc"])
        self.assertEqual([a["lc"] for a in alts], [1, 2])
        self.assertGreater(alts[0]["em"], alts[1]["em"])      # a hora de parede diria o contrário

    def test_relogios_invertidos_nos_dois_nos_o_resultado_causal_vence(self):
        fvs, posto = self.no("fvs"), self.no("atalaia")
        fvs.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", GESTOR)
        trocar(fvs, posto)
        fvs.relogio._fonte = lambda: time.time() + 3600      # secretaria 1 h adiantada
        posto.relogio._fonte = lambda: time.time() - 3600    # posto 1 h atrasado
        fvs.mudar_situacao("ana", False, GESTOR)             # hora de parede "recente"
        trocar(fvs, posto)
        posto.mudar_situacao("ana", True, GESTOR)            # depois de ver a desativação, mas com hora "antiga"
        trocar(fvs, posto)
        posto.trocar_senha("ana", "senha-123", "nova-senha-456")
        trocar(fvs, posto)
        for n in (fvs, posto):
            self.assertTrue(n.usuario("ana")["ativo"])
        self.assertEqual(posto.autenticar("ana", "nova-senha-456")["login"], "ana")  # conta é do posto
        with self.assertRaises(ErroNegocio):
            posto.autenticar("ana", "senha-123")             # a senha antiga não vale mais
        lcs = sorted(a["lc"] for a in fvs._visao()["_usuario_alt"].values())
        self.assertEqual(lcs, [1, 2, 3])
        for campo in ("hash", "sal", "iter"):                 # a senha nova também convergiu na secretaria
            self.assertEqual(fvs.usuario("ana")[campo], posto.usuario("ana")[campo], campo)

    def _concorrentes(self, ordem_das_trocas, sufixo=""):
        """Secretaria desativa e posto reativa a mesma conta sem se verem; depois trocam na ordem dada."""
        fvs, posto = self.no("fvs", "fvs" + sufixo), self.no("atalaia", "atalaia" + sufixo)
        fvs.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", GESTOR)
        trocar(fvs, posto)
        fvs.mudar_situacao("ana", False, GESTOR)
        posto.mudar_situacao("ana", True, GESTOR)
        for a, b in ordem_das_trocas(fvs, posto):
            trocar(a, b)
        return fvs, posto

    def test_mudancas_concorrentes_convergem_para_o_mesmo_resultado(self):
        fvs, posto = self._concorrentes(lambda f, p: [(f, p)])
        # as duas mudanças são mesmo concorrentes: nenhuma viu a outra, então o lc é igual
        self.assertEqual([a["lc"] for a in fvs._visao()["_usuario_alt"].values()], [1, 1])
        self.assertEqual(fvs.usuario("ana")["ativo"], posto.usuario("ana")["ativo"])
        self.assertEqual(fvs.diario.resumo(), posto.diario.resumo())
        # desempate por unidade: "fvs" > "atalaia", então a desativação da secretaria é a última
        self.assertFalse(fvs.usuario("ana")["ativo"])

    def test_concorrentes_dao_o_mesmo_resultado_nas_duas_direcoes_da_troca(self):
        f1, p1 = self._concorrentes(lambda f, p: [(f, p)], "-1")
        f2, p2 = self._concorrentes(lambda f, p: [(p, f)], "-2")   # só o argumento da troca muda de lado
        for n in (f1, p1, f2, p2):
            self.assertFalse(n.usuario("ana")["ativo"])

    def test_o_lc_se_propaga_por_no_intermediario(self):
        fvs, polo, posto = self.no("fvs"), self.no("tabatinga"), self.no("atalaia")
        fvs.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", GESTOR)
        trocar(fvs, polo)
        trocar(polo, posto)
        fvs.mudar_situacao("ana", False, GESTOR)             # lc 1, na secretaria
        trocar(fvs, polo)
        trocar(polo, posto)                                  # o posto só fala com o polo, nunca com a secretaria
        posto.relogio._fonte = lambda: time.time() - 3600
        posto.mudar_situacao("ana", True, GESTOR)            # viu a desativação pelo polo: lc 2
        trocar(polo, posto)
        trocar(fvs, polo)
        for n in (fvs, polo, posto):
            self.assertTrue(n.usuario("ana")["ativo"])
            self.assertEqual(sorted(a["lc"] for a in n._visao()["_usuario_alt"].values()), [1, 2])

    def test_o_contador_de_lamport_continua_depois_de_reabrir_o_no(self):
        fvs = self.no("fvs")
        fvs.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", GESTOR)
        fvs.mudar_situacao("ana", False, GESTOR)             # lc 1
        fvs.diario.fechar()
        fvs = self.no("fvs")                                 # mesmo diário, estado refeito do zero
        fvs.mudar_situacao("ana", True, GESTOR)              # tem de ser lc 2, não 1 de novo
        lcs = sorted(a["lc"] for a in fvs._visao()["_usuario_alt"].values())
        self.assertEqual(lcs, [1, 2])
        self.assertTrue(fvs.usuario("ana")["ativo"])

    def test_evento_antigo_sem_lc_vem_antes_dos_que_tem_lc(self):
        fvs = self.no("fvs")
        fvs.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", GESTOR)
        fvs.mudar_situacao("ana", False, GESTOR)             # lc 1
        # mudança gravada antes do relógio de Lamport existir: sem lc, e com a hora mais recente de todas
        fvs.diario.acrescentar("usuario_alt", "antigo", {
            "id": "antigo", "login": "ana", "em": time.time() + 10_000, "origem": "fvs", "ativo": True})
        self.assertFalse(fvs.usuario("ana")["ativo"])        # a com lc vale mais que a sem lc

    def test_a_ordem_de_chegada_dos_eventos_nao_muda_o_estado(self):
        fvs, posto = self.no("fvs"), self.no("atalaia")
        fvs.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", GESTOR)
        trocar(fvs, posto)
        fvs.mudar_situacao("ana", False, GESTOR)
        posto.mudar_situacao("ana", True, GESTOR)
        posto.trocar_senha("ana", "senha-123", "nova-senha-456")
        da_fvs = fvs.diario.desde({})
        do_posto = [e for e in posto.diario.desde({}) if e["origem"] == "atalaia"]
        # dois nós iguais (mesma unidade, pastas diferentes) recebem os mesmos eventos em ordem oposta
        a, b = self.no("tabatinga", "a"), self.no("tabatinga", "b")
        for no, lotes in ((a, (da_fvs, do_posto)), (b, (do_posto, da_fvs))):
            for lote in lotes:
                no.diario.incorporar(lote)
                no._visao()                                  # aplica em lotes separados, como no sync real
        self.assertEqual(a.diario.resumo(), b.diario.resumo())
        for campo in ("ativo", "hash", "sal", "iter"):
            self.assertEqual(a.usuario("ana")[campo], b.usuario("ana")[campo], campo)
        self.assertFalse(a.usuario("ana")["ativo"])          # desempate: fvs > atalaia

    def test_em_empate_a_desativacao_vence_mesmo_com_unidade_de_nome_maior(self):
        # "tabatinga" > "fvs" na ordem alfabética: antes, a reativação do polo vencia a desativação da secretaria
        for desativa, reativa in (("fvs", "tabatinga"), ("tabatinga", "fvs")):
            with self.subTest(desativa=desativa):
                fvs, polo = self.no("fvs", f"fvs-{desativa}"), self.no("tabatinga", f"tab-{desativa}")
                fvs.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", GESTOR)
                trocar(fvs, polo)
                quem = {"fvs": fvs, "tabatinga": polo}
                quem[desativa].mudar_situacao("ana", False, GESTOR)   # os dois mudam sem se ver
                quem[reativa].mudar_situacao("ana", True, GESTOR)
                trocar(fvs, polo)
                for n in (fvs, polo):
                    self.assertFalse(n.usuario("ana")["ativo"])
                self.assertEqual(fvs.diario.resumo(), polo.diario.resumo())

    def test_lc_invalido_vale_zero_e_nao_empurra_o_contador(self):
        fvs = self.no("fvs")
        fvs.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", GESTOR)
        invalidos = [True, False, -5, 10 ** 30, LC_MAXIMO + 1, "7", 2.5, None, [3]]
        for i, lc in enumerate(invalidos):
            fvs.diario.acrescentar("usuario_alt", f"ruim-{i}", {
                "id": f"ruim-{i}", "login": "ana", "em": 1.0, "lc": lc, "origem": "fvs", "ativo": False})
        self.assertFalse(fvs.usuario("ana")["ativo"])         # sem lc válido, vale como evento antigo
        fvs.mudar_situacao("ana", True, GESTOR)               # o contador não saltou: é o lc 1
        lcs = [a["lc"] for a in fvs._visao()["_usuario_alt"].values() if a["id"] not in {f"ruim-{i}" for i in range(len(invalidos))}]
        self.assertEqual(lcs, [1])
        self.assertTrue(fvs.usuario("ana")["ativo"])          # e vence os inválidos, que valem 0
        self.assertEqual(fvs.proximo_lc(), 2)

    def test_lc_no_limite_e_aceito(self):
        fvs = self.no("fvs")
        fvs.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", GESTOR)
        fvs.diario.acrescentar("usuario_alt", "limite", {
            "id": "limite", "login": "ana", "em": 1.0, "lc": LC_MAXIMO, "origem": "fvs", "ativo": False})
        self.assertEqual(fvs.proximo_lc(), LC_MAXIMO + 1)


class TestChaveLamport(unittest.TestCase):
    def test_ordena_por_lc_depois_unidade_depois_id(self):
        evs = [{"lc": 2, "origem": "a", "id": "x"}, {"lc": 1, "origem": "z", "id": "x"},
               {"lc": 1, "origem": "a", "id": "y"}, {"lc": 1, "origem": "a", "id": "x"}]
        ordem = [(e["lc"], e["origem"], e["id"]) for e in sorted(evs, key=chave_lamport)]
        self.assertEqual(ordem, [(1, "a", "x"), (1, "a", "y"), (1, "z", "x"), (2, "a", "x")])

    def test_evento_sem_lc_ou_com_lc_invalido_vale_zero(self):
        for dados in ({}, {"lc": None}, {"lc": True}, {"lc": -1}, {"lc": "3"}, {"lc": 1.0}, {"lc": LC_MAXIMO + 1}):
            self.assertEqual(lc_de(dados), 0, dados)
        self.assertEqual((lc_de({"lc": 0}), lc_de({"lc": 7}), lc_de({"lc": LC_MAXIMO})), (0, 7, LC_MAXIMO))

    def test_em_conta_a_desativacao_fica_por_ultimo_no_empate(self):
        des = {"lc": 3, "origem": "a", "id": "1", "ativo": False}
        rea = {"lc": 3, "origem": "z", "id": "2", "ativo": True}
        senha = {"lc": 3, "origem": "z", "id": "3", "hash": "h"}
        self.assertEqual(max((rea, des), key=ordem_alteracao), des)
        self.assertEqual(max((senha, des), key=ordem_alteracao), des)
        self.assertLess(ordem_alteracao({"lc": 4, "origem": "a", "id": "1", "ativo": True}),
                        ordem_alteracao({"lc": 5, "origem": "a", "id": "0", "ativo": False}))


class TestConvergenciaAleatoria(Base):
    """Operações aleatórias em 4 nós, com trocas em ordem aleatória: no fim, todos têm de concordar."""
    UNIDADES = ("fvs", "tabatinga", "tefe", "atalaia")
    SENHAS = ("senha-123", "outra-senha-1", "terceira-senha")

    def _rodada(self, semente: int, operacoes: int = 60):
        rng = random.Random(semente)
        nos = {u: self.no(u, f"{u}-{semente}") for u in self.UNIDADES}
        nos["tabatinga"].registrar_entrada("SAB", "P1", "2027-12-31", 5)     # saldo curto: nem toda reserva cabe
        logins = ["ana", "beto", "caio", "dora"]
        for i in range(operacoes):
            no = nos[rng.choice(self.UNIDADES)]
            op = rng.choice(("cadastrar", "situacao", "situacao", "senha", "reservar", "liberar", "trocar", "trocar", "trocar"))
            try:
                if op == "cadastrar":     # o mesmo login pode nascer em dois nós ao mesmo tempo
                    no.cadastrar(rng.choice(logins), f"Nome {rng.random():.4f}", "profissional", "atalaia",
                                 rng.choice(self.SENHAS), GESTOR)
                elif op == "situacao":
                    no.mudar_situacao(rng.choice(logins), rng.random() < 0.5, GESTOR)
                elif op == "senha":
                    no.trocar_senha(rng.choice(logins), rng.choice(self.SENHAS), rng.choice(self.SENHAS))
                elif op == "reservar":
                    no.reservar("tabatinga", "SAB", rng.randint(1, 3), f"caso-{semente}-{i}")
                elif op == "liberar":
                    visiveis = no.reservas()
                    if visiveis:
                        no.liberar_reserva(rng.choice(visiveis)["id"])
                else:
                    a, b = rng.sample(self.UNIDADES, 2)
                    trocar(nos[a], nos[b])
            except ErroNegocio:
                pass                      # operação recusada neste nó (conta que ainda não chegou etc.)
        for _ in range(2):                # sincronização final: todos com todos
            for a, b in itertools.combinations(self.UNIDADES, 2):
                trocar(nos[a], nos[b])
        return nos

    def test_todos_os_nos_terminam_com_o_mesmo_estado(self):
        usou_empate = 0
        for semente in range(12):
            with self.subTest(semente=semente):
                nos = self._rodada(semente)
                ref = nos["fvs"]
                contas = {k: dict(v) for k, v in ref._visao()["usuarios"].items()}
                reservas = ref.estados_reservas()
                for u, n in nos.items():
                    self.assertEqual(n.diario.resumo(), ref.diario.resumo(), u)
                    self.assertEqual({k: dict(v) for k, v in n._visao()["usuarios"].items()}, contas, u)
                    self.assertEqual(n.estados_reservas(), reservas, u)
                lcs = [a["lc"] for a in ref._visao()["_usuario_alt"].values()]
                usou_empate += len(lcs) - len(set(lcs))
        self.assertGreater(usou_empate, 0, "as rodadas nunca produziram mudanças concorrentes: o teste não prova nada")


class TestRelogio(unittest.TestCase):
    @staticmethod
    def troca(cliente: Relogio, servidor: Relogio, nome: str, t: float, ida=0.05, volta=0.05, proc=0.01,
              desvio_cliente=0.0, desvio_servidor=0.0):
        """Uma troca em que o tempo verdadeiro é ``t`` e cada máquina soma o seu desvio."""
        t1 = t + desvio_cliente
        t2 = t + ida + desvio_servidor
        t3 = t2 + proc
        t4 = t + ida + proc + volta + desvio_cliente
        cliente.observar(nome, t1, t2, t3, t4, servidor.estrato, servidor.correcao)

    def test_estima_o_desvio_do_relogio_local(self):
        ref, a = Relogio(referencia=True), Relogio()
        self.troca(a, ref, "ref", 1000.0, desvio_cliente=+100.0)   # relógio de A adiantado 100 s
        self.assertAlmostEqual(a.correcao, -100.0, places=6)
        self.assertEqual(a.estrato, 1)

    def test_atraso_assimetrico_erra_no_maximo_metade_do_tempo_de_ida_e_volta(self):
        ref, a = Relogio(referencia=True), Relogio()
        self.troca(a, ref, "ref", 1000.0, ida=0.30, volta=0.02, desvio_cliente=-50.0)
        self.assertLessEqual(abs(a.correcao - 50.0), (0.30 + 0.02) / 2 + 1e-9)

    def test_fica_com_a_amostra_de_menor_atraso(self):
        ref, a = Relogio(referencia=True), Relogio()
        self.troca(a, ref, "ref", 1000.0, ida=0.90, volta=0.05, desvio_cliente=-20.0)   # rede congestionada
        ruim = a.correcao
        self.troca(a, ref, "ref", 1010.0, ida=0.01, volta=0.01, desvio_cliente=-20.0)   # rede boa
        self.assertAlmostEqual(a.correcao, 20.0, places=6)
        self.assertGreater(abs(ruim - 20.0), 0.1)

    def test_correcao_se_propaga_pela_arvore_de_estratos(self):
        ref, a, b = Relogio(referencia=True), Relogio(), Relogio()
        self.troca(a, ref, "ref", 1000.0, desvio_cliente=+50.0)
        self.troca(b, a, "a", 1001.0, desvio_cliente=-30.0, desvio_servidor=+50.0)
        self.assertAlmostEqual(b.correcao, +30.0, places=6)
        self.assertEqual(b.estrato, 2)

    def test_ignora_vizinho_de_estrato_igual_ou_maior(self):
        ref, a, b = Relogio(referencia=True), Relogio(), Relogio()
        self.troca(a, ref, "ref", 1000.0)
        self.troca(b, a, "a", 1001.0)
        antes = a.correcao
        self.troca(a, b, "b", 1002.0, desvio_servidor=+999.0)   # b aprendeu a hora com a
        self.assertEqual(a.correcao, antes)
        self.assertEqual(a.estrato, 1)

    def test_referencia_nao_se_corrige_e_vizinho_sem_hora_nao_conta(self):
        ref, a, solto = Relogio(referencia=True), Relogio(), Relogio()
        self.troca(ref, a, "a", 1000.0, desvio_servidor=500.0)
        self.assertEqual(ref.correcao, 0.0)
        self.troca(a, solto, "solto", 1000.0)
        self.assertIsNone(a.estrato)

    def test_no_usa_a_hora_da_rede_nas_regras_de_data(self):
        n = No(carregar(CONFIG), "atalaia", tempfile.mkdtemp())
        try:
            n.relogio.observar("tabatinga", 0.0, 3 * 86400.0, 3 * 86400.0, 0.0, 0, 0.0)  # máquina 3 dias atrás
            self.assertEqual(n.hoje(), date.fromtimestamp(time.time() + 3 * 86400))
            n.diario.juntar_contatos({"x": time.time() + 3600})   # contato "do futuro" é limitado
            self.assertLessEqual(n.diario.contatos()["x"], n.relogio.agora() + 6)
        finally:
            n.diario.fechar()


class TestPedidosComFornecedorFora(Base):
    def test_pedido_vai_ao_proximo_fornecedor_enquanto_o_polo_esta_fora_e_volta_depois(self):
        posto, fvs = self.no("atalaia"), self.no("fvs")
        pedido = posto.pedir("SAB", 30)
        self.assertEqual(pedido["atendente"], "tabatinga")
        trocar(posto, fvs)
        fvs.diario.juntar_contatos({"tabatinga": fvs.relogio.agora()})   # polo com notícia recente
        self.assertEqual([p["id"] for p in fvs.pedidos_abertos("tabatinga")], [pedido["id"]])
        self.assertEqual(fvs.pedidos_abertos("fvs"), [])
        # Outro nó que só soube do polo há uma hora: o pedido passa à secretaria.
        outro = self.no("tefe")
        outro.diario.juntar_contatos({"tabatinga": outro.relogio.agora() - 3 * outro.limite_inatividade()})
        trocar(posto, outro)
        self.assertEqual(outro.atendente_do_pedido("atalaia"), "fvs")
        self.assertEqual([(p["id"], p["atendente"]) for p in outro.pedidos_abertos("fvs")], [(pedido["id"], "fvs")])
        self.assertEqual(outro.pedidos_abertos("tabatinga"), [])
        outro.diario.juntar_contatos({"tabatinga": outro.relogio.agora()})   # o polo voltou
        self.assertEqual(outro.atendente_do_pedido("atalaia"), "tabatinga")
        self.assertEqual(outro.pedidos_abertos("fvs"), [])

    def test_remessa_do_fornecedor_alternativo_atende_o_pedido(self):
        posto, fvs = self.no("atalaia"), self.no("fvs")
        pedido = posto.pedir("SAB", 10)
        fvs.registrar_entrada("SAB", "F1", "2027-12-31", 50)
        trocar(posto, fvs)
        fvs.enviar_remessa("atalaia", "SAB", 10, pedido=pedido["id"])
        self.assertEqual(fvs.pedidos_abertos(), [])


class TestEncaminhamentoAoAvo(Base):
    """Pedido que já nasce para o fornecedor de cima quando o direto falhou há pouco (vizinho_suspeito)."""

    def test_sem_suspeita_o_pedido_nasce_para_o_pai(self):
        posto = self.no("atalaia")
        pedido = posto.pedir("SAB", 10)
        self.assertEqual((pedido["para"], pedido["atendente"]), ("tabatinga", "tabatinga"))

    def test_pedido_nasce_para_o_avo_se_o_pai_esta_suspeito(self):
        posto, fvs = self.no("atalaia"), self.no("fvs")
        posto.vizinho_suspeito = lambda uid: uid == "tabatinga"
        pedido = posto.pedir("SAB", 10)
        self.assertEqual((pedido["para"], pedido["atendente"]), ("fvs", "fvs"))
        trocar(posto, fvs)
        self.assertEqual([p["id"] for p in fvs.pedidos_abertos("fvs")], [pedido["id"]])
        self.assertEqual(fvs.pedidos_abertos("tabatinga"), [])

    def test_a_suspeita_nao_derruba_a_regra_de_fornecedor_inativo_do_relogio_da_rede(self):
        # as duas regras convivem: o pedido criado para o pai continua subindo se o pai some de vez
        posto, outro = self.no("atalaia"), self.no("tefe")
        pedido = posto.pedir("SAB", 10)
        trocar(posto, outro)
        outro.diario.juntar_contatos({"tabatinga": outro.relogio.agora() - 3 * outro.limite_inatividade()})
        self.assertEqual(outro.atendente_do_pedido("atalaia", pedido["para"]), "fvs")

    def test_pedido_criado_para_o_avo_nao_volta_ao_pai_so_porque_o_pai_reapareceu(self):
        posto, fvs = self.no("atalaia"), self.no("fvs")
        posto.vizinho_suspeito = lambda uid: True
        pedido = posto.pedir("SAB", 10)
        trocar(posto, fvs)
        fvs.diario.juntar_contatos({"tabatinga": fvs.relogio.agora()})   # o polo está bem
        self.assertEqual(fvs.atendente_do_pedido("atalaia", pedido["para"]), "fvs")

    def test_so_o_pai_direto_pode_estar_suspeito_e_secretaria_sem_avo_fica_com_o_pai(self):
        polo = self.no("tabatinga")                     # pai = fvs; fvs não tem avô
        polo.vizinho_suspeito = lambda uid: True
        self.assertEqual(polo.pedir("SAB", 5)["para"], "fvs")

    def test_rede_parada_nao_parece_caida(self):
        # Com sincronização adaptativa, um nó saudável pode passar até o teto sem dar notícia.
        posto = self.no("atalaia")
        posto.diario.juntar_contatos({"tabatinga": posto.relogio.agora() - posto.rede.param("sync_teto_max_s")})
        self.assertTrue(posto.unidade_ativa("tabatinga"))

    def test_vizinho_suspeito_do_sincronizador(self):
        sync = Sincronizador(self.no("atalaia"), 2.0)
        agora = time.time()
        sync.situacao["tabatinga"].update({"ultima_falha": None, "ultimo_ok": None})
        self.assertFalse(sync.vizinho_suspeito("tabatinga"))                   # nunca falhou
        sync.situacao["tabatinga"].update({"ultima_falha": agora - 5, "ultimo_ok": None})
        self.assertTrue(sync.vizinho_suspeito("tabatinga"))                    # falhou há 5 s
        sync.situacao["tabatinga"].update({"ultima_falha": agora - 5, "ultimo_ok": agora - 1})
        self.assertFalse(sync.vizinho_suspeito("tabatinga"))                   # deu certo depois
        sync.situacao["tabatinga"].update({"ultima_falha": agora - 3 * sync.reenvio_max, "ultimo_ok": None})
        self.assertFalse(sync.vizinho_suspeito("tabatinga"))                   # falha antiga, fora da janela
        self.assertFalse(sync.vizinho_suspeito("desconhecido"))                # quem não é vizinho

    def test_o_servidor_liga_o_no_ao_sincronizador(self):
        from soro.servidor import ServidorNo
        no = self.no("atalaia")
        servidor = ServidorNo(no, intervalo_sync=60, segredo=None)
        self.assertEqual(no.vizinho_suspeito, servidor.sync.vizinho_suspeito)

    def test_conta_de_outra_unidade_nao_revela_que_a_conta_existe(self):
        fvs, posto = self.no("fvs"), self.no("atalaia")
        fvs.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", GESTOR)
        trocar(fvs, posto)
        with self.assertRaises(ErroNegocio) as c:
            fvs.autenticar("ana", "senha-123")           # senha certa, unidade errada
        self.assertEqual(str(c.exception), "Login ou senha incorretos")


class TestReservas(Base):
    def cenario(self):
        polo, a, b = self.no("tabatinga"), self.no("atalaia"), self.no("benjamin")
        polo.registrar_entrada("SAB", "P1", "2027-12-31", 5)
        trocar(polo, a)
        trocar(polo, b)
        return polo, a, b

    def test_dois_postos_com_dado_atrasado_nao_prometem_as_mesmas_ampolas(self):
        polo, a, b = self.cenario()
        ca = a.atender("botropico", "grave", 4, caso_id="ca")
        cb = b.atender("botropico", "grave", 4, caso_id="cb")   # ainda não viu a reserva de a
        self.assertEqual((ca["encaminhado_para"], cb["encaminhado_para"]), ("tabatinga", "tabatinga"))
        for x, y in ((polo, a), (polo, b), (a, b)):
            trocar(x, y)
        estados = [n.estados_reservas()[0] for n in (polo, a, b)]
        self.assertEqual(estados[0], estados[1])
        self.assertEqual(estados[0], estados[2])
        self.assertEqual(estados[0], {"res-ca": "confirmada", "res-cb": "sem_saldo"})   # empate de lc: id da unidade
        self.assertEqual(polo.reservado()[("tabatinga", "SAB")], 4)

    def test_quem_ja_viu_a_reserva_nao_encaminha_para_o_mesmo_destino(self):
        polo, a, b = self.cenario()
        a.atender("botropico", "grave", 4, caso_id="ca")
        trocar(a, b)
        cb = b.atender("botropico", "grave", 4, caso_id="cb")
        self.assertIsNone(cb["encaminhado_para"])
        self.assertFalse(cb["atendido"])
        self.assertEqual(b.onde_tem_soro("benjamin", ["SAB"], 1, excluir="benjamin")[0]["estoque"]["SAB"], 1)

    def test_atendimento_no_destino_consome_a_reserva(self):
        polo, a, b = self.cenario()
        caso = a.atender("botropico", "grave", 4, caso_id="ca")
        trocar(polo, a)
        polo.atender("botropico", "grave", 4, reserva_usada=caso["reserva"])
        self.assertEqual(polo.estados_reservas()[0][caso["reserva"]], "consumida")
        self.assertEqual(polo.reservado(), {})

    def test_liberar_e_expirar(self):
        polo, a, b = self.cenario()
        caso = a.atender("botropico", "grave", 4, caso_id="ca")
        with self.assertRaises(ErroNegocio):
            b.liberar_reserva(caso["reserva"])          # b nem conhece a reserva
        a.liberar_reserva(caso["reserva"])
        self.assertEqual(a.estados_reservas()[0][caso["reserva"]], "liberada")
        with self.assertRaises(ErroNegocio):
            a.liberar_reserva(caso["reserva"])
        caso2 = a.atender("botropico", "grave", 4, caso_id="cb")
        a.relogio._fonte = lambda: time.time() + 13 * 3600   # passou o prazo da reserva (12 h)
        self.assertEqual(a.estados_reservas()[0][caso2["reserva"]], "expirada")

    def test_caso_repetido_nao_duplica_reserva(self):
        polo, a, b = self.cenario()
        a.atender("botropico", "grave", 4, caso_id="ca")
        a.atender("botropico", "grave", 4, caso_id="ca")
        self.assertEqual(len(a._visao()["reservas"]), 1)
        self.assertEqual(len(a.diario.eventos("reserva")), 1)


class TestHTTP(Base):
    """Dois nós de verdade, cada um com servidor HTTP, sincronizando pela rede local."""

    def test_caso_registrado_num_no_chega_ao_vizinho(self):
        from soro.servidor import ServidorNo
        for i, u in enumerate(self.rede.unidades.values()):
            u.porta = 19100 + i
        a, b = self.no("benjamin"), self.no("atalaia")
        sa, sb = ServidorNo(a, intervalo_sync=0.2), ServidorNo(b, intervalo_sync=0.2)
        a.cadastrar("prof", "Prof", "profissional", "benjamin", "senha-123", GESTOR)
        sa.iniciar(bloquear=False)
        sb.iniciar(bloquear=False)
        try:
            cli = Cliente(a.u.url)
            caso = {"agravo": "escorpionico", "ampolas": 0, "id": "x1"}
            with self.assertRaises(ErroApi) as e:
                cli.postar("/api/casos", caso)
            self.assertEqual(e.exception.status, 401)
            cli.entrar("prof", "senha-123")
            cli.postar("/api/casos", caso)
            with self.assertRaises(ErroApi) as e:
                cli.obter("/api/painel")  # profissional não vê o painel de gestão
            self.assertEqual(e.exception.status, 403)
            fim = time.time() + 5
            while time.time() < fim and not b.casos():
                time.sleep(0.05)
            self.assertEqual([(c["id"], c["por"]) for c in b.casos()], [("x1", "prof")])
        finally:
            sa.parar()
            sb.parar()


class TestHTTPAutenticado(Base):
    """Sincronização assinada entre dois nós de verdade."""
    SEGREDO = b"segredo-de-teste"

    def subir(self, segredo_a, segredo_b, base):
        from soro.servidor import ServidorNo
        for i, u in enumerate(self.rede.unidades.values()):
            u.porta = base + i
        a, b = self.no("benjamin"), self.no("atalaia")
        sa = ServidorNo(a, intervalo_sync=3600, segredo=segredo_a)   # sem troca automática: o teste dispara
        sb = ServidorNo(b, intervalo_sync=3600, segredo=segredo_b)
        a.registrar_entrada("SAB", "L1", "2027-12-31", 10)
        sa.iniciar(bloquear=False)
        sb.iniciar(bloquear=False)
        self.addCleanup(sa.parar)
        self.addCleanup(sb.parar)
        return a, b, sa, sb

    def test_troca_assinada_funciona_e_conta_bytes(self):
        a, b, sa, sb = self.subir(self.SEGREDO, self.SEGREDO, 19300)
        self.assertTrue(sb.sync.trocar("benjamin"))
        self.assertEqual(b.disponivel("benjamin", "SAB"), 10)
        m = sb.sync.metricas
        self.assertGreater(m["bytes_enviados"], 0)
        self.assertGreater(m["bytes_recebidos"], 0)
        self.assertEqual(m["bytes"], m["bytes_enviados"] + m["bytes_recebidos"])
        self.assertTrue(sb.sync.estado()["autenticada"])

    def test_segredo_diferente_ou_ausente_e_recusado(self):
        from soro.sincronizacao import postar
        a, b, sa, sb = self.subir(self.SEGREDO, b"outro-segredo", 19320)
        self.assertFalse(sb.sync.trocar("benjamin"))                 # nó com outro segredo
        self.assertEqual(b.disponivel("benjamin", "SAB"), 0)
        import urllib.error
        with self.assertRaises(urllib.error.HTTPError) as e:         # sem assinatura nenhuma
            postar(f"{a.u.url}/sync", {"vetor": {}})
        self.assertEqual(e.exception.code, 401)
        with self.assertRaises(urllib.error.HTTPError) as e:         # injeção de evento falso
            postar(f"{a.u.url}/sync/eventos", {"eventos": [{"origem": "fvs", "seq": 1, "tipo": "usuario",
                                                            "chave": "x", "dados": {}, "quando": 1.0}]})
        self.assertEqual(e.exception.code, 401)
        self.assertEqual(a.diario.vetor().get("fvs"), None)

    def test_pedido_repetido_e_recusado_e_resposta_traz_a_hora(self):
        import urllib.error
        import urllib.request
        from soro import assinatura
        a, b, sa, sb = self.subir(self.SEGREDO, self.SEGREDO, 19340)
        corpo = b'{"vetor":{},"contatos":{}}'
        nonce = assinatura.novo_nonce()
        ass = assinatura.assinar_pedido(self.SEGREDO, "atalaia", nonce, "/sync", corpo)
        def enviar():
            req = urllib.request.Request(f"{a.u.url}/sync", data=corpo, method="POST", headers={
                "Content-Type": "application/json", assinatura.CAB_ORIGEM: "atalaia",
                assinatura.CAB_NONCE: nonce, assinatura.CAB_ASSINATURA: ass})
            return urllib.request.urlopen(req, timeout=5)
        with enviar() as r:
            bruto = r.read()
            self.assertTrue(assinatura.iguais(r.headers[assinatura.CAB_ASSINATURA],
                                              assinatura.assinar_resposta(self.SEGREDO, ass, bruto)))
        rel = json.loads(bruto)["relogio"]
        self.assertLessEqual(rel["t2"], rel["t3"])
        self.assertEqual((rel["estrato"], rel["correcao"]), (None, 0.0))   # benjamin ainda não sabe a hora
        with self.assertRaises(urllib.error.HTTPError) as e:
            enviar()
        self.assertEqual(e.exception.code, 401)

    def test_no_aprende_o_desvio_pelo_sync(self):
        a, b, sa, sb = self.subir(None, None, 19360)
        a.relogio.referencia = True
        a.relogio._estrato = 0
        b.relogio._fonte = lambda: time.time() - 120       # relógio do posto 2 min atrasado
        self.assertTrue(sb.sync.trocar("benjamin"))
        self.assertAlmostEqual(b.relogio.correcao, 120, delta=0.5)
        self.assertEqual(b.relogio.estrato, 1)
        self.assertAlmostEqual(b.relogio.agora(), time.time(), delta=0.5)


if __name__ == "__main__":
    unittest.main()
