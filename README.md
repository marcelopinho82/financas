# Minhas Finanças

## Rodar no computador
    pip install -r requirements.txt
    streamlit run app.py
Sem variáveis de ambiente, os dados ficam em `dados.json` na pasta do projeto.

## Publicar no Render
O plano gratuito apaga arquivos locais ao reiniciar, publicar ou ficar 15 min sem uso
(https://render.com/docs/free). Por isso os dados vão para um repositório privado no GitHub.

1. Crie **dois** repositórios: um para o código (envie esta pasta) e outro **privado**, só para os dados
   (ex.: `financas-dados`), marcando "Add a README".
2. Em GitHub → Settings → Developer settings → Fine-grained tokens, gere um token com acesso
   **apenas** ao repositório de dados e permissão **Contents: Read and write**. Anote a validade.
3. No Render: New → Blueprint → escolha o repositório do código. Preencha:
   - `APP_PASSWORD`: uma senha longa (o site fica exposto na internet)
   - `GITHUB_TOKEN`: o token do passo 2
   - `GITHUB_REPO`: `seu-usuario/financas-dados`
4. Abra o site, entre em **Dados → Importar JSON** e envie o seu `dados.json`.

Cada salvamento vira um commit no repositório de dados, então dá para recuperar versões antigas.
O primeiro acesso depois de um tempo parado leva cerca de 1 minuto.

## Cálculo (igual à planilha)
- Despesas fixas = Total pendente − Fatura atual − (Condomínio + Prestação)
- Saldo = Disponibilidades − (Fatura atual + Próxima fatura + Despesas fixas + contas + reservas)
- Vencimento: dia 01, ou o próximo dia útil (feriados bancários nacionais; não considera feriados locais).

## Testes
    pip install pytest && pytest
