import copy
import hmac
import json
import os
from datetime import datetime

import streamlit as st

import charts
import storage
from finance import (FUSO, aplicar_provisionamento_mensal, brl, calcular,
                     dados_iniciais, data_br, fechar_fatura_mensal,
                     filtrar_historico, hoje, item, ler_valor, orcamento_fds,
                     provisionado_cartao, registrar_historico,
                     reiniciar_pagamentos_mensal, validar, vencimentos)

DIAS_EVOLUCAO = 30

st.set_page_config(page_title="Minhas Finanças", page_icon="💰", layout="centered")
ss = st.session_state


# ---------------------------------------------------------------- acesso
def exigir_senha():
    senha = os.getenv("APP_PASSWORD")
    if not senha:
        # No Render a senha é obrigatória porque o app fica exposto na internet.
        if os.getenv("RENDER"):
            st.error("Defina a variável APP_PASSWORD no Render para liberar o acesso.")
            st.stop()
        return
    if ss.get("ok"):
        return
    with st.form("login"):
        digitada = st.text_input("Senha", type="password")
        if st.form_submit_button("Entrar", width="stretch"):
            # compare_digest evita comparação em tempo variável (timing attack).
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
        ref_hoje = hoje()
        if dados:
            mudou = aplicar_provisionamento_mensal(ss.dados, ref_hoje)
            mudou = reiniciar_pagamentos_mensal(ss.dados, ref_hoje) or mudou
            mudou = fechar_fatura_mensal(ss.dados, ref_hoje) or mudou
            if mudou:
                ss.versao = armazem.salvar(ss.dados, ss.versao)
        # Incrementa rev para renovar as chaves dos inputs com os valores recém-carregados.
        ss.rev = ss.get("rev", 0) + 1
    except Exception as e:  # sem carregar não deixamos salvar por cima
        st.error(f"Não foi possível carregar os dados: {e}")
        st.stop()


def salvar(novos, aviso="Salvo."):
    novos["atualizado_em"] = datetime.now(FUSO).isoformat(timespec="seconds")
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
    # Renova as chaves dos inputs para refletir os novos valores salvos.
    ss.rev += 1
    ss.aviso = aviso
    st.rerun()


exigir_senha()
armazem = storage.criar()
if "dados" not in ss:
    carregar()
dados = ss.dados
r = calcular(dados)
data_hoje = hoje()
venc_base, _ = vencimentos(data_hoje)
pago_ate = dados["cartao"].get("fatura_paga_ate")
venc_atual, venc_prox = vencimentos(data_hoje, pago_ate)
dias = (venc_atual - data_hoje).days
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
              help="Saldo somado às reservas que continuam disponíveis (exclui contas e aplicações).")
    obrig = r["cartao"] + r["contas"]
    c2.metric("Comprometido com dívidas e contas",
              f"{obrig / r['ativos']:.0%}" if r["ativos"] > 0 else "—", border=True,
              help="(Cartão + contas, sem reservas nem aplicações) ÷ total de ativos.")

    # Escapa "$" para que o Markdown do Streamlit não interprete valores como LaTeX.
    if r["saldo"] < 0:
        st.error(f"Faltam {brl(-r['saldo'])} para cobrir tudo.".replace("$", r"\$"))
    elif sem_receber < 0:
        st.warning(f"A conta só fecha com o que você ainda vai receber: hoje faltariam "
                   f"{brl(-sem_receber)}.".replace("$", r"\$"))
    else:
        st.success("O que já está em caixa cobre todos os compromissos.")

    pagas = [x for x in dados["contas"] if x["tipo"] == "conta" and x.get("pago")]
    provisionadas = [x for x in dados["contas"] if x["tipo"] in ("reserva", "investimento") and x.get("pago")]
    if pagas:
        lista_pagas = ", ".join(f"{x['nome']} ({brl(x['valor'])})" for x in pagas)
        st.info(f"✅ Contas marcadas como pagas ({brl(r['contas_pagas'])}): {lista_pagas}".replace("$", r"\$"))
    if provisionadas:
        lista_prov = ", ".join(f"{x['nome']} ({brl(x['valor'])})" for x in provisionadas)
        st.info(f"📅 Caixinhas já provisionadas no mês: {lista_prov}".replace("$", r"\$"))

    cartao = dados["cartao"]
    linhas_cartao = [
        ("Fatura atual", cartao["fatura_atual"], f"vence {data_br(venc_atual)}"),
        ("Despesas fixas", r["despesas_fixas"], "total pendente − ajustes"),
    ]
    if cartao["proxima_fatura"] > 0:
        st.caption(
            f"Próxima fatura (vence {data_br(venc_prox)}): **{brl(cartao['proxima_fatura'])}** "
            f"— não desconta do saldo atual.".replace("$", r"\$")
        )
    disp = dados["disponibilidades"]
    st.subheader("Balanço")
    st.html(charts.balanco(
        [("Em caixa", [(x["nome"], x["valor"], "") for x in disp if not x["a_receber"]]),
         ("A receber", [(x["nome"], x["valor"], "") for x in disp if x["a_receber"] and not x.get("recebido")])],
        [("Cartão", linhas_cartao)] +
        [(g, [(x["nome"], x["valor"], "") for x in dados["contas"]
              if x["tipo"] == t and not x.get("pago")])
         for g, t in (("Contas", "conta"), ("Aplicações / investimentos", "investimento"), ("Reservas disponíveis", "reserva"))],
        r))

    sem_zoom = {"displayModeBar": False}
    st.subheader("Controle da fatura do cartão")
    prov_cartao = provisionado_cartao(dados)
    fatura_atual = cartao["fatura_atual"]
    folga_cartao = prov_cartao - fatura_atual
    if prov_cartao > 0:
        pct_cartao = fatura_atual / prov_cartao
        if folga_cartao >= 0:
            st.caption(
                f"Você ainda pode gastar **{brl(folga_cartao)}** na fatura atual "
                f"({pct_cartao:.0%} da caixinha utilizado).".replace("$", r"\$")
            )
        else:
            st.error(
                f"A fatura atual ultrapassou a Caixinha Fatura do Cartão em **{brl(-folga_cartao)}** "
                f"({pct_cartao:.0%}).".replace("$", r"\$")
            )
    else:
        st.caption("Nenhum valor provisionado em Caixinha Fatura do Cartão.")
    st.plotly_chart(charts.limite_cartao(fatura_atual, prov_cartao), config=sem_zoom, theme=None)

    orc = orcamento_fds(folga_cartao, data_hoje)
    if orc["qtd_dias"] > 0:
        if folga_cartao > 0:
            st.caption(
                f"Até **{data_br(orc['fechamento'])}** ({orc['qtd_dias']} dias de sáb/dom): "
                f"**{brl(orc['por_dia'])}/dia** (**{brl(orc['por_fds'])}/fds**).".replace("$", r"\$")
            )
        else:
            st.caption(
                f"Sem saldo disponível na caixinha para os {orc['qtd_dias']} dias de fim de semana "
                f"até **{data_br(orc['fechamento'])}**."
            )
        st.html(charts.calendario_fds(
            folga_cartao, data_hoje, orc["fechamento"], orc["dias_fds"], orc["por_dia"]
        ))

    st.subheader("Para onde vai o dinheiro")
    st.plotly_chart(charts.cascata(r), config=sem_zoom, theme=None)

    st.subheader("Maiores compromissos")
    st.caption("Contas e compromissos a pagar (sem reservas).")
    st.plotly_chart(charts.compromissos(
        [(n, v, False) for n, v, _ in linhas_cartao] +
        [(x["nome"], x["valor"], False) for x in dados["contas"]
         if x["tipo"] != "reserva" and not x.get("pago")]),
        config=sem_zoom, theme=None)

    st.subheader("Evolução do saldo")
    st.caption(f"Últimos {DIAS_EVOLUCAO} dias.")
    hist_recente = filtrar_historico(dados["historico"], dias=DIAS_EVOLUCAO, ref=data_hoje)
    if len(hist_recente) >= 2:
        # O filtro já foi aplicado acima para alinhar a validação com o gráfico exibido.
        st.plotly_chart(charts.evolucao(hist_recente, dias=None), config=sem_zoom, theme=None)
    elif len(dados["historico"]) >= 2:
        st.info(f"Não há salvamentos em dois dias diferentes nos últimos {DIAS_EVOLUCAO} dias.")
    else:
        st.info("O gráfico aparece depois de salvamentos em dois dias diferentes.")

# ---------------------------------------------------------------- atualizar valores
with aba_editar:
    st.caption(
        "Digite valores sem sinal, como aparecem no app do banco (ex.: 1.234,56). "
        "Use ↩ para restaurar o último valor salvo de um campo e toque em Salvar ao terminar."
    )
    rev = ss.rev
    campos = []  # (dicionário, chave, texto digitado, rótulo)
    chaves_edicao = [
        f"e{rev}_{ident}"
        for ident in (
            "tp", "fa", "pf",
            *(x["id"] for x in dados["ajustes"]),
            *(x["id"] for x in dados["disponibilidades"]),
            *(x["id"] for x in dados["contas"]),
        )
    ]

    def _apagar_tudo(chaves):
        for chave_widget in chaves:
            ss[chave_widget] = ""
        st.toast("Campos limpos. Toque em ↩ para restaurar um valor.", icon="🧹")

    def _restaurar(chave_widget, valor_salvo):
        ss[chave_widget] = valor_salvo

    def campo(alvo, chave, rotulo, ident, ajuda=None):
        atual = brl(alvo[chave]).replace("R$ ", "")
        chave_widget = f"e{rev}_{ident}"
        # Inicializa pelo session_state para que os callbacks limpem/restaurem sem conflito.
        if chave_widget not in ss:
            ss[chave_widget] = atual
        # wrap=False mantém o botão ↩ ao lado do campo mesmo em telas estreitas (celular).
        c_inp, c_btn = st.columns([5, 1], gap="small", vertical_alignment="bottom", wrap=False)
        texto = c_inp.text_input(rotulo, key=chave_widget, help=ajuda, placeholder="0,00")
        c_btn.form_submit_button(
            "↩",
            key=f"rst{rev}_{ident}",
            help=f"Preencher com o último valor salvo ({atual})",
            on_click=_restaurar,
            args=(chave_widget, atual),
            width="stretch",
        )
        campos.append((alvo, chave, texto, rotulo))

    # enter_to_submit=False evita que Enter acione acidentalmente "Apagar tudo" ou "↩".
    with st.form("valores", enter_to_submit=False):
        novo = copy.deepcopy(dados)
        st.form_submit_button(
            "🧹 Apagar tudo",
            key=f"clr{rev}",
            help="Limpa o texto de todos os campos (nada é salvo até você tocar em Salvar).",
            on_click=_apagar_tudo,
            args=(chaves_edicao,),
            width="stretch",
        )
        st.markdown("**Cartão (Nubank)**")
        campo(novo["cartao"], "total_pendente", "Total pendente", "tp")
        campo(novo["cartao"], "fatura_atual", f"Fatura atual · vence {data_br(venc_atual)}", "fa")
        campo(novo["cartao"], "proxima_fatura", f"Próxima fatura · vence {data_br(venc_prox)}", "pf")
        fatura_paga = st.checkbox(
            f"Fatura de {data_br(venc_base)} já foi paga (avançar vencimentos)",
            value=bool(pago_ate and venc_base.isoformat() <= str(pago_ate)),
            key=f"fp{rev}",
        )
        novo["cartao"]["fatura_paga_ate"] = venc_base.isoformat() if fatura_paga else None
        st.markdown("**Ajustes do total pendente**")
        for x in novo["ajustes"]:
            campo(x, "valor", x["nome"], x["id"], "Abatido do total pendente, como na planilha.")
        st.markdown("**Disponibilidades**")
        for x in novo["disponibilidades"]:
            campo(x, "valor", x["nome"], x["id"])
            if x.get("a_receber"):
                x["recebido"] = st.checkbox(
                    "Já recebido / zerado neste mês (volta a contar no dia 15)",
                    value=bool(x.get("recebido", False)),
                    key=f"rec{rev}_{x['id']}",
                )
        with st.expander("Contas a pagar e reservas"):
            for x in novo["contas"]:
                campo(x, "valor", x["nome"], x["id"])
                rotulo_pago = ("Paga neste mês (não desconta do saldo)" if x["tipo"] == "conta"
                               else "Já provisionada neste mês (não desconta do saldo)")
                x["pago"] = st.checkbox(
                    rotulo_pago,
                    value=bool(x.get("pago", False)),
                    key=f"p{rev}_{x['id']}",
                )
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
TIPOS_CONTA = {
    "conta": "Conta a pagar",
    "investimento": "Aplicação / investimento (não disponível)",
    "reserva": "Reserva disponível (continua com você)",
}

with aba_contas:
    grupo = st.selectbox("Grupo", list(GRUPOS), format_func=GRUPOS.get)

    def extras(x, chave):
        if grupo == "disponibilidades":
            return {"a_receber": st.checkbox("Ainda vou receber (ex.: salário)",
                                             x.get("a_receber", False), key=f"r{chave}")}
        if grupo == "contas":
            atual = x.get("tipo") if x.get("tipo") in TIPOS_CONTA else "conta"
            return {"tipo": st.selectbox("Tipo", list(TIPOS_CONTA),
                                         index=list(TIPOS_CONTA).index(atual),
                                         format_func=TIPOS_CONTA.get, key=f"t{chave}")}
        return {}

    for x in dados[grupo]:
        k = f"{ss.rev}_{x['id']}"
        if x.get("a_receber") and x.get("recebido"):
            status_pago = " · recebido"
        elif x.get("pago"):
            status_pago = " · paga" if x.get("tipo") == "conta" else " · provisionada"
        else:
            status_pago = ""
        with st.expander(f"{x['nome']} — {brl(x['valor'])}{status_pago}".replace("$", r"\$")):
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
    st.download_button("⬇️ Baixar JSON", storage.para_json(dados), f"financas_{data_hoje:%Y-%m-%d}.json",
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
