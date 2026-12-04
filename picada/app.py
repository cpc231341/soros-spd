"""Aplicativo para quem foi picado: foto do animal, provável espécie e onde tem soro.

Roda separado da rede AMpolo. A busca de soro consulta a rota pública
``/api/onde-tem-soro`` de um nó da rede (por padrão o da FVS, na porta 8000).

    python app.py                                   # http://127.0.0.1:8100
    AMPOLO_URL=http://127.0.0.1:8001 python app.py  # consulta outro nó

A identificação é só uma ajuda. Quem decide o soro é a equipe de saúde, pelos
sinais do paciente; o aplicativo nunca diz para esperar ou deixar de ir.
"""
from __future__ import annotations

import io
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import torch
import uvicorn
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError

from classes import CLASSES
from treinar import AVALIACAO, criar_modelo

RAIZ = Path(__file__).resolve().parent
AMPOLO_URL = os.environ.get("AMPOLO_URL", "http://127.0.0.1:8000").rstrip("/")
TAMANHO_MAXIMO = 15 * 1024 * 1024


class Classificador:
    def __init__(self, arquivo: Path):
        dados = torch.load(arquivo, map_location="cpu", weights_only=True)
        self.classes = dados["classes"]
        self.temperatura = float(dados["temperatura"])
        self.limite = float(dados["limite"])
        self.modelo = criar_modelo(pre_treinado=False)
        self.modelo.load_state_dict(dados["pesos"])
        self.modelo.eval()

    @torch.no_grad()
    def __call__(self, img: Image.Image) -> list[tuple[str, float]]:
        x = AVALIACAO(img).unsqueeze(0)
        x = torch.cat([x, x.flip(3)])  # a foto e o espelho dela; a média fica mais estável
        prob = (self.modelo(x) / self.temperatura).softmax(1).mean(0)
        return sorted(zip(self.classes, prob.tolist()), key=lambda c: -c[1])


app = FastAPI(title="AMpolo · Fui picado", version="0.1",
              description="Reconhecimento do animal pela foto e busca de soro na rede AMpolo.")
_classificador: Classificador | None = None


def classificador() -> Classificador:
    global _classificador
    if _classificador is None:
        arquivo = RAIZ / "modelo" / "modelo.pt"
        if not arquivo.exists():
            raise HTTPException(503, "Modelo ainda não treinado: rode python treinar.py")
        _classificador = Classificador(arquivo)
    return _classificador


@app.post("/api/identificar", summary="Recebe a foto e devolve as classes mais prováveis")
async def identificar(foto: UploadFile = File(...)):
    conteudo = await foto.read(TAMANHO_MAXIMO + 1)
    if len(conteudo) > TAMANHO_MAXIMO:
        raise HTTPException(413, "Foto grande demais (máximo de 15 MB)")
    try:
        img = Image.open(io.BytesIO(conteudo))
        img = ImageOps.exif_transpose(img).convert("RGB")  # fotos de celular vêm deitadas no EXIF
    except (UnidentifiedImageError, OSError):
        raise HTTPException(422, "Não consegui abrir a imagem")
    c = classificador()
    ranking = c(img)
    classe, confianca = ranking[0]
    return {
        "classe": classe,
        "confianca": round(confianca, 3),
        "seguro": confianca >= c.limite,
        "limite": c.limite,
        **CLASSES[classe],
        "alternativas": [{"classe": k, "nome": CLASSES[k]["nome"], "confianca": round(p, 3)} for k, p in ranking[:3]],
    }


def _ampolo(caminho: str, params: dict | None = None):
    url = f"{AMPOLO_URL}{caminho}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
    try:
        with urllib.request.urlopen(url, timeout=8) as r:
            return JSONResponse(json.load(r))
    except urllib.error.HTTPError as e:
        raise HTTPException(e.code, "A rede AMpolo recusou a busca")
    except (urllib.error.URLError, OSError):
        raise HTTPException(503, "A rede AMpolo não respondeu. Ligue 192 ou vá à unidade de saúde mais próxima.")


@app.get("/api/onde-tem-soro", summary="Repassa a busca para um nó da rede AMpolo")
def onde_tem_soro(lat: float | None = Query(None, ge=-90, le=90), lon: float | None = Query(None, ge=-180, le=180),
                  local: str | None = Query(None, pattern="^[a-z0-9_-]+$"), agravo: str | None = None):
    if (lat is None or lon is None) and not local:
        raise HTTPException(422, "Informe a localização ou a localidade")
    params = {"lat": lat, "lon": lon} if lat is not None and lon is not None else {"local": local}
    if agravo:
        params["agravo"] = agravo
    return _ampolo("/api/onde-tem-soro", params)


@app.get("/api/localidades", summary="Localidades da rede, para quem não liberou a localização")
def localidades():
    return _ampolo("/api/localidades")


@app.get("/api/modelo", summary="Números do modelo medidos no conjunto de teste")
def sobre_modelo():
    arquivo = RAIZ / "modelo" / "metricas.json"
    if not arquivo.exists():
        raise HTTPException(503, "Modelo ainda não treinado")
    m = json.loads(arquivo.read_text(encoding="utf-8"))
    return {k: m[k] for k in ("fotos", "acuracia", "acuracia_balanceada", "taxa_peconhento_dito_nao_peconhento",
                              "limite_confianca", "cobertura_com_limite", "acuracia_com_limite", "por_classe")}


@app.get("/", include_in_schema=False)
def inicio():
    return FileResponse(RAIZ / "web" / "index.html")


app.mount("/web", StaticFiles(directory=RAIZ / "web"), name="web")

if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORTA", 8100)))
