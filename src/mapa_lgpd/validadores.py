"""Validadores de documentos e formatos brasileiros.

Cada função recebe uma string (com ou sem máscara) e devolve ``True``/``False``.
Os validadores aceitam apenas os separadores usuais do documento (ponto,
hífen, barra e espaço); qualquer outro caractere invalida a entrada.

Nenhuma função aqui faz consulta externa: validar o dígito verificador prova
que o número é bem-formado, não que ele foi emitido para alguém.
"""

from __future__ import annotations

import re
import uuid
from datetime import date

_SEPARADORES = re.compile(r"[.\-/\s]")
_DIGITOS = re.compile(r"^\d+$")

#: DDDs em uso no Brasil (plano de numeração da Anatel).
DDDS_VALIDOS = frozenset(
    {
        11, 12, 13, 14, 15, 16, 17, 18, 19,
        21, 22, 24, 27, 28,
        31, 32, 33, 34, 35, 37, 38,
        41, 42, 43, 44, 45, 46, 47, 48, 49,
        51, 53, 54, 55,
        61, 62, 63, 64, 65, 66, 67, 68, 69,
        71, 73, 74, 75, 77, 79,
        81, 82, 83, 84, 85, 86, 87, 88, 89,
        91, 92, 93, 94, 95, 96, 97, 98, 99,
    }
)


def limpar(valor: str) -> str:
    """Remove separadores usuais (``. - /`` e espaços)."""
    return _SEPARADORES.sub("", valor or "")


def somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def _digitos(valor: str, tamanho: int) -> list[int] | None:
    limpo = limpar(valor)
    if len(limpo) != tamanho or not _DIGITOS.match(limpo):
        return None
    return [int(c) for c in limpo]


def _dv_mod11(valores: list[int], pesos: list[int]) -> int:
    """Módulo 11 no padrão CPF/CNPJ/PIS: resto 0 ou 1 vira 0, senão 11 - resto."""
    resto = sum(v * p for v, p in zip(valores, pesos)) % 11
    return 0 if resto < 2 else 11 - resto


# --------------------------------------------------------------------------- CPF
def validar_cpf(valor: str) -> bool:
    """CPF: 9 dígitos base + 2 DVs (módulo 11, pesos 10..2 e 11..2)."""
    d = _digitos(valor, 11)
    if d is None or len(set(d)) == 1:
        return False
    dv1 = _dv_mod11(d[:9], list(range(10, 1, -1)))
    dv2 = _dv_mod11(d[:9] + [dv1], list(range(11, 1, -1)))
    return d[9] == dv1 and d[10] == dv2


def calcular_dv_cpf(base9: str) -> str:
    d = [int(c) for c in base9]
    dv1 = _dv_mod11(d, list(range(10, 1, -1)))
    dv2 = _dv_mod11(d + [dv1], list(range(11, 1, -1)))
    return f"{dv1}{dv2}"


#: Região fiscal indicada pelo 9º dígito do CPF.
REGIAO_FISCAL_CPF = {
    "0": "RS",
    "1": "DF, GO, MS, MT, TO",
    "2": "AC, AM, AP, PA, RO, RR",
    "3": "CE, MA, PI",
    "4": "AL, PB, PE, RN",
    "5": "BA, SE",
    "6": "MG",
    "7": "ES, RJ",
    "8": "SP",
    "9": "PR, SC",
}


# -------------------------------------------------------------------------- CNPJ
_CNPJ_FORMATO = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")
_PESOS_CNPJ_1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
_PESOS_CNPJ_2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]


def calcular_dv_cnpj(base12: str) -> str:
    """DVs do CNPJ numérico ou alfanumérico.

    Regra da Receita Federal para o CNPJ alfanumérico: cada caractere vale
    ``código ASCII - 48`` (``0``-``9`` -> 0-9, ``A`` -> 17 ... ``Z`` -> 42) e os
    DVs seguem o módulo 11 tradicional. Para CNPJ só numérico o resultado é
    idêntico ao algoritmo antigo.
    """
    v = [ord(c) - 48 for c in base12]
    dv1 = _dv_mod11(v, _PESOS_CNPJ_1)
    dv2 = _dv_mod11(v + [dv1], _PESOS_CNPJ_2)
    return f"{dv1}{dv2}"


def validar_cnpj(valor: str) -> bool:
    """CNPJ numérico ou alfanumérico (12 caracteres [0-9A-Z] + 2 DVs numéricos).

    Letras precisam estar em maiúsculas, como define a Receita Federal.
    """
    limpo = limpar(valor)
    if not _CNPJ_FORMATO.match(limpo) or len(set(limpo)) == 1:
        return False
    return calcular_dv_cnpj(limpo[:12]) == limpo[12:]


def cnpj_alfanumerico(valor: str) -> bool:
    return any(c.isalpha() for c in limpar(valor))


# ---------------------------------------------------------------- PIS/PASEP/NIT
_PESOS_PIS = [3, 2, 9, 8, 7, 6, 5, 4, 3, 2]


def validar_pis(valor: str) -> bool:
    """PIS/PASEP/NIT: 10 dígitos + DV (módulo 11, pesos 3,2,9..2)."""
    d = _digitos(valor, 11)
    if d is None or len(set(d)) == 1:
        return False
    return d[10] == _dv_mod11(d[:10], _PESOS_PIS)


def calcular_dv_pis(base10: str) -> str:
    return str(_dv_mod11([int(c) for c in base10], _PESOS_PIS))


# --------------------------------------------------------------------------- CNH
def calcular_dv_cnh(base9: str) -> str:
    """DVs do número de registro da CNH (algoritmo DENATRAN, com "desconto").

    1º DV: soma dos 9 dígitos com pesos 9..1, módulo 11; se o resto for >= 10,
    o DV é 0 e aplica-se um desconto de 2 no cálculo do 2º DV.
    2º DV: soma com pesos 1..9, módulo 11, menos o desconto (somando 11 se
    negativo); resultado >= 10 vira 0.
    """
    d = [int(c) for c in base9]
    resto1 = sum(n * p for n, p in zip(d, range(9, 0, -1))) % 11
    desconto = 0
    if resto1 >= 10:
        resto1, desconto = 0, 2
    dv2 = sum(n * p for n, p in zip(d, range(1, 10))) % 11 - desconto
    if dv2 < 0:
        dv2 += 11
    if dv2 >= 10:
        dv2 = 0
    return f"{resto1}{dv2}"


def validar_cnh(valor: str) -> bool:
    d = _digitos(valor, 11)
    if d is None or len(set(d)) == 1:
        return False
    texto = "".join(map(str, d))
    return calcular_dv_cnh(texto[:9]) == texto[9:]


# ---------------------------------------------------------------- Título eleitor
#: Código de UF do título de eleitor (posições 9 e 10). 28 = exterior (ZZ).
UF_TITULO = {
    1: "SP", 2: "MG", 3: "RJ", 4: "RS", 5: "BA", 6: "PR", 7: "CE", 8: "PE",
    9: "SC", 10: "GO", 11: "MA", 12: "PB", 13: "PA", 14: "ES", 15: "PI",
    16: "RN", 17: "AL", 18: "MT", 19: "MS", 20: "DF", 21: "SE", 22: "AM",
    23: "RO", 24: "AC", 25: "AP", 26: "RR", 27: "TO", 28: "ZZ",
}


def _dv_titulo(resto: int, uf: int, excecao_sp_mg: bool) -> int:
    if resto == 10:
        return 0
    if resto == 0 and excecao_sp_mg and uf in (1, 2):
        return 1
    return resto


def calcular_dv_titulo(base10: str, excecao_sp_mg: bool = False) -> str:
    """DVs do título: 1º sobre os 8 dígitos sequenciais (pesos 2..9),
    2º sobre UF + 1º DV (pesos 7, 8, 9); módulo 11, resto 10 vira 0.

    ``excecao_sp_mg`` aplica a variante em que resto 0 vira 1 para SP e MG.
    """
    d = [int(c) for c in base10]
    uf = d[8] * 10 + d[9]
    dv1 = _dv_titulo(sum(n * p for n, p in zip(d[:8], range(2, 10))) % 11, uf, excecao_sp_mg)
    dv2 = _dv_titulo((d[8] * 7 + d[9] * 8 + dv1 * 9) % 11, uf, excecao_sp_mg)
    return f"{dv1}{dv2}"


def validar_titulo_eleitor(valor: str) -> bool:
    """Título de eleitor com 12 dígitos e UF 01-28.

    Aceita as duas convenções que circulam para SP/MG quando o resto é 0
    (DV 0, regra geral; DV 1, variante histórica). Ver README, seção
    "Validação cruzada".
    """
    d = _digitos(valor, 12)
    if d is None or len(set(d)) == 1:
        return False
    texto = "".join(map(str, d))
    uf = d[8] * 10 + d[9]
    if uf not in UF_TITULO:
        return False
    dvs = texto[10:]
    return dvs == calcular_dv_titulo(texto[:10]) or dvs == calcular_dv_titulo(texto[:10], True)


# ------------------------------------------------------------------- CNS (SUS)
def validar_cns(valor: str) -> bool:
    """Cartão Nacional de Saúde (15 dígitos).

    Iniciados em 1 ou 2 (definitivos, derivados do PIS): os 11 primeiros
    dígitos geram o DV por módulo 11 com pesos 15..5; se o DV for 10, soma-se 2
    e o miolo vira ``001``, senão ``000``. Iniciados em 7, 8 ou 9
    (provisórios): a soma ponderada (pesos 15..1) deve ser múltipla de 11.
    """
    d = _digitos(valor, 15)
    if d is None:
        return False
    if d[0] in (1, 2):
        soma = sum(n * p for n, p in zip(d[:11], range(15, 4, -1)))
        dv = 11 - soma % 11
        if dv == 11:
            dv = 0
        meio = [0, 0, 0]
        if dv == 10:
            soma += 2
            dv = 11 - soma % 11
            meio = [0, 0, 1]
        return d[11:] == meio + [dv]
    if d[0] in (7, 8, 9):
        return sum(n * p for n, p in zip(d, range(15, 0, -1))) % 11 == 0
    return False


# ------------------------------------------------------------- Cartão (Luhn)
def luhn_valido(digitos: str) -> bool:
    if not digitos or not _DIGITOS.match(digitos):
        return False
    total = 0
    for i, c in enumerate(reversed(digitos)):
        n = int(c)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def bandeira_cartao(digitos: str) -> str | None:
    """Identifica a bandeira pelo prefixo (IIN) e tamanho. ``None`` se desconhecida."""
    n = len(digitos)
    p2, p4, p6 = int(digitos[:2]), int(digitos[:4]), int(digitos[:6])
    if p6 in (401178, 401179, 431274, 438935, 451416, 457393, 457631, 457632,
              504175, 627780, 636297, 636368) or 506699 <= p6 <= 506778 \
            or 509000 <= p6 <= 509999 or 650031 <= p6 <= 650978 \
            or 651652 <= p6 <= 651679 or 655000 <= p6 <= 655058:
        return "Elo" if n == 16 else None
    if p6 == 606282 or p4 == 3841:
        return "Hipercard" if n in (13, 16, 19) else None
    if digitos[0] == "4":
        return "Visa" if n in (13, 16, 19) else None
    if 51 <= p2 <= 55 or 2221 <= p4 <= 2720:
        return "Mastercard" if n == 16 else None
    if p2 in (34, 37):
        return "American Express" if n == 15 else None
    if 300 <= int(digitos[:3]) <= 305 or p2 in (36, 38, 39):
        return "Diners" if 14 <= n <= 16 else None
    if 3528 <= p4 <= 3589:
        return "JCB" if 16 <= n <= 19 else None
    if p4 == 6011 or p2 == 65 or 644 <= int(digitos[:3]) <= 649:
        return "Discover" if 16 <= n <= 19 else None
    return None


def validar_cartao(valor: str) -> bool:
    """Cartão de crédito: 13-19 dígitos, Luhn e prefixo de bandeira conhecido."""
    limpo = limpar(valor)
    if not (13 <= len(limpo) <= 19) or not _DIGITOS.match(limpo):
        return False
    return luhn_valido(limpo) and bandeira_cartao(limpo) is not None


# ------------------------------------------------------------------- Telefone
def normalizar_telefone(valor: str) -> str | None:
    """Devolve DDD+número (10 ou 11 dígitos) ou só o número (8/9), ou None.

    Celular: 9 + 8 dígitos. Fixo: começa com 2-5 e tem 8 dígitos. DDD precisa
    existir no plano da Anatel.
    """
    d = somente_digitos(valor)
    if len(d) in (12, 13) and d.startswith("55"):
        d = d[2:]
    if len(d) in (11, 12) and d.startswith("0"):  # prefixo de operadora/longa distância
        d = d[1:]
    if len(d) in (10, 11):
        if int(d[:2]) not in DDDS_VALIDOS:
            return None
        numero = d[2:]
    elif len(d) in (8, 9):
        numero = d
    else:
        return None
    if len(numero) == 9 and numero[0] == "9":
        return d
    if len(numero) == 8 and numero[0] in "2345":
        return d
    return None


def validar_telefone(valor: str) -> bool:
    return normalizar_telefone(valor) is not None


# --------------------------------------------------------------------- E-mail
_EMAIL = re.compile(
    r"^(?P<local>[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*)"
    r"@(?P<dominio>(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24})$"
)


def validar_email(valor: str) -> bool:
    if not valor or len(valor) > 254:
        return False
    m = _EMAIL.match(valor)
    return bool(m) and len(m.group("local")) <= 64


# ------------------------------------------------------------------------ CEP
#: Faixas de CEP por UF (5 primeiros dígitos), conforme Correios.
FAIXAS_CEP = [
    (1000, 19999, "SP"), (20000, 28999, "RJ"), (29000, 29999, "ES"),
    (30000, 39999, "MG"), (40000, 48999, "BA"), (49000, 49999, "SE"),
    (50000, 56999, "PE"), (57000, 57999, "AL"), (58000, 58999, "PB"),
    (59000, 59999, "RN"), (60000, 63999, "CE"), (64000, 64999, "PI"),
    (65000, 65999, "MA"), (66000, 68899, "PA"), (68900, 68999, "AP"),
    (69000, 69299, "AM"), (69300, 69399, "RR"), (69400, 69899, "AM"),
    (69900, 69999, "AC"), (70000, 72799, "DF"), (72800, 72999, "GO"),
    (73000, 73699, "DF"), (73700, 76799, "GO"), (76800, 76999, "RO"),
    (77000, 77999, "TO"), (78000, 78899, "MT"), (79000, 79999, "MS"),
    (80000, 87999, "PR"), (88000, 89999, "SC"), (90000, 99999, "RS"),
]


def uf_do_cep(valor: str) -> str | None:
    d = limpar(valor)
    if len(d) != 8 or not _DIGITOS.match(d):
        return None
    prefixo = int(d[:5])
    for ini, fim, uf in FAIXAS_CEP:
        if ini <= prefixo <= fim:
            return uf
    return None


def validar_cep(valor: str) -> bool:
    """CEP: 8 dígitos dentro de uma faixa atribuída a alguma UF."""
    return uf_do_cep(valor) is not None


# ---------------------------------------------------------------------- Placa
_PLACA = re.compile(r"^[A-Z]{3}[0-9][A-Z0-9][0-9]{2}$")


def validar_placa(valor: str) -> bool:
    """Placa antiga (AAA9999) ou Mercosul (AAA9A99), com ou sem hífen."""
    return bool(_PLACA.match((valor or "").replace("-", "").strip()))


def placa_mercosul(valor: str) -> bool:
    limpo = (valor or "").replace("-", "").strip()
    return validar_placa(limpo) and limpo[4].isalpha()


# ------------------------------------------------------------------------- RG
_RG = re.compile(r"^\d{1,2}\.?\d{3}\.?\d{3}-?[\dXx]$")


def validar_rg_formato(valor: str) -> bool:
    """RG: só formato (cada UF tem sua regra; não há DV nacional)."""
    return bool(_RG.match((valor or "").strip()))


# ----------------------------------------------------------------------- UUID
def validar_uuid4(valor: str) -> bool:
    """Chave Pix aleatória (EVP): UUID versão 4, variante RFC 4122."""
    try:
        u = uuid.UUID(valor)
    except (ValueError, AttributeError, TypeError):
        return False
    return u.version == 4 and u.variant == uuid.RFC_4122 and len(valor) == 36


# ----------------------------------------------------------------------- Data
def validar_data_nascimento(dia: int, mes: int, ano: int, hoje: date | None = None) -> bool:
    """Data real, não futura e com idade até 130 anos."""
    hoje = hoje or date.today()
    try:
        d = date(ano, mes, dia)
    except ValueError:
        return False
    return d <= hoje and hoje.year - ano <= 130
