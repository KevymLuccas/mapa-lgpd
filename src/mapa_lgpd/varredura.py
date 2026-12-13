"""Varredura de pastas, arquivos e bancos, e montagem do inventário."""

from __future__ import annotations

import fnmatch
import os
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from mapa_lgpd import __version__
from mapa_lgpd.banco import ler_banco, ler_sqlite, ocultar_senha
from mapa_lgpd.detectores import LIMIAR_PADRAO, PRIORIDADE, TIPOS, Achado, analisar, rotulo_confianca
from mapa_lgpd.leitores import LEITORES, DependenciaAusente, Trecho, tipo_arquivo
from mapa_lgpd.mascaramento import mascarar_valor

IGNORAR_PADRAO = (
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__", ".tox", ".mypy_cache",
    ".pytest_cache", "relatorio-mapa-lgpd",
)
MAX_AMOSTRAS = 3

_IDENTIFICADORES = {"CPF", "RG", "CNH", "TITULO_ELEITOR", "PIS", "CNS"}
_COMPLEMENTOS = {"NOME", "DATA_NASCIMENTO", "TELEFONE", "EMAIL", "CEP"}


@dataclass
class Ocorrencia:
    """Achado com a origem. Só existe em memória: o relatório guarda só agregados mascarados."""

    fonte: str
    tipo_fonte: str
    local: str
    posicao: dict[str, Any]
    achado: Achado


def risco_conjunto(tipos: Iterable[str]) -> str:
    """Risco de um conjunto de tipos encontrados no mesmo local/fonte.

    - alto: dado sensível, cartão de crédito, ou documento de identificação
      junto com pelo menos dois dados complementares (nome, nascimento, contato);
    - médio: algum tipo de risco médio;
    - baixo: só tipos de risco baixo (CNPJ, CEP, placa).
    """
    tipos = set(tipos)
    if not tipos:
        return "nenhum"
    if any(TIPOS[t].risco == "alto" for t in tipos):
        return "alto"
    if tipos & _IDENTIFICADORES and len(tipos & _COMPLEMENTOS) >= 2:
        return "alto"
    if any(TIPOS[t].risco == "medio" for t in tipos):
        return "medio"
    return "baixo"


@dataclass
class _Estatistica:
    contagem: int = 0
    soma: float = 0.0
    maximo: float = 0.0
    amostras: list[str] = field(default_factory=list)
    subtipos: Counter = field(default_factory=Counter)

    def adicionar(self, a: Achado) -> None:
        self.contagem += 1
        self.soma += a.score
        self.maximo = max(self.maximo, a.score)
        if a.subtipo:
            self.subtipos[a.subtipo] += 1
        if len(self.amostras) < MAX_AMOSTRAS:
            amostra = mascarar_valor(a.tipo, a.valor, a.subtipo)
            if amostra not in self.amostras:
                self.amostras.append(amostra)


class Inventario:
    """Agrega ocorrências por fonte, local e tipo."""

    def __init__(self) -> None:
        self.dados: dict[tuple[str, str], dict[str, _Estatistica]] = defaultdict(lambda: defaultdict(_Estatistica))
        self.tipo_fonte: dict[str, str] = {}
        self.fontes_varridas: list[str] = []
        self.ignorados: list[str] = []
        self.erros: list[dict[str, str]] = []
        self.avisos: list[str] = []
        self.trechos = 0

    def adicionar(self, oc: Ocorrencia) -> None:
        self.tipo_fonte[oc.fonte] = oc.tipo_fonte
        self.dados[(oc.fonte, oc.local)][oc.achado.tipo].adicionar(oc.achado)

    def para_dict(self, alvos: list[str], limiar: float) -> dict[str, Any]:
        fontes: dict[str, list[dict[str, Any]]] = defaultdict(list)
        por_tipo: dict[str, dict[str, Any]] = {}
        for (fonte, local), por in sorted(self.dados.items()):
            achados = []
            for tipo in sorted(por, key=lambda t: PRIORIDADE.index(t) if t in PRIORIDADE else 99):
                e = por[tipo]
                media = e.soma / e.contagem
                achados.append({
                    "tipo": tipo,
                    "rotulo": TIPOS[tipo].rotulo,
                    "categoria": TIPOS[tipo].categoria,
                    "contagem": e.contagem,
                    "confianca": rotulo_confianca(media, tipo),
                    "score_medio": round(media, 3),
                    "score_maximo": round(e.maximo, 3),
                    "risco": TIPOS[tipo].risco,
                    "metodo": TIPOS[tipo].metodo,
                    "amostras_mascaradas": list(e.amostras),
                    "subtipos": dict(e.subtipos),
                })
                r = por_tipo.setdefault(tipo, {"ocorrencias": 0, "fontes": set(), "locais": 0})
                r["ocorrencias"] += e.contagem
                r["fontes"].add(fonte)
                r["locais"] += 1
            fontes[fonte].append({"local": local, "risco": risco_conjunto(por), "achados": achados})

        lista_fontes = []
        for fonte, locais in sorted(fontes.items()):
            tipos = {a["tipo"] for loc in locais for a in loc["achados"]}
            lista_fontes.append({
                "fonte": fonte,
                "tipo_fonte": self.tipo_fonte.get(fonte, "?"),
                "risco": risco_conjunto(tipos),
                "tipos": sorted(tipos, key=lambda t: PRIORIDADE.index(t) if t in PRIORIDADE else 99),
                "ocorrencias": sum(a["contagem"] for loc in locais for a in loc["achados"]),
                "locais": locais,
            })
        ordem_risco = {"alto": 0, "medio": 1, "baixo": 2, "nenhum": 3}
        lista_fontes.sort(key=lambda f: (ordem_risco[f["risco"]], f["fonte"]))

        categorias: dict[str, dict[str, Any]] = {}
        for tipo in sorted(por_tipo, key=lambda t: PRIORIDADE.index(t) if t in PRIORIDADE else 99):
            info = TIPOS[tipo]
            cat = categorias.setdefault(info.categoria, {"categoria": info.categoria, "ocorrencias": 0, "tipos": []})
            r = por_tipo[tipo]
            cat["ocorrencias"] += r["ocorrencias"]
            cat["tipos"].append({
                "tipo": tipo, "rotulo": info.rotulo, "ocorrencias": r["ocorrencias"],
                "fontes": len(r["fontes"]), "locais": r["locais"], "risco": info.risco,
                "confianca_maxima": info.confianca_maxima, "metodo": info.metodo,
            })

        tipos_encontrados = set(por_tipo)
        from mapa_lgpd.relatorio import proximos_passos  # import tardio evita ciclo

        return {
            "ferramenta": {"nome": "mapa-lgpd", "versao": __version__},
            "gerado_em": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "alvos": alvos,
            "limiar": limiar,
            "estatisticas": {
                "fontes_varridas": len(self.fontes_varridas),
                "fontes_ignoradas": len(self.ignorados),
                "fontes_com_dados": len(lista_fontes),
                "locais_com_dados": sum(len(f["locais"]) for f in lista_fontes),
                "trechos_analisados": self.trechos,
                "total_ocorrencias": sum(f["ocorrencias"] for f in lista_fontes),
                "fontes_risco_alto": sum(1 for f in lista_fontes if f["risco"] == "alto"),
                "erros": len(self.erros),
            },
            "resumo_por_categoria": list(categorias.values()),
            "fontes": lista_fontes,
            "proximos_passos": proximos_passos(tipos_encontrados),
            "erros": self.erros,
            "avisos": self.avisos,
        }


def _casa(caminho_rel: str, padroes: Iterable[str]) -> bool:
    nome = caminho_rel.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(caminho_rel, p) or fnmatch.fnmatch(nome, p) for p in padroes)


class Varredor:
    def __init__(self, limiar: float = LIMIAR_PADRAO, tipos: Iterable[str] | None = None,
                 ignorar: Iterable[str] = (), limite_linhas: int | None = None,
                 forcar_sqlalchemy: bool = False,
                 ao_varrer: Callable[[str], None] | None = None):
        self.limiar = limiar
        self.tipos = [t.upper() for t in tipos] if tipos else None
        self.ignorar = tuple(IGNORAR_PADRAO) + tuple(ignorar)
        self.limite_linhas = limite_linhas
        self.forcar_sqlalchemy = forcar_sqlalchemy
        self.ao_varrer = ao_varrer
        self.inventario = Inventario()

    # ---------------------------------------------------------------- núcleo
    def _analisar_trechos(self, fonte: str, tipo_fonte: str, trechos: Iterable[Trecho]) -> Iterator[Ocorrencia]:
        for t in trechos:
            self.inventario.trechos += 1
            for a in analisar(t.texto, t.contexto, self.limiar, self.tipos):
                if a.inicio < t.ignorar_antes or (t.ignorar_desde is not None and a.inicio >= t.ignorar_desde):
                    continue
                yield Ocorrencia(fonte, tipo_fonte, t.local, t.posicao, a)

    def _arquivos(self, alvo: Path) -> Iterator[tuple[Path, str]]:
        if alvo.is_file():
            yield alvo, alvo.name
            return
        for raiz, dirs, arquivos in os.walk(alvo):
            rel_raiz = Path(raiz).relative_to(alvo).as_posix()
            rel_raiz = "" if rel_raiz == "." else rel_raiz + "/"
            dirs[:] = sorted(d for d in dirs if not _casa(rel_raiz + d, self.ignorar))
            for nome in sorted(arquivos):
                rel = rel_raiz + nome
                if _casa(rel, self.ignorar):
                    self.inventario.ignorados.append(rel)
                    continue
                yield Path(raiz) / nome, rel

    def iterar_caminho(self, alvo: str | Path) -> Iterator[Ocorrencia]:
        alvo = Path(alvo)
        if not alvo.exists():
            raise FileNotFoundError(f"caminho não encontrado: {alvo}")
        for caminho, rel in self._arquivos(alvo):
            tipo = tipo_arquivo(caminho)
            if tipo is None:
                self.inventario.ignorados.append(rel)
                continue
            if self.ao_varrer:
                self.ao_varrer(rel)
            self.inventario.fontes_varridas.append(rel)
            try:
                if tipo == "sqlite":
                    trechos = ler_sqlite(caminho, self.limite_linhas)
                else:
                    trechos = LEITORES[tipo](caminho)
                yield from self._analisar_trechos(rel, tipo, trechos)
            except DependenciaAusente as e:
                self.inventario.avisos.append(f"{rel}: {e}")
            except Exception as e:  # um arquivo corrompido não derruba a varredura
                self.inventario.erros.append({"fonte": rel, "erro": f"{type(e).__name__}: {e}"})

    def iterar_banco(self, url: str) -> Iterator[Ocorrencia]:
        nome = ocultar_senha(url)
        if self.ao_varrer:
            self.ao_varrer(nome)
        self.inventario.fontes_varridas.append(nome)
        try:
            yield from self._analisar_trechos(nome, "banco", ler_banco(url, self.limite_linhas, self.forcar_sqlalchemy))
        except DependenciaAusente as e:
            self.inventario.avisos.append(f"{nome}: {e}")
        except Exception as e:
            self.inventario.erros.append({"fonte": nome, "erro": f"{type(e).__name__}: {ocultar_senha(str(e))}"})

    # ----------------------------------------------------------- agregação
    def varrer(self, caminhos: Iterable[str | Path] = (), bancos: Iterable[str] = ()) -> dict[str, Any]:
        alvos: list[str] = []
        for c in caminhos:
            alvos.append(str(c))
            for oc in self.iterar_caminho(c):
                self.inventario.adicionar(oc)
        for url in bancos:
            alvos.append(ocultar_senha(url))
            for oc in self.iterar_banco(url):
                self.inventario.adicionar(oc)
        return self.inventario.para_dict(alvos, self.limiar)


def varrer(caminhos: Iterable[str | Path] = (), bancos: Iterable[str] = (), **opcoes: Any) -> dict[str, Any]:
    """Atalho: varre caminhos e bancos e devolve o inventário (dict serializável)."""
    return Varredor(**opcoes).varrer(caminhos, bancos)
