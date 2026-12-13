"""Confere que nenhum valor do gabarito aparece cru nos relatórios gerados.

Procura cada valor do gabarito (como foi escrito e só com dígitos/letras) em
``inventario.html``, ``inventario.json`` e ``inventario.csv``. Nomes e dados
sensíveis são palavras comuns ("Católica", "Maria") e por isso são conferidos
só por inteiro, com pelo menos duas palavras.

Uso: python benchmark/verificar_vazamento.py [--corpus benchmark/corpus] [--relatorios benchmark/saida]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", default=str(RAIZ / "benchmark" / "corpus"))
    ap.add_argument("--relatorios", default=str(RAIZ / "benchmark" / "saida"))
    a = ap.parse_args()
    arquivos = {nome: (Path(a.relatorios) / nome).read_text(encoding="utf-8-sig")
                for nome in ("inventario.html", "inventario.json", "inventario.csv")}
    # forma compacta por campo (sem pontuação dentro do campo): pega "52998224725"
    # escrito como "529.982.247-25" sem juntar números de campos vizinhos
    compactos = {nome: "\n".join(re.sub(r"[^0-9A-Za-z]", "", campo)
                                 for campo in re.split(r"[\"<>;|,\n]+", t))
                 for nome, t in arquivos.items()}
    conferidos = 0
    vazamentos = []
    for linha in open(Path(a.corpus) / "gabarito.jsonl", encoding="utf-8"):
        g = json.loads(linha)
        valor = g["valor"]
        if g["tipo"] in ("NOME", "DADO_SENSIVEL"):
            if len(valor.split()) < 2:
                continue
            formas = [valor]
        else:
            compacto = re.sub(r"[^0-9A-Za-z]", "", valor)
            formas = [valor] + ([compacto] if len(compacto) >= 8 else [])
        conferidos += 1
        for nome, texto in arquivos.items():
            for forma in formas:
                alvo = compactos[nome] if forma != valor else texto
                if forma in alvo:
                    vazamentos.append((g["tipo"], nome))
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"valores do gabarito conferidos: {conferidos}")
    print(f"tamanho dos relatórios: " + ", ".join(f"{n} {len(t)} caracteres" for n, t in arquivos.items()))
    if vazamentos:
        print(f"VAZAMENTOS: {len(vazamentos)} (tipo, arquivo) ex.: {vazamentos[:10]}")
        return 1
    print("nenhum valor cru encontrado nos relatórios")
    return 0


if __name__ == "__main__":
    sys.exit(main())
