import copy
import hmac
import json
import os

import streamlit as st

import charts
import storage
from finance import (brl, calcular, dados_iniciais, data_br, hoje, item, ler_valor,
                     registrar_historico, validar, vencimentos, FUSO)

st.set_page_config(page_title="Minhas Finanças", page_icon="💰", layout="centered")
ss = st.session_state


# ---------------------------------------------------------------- acesso
def exigir_senha():
    senha = os.getenv("APP_PASSWORD")
    if not senha:
        if os.getenv("RENDER"):
            st.error("Defina a variável APP_PASSWORD no Render para liberar o acesso.")
            st.stop()
        return
    if ss.get("ok"):
        return
    with st.form("login"):
        digitada = st.text_input("Senha", type="password")
        if st.form_submit_button("Entrar", width="stretch"):
            if hmac.compare_digest(digitada.encode(), senha.encode()):
                ss.ok = True
                st.rerun()
            st.error("Senha incorreta.")
    st.stop()


# ---------------------------------------------------------------- dados
def carregar():
    try:
        dados, versao = armazem.carregar()
        ss.dados = validar(dados) if dados else dados_iniciais()
        ss.versao = versao
        ss.rev = ss.get("rev", 0) + 1
    except Exception as e:  # sem carregar não deixamos salvar por cima
        st.error(f"Não foi possível carregar os dados: {e}")
        st.stop()


def salvar(novos, aviso="Salvo."):
    novos["atualizado_em"] = __import__("datetime").datetime.now(FUSO).isoformat(timespec="seconds")
    registrar_historico(novos, hoje())
    try:
        ss.versao = armazem.salvar(novos, ss.versao)
    except storage.Conflito:
        st.error("Os dados foram alterados em outro aparelho. Vá em Dados → Recarregar e refaça a edição.")
        return
    except Exception as e:
        st.error(f"Falha ao salvar: {e}")
        return
    ss.dados = novos
    ss.rev += 1
    ss.aviso = aviso
    st.rerun()


exigir_senha()
armazem = storage.criar()
if "dados" not in ss:
    carregar()
dados = ss.dados
r = calcular(dados)
venc_atual, venc_prox = vencimentos(hoje())
dias = (venc_atual - hoje()).days
quando = "hoje" if dias == 0 else "amanhã" if dias == 1 else f"em {dias} dias"

st.title("💰 Minhas Finanças")
if "aviso" in ss:
    st.toast(ss.pop("aviso"), icon="✅")
if os.getenv("RENDER") and not armazem.persistente:
    st.warning("Armazenamento temporário: o Render apaga o arquivo ao reiniciar. "
               "Configure GITHUB_TOKEN e GITHUB_REPO (veja o README).")

aba_geral, aba_editar, aba_contas, aba_dados = st.tabs(
    ["📊 Visão geral", "✏️ Atualizar", "⚙️ Contas", "💾 Dados"])

# ---------------------------------------------------------------- visão geral
with aba_geral:
    st.caption(f"Fatura atual vence **{data_br(venc_atual)}** ({quando}).")
    c1, c2 = st.columns(2)
    c1.metric("Saldo atual", brl(r["saldo"]), border=True,
              help="O mesmo 'Saldo atual' da planilha.")
    sem_receber = r["saldo"] - r["a_receber"]
    c2.metric("Saldo sem os valores a receber", brl(sem_receber), border=True,
              help="Como ficaria se o salário ainda não entrasse.")
    c1.metric("Saldo + reservas", brl(r["saldo"] + r["reservas"]), border=True,
              help="As reservas saem do saldo, mas continuam sendo dinheiro seu.")
    obrig = r["passivos"] - r["reservas"]
    c2.metric("Comprometido com dívidas e contas",
              f"{obrig / r['ativos']:.0%}" if r["ativos"] > 0 else "—", border=True,
              help="(Cartão + contas, sem reservas) ÷ total de ativos.")

    if r["saldo"] < 0:
        st.error(f"Faltam {brl(-r['saldo'])} para cobrir tudo.".replace("$", r"\$"))
    elif sem_receber < 0:
        st.warning(f"A conta só fecha com o que você ainda vai receber: hoje faltariam "
                   f"{brl(-sem_receber)}.".replace("$", r"\$"))
    else:
        st.success("O que já está em caixa cobre todos os compromissos.")

    cartao = dados["cartao"]
    linhas_cartao = [
        ("Fatura atual", cartao["fatura_atual"], f"vence {data_br(venc_atual)}"),
        ("Próxima fatura", cartao["proxima_fatura"], f"vence {data_br(venc_prox)}"),
        ("Despesas fixas", r["despesas_fixas"], "total pendente − fatura atual − ajustes"),
    ]
    disp = dados["disponibilidades"]
    st.subheader("Balanço")
    st.html(charts.balanco(
        [("Em caixa", [(x["nome"], x["valor"], "") for x in disp if not x["a_receber"]]),
         ("A receber", [(x["nome"], x["valor"], "") for x in disp if x["a_receber"]])],
        [("Cartão", linhas_cartao)] +
        [(g, [(x["nome"], x["valor"], "") for x in dados["contas"] if x["tipo"] == t])
         for g, t in (("Contas", "conta"), ("Reservas a guardar", "reserva"))],
        r))

    sem_zoom = {"displayModeBar": False}
    st.subheader("Para onde vai o dinheiro")
    st.plotly_chart(charts.cascata(r), config=sem_zoom, theme=None)

    st.subheader("Maiores compromissos")
    st.caption("Laranja: a pagar. Verde: reserva (dinheiro que continua seu).")
    st.plotly_chart(charts.compromissos(
        [(n, v, False) for n, v, _ in linhas_cartao] +
        [(x["nome"], x["valor"], x["tipo"] == "reserva") for x in dados["contas"]]),
        config=sem_zoom, theme=None)

    st.subheader("Evolução do saldo")
    if len(dados["historico"]) >= 2:
        st.plotly_chart(charts.evolucao(dados["historico"]), config=sem_zoom, theme=None)
    else:
        st.info("O gráfico aparece depois de salvamentos em dois dias diferentes.")

# ---------------------------------------------------------------- atualizar valores
with aba_editar:
    st.caption("Digite valores sem sinal, como aparecem no app do banco (ex.: 1.234,56). Depois toque em Salvar.")
    rev = ss.rev
    campos = []  # (dicionário, chave, texto digitado, rótulo)

    def campo(alvo, chave, rotulo, ident, ajuda=None):
        atual = brl(alvo[chave]).replace("R$ ", "")
        campos.append((alvo, chave, st.text_input(rotulo, atual, key=f"e{rev}_{ident}", help=ajuda), rotulo))

    with st.form("valores"):
        novo = copy.deepcopy(dados)
        st.markdown("**Cartão (Nubank)**")
        campo(novo["cartao"], "total_pendente", "Total pendente", "tp")
        campo(novo["cartao"], "fatura_atual", f"Fatura atual · vence {data_br(venc_atual)}", "fa")
        campo(novo["cartao"], "proxima_fatura", f"Próxima fatura · vence {data_br(venc_prox)}", "pf")
        st.markdown("**Ajustes do total pendente**")
        for x in novo["ajustes"]:
            campo(x, "valor", x["nome"], x["id"], "Abatido do total pendente, como na planilha.")
        st.markdown("**Disponibilidades**")
        for x in novo["disponibilidades"]:
            campo(x, "valor", x["nome"], x["id"])
        with st.expander("Contas a pagar e reservas"):
            for x in novo["contas"]:
                campo(x, "valor", x["nome"], x["id"])
        if st.form_submit_button("💾 Salvar", type="primary", width="stretch"):
            erros = []
            for alvo, chave, texto, rotulo in campos:
                try:
                    alvo[chave] = ler_valor(texto)
                except ValueError:
                    erros.append(rotulo)
            if erros:
                st.error("Valor inválido em: " + ", ".join(erros))
            else:
                salvar(novo)

# ---------------------------------------------------------------- estrutura das contas
GRUPOS = {"disponibilidades": "Disponibilidades", "contas": "Contas e reservas",
          "ajustes": "Ajustes do total pendente"}

with aba_contas:
    grupo = st.selectbox("Grupo", list(GRUPOS), format_func=GRUPOS.get)

    def extras(x, chave):
        if grupo == "disponibilidades":
            return {"a_receber": st.checkbox("Ainda vou receber (ex.: salário)",
                                             x.get("a_receber", False), key=f"r{chave}")}
        if grupo == "contas":
            res = st.checkbox("É reserva (caixinha/investimento)", x.get("tipo") == "reserva", key=f"t{chave}")
            return {"tipo": "reserva" if res else "conta"}
        return {}

    for x in dados[grupo]:
        k = f"{ss.rev}_{x['id']}"
        with st.expander(f"{x['nome']} — {brl(x['valor'])}".replace("$", r"\$")):
            nome = st.text_input("Nome", x["nome"], key=f"n{k}")
            extra = extras(x, k)
            a, b = st.columns(2)
            confirma = st.checkbox("Confirmo a exclusão", key=f"c{k}")
            if a.button("Salvar", key=f"s{k}", width="stretch"):
                novo = copy.deepcopy(dados)
                next(y for y in novo[grupo] if y["id"] == x["id"]).update(nome=nome.strip() or x["nome"], **extra)
                salvar(novo)
            if b.button("Excluir", key=f"d{k}", width="stretch"):
                if confirma:
                    novo = copy.deepcopy(dados)
                    novo[grupo] = [y for y in novo[grupo] if y["id"] != x["id"]]
                    salvar(novo, "Excluído.")
                else:
                    st.warning("Marque 'Confirmo a exclusão'.")

    st.markdown("**Adicionar item**")
    k = f"{ss.rev}_{grupo}"
    nome = st.text_input("Nome do novo item", key=f"nn{k}")
    valor = st.text_input("Valor", "0,00", key=f"nv{k}")
    extra = extras({}, f"novo{k}")
    if st.button("➕ Adicionar", width="stretch"):
        try:
            if not nome.strip():
                raise ValueError("informe o nome")
            novo = copy.deepcopy(dados)
            novo[grupo].append(item(nome.strip(), ler_valor(valor), **extra))
            salvar(novo, "Adicionado.")
        except ValueError as e:
            st.error(str(e))

# ---------------------------------------------------------------- dados
with aba_dados:
    st.caption(f"Armazenamento: {armazem.nome}. Última atualização: {dados['atualizado_em'] or 'nunca'}.")
    st.download_button("⬇️ Baixar JSON", storage.para_json(dados), f"financas_{hoje():%Y-%m-%d}.json",
                       "application/json", width="stretch")
    if st.button("🔄 Recarregar", width="stretch"):
        carregar()
        st.rerun()
    st.divider()
    arq = st.file_uploader("Importar JSON (substitui os dados atuais)", type="json")
    if arq and st.button("Importar", width="stretch"):
        try:
            salvar(validar(json.loads(arq.getvalue().decode("utf-8-sig"))), "Importado.")
        except (ValueError, UnicodeDecodeError) as e:
            st.error(f"Arquivo não importado: {e}")
