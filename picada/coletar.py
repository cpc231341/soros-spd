"""Baixa as fotos de treino do iNaturalist.

Usa só observações com grau de pesquisa (espécie confirmada por outras pessoas)
e fotos com licença aberta (CC0, CC-BY, CC-BY-NC). O arquivo
``dados/fotos.csv`` guarda autor e licença de cada foto, para dar o crédito.

A separação em treino (60%), validação (20%) e teste (20%) é feita por observação: as fotos de
uma mesma observação (o mesmo animal) caem sempre no mesmo grupo. Sem isso, o
teste teria fotos quase iguais às do treino e a acurácia sairia inflada.

    python coletar.py            # lista as observações e baixa as fotos
"""
from __future__ import annotations

import csv
import hashlib
import json
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from classes import CLASSES

API = "https://api.inaturalist.org/v1"
AGENTE = "picada-classificador/0.1 (projeto academico)"
AMERICA_DO_SUL = 97389
LICENCAS = "cc0,cc-by,cc-by-nc"
RAIZ = Path(__file__).resolve().parent
DADOS = RAIZ / "dados"

# Para cada classe: (táxon, nível, restringir à América do Sul, observações, fotos por observação).
# As falsas-corais (Oxyrhopus, Anilius) entram nas não peçonhentas de propósito, porque são
# o erro mais perigoso: confundir coral verdadeira com falsa.
FONTES = {
    "botropico": [("Bothrops", "genus", True, 900, 1)],
    "laquetico": [("Lachesis", "genus", False, 450, 3)],
    "crotalico": [("Crotalus durissus", "species", False, 900, 1)],
    "elapidico": [("Micrurus", "genus", True, 900, 1)],
    "escorpionico": [("Tityus", "genus", False, 900, 1)],
    "nao_peconhenta": [("Colubridae", "family", True, 500, 1), ("Boidae", "family", True, 200, 1),
                       ("Oxyrhopus", "genus", True, 150, 1), ("Anilius", "genus", False, 80, 1)],
}


def _obter(caminho: str, **params) -> dict:
    url = f"{API}/{caminho}?{urllib.parse.urlencode(params)}"
    for tentativa in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENTE}), timeout=60) as r:
                return json.load(r)
        except OSError:
            time.sleep(5 * (tentativa + 1))
    raise RuntimeError(f"falhou: {url}")


def taxon_id(nome: str, nivel: str) -> int:
    for t in _obter("taxa", q=nome, rank=nivel, per_page=10)["results"]:
        if t["name"] == nome:
            return t["id"]
    raise KeyError(nome)


def grupo(obs_id: int) -> str:
    """60% treino, 20% validação, 20% teste, fixo para cada observação."""
    x = int(hashlib.sha1(str(obs_id).encode()).hexdigest(), 16) % 100
    return "treino" if x < 60 else "validacao" if x < 80 else "teste"


def listar() -> list[dict]:
    linhas, vistas = [], set()
    for classe, fontes in FONTES.items():
        for nome, nivel, sul, quota, por_obs in fontes:
            tid = taxon_id(nome, nivel)
            time.sleep(1)
            pegas, id_abaixo = 0, None
            while pegas < quota:
                params = dict(taxon_id=tid, quality_grade="research", photos="true", photo_license=LICENCAS,
                              per_page=200, order_by="id", order="desc")
                if sul:
                    params["place_id"] = AMERICA_DO_SUL
                if id_abaixo:
                    params["id_below"] = id_abaixo
                resultados = _obter("observations", **params)["results"]
                time.sleep(1)  # o iNaturalist pede no máximo uma consulta por segundo
                if not resultados:
                    break
                for o in resultados:
                    id_abaixo = o["id"]
                    if o["id"] in vistas or pegas >= quota:
                        continue
                    fotos = [f for f in o.get("photos", []) if f.get("license_code") in LICENCAS.split(",")]
                    if not fotos:
                        continue
                    vistas.add(o["id"])
                    pegas += 1
                    for f in fotos[:por_obs]:
                        linhas.append({"classe": classe, "grupo": grupo(o["id"]), "observacao": o["id"],
                                       "foto": f["id"], "taxon": o["taxon"]["name"],
                                       "url": f["url"].replace("/square.", "/medium."),
                                       "licenca": f["license_code"], "autor": o["user"]["login"]})
            print(f"{classe:>15} {nome:<18} {pegas} observações")
    return linhas


def baixar(linha: dict) -> bool:
    destino = DADOS / "imagens" / linha["classe"] / f"{linha['observacao']}_{linha['foto']}.jpg"
    if destino.exists():
        return True
    destino.parent.mkdir(parents=True, exist_ok=True)
    for tentativa in range(3):
        try:
            req = urllib.request.Request(linha["url"], headers={"User-Agent": AGENTE})
            with urllib.request.urlopen(req, timeout=60) as r:
                destino.write_bytes(r.read())
            return True
        except OSError:
            time.sleep(2 * (tentativa + 1))
    return False


def main() -> None:
    assert set(FONTES) == set(CLASSES)
    DADOS.mkdir(exist_ok=True)
    manifesto = DADOS / "fotos.csv"
    if manifesto.exists():
        linhas = list(csv.DictReader(manifesto.open(encoding="utf-8")))
    else:
        linhas = listar()
        with manifesto.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(linhas[0]))
            w.writeheader()
            w.writerows(linhas)
    print(f"Baixando {len(linhas)} fotos...")
    with ThreadPoolExecutor(8) as ex:
        ok = sum(ex.map(baixar, linhas))
    print(f"{ok} de {len(linhas)} fotos em {DADOS / 'imagens'}")


if __name__ == "__main__":
    main()
