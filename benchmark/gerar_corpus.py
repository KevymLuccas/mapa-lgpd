"""Gera o corpus sintético de avaliação com gabarito.

Tudo é inventado: nomes vêm de listas de prenomes e sobrenomes comuns e os
documentos são números aleatórios com dígitos verificadores calculados. Não há
dado de pessoa real. O gabarito (``gabarito.jsonl``) guarda, para cada dado
pessoal, o arquivo, a unidade (linha, célula, chave JSON ou registro de
tabela), o tipo e a posição do valor dentro da unidade. ``iscas.jsonl`` lista
os valores que parecem dado pessoal mas não são (CPF com DV errado, número de
pedido, protocolo com cara de telefone, timestamps, SKU com cara de placa...).

Uso: python benchmark/gerar_corpus.py [--saida benchmark/corpus] [--pessoas 300] [--semente 2026]
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
import sqlite3
import string
import sys
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from mapa_lgpd import validadores as v  # noqa: E402
from mapa_lgpd.detectores import normalizar  # noqa: E402
from mapa_lgpd.nomes import PRENOMES  # noqa: E402

PRENOMES_COMUNS = [
    "Ana", "Maria", "Juliana", "Mariana", "Fernanda", "Patrícia", "Aline", "Camila", "Amanda", "Bruna",
    "Letícia", "Larissa", "Beatriz", "Gabriela", "Vanessa", "Renata", "Carla", "Daniela", "Luciana",
    "Sandra", "Adriana", "Tatiane", "Débora", "Simone", "Cláudia", "Rafaela", "Isabela", "Luana",
    "José", "João", "Antônio", "Francisco", "Carlos", "Paulo", "Pedro", "Lucas", "Luiz", "Marcos",
    "Gabriel", "Rafael", "Daniel", "Marcelo", "Bruno", "Eduardo", "Felipe", "Rodrigo", "Gustavo",
    "Fernando", "Fábio", "Leonardo", "Ricardo", "Thiago", "Diego", "Vinícius", "André", "Sérgio",
    "Matheus", "Igor", "Henrique", "Otávio",
]
# prenomes menos comuns: parte deles fica fora da lista embutida do detector,
# para a revocação de nomes não ser medida só com nomes que ele já conhece
PRENOMES_RAROS = [
    "Iberê", "Jandira", "Ubirajara", "Araci", "Moema", "Cauã", "Potira", "Iracema", "Kauê", "Thalyta",
    "Waldirene", "Josiel", "Rosimeire", "Claudionor", "Edileuza", "Gilvan", "Lucicleide", "Raimunda",
    "Benedito", "Valdecir", "Odete", "Juraci", "Anísio", "Zuleide", "Deusdete", "Elizete", "Genival",
]
SOBRENOMES = [
    "Silva", "Santos", "Oliveira", "Souza", "Rodrigues", "Ferreira", "Alves", "Pereira", "Lima", "Gomes",
    "Costa", "Ribeiro", "Martins", "Carvalho", "Almeida", "Lopes", "Soares", "Fernandes", "Vieira",
    "Barbosa", "Rocha", "Dias", "Nascimento", "Andrade", "Moreira", "Nunes", "Marques", "Machado",
    "Mendes", "Freitas", "Cardoso", "Ramos", "Gonçalves", "Santana", "Teixeira", "Araújo", "Moura",
    "Cavalcanti", "Batista", "Correia", "Pinto", "Campos", "Monteiro", "Barros", "Fonseca", "Peixoto",
    "Siqueira", "Tavares", "Aguiar", "Brandão", "Queiroz", "Sampaio", "Xavier", "Bezerra", "Holanda",
]
CONECTORES = ["da", "de", "dos", "do"]
CIDADES = [
    ("São Paulo", "SP", "01"), ("Campinas", "SP", "13"), ("Rio de Janeiro", "RJ", "20"),
    ("Belo Horizonte", "MG", "30"), ("Salvador", "BA", "40"), ("Recife", "PE", "50"),
    ("Fortaleza", "CE", "60"), ("Curitiba", "PR", "80"), ("Porto Alegre", "RS", "90"),
    ("João Pessoa", "PB", "58"), ("Santa Maria", "RS", "97"), ("Goiânia", "GO", "74"),
    ("Brasília", "DF", "70"), ("Florianópolis", "SC", "88"), ("Manaus", "AM", "69"),
]
DDD_POR_UF = {"SP": [11, 19], "RJ": [21], "MG": [31], "BA": [71], "PE": [81], "CE": [85], "PR": [41],
              "RS": [51, 55], "PB": [83], "GO": [62], "DF": [61], "SC": [48], "AM": [92]}
DOMINIOS = ["exemplo.com.br", "correio.test", "provedor.net", "mail.exemplo.org", "caixapostal.com"]
LOGRADOUROS = ["Rua das Flores", "Avenida Brasil", "Rua Maria Antônia", "Avenida Getúlio Vargas",
               "Rua Sete de Setembro", "Travessa São José", "Alameda Santos", "Rua Ana Néri"]
EMPRESAS = ["Distribuidora Alfa Ltda", "Comercial Horizonte S.A.", "Mercado Bom Preço Ltda",
            "Transportes Rápido Norte Ltda", "Tecnologia Ômega ME", "Papelaria Central Eireli",
            "Construtora Pedra Azul Ltda", "Farmácia Bem Estar Ltda", "Padaria Pão Quente ME"]
MODELOS = ["Fiat Strada", "VW Gol", "Chevrolet Onix", "Renault Kwid", "Honda CG 160", "Toyota Hilux",
           "Hyundai HB20", "Fiat Mobi"]
RELIGIOES = ["Católica", "Evangélica", "Espírita", "Umbanda", "Sem religião", "Budista"]
RACAS = ["Branca", "Parda", "Preta", "Amarela", "Indígena"]
DIAGNOSTICOS = ["Hipertensão arterial", "Diabetes tipo 2", "Asma", "Lombalgia", "Gestação de 20 semanas",
                "Enxaqueca crônica", "Hipotireoidismo"]
SENSIVEIS_TEXTO = [  # (frase, termo sensível dentro dela)
    ("relatou diabetes e pediu retorno", "diabetes"),
    ("informou que é evangélica e prefere atendimento aos sábados", "evangélica"),
    ("está afastada por depressão", "depressão"),
    ("pediu desconto da mensalidade do sindicato", "sindicato"),
    ("cadastrou a biometria na portaria", "biometria"),
    ("informou gravidez de 12 semanas", "gravidez"),
    ("se declarou indígena no formulário", "indígena"),
]
HOJE = date(2026, 6, 1)


class Gerador:
    def __init__(self, semente: int):
        self.r = random.Random(semente)

    # -------------------------------------------------------- documentos
    def _base(self, n: int) -> str:
        while True:
            s = "".join(self.r.choice(string.digits) for _ in range(n))
            if len(set(s)) > 1:
                return s

    def cpf(self, formatado: bool | None = None) -> str:
        base = self._base(9)
        s = base + v.calcular_dv_cpf(base)
        formatado = self.r.random() < 0.6 if formatado is None else formatado
        return f"{s[:3]}.{s[3:6]}.{s[6:9]}-{s[9:]}" if formatado else s

    def cpf_invalido(self) -> str:
        while True:
            base = self._base(9)
            dv = v.calcular_dv_cpf(base)
            errado = f"{dv[0]}{(int(dv[1]) + self.r.randint(1, 9)) % 10}"
            s = base + errado
            if not v.validar_cpf(s):
                return f"{s[:3]}.{s[3:6]}.{s[6:9]}-{s[9:]}"

    def cnpj(self, alfanumerico: bool = False, formatado: bool = True) -> str:
        if alfanumerico:
            alfabeto = string.digits + string.ascii_uppercase
            base = "".join(self.r.choice(alfabeto) for _ in range(8)) + "0001"
        else:
            base = self._base(8) + "0001"
        s = base + v.calcular_dv_cnpj(base)
        return f"{s[:2]}.{s[2:5]}.{s[5:8]}/{s[8:12]}-{s[12:]}" if formatado else s

    def pis(self, formatado: bool | None = None) -> str:
        base = self._base(10)
        s = base + v.calcular_dv_pis(base)
        formatado = self.r.random() < 0.5 if formatado is None else formatado
        return f"{s[:3]}.{s[3:8]}.{s[8:10]}-{s[10]}" if formatado else s

    def cnh(self) -> str:
        base = self._base(9)
        return base + v.calcular_dv_cnh(base)

    def titulo(self, formatado: bool | None = None) -> str:
        uf = self.r.randint(1, 28)
        base = self._base(8) + f"{uf:02d}"
        s = base + v.calcular_dv_titulo(base)
        formatado = self.r.random() < 0.5 if formatado is None else formatado
        return f"{s[:4]} {s[4:8]} {s[8:]}" if formatado else s

    def cns(self, formatado: bool | None = None) -> str:
        while True:
            if self.r.random() < 0.5:  # definitivo, derivado de um PIS
                pis = self.r.choice("12") + self._base(10)
                soma = sum(int(n) * p for n, p in zip(pis, range(15, 4, -1)))
                dv = 11 - soma % 11
                dv = 0 if dv == 11 else dv
                if dv == 10:
                    soma += 2
                    s = pis + "001" + str(11 - soma % 11)
                else:
                    s = pis + "000" + str(dv)
            else:  # provisório: soma ponderada múltipla de 11
                corpo = self.r.choice("789") + self._base(13)
                soma = sum(int(n) * p for n, p in zip(corpo, range(15, 1, -1)))
                dv = (-soma) % 11
                if dv == 10:
                    continue
                s = corpo + str(dv)
            if v.validar_cns(s):
                break
        formatado = self.r.random() < 0.5 if formatado is None else formatado
        return f"{s[:3]} {s[3:7]} {s[7:11]} {s[11:]}" if formatado else s

    def rg(self) -> str:
        s = self._base(8) + self.r.choice(string.digits + "X")
        return f"{s[:2]}.{s[2:5]}.{s[5:8]}-{s[8]}" if self.r.random() < 0.7 else s

    def telefone(self, uf: str, estilo: str | None = None) -> str:
        ddd = self.r.choice(DDD_POR_UF.get(uf, [11]))
        celular = self.r.random() < 0.7
        numero = ("9" + self._base(8)) if celular else (self.r.choice("2345") + self._base(7))
        estilo = estilo or self.r.choice(["parenteses", "parenteses", "internacional", "colado", "espaco",
                                          "internacional_colado"])
        meio = len(numero) - 4
        if estilo == "parenteses":
            return f"({ddd}) {numero[:meio]}-{numero[meio:]}"
        if estilo == "internacional":
            return f"+55 {ddd} {numero[:meio]}-{numero[meio:]}"
        if estilo == "internacional_colado":
            return f"+55{ddd}{numero}"
        if estilo == "espaco":
            return f"{ddd} {numero[:meio]}-{numero[meio:]}"
        return f"{ddd}{numero}"

    def email(self, nome: str) -> str:
        partes = [normalizar(p) for p in nome.split() if p.lower() not in CONECTORES]
        estilo = self.r.randint(0, 2)
        local = {0: f"{partes[0]}.{partes[-1]}", 1: f"{partes[0][0]}{partes[-1]}{self.r.randint(1, 99)}",
                 2: f"{partes[0]}_{partes[-1]}"}[estilo]
        local = "".join(c for c in local if c.isalnum() or c in "._")
        return f"{local}@{self.r.choice(DOMINIOS)}"

    def cep(self, prefixo: str) -> str:
        s = prefixo + self._base(6)
        while not v.validar_cep(s):
            s = prefixo + self._base(6)
        return f"{s[:5]}-{s[5:]}" if self.r.random() < 0.75 else s

    def placa(self) -> str:
        letras = "".join(self.r.choice(string.ascii_uppercase) for _ in range(3))
        if self.r.random() < 0.5:
            return f"{letras}{self.r.randint(0, 9)}{self.r.choice(string.ascii_uppercase)}{self.r.randint(0, 99):02d}"
        n = f"{self.r.randint(0, 9999):04d}"
        return f"{letras}-{n}" if self.r.random() < 0.6 else f"{letras}{n}"

    def cartao(self) -> str:
        prefixo, tamanho = self.r.choice([("4", 16), ("51", 16), ("55", 16), ("2221", 16), ("636368", 16),
                                          ("37", 15), ("4", 13)])
        while True:
            corpo = prefixo + "".join(self.r.choice(string.digits) for _ in range(tamanho - len(prefixo) - 1))
            for dv in string.digits:
                if v.luhn_valido(corpo + dv):
                    s = corpo + dv
                    break
            if v.validar_cartao(s):
                break
        if tamanho == 16 and self.r.random() < 0.7:
            return " ".join(s[i:i + 4] for i in range(0, 16, 4))
        return s

    def cartao_invalido(self) -> str:
        while True:
            s = "4" + "".join(self.r.choice(string.digits) for _ in range(15))
            if not v.luhn_valido(s):
                return " ".join(s[i:i + 4] for i in range(0, 16, 4))

    def uuid4(self) -> str:
        return str(uuid.UUID(int=self.r.getrandbits(128), version=4))

    def nascimento(self) -> date:
        return HOJE - timedelta(days=self.r.randint(18 * 365, 85 * 365))

    def nome(self) -> str:
        prenome = self.r.choice(PRENOMES_RAROS if self.r.random() < 0.2 else PRENOMES_COMUNS)
        if self.r.random() < 0.15:
            prenome += " " + self.r.choice(PRENOMES_COMUNS)
        sobrenomes = self.r.sample(SOBRENOMES, self.r.randint(1, 3))
        if self.r.random() < 0.3:
            sobrenomes.insert(len(sobrenomes) - 1, self.r.choice(CONECTORES))
        return " ".join([prenome] + sobrenomes)

    def pessoa(self) -> dict:
        cidade, uf, prefixo_cep = self.r.choice(CIDADES)
        nome = self.nome()
        return {
            "nome": nome, "cpf": self.cpf(), "rg": self.rg(), "cnh": self.cnh(), "pis": self.pis(),
            "titulo": self.titulo(), "cns": self.cns(), "telefone": self.telefone(uf),
            "email": self.email(nome), "cep": self.cep(prefixo_cep), "cidade": cidade, "uf": uf,
            "placa": self.placa(), "cartao": self.cartao(), "nascimento": self.nascimento(),
            "evp": self.uuid4(),
        }

    def numero(self, digitos: int) -> str:
        return str(self.r.randint(10 ** (digitos - 1), 10 ** digitos - 1))

    def timestamp(self) -> datetime:
        return datetime(2025, 1, 1) + timedelta(seconds=self.r.randint(0, 365 * 86400))


class Gabarito:
    def __init__(self) -> None:
        self.dados: list[dict] = []
        self.iscas: list[dict] = []

    def marcar(self, arquivo: str, unidade: str, tipo: str, valor: str, inicio: int = 0) -> None:
        self.dados.append({"arquivo": arquivo, "unidade": unidade, "tipo": tipo, "inicio": inicio,
                           "fim": inicio + len(valor), "valor": valor})

    def isca(self, arquivo: str, unidade: str, descricao: str, valor: str) -> None:
        self.iscas.append({"arquivo": arquivo, "unidade": unidade, "descricao": descricao, "valor": valor})


class Linha:
    """Monta uma linha de texto guardando a posição de cada dado."""

    def __init__(self) -> None:
        self.texto = ""
        self.marcas: list[tuple[str, str, int]] = []
        self.iscas: list[tuple[str, str]] = []

    def t(self, s: str) -> "Linha":
        self.texto += s
        return self

    def d(self, valor: str, *tipos: str) -> "Linha":
        for tipo in tipos:
            self.marcas.append((tipo, valor, len(self.texto)))
        self.texto += valor
        return self

    def i(self, valor: str, descricao: str) -> "Linha":
        self.iscas.append((descricao, valor))
        self.texto += valor
        return self


def _data_br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _chave_pix(g: Gerador, p: dict) -> tuple[str, tuple[str, ...]]:
    escolha = g.r.randint(0, 3)
    if escolha == 0:
        return p["evp"], ("CHAVE_PIX",)
    if escolha == 1:
        return p["cpf"], ("CPF", "CHAVE_PIX")
    if escolha == 2:
        return p["email"], ("EMAIL", "CHAVE_PIX")
    return g.telefone(p["uf"], "internacional_colado"), ("TELEFONE", "CHAVE_PIX")


# ------------------------------------------------------------------ texto
def gerar_txt(g: Gerador, gab: Gabarito, pessoas: list[dict], destino: Path) -> None:
    arq = "atendimentos.txt"
    linhas: list[Linha] = []
    for p in pessoas:
        n = g.r.randint(0, 8)
        nasc = _data_br(p["nascimento"])
        L = Linha()
        if n == 0:
            L.t("Atendimento: a cliente ").d(p["nome"], "NOME").t(", CPF ").d(p["cpf"], "CPF") \
                .t(", nascida em ").d(nasc, "DATA_NASCIMENTO").t(", telefone ").d(p["telefone"], "TELEFONE") \
                .t(", pediu segunda via.")
        elif n == 1:
            L.t("Cadastro atualizado de ").d(p["nome"], "NOME").t(" - e-mail ").d(p["email"], "EMAIL") \
                .t(", celular ").d(p["telefone"], "TELEFONE").t(", CEP ").d(p["cep"], "CEP").t(".")
        elif n == 2:
            frase, termo = g.r.choice(SENSIVEIS_TEXTO)
            L.t("Paciente ").d(p["nome"], "NOME").t(" (cartão SUS ").d(p["cns"], "CNS").t(") ")
            antes, depois = frase.split(termo)
            L.t(antes).d(termo, "DADO_SENSIVEL").t(depois)
            L.t("; consulta agendada para ").i(_data_br(g.timestamp().date()), "data de consulta").t(".")
        elif n == 3:
            L.t("Motorista ").d(p["nome"], "NOME").t(", CNH ").d(p["cnh"], "CNH").t(", placa do veículo ") \
                .d(p["placa"], "PLACA").t(", contato ").d(p["telefone"], "TELEFONE").t(".")
        elif n == 4:
            chave, tipos = _chave_pix(g, p)
            L.t("Reembolso para ").d(p["nome"], "NOME").t(" via Pix, chave ").d(chave, *tipos).t(".")
        elif n == 5:
            L.t("Funcionário ").d(p["nome"], "NOME").t(" - PIS ").d(p["pis"], "PIS") \
                .t(", título de eleitor ").d(p["titulo"], "TITULO_ELEITOR").t(", RG ").d(p["rg"], "RG").t(".")
        elif n == 6:
            L.t("Pagamento aprovado no cartão ").d(p["cartao"], "CARTAO_CREDITO").t(" do titular ") \
                .d(p["nome"], "NOME").t(", valor R$ ").i(f"{g.r.randint(10, 999)},{g.r.randint(0, 99):02d}", "valor").t(".")
        elif n == 7:
            alfa = g.r.random() < 0.4
            L.t("Fornecedor ").t(g.r.choice(EMPRESAS)).t(", CNPJ ").d(g.cnpj(alfa, g.r.random() < 0.8), "CNPJ") \
                .t(", responsável ").d(p["nome"], "NOME").t(", e-mail ").d(p["email"], "EMAIL").t(".")
        else:
            L.t("Entrega para ").d(p["nome"], "NOME").t(" na ").t(g.r.choice(LOGRADOUROS)) \
                .t(f", {g.r.randint(10, 2999)} - {p['cidade']}/{p['uf']}, CEP ").d(p["cep"], "CEP").t(".")
        linhas.append(L)

        # iscas intercaladas
        if g.r.random() < 0.45:
            I = Linha()
            k = g.r.randint(0, 9)
            if k == 0:
                I.t("Pedido nº ").i(g.numero(11), "número de pedido (11 dígitos)").t(" registrado em ") \
                    .i(g.timestamp().strftime("%Y-%m-%d %H:%M:%S"), "timestamp").t(".")
            elif k == 1:
                I.t("CPF informado ").i(g.cpf_invalido(), "CPF com DV inválido").t(" foi recusado pelo sistema.")
            elif k == 2:
                I.t("Protocolo de atendimento ").i(f"{g.numero(5)}-{g.numero(4)}", "protocolo com cara de telefone") \
                    .t(", aberto em ").i(g.timestamp().strftime("%d/%m/%Y %H:%M"), "data e hora").t(".")
            elif k == 3:
                I.t("Request id ").i(g.uuid4(), "UUID sem contexto Pix").t(" processado em ") \
                    .i(str(g.r.randint(1_700_000_000, 1_800_000_000)), "epoch").t(" ms.")
            elif k == 4:
                letras = "".join(g.r.choice(string.ascii_uppercase) for _ in range(3))
                I.t("SKU ").i(f"{letras}{g.numero(4)}", "SKU com cara de placa").t(" em estoque: ") \
                    .t(f"{g.r.randint(1, 90)} unidades.")
            elif k == 5:
                I.t("Pedido ").i(g.numero(8), "pedido com 8 dígitos (cara de CEP)").t(" enviado; rastreio BR") \
                    .i(g.numero(9), "código de rastreio").t("BR.")
            elif k == 6:
                I.t("Boleto: ").i("".join(g.r.choice(string.digits) for _ in range(47)), "linha digitável").t(".")
            elif k == 7:
                I.t("Data do pedido: ").i(_data_br(g.timestamp().date()), "data que não é nascimento") \
                    .t(", nota fiscal ").i(g.numero(9), "número de nota").t(".")
            elif k == 8:
                I.t("Cartão de teste recusado: ").i(g.cartao_invalido(), "cartão com Luhn inválido").t(".")
            else:
                I.t("Central de atendimento: ").i("0800 " + g.numero(3) + " " + g.numero(4), "0800").t(", ") \
                    .t("ramal ").i(g.numero(4), "ramal").t(".")
            linhas.append(I)

    with open(destino / arq, "w", encoding="utf-8", newline="\n") as f:
        f.write("Registro de atendimentos (dados 100% sintéticos)\n")
        for n, L in enumerate(linhas, start=2):
            f.write(L.texto + "\n")
            for tipo, valor, ini in L.marcas:
                gab.marcar(arq, f"L{n}", tipo, valor, ini)
            for descricao, valor in L.iscas:
                gab.isca(arq, f"L{n}", descricao, valor)


# ---------------------------------------------- texto livre (casos difíceis)
def gerar_txt_livre(g: Gerador, gab: Gabarito, pessoas: list[dict], destino: Path) -> None:
    """Anotações sem rótulo: muitos dados aparecem sem palavra de contexto,
    nomes em minúsculas ou caixa alta, números soltos. Parte do gabarito aqui é
    de propósito difícil (ou impossível) para o detector: serve para a
    revocação medida não ficar otimista."""
    arq = "anotacoes.txt"
    linhas: list[Linha] = []
    for p in pessoas:
        L = Linha()
        k = g.r.randint(0, 11)
        sem_ponto = v.limpar(p["cpf"])
        if k == 0:
            L.d(p["nome"], "NOME").t(" passou aqui e deixou o número ").d(sem_ponto, "CPF").t(" anotado.")
        elif k == 1:
            L.t("falar com ").d(p["nome"].lower(), "NOME").t(" amanhã cedo")
        elif k == 2:
            numero = g.r.choice("2345") + g.numero(7)
            tel = f"{numero[:4]}-{numero[4:]}"
            L.d(p["nome"].upper(), "NOME").t(" - ").d(tel, "TELEFONE")
        elif k == 3:
            L.t("doc ").d(p["cnh"], "CNH").t(" conferido na portaria")
        elif k == 4:
            L.t("nº ").d(v.limpar(p["pis"]), "PIS").t(" pendente de cadastro")
        elif k == 5:
            L.d(v.limpar(p["titulo"]), "TITULO_ELEITOR").t(" (ver depois)")
        elif k == 6:
            L.t("aniversário dia ").d(_data_br(p["nascimento"]), "DATA_NASCIMENTO").t(", mandar cartão")
        elif k == 7:
            L.d(p["nome"], "NOME").t(", ").d(_data_br(p["nascimento"]), "DATA_NASCIMENTO") \
                .t(", ").d(p["email"], "EMAIL")
        elif k == 8:
            L.d(p["placa"], "PLACA").t(" estacionado na garagem 2")
        elif k == 9:
            L.t("mandar boleto para <").d(p["email"], "EMAIL").t(">")
        elif k == 10:
            L.t("whats ").d(g.telefone(p["uf"], "colado"), "TELEFONE").t(" (").d(p["nome"].split()[0], "NOME").t(")")
        else:
            L.t("ligar pra ").d(p["nome"].split()[0], "NOME").t(" no ").d(f"9{g.numero(4)}-{g.numero(4)}", "TELEFONE")
        linhas.append(L)

        I = Linha()
        k = g.r.randint(0, 5)
        if k == 0:
            I.t("Total de registros processados: ").i(g.numero(11), "número solto de 11 dígitos")
        elif k == 1:
            I.t("referência ").i("4" + g.numero(15), "número de 16 dígitos começando com 4")
        elif k == 2:
            I.t("CPF já mascarado: ***.").i(f"{g.numero(3)}.{g.numero(3)}", "CPF mascarado").t("-**")
        elif k == 3:
            I.t("saldo ").i(g.numero(8), "número de 8 dígitos").t(" pontos")
        elif k == 4:
            I.t("versão ").i(f"{g.r.randint(1, 9)}.{g.r.randint(0, 99)}.{g.r.randint(0, 999)}", "versão de software")
        else:
            I.t("Reunião com a equipe ").i(g.r.choice(["Alfa", "Beta", "Norte", "Sul"]), "nome de equipe") \
                .t(" na sala ").i(str(g.r.randint(100, 999)), "sala")
        linhas.append(I)

    with open(destino / arq, "w", encoding="utf-8", newline="\n") as f:
        for n, L in enumerate(linhas, start=1):
            f.write(L.texto + "\n")
            for tipo, valor, ini in L.marcas:
                gab.marcar(arq, f"L{n}", tipo, valor, ini)
            for descricao, valor in L.iscas:
                gab.isca(arq, f"L{n}", descricao, valor)


def gerar_csv_sem_cabecalho(g: Gerador, gab: Gabarito, pessoas: list[dict], destino: Path) -> None:
    """Exportação sem cabeçalho: o detector não tem nome de coluna para ajudar."""
    arq = "contatos_sem_cabecalho.csv"
    with open(destino / arq, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=",")
        for n, p in enumerate(pessoas, start=1):
            tel = g.telefone(p["uf"], g.r.choice(["colado", "parenteses"]))
            cpf = v.limpar(p["cpf"]) if g.r.random() < 0.5 else p["cpf"]
            nasc = _data_br(p["nascimento"])
            w.writerow([p["nome"], tel, cpf, nasc, p["email"]])
            for col, tipo, valor in [("col1", "NOME", p["nome"]), ("col2", "TELEFONE", tel), ("col3", "CPF", cpf),
                                     ("col4", "DATA_NASCIMENTO", nasc), ("col5", "EMAIL", p["email"])]:
                gab.marcar(arq, f"L{n}:{col}", tipo, valor)


# -------------------------------------------------------------------- CSV
def gerar_csv(g: Gerador, gab: Gabarito, pessoas: list[dict], destino: Path) -> None:
    arq = "clientes.csv"
    colunas = ["id", "nome", "cpf", "rg", "data_nascimento", "telefone", "email", "cep", "cidade", "uf",
               "pedido", "observacao"]
    with open(destino / arq, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(colunas)
        for n, p in enumerate(pessoas, start=2):
            obs = ""
            obs_marca = None
            r = g.r.random()
            if r < 0.15:
                frase, termo = g.r.choice(SENSIVEIS_TEXTO)
                obs = "Cliente " + frase
                obs_marca = ("DADO_SENSIVEL", termo, obs.index(termo))
            elif r < 0.3:
                obs = "Prefere contato por WhatsApp"
            pedido = g.numero(g.r.choice([8, 10, 11]))
            linha = {
                "id": str(1000 + n), "nome": p["nome"], "cpf": p["cpf"], "rg": p["rg"],
                "data_nascimento": _data_br(p["nascimento"]), "telefone": p["telefone"], "email": p["email"],
                "cep": p["cep"], "cidade": p["cidade"], "uf": p["uf"], "pedido": pedido, "observacao": obs,
            }
            w.writerow([linha[c] for c in colunas])
            for col, tipo in [("nome", "NOME"), ("cpf", "CPF"), ("rg", "RG"), ("data_nascimento", "DATA_NASCIMENTO"),
                              ("telefone", "TELEFONE"), ("email", "EMAIL"), ("cep", "CEP")]:
                gab.marcar(arq, f"L{n}:{col}", tipo, linha[col])
            if obs_marca:
                gab.marcar(arq, f"L{n}:observacao", obs_marca[0], obs_marca[1], obs_marca[2])
            gab.isca(arq, f"L{n}:pedido", "número de pedido", pedido)
            gab.isca(arq, f"L{n}:id", "id sequencial", linha["id"])


# ------------------------------------------------------------------- XLSX
def gerar_xlsx(g: Gerador, gab: Gabarito, pessoas: list[dict], destino: Path) -> None:
    import openpyxl

    arq = "funcionarios.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Funcionarios"
    cab = ["Matrícula", "Nome Completo", "CPF", "PIS", "CNH", "Título de Eleitor", "Data de Nascimento",
           "Admissão", "Celular", "Salário", "Religião", "Sindicato", "Raça/Cor"]
    ws.append(cab)
    dep = wb.create_sheet("Dependentes")
    dep.append(["Responsável (matrícula)", "Nome", "Parentesco", "Nascimento", "CPF"])
    linha_dep = 2
    for n, p in enumerate(pessoas, start=2):
        matricula = int(g.numero(8))
        admissao = datetime.combine(g.timestamp().date(), datetime.min.time())
        nasc = datetime.combine(p["nascimento"], datetime.min.time())
        religiao = g.r.choice(RELIGIOES) if g.r.random() < 0.5 else None
        sindicato = "Sindicato dos Comerciários" if g.r.random() < 0.3 else None
        raca = g.r.choice(RACAS) if g.r.random() < 0.6 else None
        salario = round(g.r.uniform(1500, 15000), 2)
        ws.append([matricula, p["nome"], p["cpf"], p["pis"], p["cnh"], p["titulo"], nasc, admissao,
                   p["telefone"], salario, religiao, sindicato, raca])
        aba = "Funcionarios"
        for col, tipo, valor in [("Nome Completo", "NOME", p["nome"]), ("CPF", "CPF", p["cpf"]),
                                 ("PIS", "PIS", p["pis"]), ("CNH", "CNH", p["cnh"]),
                                 ("Título de Eleitor", "TITULO_ELEITOR", p["titulo"]),
                                 ("Data de Nascimento", "DATA_NASCIMENTO", _data_br(p["nascimento"])),
                                 ("Celular", "TELEFONE", p["telefone"])]:
            gab.marcar(arq, f"{aba}:L{n}:{col}", tipo, valor)
        for col, valor in [("Religião", religiao), ("Sindicato", sindicato), ("Raça/Cor", raca)]:
            if valor:
                gab.marcar(arq, f"{aba}:L{n}:{col}", "DADO_SENSIVEL", valor)
        gab.isca(arq, f"{aba}:L{n}:Matrícula", "matrícula", str(matricula))
        gab.isca(arq, f"{aba}:L{n}:Admissão", "data de admissão", admissao.strftime("%d/%m/%Y"))
        if g.r.random() < 0.3:
            filho = g.r.choice(PRENOMES_COMUNS) + " " + p["nome"].split()[-1]
            nasc_f = HOJE - timedelta(days=g.r.randint(365, 17 * 365))
            cpf_f = g.cpf()
            dep.append([matricula, filho, g.r.choice(["Filho(a)", "Enteado(a)"]),
                        datetime.combine(nasc_f, datetime.min.time()), cpf_f])
            gab.marcar(arq, f"Dependentes:L{linha_dep}:Nome", "NOME", filho)
            gab.marcar(arq, f"Dependentes:L{linha_dep}:Nascimento", "DATA_NASCIMENTO", _data_br(nasc_f))
            gab.marcar(arq, f"Dependentes:L{linha_dep}:CPF", "CPF", cpf_f)
            linha_dep += 1
    wb.save(destino / arq)


# ------------------------------------------------------------------- JSON
def gerar_json(g: Gerador, gab: Gabarito, pessoas: list[dict], destino: Path) -> None:
    arq = "pacientes.json"
    lista = []
    for i, p in enumerate(pessoas):
        base = f"$.pacientes[{i}]"
        logradouro = f"{g.r.choice(LOGRADOUROS)}, {g.r.randint(10, 2999)}"
        diag = g.r.choice(DIAGNOSTICOS) if g.r.random() < 0.6 else None
        sangue = g.r.choice(["A+", "A-", "B+", "O+", "O-", "AB+"]) if g.r.random() < 0.5 else None
        reg = {
            "id": g.uuid4(),
            "nome": p["nome"],
            "cns": p["cns"],
            "nascimento": p["nascimento"].isoformat(),
            "contato": {"telefone": p["telefone"], "email": p["email"]},
            "endereco": {"logradouro": logradouro, "cep": p["cep"], "cidade": p["cidade"], "uf": p["uf"]},
            "diagnostico": diag,
            "tipo_sanguineo": sangue,
            "convenio": "Plano Saúde Alfa" if g.r.random() < 0.5 else "Particular",
            "ultima_consulta": g.timestamp().date().isoformat(),
            "registrado_em": g.timestamp().isoformat(timespec="seconds"),
        }
        lista.append(reg)
        for chave, tipo, valor in [("nome", "NOME", p["nome"]), ("cns", "CNS", p["cns"]),
                                   ("nascimento", "DATA_NASCIMENTO", p["nascimento"].isoformat()),
                                   ("contato.telefone", "TELEFONE", p["telefone"]),
                                   ("contato.email", "EMAIL", p["email"]),
                                   ("endereco.cep", "CEP", p["cep"])]:
            gab.marcar(arq, f"{base}.{chave}", tipo, valor)
        if diag:
            gab.marcar(arq, f"{base}.diagnostico", "DADO_SENSIVEL", diag)
        if sangue:
            gab.marcar(arq, f"{base}.tipo_sanguineo", "DADO_SENSIVEL", sangue)
        gab.isca(arq, f"{base}.id", "UUID de registro", reg["id"])
        gab.isca(arq, f"{base}.ultima_consulta", "data de consulta", reg["ultima_consulta"])
        gab.isca(arq, f"{base}.registrado_em", "timestamp", reg["registrado_em"])
    dados = {"sistema": "clinica-exemplo", "gerado_em": "2026-06-01T08:00:00", "pacientes": lista}
    (destino / arq).write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


# ----------------------------------------------------------------- SQLite
def gerar_sqlite(g: Gerador, gab: Gabarito, pessoas: list[dict], destino: Path) -> None:
    arq = "vendas.db"
    caminho = destino / arq
    if caminho.exists():
        caminho.unlink()
    con = sqlite3.connect(caminho)
    con.executescript("""
        CREATE TABLE clientes (id INTEGER PRIMARY KEY, nome TEXT, documento TEXT, email TEXT,
                               telefone TEXT, cep TEXT, criado_em TEXT);
        CREATE TABLE pagamentos (id INTEGER PRIMARY KEY, cliente_id INTEGER, cartao TEXT, bandeira TEXT,
                                 valor REAL, chave_pix TEXT, nsu TEXT, criado_em TEXT);
        CREATE TABLE frota (id INTEGER PRIMARY KEY, placa TEXT, modelo TEXT, motorista TEXT,
                            cnh_motorista TEXT, renavam TEXT);
    """)
    reg_cli = reg_pag = reg_frota = 0
    for p in pessoas:
        reg_cli += 1
        empresa = g.r.random() < 0.25
        if empresa:
            nome = g.r.choice(EMPRESAS)
            doc = g.cnpj(g.r.random() < 0.4, g.r.random() < 0.7)
            tipo_doc = "CNPJ"
        else:
            nome, doc, tipo_doc = p["nome"], p["cpf"], "CPF"
        criado = g.timestamp().strftime("%Y-%m-%d %H:%M:%S")
        con.execute("INSERT INTO clientes VALUES (?,?,?,?,?,?,?)",
                    (reg_cli, nome, doc, p["email"], p["telefone"], p["cep"], criado))
        u = lambda col: f"clientes:R{reg_cli}:{col}"  # noqa: E731
        if not empresa:
            gab.marcar(arq, u("nome"), "NOME", nome)
        gab.marcar(arq, u("documento"), tipo_doc, doc)
        gab.marcar(arq, u("email"), "EMAIL", p["email"])
        gab.marcar(arq, u("telefone"), "TELEFONE", p["telefone"])
        gab.marcar(arq, u("cep"), "CEP", p["cep"])
        gab.isca(arq, u("criado_em"), "timestamp", criado)

        if g.r.random() < 0.7:
            reg_pag += 1
            usa_cartao = g.r.random() < 0.5
            chave, tipos = _chave_pix(g, p) if not usa_cartao else (None, ())
            nsu = g.numero(12)
            cartao = p["cartao"] if usa_cartao else None
            con.execute("INSERT INTO pagamentos VALUES (?,?,?,?,?,?,?,?)",
                        (reg_pag, reg_cli, cartao, v.bandeira_cartao(v.limpar(cartao)) if cartao else None,
                         round(g.r.uniform(10, 900), 2), chave, nsu, g.timestamp().isoformat(sep=" ")))
            if cartao:
                gab.marcar(arq, f"pagamentos:R{reg_pag}:cartao", "CARTAO_CREDITO", cartao)
            for tipo in tipos:
                gab.marcar(arq, f"pagamentos:R{reg_pag}:chave_pix", tipo, chave)
            gab.isca(arq, f"pagamentos:R{reg_pag}:nsu", "NSU (12 dígitos)", nsu)

        if g.r.random() < 0.3:
            reg_frota += 1
            renavam = g.numero(11)
            con.execute("INSERT INTO frota VALUES (?,?,?,?,?,?)",
                        (reg_frota, p["placa"], g.r.choice(MODELOS), p["nome"], p["cnh"], renavam))
            gab.marcar(arq, f"frota:R{reg_frota}:placa", "PLACA", p["placa"])
            gab.marcar(arq, f"frota:R{reg_frota}:motorista", "NOME", p["nome"])
            gab.marcar(arq, f"frota:R{reg_frota}:cnh_motorista", "CNH", p["cnh"])
            gab.isca(arq, f"frota:R{reg_frota}:renavam", "RENAVAM (11 dígitos)", renavam)
    con.commit()
    con.close()


# --------------------------------------------------------------- dumps SQL
def _sql_str(s: str | None, estilo: str) -> str:
    if s is None:
        return "NULL"
    if estilo == "mysql":
        return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"
    return "'" + s.replace("'", "''") + "'"


def gerar_dump_mysql(g: Gerador, gab: Gabarito, pessoas: list[dict], destino: Path) -> None:
    arq = "dump_mysql.sql"
    linhas = [
        "-- Dump sintético no formato do mysqldump (dados 100% inventados)",
        "SET NAMES utf8mb4;",
        "DROP TABLE IF EXISTS `cadastro`;",
        "CREATE TABLE `cadastro` (",
        "  `id` int NOT NULL AUTO_INCREMENT,",
        "  `nome` varchar(120) NOT NULL,",
        "  `cpf` char(14) DEFAULT NULL,",
        "  `rg` varchar(20) DEFAULT NULL,",
        "  `nascimento` date DEFAULT NULL,",
        "  `celular` varchar(20) DEFAULT NULL,",
        "  `email` varchar(120) DEFAULT NULL,",
        "  `cep` char(9) DEFAULT NULL,",
        "  `placa` char(8) DEFAULT NULL,",
        "  `pedido` bigint DEFAULT NULL,",
        "  `criado_em` datetime DEFAULT NULL,",
        "  PRIMARY KEY (`id`)",
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;",
        "LOCK TABLES `cadastro` WRITE;",
    ]
    tuplas = []
    for i, p in enumerate(pessoas, start=1):
        nome = p["nome"]
        if g.r.random() < 0.05:
            nome = nome.split()[0] + " D'Ávila"
        pedido = g.numero(11)
        criado = g.timestamp().strftime("%Y-%m-%d %H:%M:%S")
        valores = [str(i), _sql_str(nome, "mysql"), _sql_str(p["cpf"], "mysql"), _sql_str(p["rg"], "mysql"),
                   _sql_str(p["nascimento"].isoformat(), "mysql"), _sql_str(p["telefone"], "mysql"),
                   _sql_str(p["email"], "mysql"), _sql_str(p["cep"], "mysql"), _sql_str(p["placa"], "mysql"),
                   pedido, _sql_str(criado, "mysql")]
        tuplas.append("(" + ",".join(valores) + ")")
        u = lambda col: f"cadastro:R{i}:{col}"  # noqa: E731
        for col, tipo, valor in [("nome", "NOME", nome), ("cpf", "CPF", p["cpf"]), ("rg", "RG", p["rg"]),
                                 ("nascimento", "DATA_NASCIMENTO", p["nascimento"].isoformat()),
                                 ("celular", "TELEFONE", p["telefone"]), ("email", "EMAIL", p["email"]),
                                 ("cep", "CEP", p["cep"]), ("placa", "PLACA", p["placa"])]:
            gab.marcar(arq, u(col), tipo, valor)
        gab.isca(arq, u("pedido"), "número de pedido (11 dígitos)", pedido)
        gab.isca(arq, u("criado_em"), "timestamp", criado)
    # INSERT estendido em lotes de 50 tuplas, como o mysqldump
    for k in range(0, len(tuplas), 50):
        linhas.append("INSERT INTO `cadastro` VALUES " + ",".join(tuplas[k:k + 50]) + ";")
    linhas += ["UNLOCK TABLES;", ""]
    (destino / arq).write_text("\n".join(linhas), encoding="utf-8")


def gerar_dump_postgres(g: Gerador, gab: Gabarito, pessoas: list[dict], destino: Path) -> None:
    arq = "dump_postgres.sql"
    linhas = [
        "-- Dump sintético no formato do pg_dump (dados 100% inventados)",
        "SET client_encoding = 'UTF8';",
        "CREATE TABLE public.fornecedores (",
        "    id integer NOT NULL,",
        "    razao_social text,",
        "    cnpj character varying(18),",
        "    telefone text,",
        "    responsavel text,",
        "    nota_fiscal text",
        ");",
        "COPY public.fornecedores (id, razao_social, cnpj, telefone, responsavel, nota_fiscal) FROM stdin;",
    ]
    for i, p in enumerate(pessoas, start=1):
        cnpj = g.cnpj(g.r.random() < 0.5, g.r.random() < 0.7)
        tel = g.telefone(p["uf"], "parenteses")
        nf = g.numero(9)
        linhas.append("\t".join([str(i), g.r.choice(EMPRESAS), cnpj, tel, p["nome"], nf]))
        u = lambda col: f"fornecedores:R{i}:{col}"  # noqa: E731
        gab.marcar(arq, u("cnpj"), "CNPJ", cnpj)
        gab.marcar(arq, u("telefone"), "TELEFONE", tel)
        gab.marcar(arq, u("responsavel"), "NOME", p["nome"])
        gab.isca(arq, u("nota_fiscal"), "número de nota fiscal", nf)
    linhas += ["\\.", "", "ALTER TABLE ONLY public.fornecedores ADD CONSTRAINT fornecedores_pkey PRIMARY KEY (id);", ""]
    (destino / arq).write_text("\n".join(linhas), encoding="utf-8")


def gerar(saida: Path, n_pessoas: int = 300, semente: int = 2026) -> dict:
    g = Gerador(semente)
    gab = Gabarito()
    if saida.exists():
        shutil.rmtree(saida)
    dados = saida / "dados"
    dados.mkdir(parents=True)
    grupos = [[g.pessoa() for _ in range(n_pessoas)] for _ in range(9)]
    gerar_txt_livre(g, gab, grupos[7], dados)
    gerar_csv_sem_cabecalho(g, gab, grupos[8], dados)
    gerar_txt(g, gab, grupos[0], dados)
    gerar_csv(g, gab, grupos[1], dados)
    gerar_xlsx(g, gab, grupos[2], dados)
    gerar_json(g, gab, grupos[3], dados)
    gerar_sqlite(g, gab, grupos[4], dados)
    gerar_dump_mysql(g, gab, grupos[5], dados)
    gerar_dump_postgres(g, gab, grupos[6], dados)
    with open(saida / "gabarito.jsonl", "w", encoding="utf-8") as f:
        for d in gab.dados:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    with open(saida / "iscas.jsonl", "w", encoding="utf-8") as f:
        for d in gab.iscas:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    nomes = [d["valor"] for d in gab.dados if d["tipo"] == "NOME"]
    fora = sum(1 for n in nomes if normalizar(n.split()[0]) not in PRENOMES)
    return {"dados": len(gab.dados), "iscas": len(gab.iscas), "nomes": len(nomes),
            "nomes_com_prenome_fora_da_lista": fora}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--saida", default=str(RAIZ / "benchmark" / "corpus"))
    ap.add_argument("--pessoas", type=int, default=300, help="pessoas por arquivo")
    ap.add_argument("--semente", type=int, default=2026)
    a = ap.parse_args()
    resumo = gerar(Path(a.saida), a.pessoas, a.semente)
    print(json.dumps(resumo, ensure_ascii=False))


if __name__ == "__main__":
    main()
