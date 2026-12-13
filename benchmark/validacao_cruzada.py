"""Validação cruzada dos validadores do mapa-lgpd contra bibliotecas independentes.

Para cada tipo gera amostras válidas (metade com o gerador do mapa-lgpd,
metade com o gerador da biblioteca de referência, quando ela tem um) e
amostras inválidas (dígito trocado, DV trocado e números aleatórios). Cada
amostra passa pelo validador do mapa-lgpd e pelo de cada biblioteca; toda
divergência é listada com a causa conhecida, ou marcada como NÃO EXPLICADA.

Bibliotecas: validate-docbr, brutils, python-stdnum (instale com
``pip install -e .[teste]``).

Uso: python benchmark/validacao_cruzada.py [--n 1500] [--semente 42] [--saida benchmark/validacao_cruzada.json]
"""

from __future__ import annotations

import argparse
import json
import random
import string
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Callable

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

import brutils  # noqa: E402
import validate_docbr as docbr  # noqa: E402
from stdnum import luhn as std_luhn  # noqa: E402
from stdnum.br import cnpj as std_cnpj  # noqa: E402
from stdnum.br import cpf as std_cpf  # noqa: E402

from mapa_lgpd import validadores as v  # noqa: E402

Validador = Callable[[str], bool]


def _seguro(f: Validador) -> Validador:
    def g(x: str) -> bool:
        try:
            return bool(f(x))
        except Exception:
            return False
    return g


# ------------------------------------------------------------- geradores
class Amostras:
    def __init__(self, semente: int):
        self.r = random.Random(semente)
        random.seed(semente)  # validate-docbr e brutils usam o random global

    def digitos(self, n: int) -> str:
        return "".join(self.r.choice(string.digits) for _ in range(n))

    def mutar(self, s: str) -> str:
        """Troca um dígito por outro (erro de digitação típico)."""
        i = self.r.randrange(len(s))
        alfabeto = string.digits if s[i].isdigit() else string.ascii_uppercase
        novo = self.r.choice([c for c in alfabeto if c != s[i]])
        return s[:i] + novo + s[i + 1:]

    def invalidas(self, validas: list[str], tamanho: int, n: int) -> list[str]:
        """1/3 com um dígito trocado, 1/3 com o último dígito trocado, 1/3 aleatórias."""
        out = []
        for i in range(n):
            base = self.r.choice(validas)
            if i % 3 == 0:
                out.append(self.mutar(base))
            elif i % 3 == 1:
                out.append(base[:-1] + str((int(base[-1]) + self.r.randint(1, 9)) % 10))
            else:
                out.append(self.digitos(tamanho))
        out += [c * tamanho for c in string.digits]  # sequências repetidas
        return out


def _apenas_digitos_ou_alnum(s: str) -> str:
    return "".join(c for c in s if c.isalnum()).upper()


def gerar_casos(a: Amostras, n: int) -> dict[str, list[str]]:
    r = a.r
    meio = n // 2
    casos: dict[str, list[str]] = {}

    # CPF
    validas = [(lambda b: b + v.calcular_dv_cpf(b))(a.digitos(9)) for _ in range(meio)]
    validas += [docbr.CPF().generate() for _ in range(meio // 2)] + [brutils.generate_cpf() for _ in range(meio // 2)]
    casos["CPF"] = validas + a.invalidas(validas, 11, n)

    # CNPJ numérico e alfanumérico
    validas = []
    for i in range(meio):
        alfabeto = string.digits + (string.ascii_uppercase if i % 2 else "")
        base = "".join(r.choice(alfabeto) for _ in range(12))
        validas.append(base + v.calcular_dv_cnpj(base))
    validas += [docbr.CNPJ().generate() for _ in range(meio // 4)]
    validas += [brutils.generate_cnpj() for _ in range(meio // 4)]
    validas += [brutils.generate_cnpj(alphanumeric=True) for _ in range(meio // 2)]
    casos["CNPJ"] = validas + a.invalidas(validas, 14, n)

    # PIS
    validas = [(lambda b: b + v.calcular_dv_pis(b))(a.digitos(10)) for _ in range(meio)]
    validas += [docbr.PIS().generate() for _ in range(meio // 2)] + [brutils.generate_pis() for _ in range(meio // 2)]
    casos["PIS"] = validas + a.invalidas(validas, 11, n)

    # CNH
    validas = [(lambda b: b + v.calcular_dv_cnh(b))(a.digitos(9)) for _ in range(meio)]
    validas += [docbr.CNH().generate() for _ in range(meio)]
    casos["CNH"] = validas + a.invalidas(validas, 11, n)

    # Título de eleitor (todas as UFs, metade SP/MG para exercitar a exceção)
    validas = []
    for i in range(meio):
        uf = r.choice([1, 2]) if i % 2 else r.randint(1, 28)
        base = a.digitos(8) + f"{uf:02d}"
        validas.append(base + v.calcular_dv_titulo(base, excecao_sp_mg=bool(i % 4 == 1)))
    validas += [docbr.TituloEleitoral().generate() for _ in range(meio // 2)]
    ufs = ["SP", "MG", "RJ", "BA", "RS", "PE", "ZZ"]
    validas += [t for t in (brutils.generate_voter_id(r.choice(ufs)) for _ in range(meio // 2)) if t and len(t) == 12]
    casos["TITULO_ELEITOR"] = validas + a.invalidas(validas, 12, n)

    # CNS
    validas = [docbr.CNS().generate() for _ in range(n)]
    casos["CNS"] = validas + a.invalidas(validas, 15, n)

    # Luhn (cartões)
    validas = []
    for _ in range(n):
        corpo = r.choice(["4", "5", "37", "6011", "3528"]) + a.digitos(r.choice([12, 14]))
        for dv in string.digits:
            if std_luhn.is_valid(corpo + dv):
                validas.append(corpo + dv)
                break
    casos["LUHN"] = validas + a.invalidas(validas, 16, n)

    # Telefone (DDD + número), formato só dígitos
    validas = [brutils.generate_phone() for _ in range(meio)]
    ddds = sorted(v.DDDS_VALIDOS)
    for i in range(meio):
        numero = ("9" + a.digitos(8)) if i % 2 else (r.choice("2345") + a.digitos(7))
        validas.append(f"{r.choice(ddds)}{numero}")
    casos["TELEFONE"] = validas + [a.digitos(r.choice([10, 11])) for _ in range(n)]

    # CEP
    validas = [brutils.generate_cep() for _ in range(n)]
    casos["CEP"] = validas + [a.digitos(r.choice([7, 8, 9])) for _ in range(n // 2)] + \
        [a.digitos(8) for _ in range(n // 2)]

    # Placa
    validas = [brutils.generate_license_plate("LLLNLNN") for _ in range(meio)]
    validas += [brutils.generate_license_plate("LLLNNNN") for _ in range(meio)]
    letras = string.ascii_uppercase
    invalidas = ["".join(r.choice(letras + string.digits) for _ in range(7)) for _ in range(n)]
    casos["PLACA"] = [p for p in validas if p] + invalidas

    # E-mail
    nomes = ["ana", "joao.silva", "m_souza", "contato+loja", "x", "a.b.c"]
    dominios = ["exemplo.com.br", "mail.test", "provedor.net", "sub.dominio.org"]
    validas = [f"{r.choice(nomes)}{r.randint(0, 999)}@{r.choice(dominios)}" for _ in range(n)]
    ruins = ["semarroba.com", "@dominio.com", "a@", "a@b", "a@@b.com", "a b@c.com", "a@b..com", "a@-b.com",
             ".a@b.com", "a.@b.com", "a@b.c", "a@b_c.com"]
    casos["EMAIL"] = validas + [r.choice(ruins) for _ in range(n)]
    return casos


# ------------------------------------------------------------ referências
REFERENCIAS: dict[str, dict[str, Validador]] = {
    "CPF": {"validate-docbr": docbr.CPF().validate, "brutils": brutils.is_valid_cpf, "stdnum": std_cpf.is_valid},
    "CNPJ": {"validate-docbr": docbr.CNPJ().validate, "brutils": brutils.is_valid_cnpj, "stdnum": std_cnpj.is_valid},
    "PIS": {"validate-docbr": docbr.PIS().validate, "brutils": brutils.is_valid_pis},
    "CNH": {"validate-docbr": docbr.CNH().validate, "brutils": brutils.is_valid_cnh},
    "TITULO_ELEITOR": {"validate-docbr": docbr.TituloEleitoral().validate, "brutils": brutils.is_valid_voter_id},
    "CNS": {"validate-docbr": docbr.CNS().validate},
    "LUHN": {"stdnum": std_luhn.is_valid},
    "TELEFONE": {"brutils": brutils.is_valid_phone},
    "CEP": {"brutils": brutils.is_valid_cep},
    "PLACA": {"brutils": brutils.is_valid_license_plate},
    "EMAIL": {"brutils": brutils.is_valid_email},
}

NOSSOS: dict[str, Validador] = {
    "CPF": v.validar_cpf, "CNPJ": v.validar_cnpj, "PIS": v.validar_pis, "CNH": v.validar_cnh,
    "TITULO_ELEITOR": v.validar_titulo_eleitor, "CNS": v.validar_cns, "LUHN": v.luhn_valido,
    "TELEFONE": v.validar_telefone, "CEP": v.validar_cep, "PLACA": v.validar_placa, "EMAIL": v.validar_email,
}


# ------------------------------------------------------- causas conhecidas
def _resto_titulo_zero_sp_mg(s: str) -> bool:
    if len(s) != 12 or not s.isdigit():
        return False
    uf = int(s[8:10])
    if uf not in (1, 2):
        return False
    d = [int(c) for c in s]
    r1 = sum(n * p for n, p in zip(d[:8], range(2, 10))) % 11
    dv1_geral = 0 if r1 == 10 else r1
    dv1_sp = 1 if r1 == 0 else dv1_geral
    return r1 == 0 or (d[8] * 7 + d[9] * 8 + dv1_geral * 9) % 11 == 0 or \
        (d[8] * 7 + d[9] * 8 + dv1_sp * 9) % 11 == 0


def explicar(tipo: str, lib: str, s: str, nosso: bool, deles: bool) -> str | None:
    """Devolve a causa conhecida de uma divergência, ou None."""
    if tipo == "CNH" and lib == "brutils" and s.isdigit() and len(s) == 11:
        d = [int(c) for c in s]
        if sum(n * p for n, p in zip(d[:9], range(9, 0, -1))) % 11 >= 10:
            return ("CNH com 1º resto >= 10: o DENATRAN aplica desconto de 2 no 2º DV; o brutils só aplica o "
                    "desconto quando 'first_verificator > 9', o que nunca ocorre (o DV já foi reduzido a 0)")
    if tipo == "CNH" and len(set(s)) == 1 and not nosso:
        return "sequência de dígitos repetidos: o mapa-lgpd rejeita de propósito"
    if tipo == "TITULO_ELEITOR" and _resto_titulo_zero_sp_mg(s):
        return ("título de SP/MG com resto 0: há duas convenções (DV 0 pela regra geral; DV 1 pela exceção "
                "histórica de SP/MG). O mapa-lgpd aceita as duas; validate-docbr só a geral; brutils só a exceção")
    if tipo == "TITULO_ELEITOR" and len(set(s)) == 1 and not nosso:
        return "sequência de dígitos repetidos: o mapa-lgpd rejeita de propósito"
    if tipo in ("PIS", "CNS", "CNPJ", "CPF") and len(set(s)) == 1 and not nosso:
        return "sequência de dígitos repetidos: o mapa-lgpd rejeita de propósito"
    if tipo == "TELEFONE" and s.isdigit() and len(s) in (10, 11) and int(s[:2]) not in v.DDDS_VALIDOS and deles:
        return "DDD inexistente no plano de numeração da Anatel: o brutils aceita qualquer DDD de 11 a 99"
    if tipo == "TELEFONE" and s.isdigit() and len(s) == 10 and int(s[:2]) in v.DDDS_VALIDOS and s[2] in "2345" \
            and not deles and nosso:
        return "telefone fixo (8 dígitos começando em 2-5) que o brutils rejeita"
    if tipo == "CEP" and s.isdigit() and len(s) == 8 and v.uf_do_cep(s) is None and deles:
        return "CEP fora das faixas atribuídas às UFs pelos Correios (ex.: prefixo 00xxx): o brutils só confere 8 dígitos"
    if tipo == "TELEFONE" and s.isdigit() and len(s) == 11 and s[0] == "0" and nosso and not deles:
        return "número com 0 antes do DDD (notação 0DD + número): o mapa-lgpd remove o 0, o brutils rejeita"
    if tipo == "EMAIL" and deles and not nosso and "@" in s:
        local, _, dominio = s.rpartition("@")
        if ".." in dominio or ".." in local:
            return "pontos consecutivos: inválido pela RFC 5322 (dot-atom), o brutils aceita"
        if local.startswith(".") or local.endswith("."):
            return "parte local começando ou terminando em ponto: inválido pela RFC 5322, o brutils aceita"
        if any(r.startswith("-") or r.endswith("-") for r in dominio.split(".")):
            return "rótulo de domínio começando/terminando em hífen: inválido pela RFC 1035, o brutils aceita"
        if "_" in dominio:
            return "sublinhado no nome de domínio: inválido para hostnames (RFC 1123), o brutils aceita"
        if len(dominio.rsplit(".", 1)[-1]) < 2:
            return "TLD com uma letra: não existe TLD assim, o brutils aceita"
    return None


def rodar(n: int, semente: int) -> dict:
    casos = gerar_casos(Amostras(semente), n)
    resumo: dict[str, dict] = {}
    for tipo, amostras in casos.items():
        nosso_f = NOSSOS[tipo]
        r_tipo = {"amostras": len(amostras), "validas_para_mapa_lgpd": 0, "por_biblioteca": {}}
        r_tipo["validas_para_mapa_lgpd"] = sum(1 for s in amostras if nosso_f(s))
        for lib, ref in REFERENCIAS[tipo].items():
            ref = _seguro(ref)
            causas: Counter[str] = Counter()
            exemplos: dict[str, list[str]] = defaultdict(list)
            for s in amostras:
                nosso, deles = nosso_f(s), ref(s)
                if nosso == deles:
                    continue
                causa = explicar(tipo, lib, s, nosso, deles) or "NÃO EXPLICADA"
                causas[causa] += 1
                if len(exemplos[causa]) < 3:
                    exemplos[causa].append(f"{s} (mapa-lgpd={nosso}, {lib}={deles})")
            r_tipo["por_biblioteca"][lib] = {
                "divergencias": sum(causas.values()),
                "nao_explicadas": causas.get("NÃO EXPLICADA", 0),
                "causas": [{"causa": c, "quantidade": q, "exemplos": exemplos[c]} for c, q in causas.most_common()],
            }
        resumo[tipo] = r_tipo
    return resumo


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n", type=int, default=1500, help="amostras válidas e inválidas por tipo (cada)")
    ap.add_argument("--semente", type=int, default=42)
    ap.add_argument("--saida", default=str(RAIZ / "benchmark" / "validacao_cruzada.json"))
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    resumo = rodar(a.n, a.semente)
    total_nao = 0
    print("| Tipo | Amostras | Biblioteca | Divergências | Não explicadas |")
    print("|---|---:|---|---:|---:|")
    for tipo, r in resumo.items():
        for lib, d in r["por_biblioteca"].items():
            total_nao += d["nao_explicadas"]
            print(f"| {tipo} | {r['amostras']} | {lib} | {d['divergencias']} | {d['nao_explicadas']} |")
    print()
    for tipo, r in resumo.items():
        for lib, d in r["por_biblioteca"].items():
            for c in d["causas"]:
                print(f"[{tipo} x {lib}] {c['quantidade']}x {c['causa']}")
                for e in c["exemplos"]:
                    print(f"    ex.: {e}")
    Path(a.saida).write_text(json.dumps(resumo, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\ndivergências não explicadas: {total_nao}")
    sys.exit(1 if total_nao else 0)


if __name__ == "__main__":
    main()
