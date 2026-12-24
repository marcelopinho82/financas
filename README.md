# Minhas Finanças

Painel pessoal feito em Streamlit para acompanhar cartão, disponibilidades, contas a pagar e reservas, reproduzindo os cálculos da planilha em centavos e mantendo histórico diário.

## Funcionalidades

- **Visão geral**: métricas principais, balanço (ativos × passivos), gráfico de cascata, maiores compromissos e **evolução do saldo limitada aos últimos 30 dias** (o histórico completo de até 730 dias continua salvo no JSON).
- **Atualizar**: formulário para atualizar todos os valores de uma vez, com botão **Apagar tudo** (limpa os campos sem salvar) e botão **↩** ao lado de cada campo para restaurar o último valor salvo daquele item. Campos em branco valem `0,00` ao salvar.
- **Contas**: cadastro, edição e exclusão de disponibilidades, contas/reservas e ajustes do total pendente.
- **Dados**: exportar/importar JSON e recarregar do armazenamento.

## Requisitos

- **Python 3.11+** (necessário para `streamlit==1.69.0`; o Render usa Python `3.13` via `.python-version`).

## Rodar no computador

```bash
pip install -r requirements.txt
streamlit run app.py
```

Sem variáveis de ambiente configuradas, os dados ficam em `dados.json` na pasta do projeto.

## Variáveis de ambiente

| Variável | Padrão | Uso |
| --- | --- | --- |
| `APP_PASSWORD` | *(desativada localmente)* | Senha de acesso ao app (obrigatória no Render). |
| `GITHUB_TOKEN` | — | Token fine-grained com permissão **Contents: Read and write** no repo de dados. |
| `GITHUB_REPO` | — | Repositório privado de dados (`usuario/repo`, URL HTTPS ou SSH). |
| `GITHUB_PATH` | `dados.json` | Caminho do arquivo JSON dentro do repositório de dados. |
| `DADOS_PATH` | `dados.json` | Caminho do arquivo local quando não há configuração do GitHub. |

## Publicar no Render

O plano gratuito apaga arquivos locais ao reiniciar, publicar ou ficar 15 min sem uso (<https://render.com/docs/free>). Por isso, os dados ficam em um repositório privado no GitHub.

1. Crie **dois** repositórios: um para o código (envie esta pasta) e outro **privado**, só para os dados (ex.: `financas-dados`), marcando "Add a README".
2. Em GitHub → Settings → Developer settings → Fine-grained tokens, gere um token com acesso **apenas** ao repositório de dados e permissão **Contents: Read and write**. Anote a validade.
3. No Render: **New → Blueprint** → escolha o repositório do código e preencha:
   - `APP_PASSWORD`: uma senha longa (o app não abre no Render sem ela)
   - `GITHUB_TOKEN`: o token do passo 2
   - `GITHUB_REPO`: `seu-usuario/financas-dados`
   - `GITHUB_PATH` *(opcional)*: altere se quiser salvar em outro caminho que não `dados.json`
4. Abra o site, entre em **Dados → Importar JSON** e envie o seu `dados.json`.

Cada salvamento vira um commit no repositório de dados, permitindo recuperar versões antigas. Por segurança, o app recusa gravar em repositórios públicos. O primeiro acesso após um período parado leva cerca de 1 minuto.

## Cálculo (igual à planilha)

- **Despesas fixas** = Total pendente − Fatura atual − Ajustes do total pendente *(ex.: Condomínio + Prestação)*
- **Saldo** = Disponibilidades − (Fatura atual + Próxima fatura + Despesas fixas + contas + reservas)
- No JSON, valores do cartão e das contas são armazenados positivos quando há algo a pagar (na planilha aparecem negativos).
- **Vencimento**: dia 01 de cada mês, ou o próximo dia útil bancário (feriados bancários nacionais; não considera feriados locais).

## Estrutura do projeto

- `app.py`: interface Streamlit, autenticação e fluxos das abas.
- `finance.py`: formatação/leitura de moeda, calendário bancário, validação, cálculo e histórico.
- `charts.py`: gráficos Plotly e balanço em HTML.
- `storage.py`: persistência em arquivo local ou repositório privado no GitHub.
- `tests/test_app.py`: testes automatizados de cálculo, datas, parsing, armazenamento e interface.

## Testes

O `pytest` não está no `requirements.txt` por ser dependência apenas de desenvolvimento:

```bash
pip install pytest
pytest
```
