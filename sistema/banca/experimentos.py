"""Experimentos da avaliação experimental (notebook ``avaliacao_experimental.ipynb``).

Diferente da banca de testes (``banca.ipynb``, nós em processo, sem rede), aqui os nós são **processos
de verdade**, um por unidade, conversando por HTTP em 127.0.0.1. Os processos usam o Python do projeto
(``sistema/.venv``), que tem fastapi e uvicorn; o notebook em si só precisa da biblioteca padrão,
do matplotlib e do pacote ``soro``.

E1 a E5 vêm do ``python -m soro avaliar`` (rodado várias vezes). E6 e E8 sobem a rede aqui. E7 roda em
processo, com relógios sorteados.
"""
from __future__ import annotations

import json
import math
import os
import platform
import random
import secrets
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

from apoio import GESTOR, RAIZ, Laboratorio, atrasar, historico_conta
from soro import assinatura
from soro.__main__ import esperar_no
from soro.cliente import Cliente, ErroApi
from soro.config import carregar
from soro.exemplo import SENHA_EXEMPLO, criar_contas, operador

PASTA = Path(__file__).resolve().parent
RESULTADOS = PASTA / "resultados"
CONFIG = RAIZ / "redes" / "amazonas.json"


# --- ambiente (passo 0) ---------------------------------------------------------------------
def python_do_projeto() -> str:
    """Python que roda os nós: o do ``.venv`` do projeto, se existir."""
    for candidato in (RAIZ / ".venv" / "Scripts" / "python.exe", RAIZ / ".venv" / "bin" / "python"):
        if candidato.exists():
            return str(candidato)
    return sys.executable


def _nome_do_processador() -> str:
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    return platform.processor() or platform.machine()


def _memoria_gb() -> float | None:
    try:
        import psutil
        return psutil.virtual_memory().total / 2 ** 30
    except ImportError:
        pass
    if os.name == "nt":
        import ctypes

        class Estado(ctypes.Structure):
            _fields_ = [("tamanho", ctypes.c_ulong), ("uso", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                        ("livre", ctypes.c_ulonglong), ("pag_total", ctypes.c_ulonglong),
                        ("pag_livre", ctypes.c_ulonglong), ("virt_total", ctypes.c_ulonglong),
                        ("virt_livre", ctypes.c_ulonglong), ("ext", ctypes.c_ulonglong)]
        e = Estado(); e.tamanho = ctypes.sizeof(Estado)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e))
        return e.total / 2 ** 30
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except (ValueError, OSError, AttributeError):
        return None


def ambiente() -> dict:
    """Dados da máquina e da execução, para a seção 5.1 (metodologia)."""
    py = python_do_projeto()
    saida = subprocess.run([py, "-c", "import sys, fastapi, uvicorn; print(sys.version.split()[0], fastapi.__version__, uvicorn.__version__)"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.split()
    rede = carregar(CONFIG)
    memoria = _memoria_gb()
    return {
        "Sistema operacional": platform.platform(),
        "Processador": _nome_do_processador(),
        "Núcleos lógicos": os.cpu_count(),
        "Memória (GB)": None if memoria is None else round(memoria, 1),
        "Python dos nós": saida[0] if saida else "não encontrado (falta o .venv do projeto)",
        "FastAPI / uvicorn": f"{saida[1]} / {saida[2]}" if len(saida) == 3 else "?",
        "Nós da rede": len(rede.unidades),
        "Intervalo de sincronização no avaliar (s)": 0.5,
        "Endereços": "127.0.0.1, todos os nós na mesma máquina",
    }


def rodar_testes_unitarios() -> dict:
    """Roda a suíte do projeto com o Python do projeto e devolve só o resumo (sem caminhos)."""
    r = subprocess.run([python_do_projeto(), "-m", "unittest", "discover", "-s", "tests"], cwd=RAIZ,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    linhas = r.stderr.strip().splitlines()
    falhos = [l.split(" (")[0].replace("ERROR: ", "").replace("FAIL: ", "") for l in linhas
              if l.startswith(("ERROR:", "FAIL:"))]
    return {"resumo": next((l for l in reversed(linhas) if l.startswith(("Ran ", "OK", "FAILED"))), ""),
            "final": linhas[-1] if linhas else "", "falhos": falhos}


# --- estatística e tabelas ------------------------------------------------------------------
def estat(valores: list[float]) -> dict:
    v = [x for x in valores if x is not None]
    if not v:
        return {"media": None, "min": None, "max": None, "n": 0}
    return {"media": statistics.mean(v), "min": min(v), "max": max(v), "n": len(v)}


def fmt(x, casas: int = 2) -> str:
    return "n/d" if x is None else f"{x:.{casas}f}"


def tabela_md(cabecalho: list[str], linhas: list[list]) -> str:
    texto = ["| " + " | ".join(cabecalho) + " |", "|" + "|".join("---" for _ in cabecalho) + "|"]
    texto += ["| " + " | ".join(str(c) for c in l) + " |" for l in linhas]
    return "\n".join(texto)


# --- E1 a E5: python -m soro avaliar, várias vezes ------------------------------------------
def rodar_avaliar(repeticoes: int, refazer: bool = False) -> list[dict]:
    """Roda ``python -m soro avaliar`` ``repeticoes`` vezes. Cada saída vai para ``resultados/``.

    Guarda cada execução em um arquivo próprio e reaproveita as que já existem (``refazer=False``), para a
    demonstração em sala poder abrir o notebook sem esperar. Não toca em ``sistema/resultados/avaliacao.json``.
    """
    RESULTADOS.mkdir(exist_ok=True)
    saidas = []
    for i in range(1, repeticoes + 1):
        arquivo = RESULTADOS / f"avaliar_{i}.json"
        if refazer or not arquivo.exists():
            inicio = time.perf_counter()
            r = subprocess.run([python_do_projeto(), "-m", "soro", "avaliar", "--saida", str(arquivo)], cwd=RAIZ,
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(RAIZ)})
            if r.returncode != 0:
                raise RuntimeError("o avaliar falhou:\n" + "\n".join(r.stderr.strip().splitlines()[-8:]))
            print(f"  execução {i}/{repeticoes}: {time.perf_counter() - inicio:.0f} s")
        else:
            print(f"  execução {i}/{repeticoes}: resultado já existente em resultados/{arquivo.name}")
        saidas.append(json.loads(arquivo.read_text(encoding="utf-8")))
    return saidas


def amdahl(linhas: list[dict]) -> dict:
    """Fração serial estimada pela lei de Amdahl, a partir do speedup medido com p > 1 processos."""
    fs = []
    for l in linhas:
        p, s = l["processos"], l["speedup"]
        if p > 1 and s > 0:
            fs.append((1 / s - 1 / p) / (1 - 1 / p))
    f = statistics.mean(fs) if fs else None
    return {"fracao_serial": f, "speedup_maximo": None if not f else 1 / f}


# --- rede real (processos) para E6 e E8 -----------------------------------------------------
class RedeReal:
    """A rede de exemplo como processos de verdade, com o Python do projeto, numa pasta temporária."""

    def __init__(self, porta_base: int, vizinhos_extra: list[tuple[str, str]] | None = None, intervalo: float = 0.5):
        self.py = python_do_projeto()
        self.pasta = Path(tempfile.mkdtemp(prefix="banca-rede-"))
        arquivo = json.loads(CONFIG.read_text(encoding="utf-8"))
        for a, b in vizinhos_extra or []:                    # a rede é simétrica: basta declarar de um lado
            for u in arquivo["unidades"]:
                if u["id"] == a and b not in u.setdefault("vizinhos", []):
                    u["vizinhos"].append(b)
        self.config = self.pasta / "rede.json"
        self.config.write_text(json.dumps(arquivo, ensure_ascii=False), encoding="utf-8")
        self.porta_base, self.intervalo = porta_base, intervalo
        self.rede = carregar(self.config)
        for i, u in enumerate(self.rede.unidades.values()):
            u.porta = porta_base + i
        self.segredo = secrets.token_hex(32)
        self.procs: dict[str, subprocess.Popen] = {}
        self.cli: dict[str, Cliente] = {}

    def iniciar(self, uid: str) -> None:
        cmd = [self.py, "-m", "soro", "no", uid, "--config", str(self.config), "--dados", str(self.pasta / "dados"),
               "--porta-base", str(self.porta_base), "--intervalo", str(self.intervalo)]
        env = {**os.environ, "PYTHONPATH": str(RAIZ), assinatura.VARIAVEL: self.segredo, "PYTHONIOENCODING": "utf-8"}
        self.procs[uid] = subprocess.Popen(cmd, cwd=RAIZ, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def matar(self, uid: str) -> None:
        self.procs[uid].terminate()
        self.procs[uid].wait()

    def __enter__(self) -> "RedeReal":
        for uid in self.rede.unidades:
            self.iniciar(uid)
        for u in self.rede.unidades.values():
            esperar_no(u.url, 30.0)
        self.cli = criar_contas(self.rede)
        return self

    def __exit__(self, *_) -> None:
        for p in self.procs.values():
            if p.poll() is None:
                p.terminate()
        for p in self.procs.values():
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
        shutil.rmtree(self.pasta, ignore_errors=True)


def _esperar(condicao, limite_s: float) -> bool:
    fim = time.perf_counter() + limite_s
    while time.perf_counter() < fim:
        try:
            if condicao():
                return True
        except (OSError, ErroApi):
            pass
        time.sleep(0.05)
    return False


# --- E6: failover do pedido ---------------------------------------------------------------------
def e6_failover(porta_base: int, com_contingencia: bool, espera_max_s: float = 15.0) -> dict:
    """Derruba o polo, o posto pede, a secretaria atende e o posto recebe. Mede os tempos desde a queda.

    ``com_contingencia`` acrescenta à rede um vizinho direto do posto na secretaria (atalaia <-> fvs), em
    arquivo temporário: o ``amazonas.json`` do projeto não muda. Sem isso, o pedido não tem caminho até o avô.
    """
    extra = [("atalaia", "fvs")] if com_contingencia else []
    with RedeReal(porta_base, vizinhos_extra=extra) as rr:
        fvs, posto = rr.cli["fvs"], rr.cli["atalaia"]
        validade = (date.today() + timedelta(days=365)).isoformat()
        fvs.postar("/api/entradas", {"soro": "SAB", "lote": "E6-F", "validade": validade, "qtd": 60})
        t0 = time.perf_counter()
        rr.matar("tabatinga")
        posto.postar("/api/sincronizar")                   # o posto tenta o polo e vê que ele não responde
        deteccao = time.perf_counter() - t0
        pedido = posto.postar("/api/pedidos", {"soro": "SAB", "qtd": 10})
        r = {"topologia": "com contingência (posto tem a FVS como vizinha)" if com_contingencia else "original",
             "pedido_para": pedido["para"], "deteccao_s": deteccao, "pedido_na_fvs_s": None,
             "remessa_no_posto_s": None, "recebido_s": None, "ampolas_no_posto": 0}
        if _esperar(lambda: any(p["id"] == pedido["id"] for p in fvs.obter("/api/remessas")["pedidos_recebidos"]), espera_max_s):
            r["pedido_na_fvs_s"] = time.perf_counter() - t0
            remessa = fvs.postar("/api/remessas", {"destino": "atalaia", "soro": "SAB", "qtd": 10, "pedido": pedido["id"]})
            if _esperar(lambda: any(x["id"] == remessa["id"] for x in posto.obter("/api/remessas")["chegando"]), espera_max_s):
                r["remessa_no_posto_s"] = time.perf_counter() - t0
                posto.postar(f"/api/remessas/{remessa['id']}/receber", {})
                r["recebido_s"] = time.perf_counter() - t0
                r["ampolas_no_posto"] = posto.obter("/api/estoque")["disponivel"]["SAB"]
        return r


# --- E7: Lamport com relógios invertidos --------------------------------------------------------
def e7_lamport(repeticoes: int = 100, escalas_s: tuple = (5, 60, 3600), semente: int = 7) -> list[dict]:
    """Dois nós alteram a mesma conta com relógios de parede sorteados. Compara Lamport e hora de parede.

    A secretaria desativa a conta e, **depois de ver isso**, o posto a reativa. O resultado correto é a
    conta ativa. O sistema usa o ``lc``; a regra antiga (última mudança pela hora de parede) é calculada
    sobre os mesmos eventos. Cada relógio é sorteado em ±``escala`` segundos.
    """
    rng = random.Random(semente)
    linhas = []
    for escala in escalas_s:
        lamport = parede = 0
        for _ in range(repeticoes):
            lab = Laboratorio()
            try:
                fvs, posto = lab.no("fvs"), lab.no("atalaia")
                fvs.cadastrar("ana", "Ana", "profissional", "atalaia", "senha-123", GESTOR)
                lab.trocar(fvs, posto)
                atrasar(fvs, rng.uniform(-escala, escala))
                atrasar(posto, rng.uniform(-escala, escala))
                fvs.mudar_situacao("ana", False, GESTOR)
                lab.trocar(fvs, posto)
                posto.mudar_situacao("ana", True, GESTOR)
                lab.trocar(fvs, posto)
                lamport += bool(fvs.usuario("ana")["ativo"] and posto.usuario("ana")["ativo"])
                parede += bool(max(historico_conta(fvs, "ana"), key=lambda a: a["em"])["ativo"])
            finally:
                lab.limpar()
        linhas.append({"escala_s": escala, "repeticoes": repeticoes, "lamport_certo": lamport, "parede_certo": parede})
    return linhas


# --- E8: latência e vazão ------------------------------------------------------------------------
def _caso(cliente: Cliente) -> bool:
    corpo = {"id": uuid.uuid4().hex, "agravo": "escorpionico", "gravidade": "leve", "ampolas": 0}
    try:
        cliente.postar("/api/casos", corpo)
        return True
    except (ErroApi, OSError):
        return False


def e8_latencia(porta_base: int, clientes: tuple = (1, 10, 50), por_cliente: int = 20) -> list[dict]:
    """Clientes concorrentes registrando casos, espalhados pelos nós. Mede latência por chamada e vazão."""
    with RedeReal(porta_base) as rr:
        ids = list(rr.rede.unidades)
        linhas = []
        for n in clientes:
            cls = []
            for i in range(n):                              # um cliente (com o seu cookie) por thread
                u = rr.rede.unidade(ids[i % len(ids)])
                c = Cliente(u.url, tempo_limite=30)
                c.entrar(operador(u), SENHA_EXEMPLO, esperar_s=15)
                cls.append(c)
            tempos, erros, trava = [], [0], threading.Lock()
            largada = threading.Barrier(n + 1)

            def trabalhar(c):
                largada.wait()
                for _ in range(por_cliente):
                    t0 = time.perf_counter()
                    ok = _caso(c)
                    dt = time.perf_counter() - t0
                    with trava:
                        tempos.append(dt)
                        erros[0] += 0 if ok else 1
            ths = [threading.Thread(target=trabalhar, args=(c,)) for c in cls]
            [t.start() for t in ths]
            largada.wait()
            inicio = time.perf_counter()
            [t.join() for t in ths]
            total = time.perf_counter() - inicio
            tempos.sort()
            p95 = tempos[min(len(tempos) - 1, math.ceil(0.95 * len(tempos)) - 1)]
            linhas.append({"clientes": n, "chamadas": len(tempos), "erros": erros[0],
                           "media_ms": 1000 * statistics.mean(tempos), "p95_ms": 1000 * p95,
                           "req_s": len(tempos) / total})
        return linhas
