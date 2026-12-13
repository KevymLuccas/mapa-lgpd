"""Mede precisão e revocação por detector no corpus sintético.

Roda a varredura do mapa-lgpd sobre ``corpus/dados`` e compara cada achado com
o gabarito. Um achado é verdadeiro positivo quando está no mesmo arquivo, na
mesma unidade (linha, célula, chave JSON ou registro de tabela), tem o mesmo
tipo e a posição se sobrepõe à do gabarito. Cada item do gabarito casa com no
máximo um achado.

Uso: python benchmark/avaliar.py [--corpus benchmark/corpus] [--limiar 0.5] [--saida benchmark/resultados.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from mapa_lgpd.detectores import LIMIAR_PADRAO, TIPOS  # noqa: E402
from mapa_lgpd.varredura import Ocorrencia, Varredor  # noqa: E402

CHECKSUM = {"CPF", "CNPJ", "CNH", "TITULO_ELEITOR", "PIS", "CNS", "CARTAO_CREDITO"}


def unidade(oc: Ocorrencia) -> tuple[str, int]:
    """(chave da unidade, deslocamento a somar ao início do achado)."""
    p = oc.posicao
    if oc.tipo_fonte == "csv":
        return f"L{p['linha']}:{p['coluna']}", 0
    if oc.tipo_fonte == "xlsx":
        return f"{p['aba']}:L{p['linha']}:{p['coluna']}", 0
    if "caminho" in p:
        return p["caminho"], 0
    if "tabela" in p and "registro" in p:
        return f"{p['tabela']}:R{p['registro']}:{p['coluna']}", 0
    return f"L{p['linha']}", p.get("deslocamento", 0)


def avaliar(corpus: Path, limiar: float = LIMIAR_PADRAO) -> dict:
    gabarito = [json.loads(linha) for linha in open(corpus / "gabarito.jsonl", encoding="utf-8")]
    iscas = [json.loads(linha) for linha in open(corpus / "iscas.jsonl", encoding="utf-8")]

    esperado: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for g in gabarito:
        esperado[(g["arquivo"], g["unidade"], g["tipo"])].append({**g, "usado": False})

    varredor = Varredor(limiar=limiar)
    vp: dict[str, int] = defaultdict(int)
    fp: dict[str, int] = defaultdict(int)
    exemplos_fp: dict[str, list[str]] = defaultdict(list)
    unidades_com_achado: set[tuple[str, str]] = set()
    for oc in varredor.iterar_caminho(corpus / "dados"):
        und, desloc = unidade(oc)
        a = oc.achado
        ini, fim = a.inicio + desloc, a.fim + desloc
        unidades_com_achado.add((oc.fonte, und))
        casou = False
        for g in esperado.get((oc.fonte, und, a.tipo), []):
            if not g["usado"] and ini < g["fim"] and fim > g["inicio"]:
                g["usado"] = True
                casou = True
                break
        if casou:
            vp[a.tipo] += 1
        else:
            fp[a.tipo] += 1
            if len(exemplos_fp[a.tipo]) < 8:
                exemplos_fp[a.tipo].append(f"{oc.fonte} {und}: {a.valor!r} (score {a.score:.2f})")

    fn: dict[str, int] = defaultdict(int)
    exemplos_fn: dict[str, list[str]] = defaultdict(list)
    for itens in esperado.values():
        for g in itens:
            if not g["usado"]:
                fn[g["tipo"]] += 1
                if len(exemplos_fn[g["tipo"]]) < 8:
                    exemplos_fn[g["tipo"]].append(f"{g['arquivo']} {g['unidade']}: {g['valor']!r}")

    # iscas "disparadas": unidade da isca recebeu algum achado que não está no gabarito
    unidades_gabarito = {(g["arquivo"], g["unidade"]) for g in gabarito}
    iscas_disparadas = [i for i in iscas if (i["arquivo"], i["unidade"]) in unidades_com_achado
                        and (i["arquivo"], i["unidade"]) not in unidades_gabarito]

    por_tipo = {}
    for tipo in TIPOS:
        t_vp, t_fp, t_fn = vp[tipo], fp[tipo], fn[tipo]
        if t_vp + t_fp + t_fn == 0:
            continue
        prec = t_vp / (t_vp + t_fp) if t_vp + t_fp else None
        rev = t_vp / (t_vp + t_fn) if t_vp + t_fn else None
        f1 = 2 * prec * rev / (prec + rev) if prec and rev else None
        por_tipo[tipo] = {
            "rotulo": TIPOS[tipo].rotulo, "gabarito": t_vp + t_fn, "vp": t_vp, "fp": t_fp, "fn": t_fn,
            "precisao": prec, "revocacao": rev, "f1": f1, "checksum": tipo in CHECKSUM,
            "exemplos_fp": exemplos_fp[tipo], "exemplos_fn": exemplos_fn[tipo],
        }
    tot_vp, tot_fp, tot_fn = sum(vp.values()), sum(fp.values()), sum(fn.values())
    return {
        "limiar": limiar,
        "itens_gabarito": len(gabarito),
        "iscas": len(iscas),
        "iscas_que_dispararam_achado": len(iscas_disparadas),
        "exemplos_iscas_disparadas": [f"{i['arquivo']} {i['unidade']}: {i['descricao']}"
                                      for i in iscas_disparadas[:10]],
        "total": {"vp": tot_vp, "fp": tot_fp, "fn": tot_fn,
                  "precisao": tot_vp / (tot_vp + tot_fp) if tot_vp + tot_fp else None,
                  "revocacao": tot_vp / (tot_vp + tot_fn) if tot_vp + tot_fn else None},
        "por_tipo": por_tipo,
        "erros_varredura": varredor.inventario.erros,
    }


def _fmt(x: float | None) -> str:
    return "-" if x is None else f"{x:.3f}"


def tabela_markdown(r: dict) -> str:
    linhas = ["| Tipo | Itens no gabarito | VP | FP | FN | Precisão | Revocação | F1 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for tipo, d in r["por_tipo"].items():
        linhas.append(f"| {d['rotulo']} | {d['gabarito']} | {d['vp']} | {d['fp']} | {d['fn']} | "
                      f"{_fmt(d['precisao'])} | {_fmt(d['revocacao'])} | {_fmt(d['f1'])} |")
    t = r["total"]
    linhas.append(f"| **Total** | {t['vp'] + t['fn']} | {t['vp']} | {t['fp']} | {t['fn']} | "
                  f"{_fmt(t['precisao'])} | {_fmt(t['revocacao'])} | |")
    return "\n".join(linhas)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", default=str(RAIZ / "benchmark" / "corpus"))
    ap.add_argument("--limiar", type=float, default=LIMIAR_PADRAO)
    ap.add_argument("--saida", default=str(RAIZ / "benchmark" / "resultados.json"))
    ap.add_argument("--detalhes", action="store_true", help="mostra exemplos de FP e FN")
    a = ap.parse_args()
    r = avaliar(Path(a.corpus), a.limiar)
    sys.stdout.reconfigure(encoding="utf-8")
    print(tabela_markdown(r))
    print(f"\niscas: {r['iscas']}, iscas que dispararam achado: {r['iscas_que_dispararam_achado']}")
    if a.detalhes:
        for tipo, d in r["por_tipo"].items():
            for e in d["exemplos_fp"]:
                print(f"FP {tipo}: {e}")
            for e in d["exemplos_fn"]:
                print(f"FN {tipo}: {e}")
        for e in r["exemplos_iscas_disparadas"]:
            print(f"ISCA: {e}")
    if r["erros_varredura"]:
        print(f"erros de leitura: {r['erros_varredura']}")
    # o arquivo de resultados não guarda exemplos (eles têm valores sintéticos crus)
    publico = {**r, "por_tipo": {k: {c: x for c, x in d.items() if not c.startswith("exemplos")}
                                 for k, d in r["por_tipo"].items()}}
    publico.pop("exemplos_iscas_disparadas")
    Path(a.saida).write_text(json.dumps(publico, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
