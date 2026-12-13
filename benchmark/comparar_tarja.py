"""Comparação com o tarja nos arquivos de texto livre do corpus sintético.

O tarja (pacote ``tarja``, Apache-2.0) detecta identificadores brasileiros em
texto. Ele não lê planilhas nem bancos, então a comparação usa só os ``.txt``
do corpus (``atendimentos.txt`` e ``anotacoes.txt``), linha a linha, e só os
tipos que as duas ferramentas cobrem. Cada ferramenta roda com a configuração
padrão (mapa-lgpd com limiar 0.5; tarja com ``find(texto)`` sem argumentos).

Chave Pix: o tarja só tem a chave aleatória (EVP). Por isso só itens EVP do
gabarito entram nessa linha; chaves Pix que são CPF/telefone já contam na
linha do próprio tipo.

Rode com o Python do ambiente onde o tarja está instalado:
    python -m venv .venv-tarja
    .venv-tarja/Scripts/python -m pip install tarja
    .venv-tarja/Scripts/python benchmark/comparar_tarja.py
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from mapa_lgpd.detectores import analisar  # noqa: E402
from mapa_lgpd.validadores import validar_uuid4  # noqa: E402

ARQUIVOS = ("atendimentos.txt", "anotacoes.txt")

# entidade do tarja -> tipo do mapa-lgpd
MAPA_TARJA = {
    "BR_CPF": "CPF", "BR_CNPJ": "CNPJ", "BR_CNS": "CNS", "BR_NIS": "PIS",
    "BR_TITULO_ELEITOR": "TITULO_ELEITOR", "BR_CNH": "CNH", "BR_PLACA": "PLACA",
    "BR_PIX_EVP": "PIX_EVP", "BR_TELEFONE": "TELEFONE", "BR_CEP": "CEP", "BR_CARTAO": "CARTAO_CREDITO",
}
COMUNS = list(dict.fromkeys(MAPA_TARJA.values()))


def _gabarito(corpus: Path) -> dict[tuple[str, str, str], list[dict]]:
    esperado: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for linha in open(corpus / "gabarito.jsonl", encoding="utf-8"):
        g = json.loads(linha)
        if g["arquivo"] not in ARQUIVOS:
            continue
        tipo = g["tipo"]
        if tipo == "CHAVE_PIX":
            if not validar_uuid4(g["valor"]):
                continue
            tipo = "PIX_EVP"
        if tipo in COMUNS:
            esperado[(g["arquivo"], g["unidade"], tipo)].append(g)
    return esperado


def _achados_mapa(texto: str) -> list[tuple[str, int, int]]:
    saida = []
    for a in analisar(texto):
        if a.tipo == "CHAVE_PIX":
            if a.subtipo == "EVP":
                saida.append(("PIX_EVP", a.inicio, a.fim))
        elif a.tipo in COMUNS:
            saida.append((a.tipo, a.inicio, a.fim))
    return saida


def _achados_tarja(texto: str) -> list[tuple[str, int, int]]:
    import tarja

    return [(MAPA_TARJA[m.entity], m.start, m.end) for m in tarja.find(texto) if m.entity in MAPA_TARJA]


def medir(corpus: Path, detector) -> dict:
    esperado = _gabarito(corpus)
    usados: set[int] = set()
    vp: dict[str, int] = defaultdict(int)
    fp: dict[str, int] = defaultdict(int)
    for arq in ARQUIVOS:
        with open(corpus / "dados" / arq, encoding="utf-8") as f:
            for n, linha in enumerate(f, start=1):
                texto = linha.rstrip("\n")
                for tipo, ini, fim in detector(texto):
                    alvo = None
                    for g in esperado.get((arq, f"L{n}", tipo), []):
                        if id(g) not in usados and ini < g["fim"] and fim > g["inicio"]:
                            alvo = g
                            break
                    if alvo is None:
                        fp[tipo] += 1
                    else:
                        usados.add(id(alvo))
                        vp[tipo] += 1
    total = defaultdict(int)
    for (_, _, tipo), itens in esperado.items():
        total[tipo] += len(itens)
    resultado = {}
    for tipo in COMUNS:
        t_vp, t_fp, t_fn = vp[tipo], fp[tipo], total[tipo] - vp[tipo]
        resultado[tipo] = {
            "gabarito": total[tipo], "vp": t_vp, "fp": t_fp, "fn": t_fn,
            "precisao": t_vp / (t_vp + t_fp) if t_vp + t_fp else None,
            "revocacao": t_vp / total[tipo] if total[tipo] else None,
        }
    return resultado


def _fmt(x: float | None) -> str:
    return "-" if x is None else f"{x:.3f}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", default=str(RAIZ / "benchmark" / "corpus"))
    ap.add_argument("--saida", default=str(RAIZ / "benchmark" / "comparacao_tarja.json"))
    a = ap.parse_args()
    import tarja

    corpus = Path(a.corpus)
    mapa = medir(corpus, _achados_mapa)
    tj = medir(corpus, _achados_tarja)
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"tarja {tarja.__version__} | arquivos: {', '.join(ARQUIVOS)}\n")
    print("| Tipo | Itens | mapa-lgpd P | mapa-lgpd R | tarja P | tarja R |")
    print("|---|---:|---:|---:|---:|---:|")
    for tipo in COMUNS:
        m, t = mapa[tipo], tj[tipo]
        print(f"| {tipo} | {m['gabarito']} | {_fmt(m['precisao'])} | {_fmt(m['revocacao'])} | "
              f"{_fmt(t['precisao'])} | {_fmt(t['revocacao'])} |")
    print("\nVP/FP/FN:")
    for tipo in COMUNS:
        m, t = mapa[tipo], tj[tipo]
        print(f"  {tipo}: mapa-lgpd {m['vp']}/{m['fp']}/{m['fn']}  tarja {t['vp']}/{t['fp']}/{t['fn']}")
    Path(a.saida).write_text(json.dumps({"tarja_versao": tarja.__version__, "arquivos": ARQUIVOS,
                                         "mapa_lgpd": mapa, "tarja": tj}, ensure_ascii=False, indent=2),
                             encoding="utf-8")


if __name__ == "__main__":
    main()
