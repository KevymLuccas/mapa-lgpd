# Como contribuir

Obrigado pelo interesse no mapa-lgpd! Este guia é curto de propósito.

## Regra número 1: só dados sintéticos

**Nunca** inclua dados pessoais reais em issues, pull requests, testes ou fixtures: nem CPF, telefone, e-mail ou nome de gente de verdade, nem "só um exemplo". Use valores gerados com DV calculado (as funções `calcular_dv_*` de `mapa_lgpd.validadores` ajudam) e nomes inventados. Se um caso real falhou, reproduza o **formato** com valores sintéticos.

## Ambiente

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate    Windows: .venv\Scripts\activate
pip install -e ".[teste,todos]"
pytest --cov=mapa_lgpd --cov-report=term-missing
```

## Antes de abrir o PR

1. Abra uma issue descrevendo o problema ou a ideia, principalmente se for um tipo novo ou uma mudança de score.
2. Adicione testes. A cobertura dos detectores e validadores deve continuar ≥ 90% (hoje está em 99%).
3. Mexeu em detector, contexto ou limiar? Rode o benchmark e cole o antes e o depois no PR:
   ```bash
   python benchmark/gerar_corpus.py
   python benchmark/avaliar.py
   ```
   A precisão dos tipos com dígito verificador não pode cair abaixo de 0,95.
4. Mexeu em validador? Rode `python benchmark/validacao_cruzada.py`. Toda divergência com as bibliotecas de referência precisa de uma causa explicada no script, com a regra oficial citada.
5. O relatório nunca pode exibir valor cru. Se mexer em `relatorio.py` ou `varredura.py`, rode `mapa-lgpd varrer benchmark/corpus/dados --saida benchmark/saida` e depois `python benchmark/verificar_vazamento.py`.

## Estilo

- Código, mensagens e documentação em português do Brasil.
- Python 3.10+. O núcleo usa só a biblioteca padrão e o openpyxl. Dependências novas entram como extra opcional no `pyproject.toml`.
- Funções pequenas, com docstring quando a regra não for óbvia. Para regra de DV, cite a fonte.
- Citações da LGPD só quando você tiver certeza do artigo.

## Adicionando um tipo novo

1. Validador em `validadores.py`, com testes de válidos, inválidos e bordas.
2. Detector em `detectores.py`: regex de candidatos, validação, palavras de contexto e registro em `TIPOS`.
3. Máscara e generalização em `mascaramento.py`.
4. Gerador de valores e iscas em `benchmark/gerar_corpus.py`, mais uma linha na tabela de tipos do README.
