"""Mascaramento, pseudonimização, remoção e generalização de dados pessoais."""

from __future__ import annotations

import csv
import hashlib
import hmac
import json
import os
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Iterable

from mapa_lgpd import validadores as v
from mapa_lgpd.detectores import LIMIAR_PADRAO, TIPOS, Achado, analisar, normalizar
from mapa_lgpd.leitores import (
    EXTENSOES, _aumentar_limite_csv, _nomes_colunas, _valor_texto, abrir_texto, detectar_codificacao,
    detectar_dialeto,
)

ESTRATEGIAS = ("mascarar", "pseudonimizar", "remover", "generalizar")
ENV_CHAVE_PADRAO = "MAPA_LGPD_CHAVE"
TAMANHO_MINIMO_CHAVE = 16

#: Para documentos: quais posições (entre os caracteres alfanuméricos) ficam visíveis.
_VISIVEIS = {
    "CPF": range(3, 9),
    "CNPJ": range(2, 8),
    "PIS": range(3, 8),
    "CNH": range(3, 8),
    "TITULO_ELEITOR": range(4, 8),
    "CNS": range(4, 11),
}


class ChaveAusente(RuntimeError):
    pass


def carregar_chave(nome_env: str = ENV_CHAVE_PADRAO) -> bytes:
    """Lê a chave HMAC de uma variável de ambiente. Nunca há chave padrão."""
    valor = os.environ.get(nome_env, "")
    if not valor:
        raise ChaveAusente(
            f"defina a variável de ambiente {nome_env} com uma chave secreta "
            f"(mínimo {TAMANHO_MINIMO_CHAVE} caracteres) para pseudonimizar")
    if len(valor) < TAMANHO_MINIMO_CHAVE:
        raise ChaveAusente(f"a chave em {nome_env} é curta demais (mínimo {TAMANHO_MINIMO_CHAVE} caracteres)")
    return valor.encode("utf-8")


def _ocultar_alnum(valor: str, visivel) -> str:
    """Troca por '*' os caracteres alfanuméricos cujo índice não está em ``visivel``."""
    saida = []
    idx = 0
    for c in valor:
        if c.isalnum():
            saida.append(c if idx in visivel else "*")
            idx += 1
        else:
            saida.append(c)
    return "".join(saida)


def _ocultar_palavras(valor: str) -> str:
    def troca(m: re.Match) -> str:
        p = m.group()
        if p.lower() in ("da", "de", "do", "das", "dos", "e"):
            return p
        return p[0] + "*" * (len(p) - 1)
    return re.sub(r"\w+", troca, valor)


def mascarar_valor(tipo: str, valor: str, subtipo: str | None = None) -> str:
    """Máscara que preserva o formato, ex.: ``***.456.789-**``. Usada nas amostras
    do relatório e na estratégia ``mascarar``."""
    if tipo == "CHAVE_PIX" and subtipo and subtipo != "EVP":
        return mascarar_valor(subtipo, valor)
    n = sum(c.isalnum() for c in valor)
    if tipo in _VISIVEIS:
        return _ocultar_alnum(valor, _VISIVEIS[tipo])
    if tipo == "RG":
        return _ocultar_alnum(valor, range(2, 5))
    if tipo == "CARTAO_CREDITO":
        return _ocultar_alnum(valor, range(n - 4, n))
    if tipo == "TELEFONE":
        norm = v.normalizar_telefone(valor) or v.somente_digitos(valor)
        assinante = len(norm) - 2 if len(norm) >= 10 else len(norm)
        visivel = set(range(0, n - assinante)) | {n - 2, n - 1}
        return _ocultar_alnum(valor, visivel)
    if tipo == "EMAIL" and "@" in valor:
        local, dominio = valor.rsplit("@", 1)
        partes = dominio.split(".")
        tld = ".".join(partes[1:]) if len(partes) > 1 else ""
        return f"{local[:1]}***@{partes[0][:1]}***" + (f".{tld}" if tld else "")
    if tipo == "CEP":
        return _ocultar_alnum(valor, range(0, 3))
    if tipo == "PLACA":
        return _ocultar_alnum(valor, range(n - 2, n))
    if tipo == "CHAVE_PIX":
        return _ocultar_alnum(valor, set(range(0, 4)) | set(range(n - 4, n)))
    if tipo in ("NOME", "DADO_SENSIVEL"):
        return _ocultar_palavras(valor)
    return _ocultar_alnum(valor, ())


def normalizar_valor(tipo: str, valor: str) -> str:
    """Forma canônica: o mesmo dado escrito de jeitos diferentes vira a mesma string."""
    if tipo in ("CPF", "CNPJ", "PIS", "CNH", "TITULO_ELEITOR", "CNS", "CARTAO_CREDITO", "CEP", "PLACA", "RG"):
        return v.limpar(valor).upper()
    if tipo == "TELEFONE":
        norm = v.normalizar_telefone(valor)
        return norm if norm else v.somente_digitos(valor)
    if tipo == "EMAIL":
        return valor.strip().lower()
    if tipo == "CHAVE_PIX":
        return valor.strip().lower() if "@" in valor or "-" in valor and len(valor) == 36 else v.limpar(valor).upper()
    if tipo == "DATA_NASCIMENTO":
        d = re.findall(r"\d+", valor)
        if len(d) == 3:
            if len(d[0]) == 4:
                return f"{int(d[0]):04d}-{int(d[1]):02d}-{int(d[2]):02d}"
            return f"{int(d[2]):04d}-{int(d[1]):02d}-{int(d[0]):02d}"
    return " ".join(normalizar(valor).split())


def pseudonimizar_valor(tipo: str, valor: str, chave: bytes) -> str:
    """HMAC-SHA256 determinístico: o mesmo valor com a mesma chave gera o mesmo token."""
    mensagem = f"{tipo}:{normalizar_valor(tipo, valor)}".encode("utf-8")
    return f"{tipo}_{hmac.new(chave, mensagem, hashlib.sha256).hexdigest()[:16]}"


def generalizar_valor(tipo: str, valor: str, subtipo: str | None = None) -> str:
    """Reduz a precisão: CEP -> UF, data -> ano, telefone -> DDD, e-mail -> domínio..."""
    if tipo == "CEP":
        d = v.limpar(valor)
        return f"{d[:2]}xxx-xxx ({v.uf_do_cep(d) or '?'})"
    if tipo == "DATA_NASCIMENTO":
        return normalizar_valor(tipo, valor)[:4]
    if tipo == "TELEFONE":
        norm = v.normalizar_telefone(valor) or ""
        return f"DDD {norm[:2]}" if len(norm) >= 10 else "[telefone]"
    if tipo == "EMAIL" and "@" in valor:
        return "*@" + valor.rsplit("@", 1)[1].lower()
    if tipo == "CPF":
        return f"[CPF região fiscal {v.REGIAO_FISCAL_CPF[v.limpar(valor)[8]]}]"
    if tipo == "TITULO_ELEITOR":
        return f"[título UF {v.UF_TITULO.get(int(v.limpar(valor)[8:10]), '?')}]"
    if tipo == "CARTAO_CREDITO":
        return f"[cartão {v.bandeira_cartao(v.limpar(valor)) or 'desconhecido'}]"
    if tipo == "NOME":
        return " ".join(p[0].upper() + "." for p in valor.split() if p.lower() not in ("da", "de", "do", "das", "dos", "e"))
    if tipo == "CNPJ":
        return f"[CNPJ raiz {v.limpar(valor)[:8]}]"
    if tipo == "CHAVE_PIX":
        return "[chave Pix]"
    return mascarar_valor(tipo, valor, subtipo)


class Mascarador:
    """Aplica uma estratégia a todos os dados encontrados num texto."""

    def __init__(self, estrategia: str = "mascarar", chave: bytes | None = None,
                 tipos: Iterable[str] | None = None, limiar: float = LIMIAR_PADRAO):
        if estrategia not in ESTRATEGIAS:
            raise ValueError(f"estratégia inválida: {estrategia!r} (use {', '.join(ESTRATEGIAS)})")
        if estrategia == "pseudonimizar" and not chave:
            raise ChaveAusente("pseudonimizar exige uma chave (veja carregar_chave)")
        self.estrategia = estrategia
        self.chave = chave
        # dado sensível só é alterado se pedido explicitamente: a palavra-chave
        # sozinha costuma ser contexto, não o dado
        self.tipos = {t.upper() for t in tipos} if tipos else set(TIPOS) - {"DADO_SENSIVEL"}
        desconhecidos = self.tipos - set(TIPOS)
        if desconhecidos:
            raise ValueError(f"tipos desconhecidos: {', '.join(sorted(desconhecidos))}")
        self.limiar = limiar
        self.contagem: Counter[str] = Counter()

    def substituto(self, a: Achado) -> str:
        if self.estrategia == "mascarar":
            return mascarar_valor(a.tipo, a.valor, a.subtipo)
        if self.estrategia == "pseudonimizar":
            tipo = a.subtipo if a.tipo == "CHAVE_PIX" and a.subtipo != "EVP" else a.tipo
            return pseudonimizar_valor(tipo, a.valor, self.chave)  # type: ignore[arg-type]
        if self.estrategia == "remover":
            return f"[REMOVIDO:{a.tipo}]"
        return generalizar_valor(a.tipo, a.valor, a.subtipo)

    def texto(self, texto: str, contexto: str = "") -> str:
        achados = [a for a in analisar(texto, contexto, self.limiar) if a.tipo in self.tipos]
        escolhidos: list[Achado] = []
        for a in sorted(achados, key=lambda a: (a.inicio, -(a.fim - a.inicio))):
            if escolhidos and a.inicio < escolhidos[-1].fim:
                continue  # ex.: CHAVE_PIX derivada no mesmo trecho de um CPF
            escolhidos.append(a)
        for a in reversed(escolhidos):
            texto = texto[:a.inicio] + self.substituto(a) + texto[a.fim:]
            self.contagem[a.tipo] += 1
        return texto

    def valor(self, valor: Any, contexto: str = "") -> Any:
        """Para valores JSON/planilha: números que viram dado pessoal passam a string."""
        if isinstance(valor, str):
            return self.texto(valor, contexto)
        if isinstance(valor, bool) or valor is None:
            return valor
        if isinstance(valor, (int, float, date)):  # date cobre datetime
            texto = _valor_texto(valor) or ""
            novo = self.texto(texto, contexto)
            return valor if novo == texto else novo
        return valor


# --------------------------------------------------------------- arquivos
def _json_recursivo(obj: Any, m: Mascarador, chave: str = "") -> Any:
    if isinstance(obj, dict):
        return {k: _json_recursivo(val, m, str(k)) for k, val in obj.items()}
    if isinstance(obj, list):
        return [_json_recursivo(val, m, chave) for val in obj]
    return m.valor(obj, chave)


def mascarar_arquivo(entrada: str | Path, saida: str | Path, mascarador: Mascarador) -> Counter[str]:
    """Gera uma cópia de ``entrada`` com os dados pessoais tratados. Devolve a contagem por tipo."""
    entrada, saida = Path(entrada), Path(saida)
    if entrada.resolve() == saida.resolve():
        raise ValueError("o arquivo de saída precisa ser diferente do de entrada")
    tipo = EXTENSOES.get(entrada.suffix.lower())
    saida.parent.mkdir(parents=True, exist_ok=True)
    if tipo in ("texto", "sql"):
        with abrir_texto(entrada, newline="") as fe, open(saida, "w", encoding="utf-8", newline="") as fs:
            for linha in fe:
                corpo = linha.rstrip("\r\n")
                fs.write(mascarador.texto(corpo) + linha[len(corpo):])
    elif tipo == "csv":
        _aumentar_limite_csv()
        with abrir_texto(entrada, newline="") as fe:
            dialeto = detectar_dialeto(fe.read(64 * 1024))
            fe.seek(0)
            linhas = csv.reader(fe, dialeto)
            with open(saida, "w", encoding="utf-8", newline="") as fs:
                escritor = csv.writer(fs, dialeto)
                primeira = next(linhas, None)
                if primeira is not None:
                    nomes, tem_cab = _nomes_colunas(primeira, len(primeira))
                    if tem_cab:
                        escritor.writerow(primeira)
                    else:
                        escritor.writerow([mascarador.texto(c, nomes[i]) for i, c in enumerate(primeira)])
                    for linha in linhas:
                        escritor.writerow([
                            mascarador.texto(c, nomes[i] if i < len(nomes) else "") for i, c in enumerate(linha)])
    elif tipo == "json":
        with abrir_texto(entrada) as fe:
            dados = json.load(fe)
        with open(saida, "w", encoding="utf-8") as fs:
            json.dump(_json_recursivo(dados, mascarador), fs, ensure_ascii=False, indent=2)
    elif tipo == "jsonl":
        with abrir_texto(entrada, newline="") as fe, open(saida, "w", encoding="utf-8", newline="\n") as fs:
            for linha in fe:
                if not linha.strip():
                    continue
                try:
                    obj = json.loads(linha)
                except ValueError:
                    fs.write(mascarador.texto(linha.rstrip("\r\n")) + "\n")
                    continue
                fs.write(json.dumps(_json_recursivo(obj, mascarador), ensure_ascii=False) + "\n")
    elif tipo == "xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(entrada)
        for ws in wb.worksheets:
            linhas = list(ws.iter_rows())
            if not linhas:
                continue
            primeira = [c.value for c in linhas[0]]
            nomes, tem_cab = _nomes_colunas(primeira, ws.max_column)
            for linha in linhas[1:] if tem_cab else linhas:
                for i, celula in enumerate(linha):
                    if celula.value is None or celula.data_type == "f":
                        continue
                    novo = mascarador.valor(celula.value, nomes[i] if i < len(nomes) else "")
                    if novo is not celula.value and novo != celula.value:
                        celula.value = novo
        wb.save(saida)
    else:
        raise ValueError(f"formato não suportado para mascaramento: {entrada.suffix or entrada.name} "
                         "(suportados: texto, .csv, .json, .jsonl, .sql, .xlsx)")
    return mascarador.contagem


__all__ = [
    "ESTRATEGIAS", "ENV_CHAVE_PADRAO", "ChaveAusente", "Mascarador", "carregar_chave", "detectar_codificacao",
    "generalizar_valor", "mascarar_arquivo", "mascarar_valor", "normalizar_valor", "pseudonimizar_valor",
]
