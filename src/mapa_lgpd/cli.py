"""Linha de comando: ``mapa-lgpd varrer | relatorio | mascarar | tipos``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from mapa_lgpd import __version__
from mapa_lgpd.detectores import LIMIAR_PADRAO, TIPOS
from mapa_lgpd.mascaramento import (
    ENV_CHAVE_PADRAO, ESTRATEGIAS, ChaveAusente, Mascarador, carregar_chave, mascarar_arquivo,
)
from mapa_lgpd.relatorio import FORMATOS, carregar_json, gerar_relatorios
from mapa_lgpd.varredura import Varredor

PASTA_SAIDA_PADRAO = "relatorio-mapa-lgpd"


def _lista(valor: str | None) -> list[str]:
    return [v.strip() for v in valor.split(",") if v.strip()] if valor else []


def _tipos(valor: str | None) -> list[str] | None:
    tipos = [t.upper() for t in _lista(valor)]
    desconhecidos = [t for t in tipos if t not in TIPOS]
    if desconhecidos:
        raise argparse.ArgumentTypeError(
            f"tipos desconhecidos: {', '.join(desconhecidos)} (veja 'mapa-lgpd tipos')")
    return tipos or None


def _limiar(valor: str) -> float:
    v = float(valor)
    if not 0 <= v <= 1:
        raise argparse.ArgumentTypeError("o limiar deve ficar entre 0 e 1")
    return v


def _formatos(valor: str) -> list[str]:
    fmts = [f.lower() for f in _lista(valor)]
    invalidos = [f for f in fmts if f not in FORMATOS]
    if invalidos or not fmts:
        raise argparse.ArgumentTypeError(f"formatos válidos: {', '.join(FORMATOS)}")
    return fmts


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mapa-lgpd",
        description="Mapeia dados pessoais brasileiros em arquivos e bancos e gera o inventário LGPD.",
    )
    p.add_argument("--versao", "--version", action="version", version=f"mapa-lgpd {__version__}")
    sub = p.add_subparsers(dest="comando", required=True)

    v = sub.add_parser("varrer", help="varre pastas, arquivos e bancos e gera o relatório")
    v.add_argument("alvos", nargs="*", help="pastas ou arquivos a varrer")
    v.add_argument("--banco", action="append", default=[], metavar="URL",
                   help="URL do banco (sqlite:///arquivo.db; postgresql://... e mysql+pymysql://... "
                        "com o extra [bancos]). Pode repetir.")
    v.add_argument("--saida", default=PASTA_SAIDA_PADRAO, help="pasta dos relatórios (padrão: %(default)s)")
    v.add_argument("--formatos", type=_formatos, default=list(FORMATOS), help="html,json,csv (padrão: todos)")
    v.add_argument("--ignorar", action="append", default=[], metavar="GLOB",
                   help="padrão glob a ignorar (ex.: '*.log', 'backup/*'). Pode repetir.")
    v.add_argument("--limiar", type=_limiar, default=LIMIAR_PADRAO,
                   help="score mínimo de 0 a 1 (padrão: %(default)s)")
    v.add_argument("--tipos", type=_tipos, default=None, help="só estes tipos (ex.: CPF,EMAIL)")
    v.add_argument("--limite-linhas", type=int, default=None, metavar="N",
                   help="máximo de linhas lidas por tabela de banco")
    v.add_argument("-q", "--quieto", action="store_true", help="não lista os arquivos durante a varredura")

    r = sub.add_parser("relatorio", help="gera HTML/JSON/CSV a partir de um inventario.json")
    r.add_argument("entrada", help="inventario.json gerado por 'mapa-lgpd varrer'")
    r.add_argument("--saida", default=PASTA_SAIDA_PADRAO, help="pasta de saída (padrão: %(default)s)")
    r.add_argument("--formatos", type=_formatos, default=["html", "csv"], help="padrão: html,csv")

    m = sub.add_parser("mascarar", help="gera uma cópia do arquivo com os dados pessoais tratados")
    m.add_argument("arquivo")
    m.add_argument("--saida", required=True, help="arquivo de saída (precisa ser diferente da entrada)")
    m.add_argument("--estrategia", choices=ESTRATEGIAS, default="mascarar")
    m.add_argument("--tipos", type=_tipos, default=None,
                   help="só estes tipos (padrão: todos menos DADO_SENSIVEL)")
    m.add_argument("--chave-env", default=ENV_CHAVE_PADRAO,
                   help="variável de ambiente com a chave do HMAC (padrão: %(default)s)")
    m.add_argument("--limiar", type=_limiar, default=LIMIAR_PADRAO)

    sub.add_parser("tipos", help="lista os tipos de dado detectados")
    return p


def _cmd_varrer(a: argparse.Namespace) -> int:
    if not a.alvos and not a.banco:
        print("erro: informe uma pasta/arquivo ou --banco URL", file=sys.stderr)
        return 2
    for alvo in a.alvos:
        if not Path(alvo).exists():
            print(f"erro: caminho não encontrado: {alvo}", file=sys.stderr)
            return 2
    saida = Path(a.saida)
    ignorar = list(a.ignorar)
    # não varrer a própria pasta de relatórios se ela estiver dentro do alvo
    ignorar.append(saida.name)

    def progresso(nome: str) -> None:
        if not a.quieto:
            print(f"  varrendo {nome}", file=sys.stderr)

    varredor = Varredor(limiar=a.limiar, tipos=a.tipos, ignorar=ignorar,
                        limite_linhas=a.limite_linhas, ao_varrer=progresso)
    inv = varredor.varrer(a.alvos, a.banco)
    gerados = gerar_relatorios(inv, saida, a.formatos)
    e = inv["estatisticas"]
    print(f"{e['fontes_varridas']} fontes varridas, {e['fontes_com_dados']} com dados pessoais "
          f"({e['fontes_risco_alto']} de risco alto), {e['total_ocorrencias']} ocorrências.")
    for cat in inv["resumo_por_categoria"]:
        tipos = ", ".join(f"{t['rotulo']}: {t['ocorrencias']}" for t in cat["tipos"])
        print(f"  {cat['categoria']}: {tipos}")
    for aviso in inv["avisos"]:
        print(f"aviso: {aviso}", file=sys.stderr)
    for erro in inv["erros"]:
        print(f"erro ao ler {erro['fonte']}: {erro['erro']}", file=sys.stderr)
    for g in gerados:
        print(f"relatório: {g}")
    return 0


def _cmd_relatorio(a: argparse.Namespace) -> int:
    try:
        inv = carregar_json(a.entrada)
    except (OSError, ValueError) as e:
        print(f"erro: {e}", file=sys.stderr)
        return 2
    for g in gerar_relatorios(inv, a.saida, a.formatos):
        print(f"relatório: {g}")
    return 0


def _cmd_mascarar(a: argparse.Namespace) -> int:
    entrada = Path(a.arquivo)
    if not entrada.is_file():
        print(f"erro: arquivo não encontrado: {entrada}", file=sys.stderr)
        return 2
    try:
        chave = carregar_chave(a.chave_env) if a.estrategia == "pseudonimizar" else None
        m = Mascarador(a.estrategia, chave, a.tipos, a.limiar)
        contagem = mascarar_arquivo(entrada, a.saida, m)
    except (ChaveAusente, ValueError) as e:
        print(f"erro: {e}", file=sys.stderr)
        return 2
    total = sum(contagem.values())
    resumo = ", ".join(f"{TIPOS[t].rotulo}: {n}" for t, n in contagem.most_common()) or "nada encontrado"
    print(f"{total} valores tratados com '{a.estrategia}' ({resumo}).")
    print(f"saída: {a.saida}")
    return 0


def _cmd_tipos(_: argparse.Namespace) -> int:
    for t in TIPOS.values():
        print(f"{t.codigo:<16} {t.rotulo:<38} risco {t.risco:<6} confiança máx. {t.confianca_maxima:<6} "
              f"{t.metodo}")
    return 0


def main(argv: list[str] | None = None) -> int:
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    a = _parser().parse_args(argv)
    comandos = {"varrer": _cmd_varrer, "relatorio": _cmd_relatorio,
                "mascarar": _cmd_mascarar, "tipos": _cmd_tipos}
    return comandos[a.comando](a)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
