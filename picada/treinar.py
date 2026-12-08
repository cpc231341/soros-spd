"""Treina o classificador de animal peçonhento a partir das fotos de ``coletar.py``.

Parte de uma ConvNeXt-Tiny pré-treinada na ImageNet e ajusta a rede inteira por
até 30 épocas. A taxa de aprendizado sobe na primeira época e desce em cosseno
até o fim. O treino para antes se a acurácia balanceada da validação passar 6
épocas sem melhorar, e volta para os pesos da melhor época. Depois do treino:

* ajusta a temperatura das probabilidades na validação, para a confiança
  mostrada no aplicativo corresponder à taxa real de acerto;
* escolhe na validação o limite de confiança abaixo do qual o aplicativo diz
  "não sei", e mede no teste quanto isso cobre e quanto acerta;
* mede no teste o erro mais perigoso: animal peçonhento classificado como
  não peçonhento.

    python treinar.py                  # treina e grava modelo/
    python treinar.py --epocas 2       # rodada rápida para conferir
    python treinar.py --paciencia 8    # espera mais antes de parar
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import time
from collections import Counter
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms

from classes import CLASSES, ORDEM
from coletar import grupo

RAIZ = Path(__file__).resolve().parent
DADOS = RAIZ / "dados"
SAIDA = RAIZ / "modelo"
MEDIA, DESVIO = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
PRECISAO_ALVO = 0.95  # o "não sei" entra para a parte respondida acertar pelo menos isso na validação

# Sem variação de matiz: a cor dos anéis é o que separa coral verdadeira de falsa.
TREINO = transforms.Compose([
    transforms.RandomResizedCrop(224, scale=(0.45, 1.0)),
    transforms.RandomHorizontalFlip(),
    transforms.RandomRotation(15),
    transforms.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.1),
    transforms.ToTensor(),
    transforms.Normalize(MEDIA, DESVIO),
])
AVALIACAO = transforms.Compose([
    transforms.Resize(256),
    transforms.CenterCrop(224),
    transforms.ToTensor(),
    transforms.Normalize(MEDIA, DESVIO),
])


class Fotos(Dataset):
    def __init__(self, itens: list[tuple[Path, int]], transformar):
        self.itens, self.transformar = itens, transformar

    def __len__(self):
        return len(self.itens)

    def __getitem__(self, i):
        caminho, rotulo = self.itens[i]
        with Image.open(caminho) as img:
            return self.transformar(img.convert("RGB")), rotulo


def carregar_itens() -> dict[str, list[tuple[Path, int]]]:
    grupos: dict[str, list] = {"treino": [], "validacao": [], "teste": []}
    for linha in csv.DictReader((DADOS / "fotos.csv").open(encoding="utf-8")):
        caminho = DADOS / "imagens" / linha["classe"] / f"{linha['observacao']}_{linha['foto']}.jpg"
        if not caminho.exists():
            continue
        try:
            with Image.open(caminho) as img:
                img.verify()
        except Exception:
            continue
        # O grupo é recalculado pelo id da observação, então mudar a divisão não exige baixar de novo.
        grupos[grupo(int(linha["observacao"]))].append((caminho, ORDEM.index(linha["classe"])))
    return grupos


def criar_modelo(pre_treinado: bool = True) -> nn.Module:
    pesos = models.ConvNeXt_Tiny_Weights.IMAGENET1K_V1 if pre_treinado else None
    m = models.convnext_tiny(weights=pesos)
    m.classifier[2] = nn.Linear(m.classifier[2].in_features, len(ORDEM))
    return m


@torch.no_grad()
def logits_de(modelo, carregador, disp) -> tuple[torch.Tensor, torch.Tensor]:
    modelo.eval()
    todos, rotulos = [], []
    for x, y in carregador:
        with torch.autocast(disp.type, enabled=disp.type == "cuda"):
            todos.append(modelo(x.to(disp, non_blocking=True)).float().cpu())
        rotulos.append(y)
    return torch.cat(todos), torch.cat(rotulos)


def acuracia_balanceada(pred: torch.Tensor, y: torch.Tensor) -> float:
    return float(np.mean([(pred[y == c] == c).float().mean().item() for c in y.unique()]))


def ajustar_temperatura(logits: torch.Tensor, y: torch.Tensor) -> float:
    t = torch.zeros(1, requires_grad=True)
    otim = torch.optim.LBFGS([t], lr=0.1, max_iter=200)

    def passo():
        otim.zero_grad()
        perda = nn.functional.cross_entropy(logits / t.exp(), y)
        perda.backward()
        return perda

    otim.step(passo)
    return float(t.detach().exp())


def escolher_limite(prob: torch.Tensor, y: torch.Tensor) -> float:
    """Menor limite de confiança com o qual o que é respondido acerta pelo menos PRECISAO_ALVO."""
    conf, pred = prob.max(1)
    for limite in np.arange(0.30, 0.99, 0.01):
        respondidas = conf >= limite
        if respondidas.sum() and (pred[respondidas] == y[respondidas]).float().mean() >= PRECISAO_ALVO:
            return round(float(limite), 2)
    return 0.99


def relatorio(prob: torch.Tensor, y: torch.Tensor, limite: float) -> dict:
    conf, pred = prob.max(1)
    n = len(ORDEM)
    confusao = torch.zeros(n, n, dtype=torch.long)
    for a, b in zip(y, pred):
        confusao[a, b] += 1
    peconhentos = torch.tensor([CLASSES[c]["peconhento"] for c in ORDEM])
    nao_pec = ORDEM.index("nao_peconhenta")
    eram_pec = peconhentos[y]
    respondidas = conf >= limite
    por_classe = {}
    for i, c in enumerate(ORDEM):
        vp = confusao[i, i].item()
        por_classe[c] = {"fotos": int(confusao[i].sum()),
                         "revocacao": round(vp / max(1, confusao[i].sum().item()), 3),
                         "precisao": round(vp / max(1, confusao[:, i].sum().item()), 3)}
    return {
        "fotos": len(y),
        "acuracia": round((pred == y).float().mean().item(), 3),
        "acuracia_balanceada": round(acuracia_balanceada(pred, y), 3),
        "peconhento_dito_nao_peconhento": int(((pred == nao_pec) & eram_pec).sum()),
        "taxa_peconhento_dito_nao_peconhento": round(((pred == nao_pec) & eram_pec).sum().item()
                                                      / max(1, eram_pec.sum().item()), 3),
        "coral_dita_nao_peconhenta": int(confusao[ORDEM.index("elapidico"), nao_pec]),
        # O mesmo erro, contando só as respostas acima do limite (as que o aplicativo dá como certas).
        "peconhento_dito_nao_peconhento_com_limite": int(((pred == nao_pec) & eram_pec & respondidas).sum()),
        "limite_confianca": limite,
        "cobertura_com_limite": round(respondidas.float().mean().item(), 3),
        "acuracia_com_limite": round((pred[respondidas] == y[respondidas]).float().mean().item(), 3)
        if respondidas.any() else None,
        "por_classe": por_classe,
        "confusao": {"classes": ORDEM, "linhas_real_colunas_previsto": confusao.tolist()},
    }


def desenhar_confusao(confusao: list[list[int]], arquivo: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    m = np.array(confusao, dtype=float)
    norm = m / m.sum(1, keepdims=True).clip(min=1)
    fig, ax = plt.subplots(figsize=(7, 6))
    ax.imshow(norm, cmap="Greens", vmin=0, vmax=1)
    nomes = [CLASSES[c]["nome"].split(" (")[0] for c in ORDEM]
    ax.set_xticks(range(len(ORDEM)), nomes, rotation=35, ha="right")
    ax.set_yticks(range(len(ORDEM)), nomes)
    ax.set_xlabel("Previsto")
    ax.set_ylabel("Real")
    for i in range(len(ORDEM)):
        for j in range(len(ORDEM)):
            ax.text(j, i, int(m[i, j]), ha="center", va="center",
                    color="white" if norm[i, j] > 0.5 else "#111A17", fontsize=9)
    ax.set_title("Matriz de confusão no teste")
    fig.tight_layout()
    fig.savefig(arquivo, dpi=150)
    plt.close(fig)


def reavaliar(grupos: dict, lote: int, disp) -> None:
    """Recalcula as métricas do teste com o modelo salvo, mantendo o histórico do treino."""
    salvo = torch.load(SAIDA / "modelo.pt", map_location=disp, weights_only=True)
    modelo = criar_modelo(pre_treinado=False).to(disp)
    modelo.load_state_dict(salvo["pesos"])
    teste = DataLoader(Fotos(grupos["teste"], AVALIACAO), batch_size=lote, num_workers=8)
    lg, y = logits_de(modelo, teste, disp)
    antigo = json.loads((SAIDA / "metricas.json").read_text(encoding="utf-8"))
    rel = relatorio((lg / salvo["temperatura"]).softmax(1), y, salvo["limite"])
    antigo.update(rel)
    (SAIDA / "metricas.json").write_text(json.dumps(antigo, indent=2, ensure_ascii=False), encoding="utf-8")
    desenhar_confusao(rel["confusao"]["linhas_real_colunas_previsto"], SAIDA / "confusao.png")
    print(json.dumps({k: v for k, v in rel.items() if k not in ("confusao", "por_classe")}, indent=2, ensure_ascii=False))


class Progresso:
    """Grava o andamento do treino, um JSON por linha, para acompanhar de fora (opcional)."""

    def __init__(self, arquivo: str | None):
        self.f = open(arquivo, "a", encoding="utf-8") if arquivo else None

    def __call__(self, tipo: str, **dados) -> None:
        if self.f:
            self.f.write(json.dumps({"tipo": tipo, "t": time.time(), **dados}, ensure_ascii=False) + "\n")
            self.f.flush()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epocas", type=int, default=30)
    ap.add_argument("--paciencia", type=int, default=6, help="épocas sem melhora na validação antes de parar")
    ap.add_argument("--melhora_minima", type=float, default=0.002)
    ap.add_argument("--lote", type=int, default=48)
    ap.add_argument("--semente", type=int, default=7)
    ap.add_argument("--progresso", help="arquivo .jsonl onde gravar cada lote e cada época")
    ap.add_argument("--so-avaliar", action="store_true", help="refaz só as métricas do teste com modelo/modelo.pt")
    args = ap.parse_args()
    registrar = Progresso(args.progresso)

    random.seed(args.semente)
    torch.manual_seed(args.semente)
    disp = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    grupos = carregar_itens()
    for g, itens in grupos.items():
        cont = Counter(ORDEM[r] for _, r in itens)
        print(f"{g:>9}: {len(itens)} fotos  " + "  ".join(f"{c}={cont[c]}" for c in ORDEM))

    if args.so_avaliar:
        reavaliar(grupos, args.lote, disp)
        return

    carregar = lambda g, t, emb: DataLoader(Fotos(grupos[g], t), batch_size=args.lote, shuffle=emb,
                                            num_workers=8, pin_memory=True, persistent_workers=True)
    treino, valid, teste = carregar("treino", TREINO, True), carregar("validacao", AVALIACAO, False), \
        carregar("teste", AVALIACAO, False)

    cont = Counter(r for _, r in grupos["treino"])
    pesos = torch.tensor([len(grupos["treino"]) / (len(ORDEM) * cont[i]) for i in range(len(ORDEM))])
    modelo = criar_modelo().to(disp)
    perda_fn = nn.CrossEntropyLoss(weight=pesos.to(disp), label_smoothing=0.1)
    cabeca = list(modelo.classifier.parameters())
    corpo = [p for n, p in modelo.named_parameters() if not n.startswith("classifier")]
    otim = torch.optim.AdamW([{"params": corpo, "lr": 1e-4}, {"params": cabeca, "lr": 1e-3}], weight_decay=0.05)
    # Aquecimento linear na primeira época e cosseno até a última. Como a taxa só desce,
    # parar cedo não deixa o modelo num ponto de taxa alta.
    passos, aquecer = args.epocas * len(treino), len(treino)
    agenda = torch.optim.lr_scheduler.LambdaLR(otim, lambda p: (p + 1) / aquecer if p < aquecer else
                                               0.5 * (1 + np.cos(np.pi * (p - aquecer) / max(1, passos - aquecer))))
    escala = torch.amp.GradScaler(enabled=disp.type == "cuda")

    SAIDA.mkdir(exist_ok=True)
    melhor, melhor_epoca, historico = -1.0, 0, []
    perda_val_fn = nn.CrossEntropyLoss()
    registrar("inicio", epocas=args.epocas, paciencia=args.paciencia, lote=args.lote, lotes_por_epoca=len(treino),
              classes=ORDEM, nomes=[CLASSES[c]["nome"] for c in ORDEM], modelo="ConvNeXt-Tiny (ImageNet)",
              dispositivo=torch.cuda.get_device_name(0) if disp.type == "cuda" else "CPU",
              fotos={g: len(i) for g, i in grupos.items()},
              por_classe={g: [sum(1 for _, r in i if r == k) for k in range(len(ORDEM))] for g, i in grupos.items()})
    for epoca in range(1, args.epocas + 1):
        modelo.train()
        inicio, soma, acertos, n = time.time(), 0.0, 0, 0
        for b, (x, y) in enumerate(treino, 1):
            t0 = time.time()
            x, y = x.to(disp, non_blocking=True), y.to(disp, non_blocking=True)
            with torch.autocast(disp.type, enabled=disp.type == "cuda"):
                saida = modelo(x)
                perda = perda_fn(saida, y)
            otim.zero_grad(set_to_none=True)
            escala.scale(perda).backward()
            escala.step(otim)
            escala.update()
            agenda.step()
            certos = (saida.argmax(1) == y).sum().item()
            soma, acertos, n = soma + perda.item() * len(y), acertos + certos, n + len(y)
            registrar("lote", epoca=epoca, lote=b, perda=round(perda.item(), 4), acuracia=round(certos / len(y), 4),
                      lr=otim.param_groups[0]["lr"], imagens_s=round(len(y) / max(1e-6, time.time() - t0), 1),
                      memoria_mb=round(torch.cuda.max_memory_allocated() / 2**20) if disp.type == "cuda" else None)
        lg, yv = logits_de(modelo, valid, disp)
        pred_val = lg.argmax(1)
        bal = acuracia_balanceada(pred_val, yv)
        perda_val = perda_val_fn(lg, yv).item()
        historico.append({"epoca": epoca, "perda_treino": round(soma / n, 4), "perda_validacao": round(perda_val, 4),
                          "validacao_balanceada": round(bal, 4)})
        marca, melhorou = "", bal > melhor + args.melhora_minima
        if melhorou:
            melhor, melhor_epoca, marca = bal, epoca, "  *"
            torch.save(modelo.state_dict(), SAIDA / "pesos.pt")
        registrar("epoca", epoca=epoca, perda_treino=soma / n, acuracia_treino=acertos / n, perda_validacao=perda_val,
                  acuracia_validacao=(pred_val == yv).float().mean().item(), validacao_balanceada=bal,
                  revocacao_validacao=[(pred_val[yv == k] == k).float().mean().item() for k in range(len(ORDEM))],
                  lr=otim.param_groups[0]["lr"], segundos=time.time() - inicio, melhorou=melhorou,
                  melhor_epoca=melhor_epoca, melhor=melhor, sem_melhora=epoca - melhor_epoca)
        print(f"época {epoca:>2}  perda treino {soma / n:.3f}  perda validação {perda_val:.3f}"
              f"  acurácia balanceada {bal:.3f}  {time.time() - inicio:.0f} s{marca}", flush=True)
        if epoca - melhor_epoca >= args.paciencia:
            print(f"Parando: {args.paciencia} épocas sem melhora desde a época {melhor_epoca}")
            registrar("parada", epoca=epoca, melhor_epoca=melhor_epoca)
            break

    modelo.load_state_dict(torch.load(SAIDA / "pesos.pt", map_location=disp))
    registrar("teste", melhor_epoca=melhor_epoca)
    lg_val, y_val = logits_de(modelo, valid, disp)
    temperatura = ajustar_temperatura(lg_val, y_val)
    limite = escolher_limite((lg_val / temperatura).softmax(1), y_val)
    lg_teste, y_teste = logits_de(modelo, teste, disp)
    rel = relatorio((lg_teste / temperatura).softmax(1), y_teste, limite)
    rel.update({"modelo": "convnext_tiny (ImageNet) ajustada", "temperatura": round(temperatura, 3),
                "melhor_validacao_balanceada": round(melhor, 4), "melhor_epoca": melhor_epoca,
                "epocas_rodadas": len(historico), "historico": historico,
                "fotos_treino": len(grupos["treino"]), "fotos_validacao": len(grupos["validacao"])})
    torch.save({"pesos": modelo.state_dict(), "classes": ORDEM, "temperatura": temperatura, "limite": limite},
               SAIDA / "modelo.pt")
    (SAIDA / "pesos.pt").unlink()
    (SAIDA / "metricas.json").write_text(json.dumps(rel, indent=2, ensure_ascii=False), encoding="utf-8")
    desenhar_confusao(rel["confusao"]["linhas_real_colunas_previsto"], SAIDA / "confusao.png")
    registrar("fim", **{k: v for k, v in rel.items() if k != "historico"})
    print(json.dumps({k: v for k, v in rel.items() if k not in ("confusao", "historico")}, indent=2,
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
