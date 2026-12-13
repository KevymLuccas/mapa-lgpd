"""Detectores de dados pessoais em texto.

Cada detector encontra candidatos por expressão regular, confirma com um
validador (dígito verificador ou formato) e ajusta a pontuação conforme as
palavras de contexto em pt-BR próximas ao valor (ou o nome da coluna/chave).

A função pública é :func:`analisar`.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Iterable, Iterator

from mapa_lgpd import validadores as v
from mapa_lgpd.nomes import CONECTORES, PRENOMES, SOBRENOMES

LIMIAR_PADRAO = 0.5


# ----------------------------------------------------------------- tipos
@dataclass(frozen=True)
class InfoTipo:
    codigo: str
    rotulo: str
    categoria: str
    risco: str  # "alto" | "medio" | "baixo"
    metodo: str
    confianca_maxima: str = "alta"  # "alta" | "media" | "baixa"


TIPOS: dict[str, InfoTipo] = {
    t.codigo: t
    for t in [
        InfoTipo("CPF", "CPF", "Identificação", "medio", "dígito verificador + contexto"),
        InfoTipo("CNPJ", "CNPJ (inclui alfanumérico)", "Pessoa jurídica", "baixo",
                 "dígito verificador (ASCII-48, módulo 11) + contexto"),
        InfoTipo("RG", "RG", "Identificação", "medio", "formato + contexto", "baixa"),
        InfoTipo("CNH", "CNH (registro)", "Identificação", "medio", "dígito verificador + contexto"),
        InfoTipo("TITULO_ELEITOR", "Título de eleitor", "Identificação", "medio",
                 "dígito verificador + UF + contexto"),
        InfoTipo("PIS", "PIS/PASEP/NIT", "Identificação", "medio", "dígito verificador + contexto"),
        InfoTipo("CNS", "Cartão Nacional de Saúde (SUS)", "Identificação", "medio",
                 "dígito verificador + contexto"),
        InfoTipo("TELEFONE", "Telefone", "Contato", "medio", "DDD Anatel + formato + contexto"),
        InfoTipo("EMAIL", "E-mail", "Contato", "medio", "formato"),
        InfoTipo("CEP", "CEP", "Localização", "baixo", "faixa de CEP por UF + contexto"),
        InfoTipo("PLACA", "Placa de veículo", "Veículo", "baixo", "formato antigo/Mercosul + contexto"),
        InfoTipo("CHAVE_PIX", "Chave Pix", "Financeiro", "medio", "UUID v4 + contexto Pix"),
        InfoTipo("CARTAO_CREDITO", "Cartão de crédito", "Financeiro", "alto", "Luhn + bandeira"),
        InfoTipo("DATA_NASCIMENTO", "Data de nascimento", "Pessoal", "medio",
                 "data válida + contexto obrigatório"),
        InfoTipo("NOME", "Nome de pessoa", "Pessoal", "medio",
                 "heurística (lista de prenomes)", "baixa"),
        InfoTipo("DADO_SENSIVEL", "Possível dado sensível (art. 5º, II)", "Sensível", "alto",
                 "palavras-chave", "media"),
    ]
}

PRIORIDADE = [
    "EMAIL", "CNPJ", "CPF", "CARTAO_CREDITO", "CHAVE_PIX", "CNS", "TITULO_ELEITOR", "PIS", "CNH",
    "TELEFONE", "DATA_NASCIMENTO", "CEP", "RG", "PLACA", "NOME",
]
_ORDEM = {t: i for i, t in enumerate(PRIORIDADE)}


@dataclass
class Achado:
    """Um dado pessoal encontrado. ``valor`` é o texto original e nunca vai
    para relatórios; use :func:`mapa_lgpd.mascaramento.mascarar_valor`."""

    tipo: str
    inicio: int
    fim: int
    valor: str
    score: float
    subtipo: str | None = None
    contexto_positivo: bool = False

    @property
    def confianca(self) -> str:
        return rotulo_confianca(self.score, self.tipo)


def rotulo_confianca(score: float, tipo: str) -> str:
    rotulo = "alta" if score >= 0.85 else "media" if score >= 0.65 else "baixa"
    ordem = ["baixa", "media", "alta"]
    teto = TIPOS[tipo].confianca_maxima if tipo in TIPOS else "alta"
    return ordem[min(ordem.index(rotulo), ordem.index(teto))]


# -------------------------------------------------------------- normalização
def normalizar(texto: str) -> str:
    """Minúsculas e sem acentos (preserva o tamanho para texto latino comum)."""
    decomposto = unicodedata.normalize("NFD", texto)
    return "".join(c for c in decomposto if unicodedata.category(c) != "Mn").lower()


def normalizar_cabecalho(nome: str) -> str:
    nome = re.sub(r"([a-z])([A-Z])", r"\1 \2", nome or "")
    nome = normalizar(nome)
    return " " + re.sub(r"[_\-.\[\]$/\\:#]+", " ", nome).strip() + " "


# ------------------------------------------------------------------ contexto
def _rx(*partes: str) -> re.Pattern:
    return re.compile("|".join(partes))


NEG_COMUM = (
    r"\bpedido|\bprotocolo|\bnota fiscal|\bnfe?\b|\bnf-e\b|\bboleto|codigo de barras|\bsku\b"
    r"|\brastreio|\brastreamento|\bordem\b|\border\b|\bfatura|\btransacao|\btimestamp|\bnsu\b"
    r"|\blote\b|\bserie\b|\bserial|\bprocesso\b|\bcodigo\b|\bcod\b|\bid\b|\brenavam|\bchassi"
    r"|\bpatrimonio|\bcontrato\b|\bticket|\bchamado|\bversao\b|\bepoch\b|\bunix\b|\bhash\b"
    r"|\bproduto|\bitem\b|\bconta corrente|\bagencia\b|\btoken\b|\bsessao\b|\brequest"
)

CTX = {
    "CPF": (_rx(r"\bcpf", r"\bc\.p\.f", r"cadastro de pessoas? fisica", r"\bcic\b"), _rx(NEG_COMUM)),
    "CNPJ": (
        _rx(r"\bcnpj", r"\bc\.n\.p\.j", r"pessoa juridica", r"\bempresa", r"\brazao social",
            r"\bfornecedor", r"\bmei\b", r"\bpj\b", r"\bemitente", r"\bprestador", r"\bcliente pj"),
        _rx(NEG_COMUM),
    ),
    "PIS": (_rx(r"\bpis\b", r"\bpasep", r"\bnit\b", r"\bnis\b", r"inscricao do trabalhador",
                r"\besocial"), _rx(NEG_COMUM)),
    "CNH": (_rx(r"\bcnh\b", r"\bhabilitacao", r"carteira de motorista", r"\bmotorista",
                r"\bcondutor", r"registro nacional de habilitacao"), _rx(NEG_COMUM)),
    "TITULO_ELEITOR": (_rx(r"\btitulo", r"\beleitor", r"\beleitoral", r"inscricao eleitoral",
                           r"\bzona\b", r"\bsecao\b"), _rx(NEG_COMUM)),
    "CNS": (_rx(r"\bcns\b", r"cartao (?:nacional )?(?:de )?saude", r"cartao (?:do )?sus",
                r"\bsus\b", r"carteirinha"), _rx(NEG_COMUM)),
    "RG": (_rx(r"\brg\b", r"\br\.g\.", r"\bidentidade", r"registro geral", r"\bssp\b",
               r"orgao emissor", r"\bci\b"), _rx(NEG_COMUM)),
    "TELEFONE": (
        _rx(r"\btel\b", r"\btel\.", r"\btelefone", r"\bfone", r"\bcelular", r"\bcel\b",
            r"\bwhats", r"\bwpp\b", r"\bzap\b", r"\bcontato", r"\blig(?:ar|ou|ue|acao)\b", r"\bmovel", r"\bphone",
            r"\bmobile", r"\bfixo\b", r"\bsms\b", r"\brecado"),
        _rx(NEG_COMUM, r"\bcpf", r"\bcnpj", r"\bpis\b", r"\bnit\b", r"\bcnh\b", r"\btitulo",
            r"\brg\b", r"\bcep\b", r"\bcartao", r"\bvalor", r"r\$", r"\btotal\b",
            r"\bquantidade", r"\bqtd", r"\bcns\b", r"\bsus\b"),
    ),
    "CEP": (
        _rx(r"\bcep\b", r"\bc\.e\.p", r"codigo postal", r"\bendereco", r"\bend\.", r"\brua\b",
            r"\bav\.", r"\bavenida", r"\bbairro", r"\bcidade", r"\blogradouro", r"\bzip"),
        _rx(NEG_COMUM, r"\bcpf", r"\btelefone", r"\bvalor", r"r\$", r"\brg\b"),
    ),
    "PLACA": (
        _rx(r"\bplaca", r"\bveiculo", r"\bcarro\b", r"\bmoto\b", r"\bmotocicleta", r"\bautomovel",
            r"\bfrota", r"\bdetran"),
        _rx(NEG_COMUM, r"\bmodelo\b", r"\bpeca\b", r"\bref\b", r"\breferencia"),
    ),
    "CARTAO_CREDITO": (
        _rx(r"\bcartao", r"\bcredito", r"\bdebito", r"\bvisa\b", r"\bmastercard", r"\bmaster\b",
            r"\belo\b", r"\bamex", r"\bhipercard", r"\bpan\b", r"\bcard\b"),
        _rx(NEG_COMUM),
    ),
    "DATA_NASCIMENTO": (
        _rx(r"\bnasc", r"\bdt\.? ?nasc", r"\bnascid[oa]", r"\baniversario", r"\bd\.n\.",
            r"\bdn\b", r"\bbirth", r"\bdob\b"),
        _rx(r"\bpedido", r"\bemissao", r"\bemitid", r"\bvencimento", r"\bvenc\b", r"\bpagamento",
            r"\bpago\b", r"\bcompra", r"\bentrega", r"\bcadastr", r"\badmissao", r"\bdemissao",
            r"\bcriad", r"\batualizad", r"\bdesde\b", r"\bvalidade", r"\bexpedi", r"\bagendad",
            r"\bconsulta", r"\bprazo", r"\bfatura", r"\bnota\b", r"\bultimo acesso", r"\blogin",
            r"\bcontrata", r"\binicio\b", r"\bfim\b", r"\btermino", r"\bem \d"),
    ),
    "PIX": (_rx(r"\bpix\b", r"chave aleatoria", r"\bevp\b"), None),
    "NOME": (
        _rx(r"\bnome", r"\bcliente", r"\bpaciente", r"\btitular", r"\bresponsavel", r"\bsra?\.",
            r"\bsenhora?\b", r"\bcolaborador", r"\bfuncionari", r"\balun[oa]", r"\bcontato\b",
            r"\bdestinatario", r"\bremetente", r"\bsocio", r"\bmae\b", r"\bpai\b", r"\bfiliacao",
            r"\bassinado", r"\batenciosamente", r"\bdra?\.", r"\bpessoa", r"\bfavorecid",
            r"\bpagador", r"\bbeneficiari", r"\bmotorista", r"\bcandidat"),
        _rx(r"\brua\b", r"\bav\b", r"\bav\.", r"\bavenida", r"\btravessa", r"\balameda",
            r"\bpraca", r"\brodovia", r"\bestrada", r"\bescola", r"\bcolegio", r"\bhospital",
            r"\bedificio", r"\bcondominio", r"\bbairro", r"\bigreja", r"\bfaculdade",
            r"\buniversidade", r"\binstituto", r"\bfundacao", r"\bloja", r"\bfarmacia",
            r"\bposto\b", r"\bclinica", r"\bshopping", r"\bpraia", r"\bparque", r"\bvila\b",
            r"\bjardim\b", r"\bmunicipio", r"\bcidade\b", r"\bnaturalidade", r"\blocalidade",r"\bsao\b", r"\bsanta?\b",
            r"\bsanto\b", r"\bnossa senhora", r"\bponte\b", r"\bestadio", r"\bginasio"),
    ),
}


class Contexto:
    """Avalia palavras de contexto perto de um trecho do texto.

    A palavra mais próxima decide: se uma palavra positiva estiver mais perto
    que uma negativa, o contexto é positivo, e vice-versa. Sem palavras no
    texto, vale o nome da coluna/chave (``cabecalho``).
    """

    def __init__(self, texto: str, cabecalho: str = ""):
        self.texto = texto
        self.cab = normalizar_cabecalho(cabecalho) if cabecalho else ""
        self._cache: dict[tuple[int, int, int, int], tuple[str, str]] = {}

    def _janelas(self, ini: int, fim: int, antes: int, depois: int) -> tuple[str, str]:
        chave = (ini, fim, antes, depois)
        if chave not in self._cache:
            a = normalizar(self.texto[max(0, ini - antes):ini])
            d = normalizar(self.texto[fim:fim + depois])
            self._cache[chave] = (a, d)
        return self._cache[chave]

    @staticmethod
    def _distancia(rx: re.Pattern | None, antes: str, depois: str) -> int | None:
        if rx is None:
            return None
        melhor = None
        for m in rx.finditer(antes):
            dist = len(antes) - m.end()
            melhor = dist if melhor is None else min(melhor, dist)
        m = rx.search(depois)
        if m:
            dist = m.start() + 5  # palavras depois do valor pesam um pouco menos
            melhor = dist if melhor is None else min(melhor, dist)
        return melhor

    def avaliar(self, ini: int, fim: int, chave: str, antes: int = 45, depois: int = 20) -> int:
        """+1 contexto positivo, -1 negativo, 0 neutro.

        Vale primeiro o texto antes do valor (rótulos costumam vir antes). O
        texto depois só conta se não houver nada antes, e só a favor: um
        rótulo logo depois do valor quase sempre pertence ao próximo campo.
        """
        pos, neg = CTX[chave]
        a, d = self._janelas(ini, fim, antes, depois)
        dp = self._distancia(pos, a, "")
        dn = self._distancia(neg, a, "")
        if dp is not None and (dn is None or dp <= dn):
            return 1
        if dn is not None:
            return -1
        if d.lstrip()[:1] in ("(", "-") and self._distancia(pos, "", d[:15]) is not None:
            return 1  # ex.: "529.982.247-25 (CPF)"
        if self.cab:
            if pos.search(self.cab):
                return 1
            if neg is not None and neg.search(self.cab):
                return -1
        return 0


def _pontuar(base: float, ctx: int, bonus: float, penal: float = 0.35) -> float:
    s = base + (bonus if ctx > 0 else -penal if ctx < 0 else 0.0)
    return round(max(0.0, min(1.0, s)), 3)


# ------------------------------------------------------------ expressões
# Fronteiras: não pode estar colado a letra/dígito, nem a "separador+dígito"
# (evita pegar pedaço de um número formatado maior).
_LB = r"(?<![0-9A-Za-z@])(?<![0-9A-Za-z][.\-/])"
_RB = r"(?![0-9A-Za-z@])(?![.\-/][0-9A-Za-z])"

RX_CPF = re.compile(_LB + r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}" + _RB)
RX_CPF_FMT = re.compile(r"^\d{3}\.\d{3}\.\d{3}-\d{2}$")
RX_CNPJ = re.compile(_LB + r"[0-9A-Z]{2}\.?[0-9A-Z]{3}\.?[0-9A-Z]{3}/?[0-9A-Z]{4}-?\d{2}" + _RB)
RX_CNPJ_FMT = re.compile(r"^[0-9A-Z]{2}\.[0-9A-Z]{3}\.[0-9A-Z]{3}/[0-9A-Z]{4}-\d{2}$")
RX_PIS = re.compile(_LB + r"\d{3}\.?\d{5}\.?\d{2}-?\d" + _RB)
RX_PIS_FMT = re.compile(r"^\d{3}\.\d{5}\.\d{2}-\d$")
RX_CNH = re.compile(_LB + r"\d{3} ?\d{3} ?\d{3} ?\d{2}" + _RB)
RX_TITULO = re.compile(_LB + r"\d{4}[ .]?\d{4}[ .]?\d{2}[ .]?\d{2}" + _RB)
RX_CNS = re.compile(_LB + r"[12789]\d{2}[ .]?\d{4}[ .]?\d{4}[ .]?\d{4}" + _RB)
RX_RG_FMT = re.compile(_LB + r"\d{1,2}\.\d{3}\.\d{3}-?[\dXx]" + _RB)
RX_RG_LIVRE = re.compile(_LB + r"\d{1,2}\.?\d{3}\.?\d{3}-?[\dXx]" + _RB)
RX_TELEFONE = re.compile(
    r"(?<![0-9A-Za-z@])(?<![0-9A-Za-z][.\-/])"
    r"(?:\+?55[\s.-]?)?"
    r"(?:\(\s*0?\d{2}\s*\)\s?|0?\d{2}[\s.-]?)?"
    r"(?:9[\s.]?\d{4}|[2-5]\d{3})[\s.-]?\d{4}" + _RB
)
RX_EMAIL = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,252})"
    r"\.[A-Za-z]{2,24}(?![A-Za-z0-9-])"
)
RX_CEP = re.compile(_LB + r"(?:\d{5}-\d{3}|\d{2}\.\d{3}-\d{3}|\d{8})" + _RB)
RX_PLACA = re.compile(r"(?<![0-9A-Za-z\-])[A-Z]{3}-?\d[A-Z0-9]\d{2}(?![0-9A-Za-z])")
RX_CARTAO = re.compile(_LB + r"\d(?:[ -]?\d){12,18}" + _RB)
RX_DATA_BR = re.compile(_LB + r"(\d{1,2})([/.-])(\d{1,2})\2(\d{4})" + r"(?![0-9A-Za-z])(?!\s?\d{1,2}:\d{2})")
RX_DATA_ISO = re.compile(_LB + r"(\d{4})-(\d{2})-(\d{2})(?![0-9A-Za-z:])(?![T ]?\d{2}:\d{2})")
RX_UUID = re.compile(
    r"(?<![0-9A-Za-z-])[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-4[0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}"
    r"-[0-9a-fA-F]{12}(?![0-9A-Za-z-])"
)
RX_PALAVRA = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]+(?:'[A-Za-zÀ-ÖØ-öø-ÿ]+)?")


# --------------------------------------------------------------- detectores
Detector = Callable[[str, Contexto], Iterator[Achado]]


def _det_cpf(texto: str, ctx: Contexto) -> Iterator[Achado]:
    for m in RX_CPF.finditer(texto):
        s = m.group()
        if not v.validar_cpf(s):
            continue
        c = ctx.avaliar(m.start(), m.end(), "CPF")
        base = 0.95 if RX_CPF_FMT.match(s) else 0.7
        yield Achado("CPF", m.start(), m.end(), s, _pontuar(base, c, 0.2), contexto_positivo=c > 0)


def _det_cnpj(texto: str, ctx: Contexto) -> Iterator[Achado]:
    for m in RX_CNPJ.finditer(texto):
        s = m.group()
        if not v.validar_cnpj(s):
            continue
        alfa = v.cnpj_alfanumerico(s)
        formatado = bool(RX_CNPJ_FMT.match(s))
        if formatado:
            base = 0.9 if alfa else 0.95
        else:
            base = 0.5 if alfa else 0.7
        c = ctx.avaliar(m.start(), m.end(), "CNPJ")
        yield Achado("CNPJ", m.start(), m.end(), s, _pontuar(base, c, 0.3),
                     "alfanumerico" if alfa else "numerico", c > 0)


def _det_pis(texto: str, ctx: Contexto) -> Iterator[Achado]:
    for m in RX_PIS.finditer(texto):
        s = m.group()
        if not v.validar_pis(s):
            continue
        c = ctx.avaliar(m.start(), m.end(), "PIS")
        base = 0.85 if RX_PIS_FMT.match(s) else 0.35
        yield Achado("PIS", m.start(), m.end(), s, _pontuar(base, c, 0.5), contexto_positivo=c > 0)


def _det_cnh(texto: str, ctx: Contexto) -> Iterator[Achado]:
    for m in RX_CNH.finditer(texto):
        s = m.group()
        if not v.validar_cnh(s):
            continue
        c = ctx.avaliar(m.start(), m.end(), "CNH")
        yield Achado("CNH", m.start(), m.end(), s, _pontuar(0.35, c, 0.5), contexto_positivo=c > 0)


def _det_titulo(texto: str, ctx: Contexto) -> Iterator[Achado]:
    for m in RX_TITULO.finditer(texto):
        s = m.group()
        if not v.validar_titulo_eleitor(s):
            continue
        c = ctx.avaliar(m.start(), m.end(), "TITULO_ELEITOR")
        base = 0.45 if " " in s else 0.35
        uf = v.UF_TITULO[int(v.limpar(s)[8:10])]
        yield Achado("TITULO_ELEITOR", m.start(), m.end(), s, _pontuar(base, c, 0.5), uf, c > 0)


def _det_cns(texto: str, ctx: Contexto) -> Iterator[Achado]:
    for m in RX_CNS.finditer(texto):
        s = m.group()
        if not v.validar_cns(s):
            continue
        c = ctx.avaliar(m.start(), m.end(), "CNS")
        base = 0.55 if " " in s else 0.4
        sub = "definitivo" if s[0] in "12" else "provisorio"
        yield Achado("CNS", m.start(), m.end(), s, _pontuar(base, c, 0.45), sub, c > 0)


def _det_rg(texto: str, ctx: Contexto) -> Iterator[Achado]:
    vistos: set[int] = set()
    for m in RX_RG_FMT.finditer(texto):
        vistos.add(m.start())
        c = ctx.avaliar(m.start(), m.end(), "RG")
        yield Achado("RG", m.start(), m.end(), m.group(), _pontuar(0.45, c, 0.35), contexto_positivo=c > 0)
    for m in RX_RG_LIVRE.finditer(texto):
        if m.start() in vistos:
            continue
        c = ctx.avaliar(m.start(), m.end(), "RG")
        if c > 0:  # RG sem máscara só com contexto explícito
            yield Achado("RG", m.start(), m.end(), m.group(), 0.6, contexto_positivo=True)


def _det_telefone(texto: str, ctx: Contexto) -> Iterator[Achado]:
    for m in RX_TELEFONE.finditer(texto):
        s = m.group()
        norm = v.normalizar_telefone(s)
        if norm is None:
            continue
        formatado = bool(re.search(r"[()+\-]", s)) or bool(re.search(r"\d\s\d", s))
        com_ddd = len(norm) >= 10
        if formatado and com_ddd:
            base = 0.75
        elif formatado:
            base = 0.5 if len(norm) == 9 else 0.4
        else:
            base = 0.35
        c = ctx.avaliar(m.start(), m.end(), "TELEFONE")
        sub = "celular" if norm[-9:-8] == "9" and len(norm) in (9, 11) else "fixo"
        yield Achado("TELEFONE", m.start(), m.end(), s, _pontuar(base, c, 0.4), sub, c > 0)


def _det_email(texto: str, ctx: Contexto) -> Iterator[Achado]:
    for m in RX_EMAIL.finditer(texto):
        s = m.group().rstrip(".")
        if v.validar_email(s):
            yield Achado("EMAIL", m.start(), m.start() + len(s), s, 0.9)


def _det_cep(texto: str, ctx: Contexto) -> Iterator[Achado]:
    for m in RX_CEP.finditer(texto):
        s = m.group()
        uf = v.uf_do_cep(s)
        if uf is None:
            continue
        c = ctx.avaliar(m.start(), m.end(), "CEP")
        base = 0.55 if "-" in s else 0.25
        yield Achado("CEP", m.start(), m.end(), s, _pontuar(base, c, 0.4), uf, c > 0)


def _det_placa(texto: str, ctx: Contexto) -> Iterator[Achado]:
    for m in RX_PLACA.finditer(texto):
        s = m.group()
        if not v.validar_placa(s):
            continue
        mercosul = v.placa_mercosul(s)
        base = 0.55 if mercosul else (0.5 if "-" in s else 0.4)
        c = ctx.avaliar(m.start(), m.end(), "PLACA")
        yield Achado("PLACA", m.start(), m.end(), s, _pontuar(base, c, 0.3),
                     "mercosul" if mercosul else "antiga", c > 0)


def _det_cartao(texto: str, ctx: Contexto) -> Iterator[Achado]:
    for m in RX_CARTAO.finditer(texto):
        s = m.group()
        if not v.validar_cartao(s):
            continue
        digitos = v.limpar(s)
        c = ctx.avaliar(m.start(), m.end(), "CARTAO_CREDITO")
        base = 0.85 if re.search(r"[ -]", s) else 0.65
        yield Achado("CARTAO_CREDITO", m.start(), m.end(), s, _pontuar(base, c, 0.15, 0.45),
                     v.bandeira_cartao(digitos), c > 0)


def _det_data_nascimento(texto: str, ctx: Contexto) -> Iterator[Achado]:
    for rx, ordem in ((RX_DATA_BR, "dma"), (RX_DATA_ISO, "amd")):
        for m in rx.finditer(texto):
            if ordem == "dma":
                dia, mes, ano = int(m.group(1)), int(m.group(3)), int(m.group(4))
            else:
                ano, mes, dia = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if not v.validar_data_nascimento(dia, mes, ano):
                continue
            c = ctx.avaliar(m.start(), m.end(), "DATA_NASCIMENTO", antes=35)
            if c > 0:
                yield Achado("DATA_NASCIMENTO", m.start(), m.end(), m.group(), 0.8, contexto_positivo=True)


def _det_pix_evp(texto: str, ctx: Contexto) -> Iterator[Achado]:
    for m in RX_UUID.finditer(texto):
        s = m.group()
        if not v.validar_uuid4(s):
            continue
        c = ctx.avaliar(m.start(), m.end(), "PIX", antes=40)
        if c > 0:
            yield Achado("CHAVE_PIX", m.start(), m.end(), s, 0.9, "EVP", True)


def _capitalizada(p: str) -> bool:
    return p[0].isupper() and (p[1:].islower() or p.isupper()) and len(p) > 1


def _det_nome(texto: str, ctx: Contexto) -> Iterator[Achado]:
    palavras = list(RX_PALAVRA.finditer(texto))
    i = 0
    while i < len(palavras):
        m = palavras[i]
        p = m.group()
        if not (_capitalizada(p) and normalizar(p) in PRENOMES):
            i += 1
            continue
        # anterior colado a palavra capitalizada que não é nome -> provável nome de lugar/empresa
        j = i + 1
        fim = m.end()
        sobrenomes = 0
        conhecidos = 0
        while j < len(palavras):
            entre = texto[palavras[j - 1].end():palavras[j].start()]
            if entre not in (" ",):
                break
            q = palavras[j].group()
            nq = normalizar(q)
            if nq in CONECTORES and j + 1 < len(palavras) and _capitalizada(palavras[j + 1].group()) \
                    and texto[palavras[j].end():palavras[j + 1].start()] == " ":
                j += 1
                continue
            if not _capitalizada(q) or sobrenomes >= 5:
                break
            sobrenomes += 1
            conhecidos += nq in SOBRENOMES or nq in PRENOMES
            fim = palavras[j].end()
            j += 1
        ini = m.start()
        c = ctx.avaliar(ini, fim, "NOME", antes=30, depois=0)
        celula_inteira = texto.strip() == texto[ini:fim]
        if sobrenomes == 0 and not (c > 0 and celula_inteira):
            i += 1
            continue
        base = 0.5 if sobrenomes else 0.35
        if conhecidos:
            base += 0.1
        if celula_inteira and c > 0:
            base += 0.1
        yield Achado("NOME", ini, fim, texto[ini:fim], _pontuar(base, c, 0.25, 0.45), contexto_positivo=c > 0)
        i = j


# ------------------------------------------------------- dados sensíveis
SENSIVEIS: dict[str, list[str]] = {
    "saude": [
        r"diagnostic\w*", r"cid[- ]?10", r"\bcid\b", r"doenca\w*", r"enfermidade", r"\bhiv\b",
        r"soropositiv\w*", r"\baids\b", r"cancer", r"oncologic\w*", r"tumor", r"diabet\w*",
        r"hipertens\w*", r"depressao", r"ansiedade generalizada", r"esquizofreni\w*", r"bipolar",
        r"transtorno\w*", r"gestante", r"gravidez", r"gravida", r"prontuario\w*", r"laudo medico",
        r"atestado medico", r"medicament\w*", r"quimioterapia", r"radioterapia", r"hepatite",
        r"tuberculose", r"deficiencia", r"\bpcd\b", r"tipo sanguineo", r"internacao", r"cirurgia",
        r"psiquiatr\w*", r"autis\w*", r"alergi\w*", r"epilepsia", r"cardiopatia", r"dependencia quimica",
    ],
    "religiao": [
        r"religiao", r"religios[oa]", r"conviccao religiosa", r"igreja", r"evangelic[oa]",
        r"catolic[oa]", r"espirita", r"umbanda", r"candomble", r"budista", r"judaic[oa]",
        r"\bjudeu\b", r"\bjudia\b", r"muculman[oa]", r"islamic[oa]", r"\bateu\b", r"\bateia\b",
        r"testemunha de jeova", r"dizimo", r"congregacao",
    ],
    "filiacao_sindical": [
        r"sindicat\w*", r"sindicaliza\w*", r"filiacao sindical", r"contribuicao sindical",
        r"mensalidade sindical",
    ],
    "origem_racial_etnica": [
        r"\braca\b", r"cor/raca", r"raca/cor", r"cor ou raca", r"\betnia\b", r"etnic[oa]",
        r"\bpard[oa]\b", r"indigena", r"quilombola", r"afrodescendente", r"origem racial",
        r"autodeclarad[oa] (?:pret|pard|indigena|amarel|branc)\w*",
    ],
    "biometria": [
        r"biometri\w*", r"impressao digital", r"impressoes digitais", r"reconhecimento facial",
        r"\biris\b", r"template biometrico", r"geometria da mao", r"face ?id",
    ],
    "genetico": [r"\bdna\b", r"genetic[oa]", r"genoma", r"sequenciamento genetico"],
    "opiniao_politica": [
        r"filiacao partidaria", r"filiad[oa] ao partido", r"partido politico", r"opiniao politica",
        r"orientacao politica", r"militante",
    ],
    "vida_sexual": [
        r"orientacao sexual", r"homossexual", r"bissexual", r"heterossexual", r"\blgbt\w*",
        r"vida sexual", r"\bgay\b", r"\blesbica\b",
    ],
}
RX_SENSIVEIS = {
    cat: re.compile(r"(?<![a-z0-9])(?:" + "|".join(p for p in pals) + r")(?![a-z0-9])")
    for cat, pals in SENSIVEIS.items()
}
_CAB_SENSIVEL = {
    "saude": re.compile(r" (?:cid|diagnostico|doenca|doencas|condicao de saude|alergias?|deficiencia"
                        r"|tipo sanguineo|medicamentos?|comorbidades?|prontuario|laudo|exame) "),
    "religiao": re.compile(r" (?:religiao|crenca|igreja) "),
    "filiacao_sindical": re.compile(r" (?:sindicato|sindicalizado|filiacao sindical) "),
    "origem_racial_etnica": re.compile(r" (?:raca|cor raca|raca cor|etnia) "),
    "biometria": re.compile(r" (?:biometria|impressao digital|template biometrico|face template) "),
    "genetico": re.compile(r" (?:dna|genetico|genotipo) "),
    "opiniao_politica": re.compile(r" (?:partido|filiacao partidaria) "),
    "vida_sexual": re.compile(r" (?:orientacao sexual) "),
}
_VAZIOS = {"", "-", "null", "none", "n/a", "na", "nan"}


def _det_sensivel(texto: str, ctx: Contexto) -> Iterator[Achado]:
    norm = normalizar(texto)
    mesma_medida = len(norm) == len(texto)
    cat_cabecalho = None
    if ctx.cab and norm.strip() not in _VAZIOS:
        for cat, rx in _CAB_SENSIVEL.items():
            if rx.search(ctx.cab):
                cat_cabecalho = cat
                inicio = len(texto) - len(texto.lstrip())
                yield Achado("DADO_SENSIVEL", inicio, len(texto.rstrip()), texto.strip(), 0.65, cat, True)
                break
    for cat, rx in RX_SENSIVEIS.items():
        if cat == cat_cabecalho:
            continue  # a célula inteira já foi marcada pela coluna
        for m in rx.finditer(norm):
            ini, fim = (m.start(), m.end()) if mesma_medida else (0, len(texto))
            yield Achado("DADO_SENSIVEL", ini, fim, texto[ini:fim], 0.6, cat)


DETECTORES_PRIMARIOS: dict[str, Detector] = {
    "CPF": _det_cpf,
    "CNPJ": _det_cnpj,
    "PIS": _det_pis,
    "CNH": _det_cnh,
    "TITULO_ELEITOR": _det_titulo,
    "CNS": _det_cns,
    "RG": _det_rg,
    "TELEFONE": _det_telefone,
    "EMAIL": _det_email,
    "CEP": _det_cep,
    "PLACA": _det_placa,
    "CARTAO_CREDITO": _det_cartao,
    "DATA_NASCIMENTO": _det_data_nascimento,
    "CHAVE_PIX": _det_pix_evp,
    "NOME": _det_nome,
}

_PIX_DERIVADOS = {"CPF", "CNPJ", "TELEFONE", "EMAIL"}


def _resolver_sobreposicao(candidatos: list[Achado]) -> list[Achado]:
    ordenados = sorted(
        candidatos,
        key=lambda a: (-int(a.contexto_positivo), -a.score, _ORDEM.get(a.tipo, 99), a.inicio),
    )
    aceitos: list[Achado] = []
    for a in ordenados:
        if all(a.fim <= b.inicio or a.inicio >= b.fim for b in aceitos):
            aceitos.append(a)
    return aceitos


def analisar(
    texto: str,
    contexto: str = "",
    limiar: float = LIMIAR_PADRAO,
    tipos: Iterable[str] | None = None,
) -> list[Achado]:
    """Encontra dados pessoais em ``texto``.

    ``contexto`` é o nome da coluna, chave JSON ou campo de onde o texto veio;
    ele vale como palavra de contexto quando o próprio texto não tem nenhuma.
    """
    if not texto or not texto.strip():
        return []
    filtro = {t.upper() for t in tipos} if tipos else None
    ctx = Contexto(texto, contexto)
    candidatos: list[Achado] = []
    for tipo, det in DETECTORES_PRIMARIOS.items():
        candidatos.extend(a for a in det(texto, ctx) if a.score >= limiar)
    aceitos = _resolver_sobreposicao(candidatos)

    extras: list[Achado] = []
    for a in aceitos:
        if a.tipo in _PIX_DERIVADOS and ctx.avaliar(a.inicio, a.fim, "PIX", antes=40) > 0:
            extras.append(Achado("CHAVE_PIX", a.inicio, a.fim, a.valor, a.score, a.tipo, True))
    extras.extend(a for a in _det_sensivel(texto, ctx) if a.score >= limiar)

    resultado = aceitos + extras
    if filtro is not None:
        resultado = [a for a in resultado if a.tipo in filtro]
    return sorted(resultado, key=lambda a: (a.inicio, _ORDEM.get(a.tipo, 99)))
