from datetime import date, timedelta

import pytest
from streamlit.testing.v1 import AppTest

import charts
from finance import (aplicar_provisionamento_mensal, brl, calcular,
                     dados_iniciais, fechar_fatura_mensal, fechamento_fatura,
                     filtrar_historico, hoje, ler_valor, orcamento_fds,
                     provisionado_cartao, reiniciar_pagamentos_mensal,
                     validar, vencimentos)


def planilha():
    """Valores de exemplo com o mesmo desenho da planilha."""
    d = dados_iniciais()
    d["cartao"] = dict(total_pendente=3635.57, fatura_atual=5073.66, proxima_fatura=442.61)
    for x, v in zip(d["ajustes"], [1177.78, 510]):
        x["valor"] = v
    for x, v in zip(d["disponibilidades"], [10246.30, 0, 0, 5625.45]):
        x["valor"] = v
    for x, v in zip(d["contas"], [1730, 1059.5, 216, 1500, 3000, 385.37, 23.99, 159.8]):
        x["valor"] = v
    return d


def test_igual_a_planilha():
    r = calcular(planilha())
    assert r["total_b5"] == -1947.79
    assert r["saldo"] == 775.64
    assert r["reservas"] == 3216.0
    assert r["investimentos"] == 2559.5


def test_conta_paga_nao_desconta_do_saldo():
    d = planilha()
    # Marca Telefone Fixo (23,99) e Internet (159,80) como pagos
    for x in d["contas"]:
        if x["nome"] in ("Telefone Fixo", "Internet"):
            x["pago"] = True
    r = calcular(d)
    assert r["contas_pagas"] == 183.79
    assert r["saldo"] == round(775.64 + 183.79, 2)
    validado = validar(d)
    assert any(x.get("pago") for x in validado["contas"])


def test_provisionamento_mensal_dia_01():
    d = planilha()
    # Em dezembro/2026 inicializa sem transferir ainda.
    assert aplicar_provisionamento_mensal(d, date(2026, 12, 25)) is True
    assert d["provisionado_mes"] == "2026-12"
    assert calcular(d)["reservas"] == 3216.0

    # A partir de 01/01/2027, Lavanderia (216) e Fatura do Cartão (3000) vão para o ativo (em caixa)
    # e todas as caixinhas deixam de descontar do saldo.
    assert aplicar_provisionamento_mensal(d, date(2027, 1, 1)) is True
    assert d["provisionado_mes"] == "2027-01"
    disp = {x["nome"]: x["valor"] for x in d["disponibilidades"]}
    assert disp["Caixinha Lavanderia"] == 216.0
    assert disp["Caixinha Fatura do Cartão"] == 3000.0
    r = calcular(d)
    assert d["cartao"]["total_pendente"] == 0.0
    assert r["despesas_fixas"] == 0.0
    assert r["a_receber"] == 0.0
    assert r["reservas"] == 0.0
    assert r["investimentos"] == 0.0
    # Não duplica ao rodar novamente no mesmo mês.
    assert aplicar_provisionamento_mensal(d, date(2027, 1, 2)) is False

    # Inicializa reiniciado_mes em 02/01 (< dia 15 -> registra mês anterior "2026-12").
    assert reiniciar_pagamentos_mensal(d, date(2027, 1, 2)) is True
    assert d["reiniciado_mes"] == "2026-12"
    # Antes do dia 15, mantém tudo marcado como pago/provisionado.
    assert reiniciar_pagamentos_mensal(d, date(2027, 1, 14)) is False
    assert all(x["pago"] for x in d["contas"] if x["tipo"] in ("reserva", "investimento"))

    # No dia 15, desmarca tudo para o próximo ciclo (inclusive Próximo Salário volta a contar).
    assert reiniciar_pagamentos_mensal(d, date(2027, 1, 15)) is True
    assert d["reiniciado_mes"] == "2027-01"
    assert not any(x.get("pago") for x in d["contas"])
    assert calcular(d)["a_receber"] == 10246.30
    # Não desmarca de novo no mesmo mês se o usuário marcar algo após o dia 15.
    assert reiniciar_pagamentos_mensal(d, date(2027, 1, 20)) is False


def test_limite_cartao_e_provisionado():
    d = planilha()
    assert provisionado_cartao(d) == 3000.0
    # Após virada do dia 01, o valor vai para o ativo (em caixa) e continua sendo 3000.0.
    aplicar_provisionamento_mensal(d, date(2026, 12, 25))
    aplicar_provisionamento_mensal(d, date(2027, 1, 1))
    assert provisionado_cartao(d) == 3000.0
    fig = charts.limite_cartao(2100.0, 3000.0)
    assert list(fig.data[0].x) == [3000.0, 2100.0]


def test_fechar_fatura_apos_dia_25():
    d = planilha()
    assert fechar_fatura_mensal(d, date(2026, 12, 25)) is True
    assert d["cartao"]["fechado_mes"] == "2026-11"
    assert d["cartao"]["fatura_atual"] == 5073.66
    # Depois do dia 25, próxima fatura vira fatura atual e próxima zera.
    assert fechar_fatura_mensal(d, date(2026, 12, 26)) is True
    assert d["cartao"]["fechado_mes"] == "2026-12"
    assert d["cartao"]["fatura_atual"] == 442.61
    assert d["cartao"]["proxima_fatura"] == 0.0
    # Não repete no mesmo mês.
    assert fechar_fatura_mensal(d, date(2026, 12, 27)) is False


def test_compromissos_percentual():
    fig = charts.compromissos([("Luz", 250.0, False), ("Cartão", 750.0, False)])
    assert list(fig.data[0].text) == ["250,00 (25%)", "750,00 (75%)"]


def test_cascata_percentual():
    r = calcular(planilha())
    fig = charts.cascata(r)
    assert "(100%)" in fig.data[0].text[0]
    assert all("%)" in t for t in fig.data[0].text)


def test_orcamento_fds_ate_dia_25():
    assert fechamento_fatura(date(2026, 12, 25)) == date(2027, 1, 25)
    assert fechamento_fatura(date(2027, 1, 10)) == date(2027, 1, 25)
    orc = orcamento_fds(2816.21, date(2026, 12, 25))
    assert orc["qtd_dias"] == 10
    assert orc["por_dia"] == 281.62
    assert orc["por_fds"] == 563.24
    html = charts.calendario_fds(2816.21, date(2026, 12, 25), orc["fechamento"], orc["dias_fds"], orc["por_dia"])
    assert "26/12" in html and "R$ 281,62" in html


@pytest.mark.parametrize("ref,atual,prox", [
    (date(2026, 12, 22), date(2027, 1, 4), date(2027, 2, 1)),
    (date(2027, 1, 4), date(2027, 1, 4), date(2027, 2, 1)),
    (date(2027, 1, 5), date(2027, 2, 1), date(2027, 3, 1)),
    (date(2027, 4, 2), date(2027, 5, 3), date(2027, 6, 1)),
])
def test_vencimentos(ref, atual, prox):
    assert vencimentos(ref) == (atual, prox)


def test_vencimentos_fatura_ja_paga():
    # Em 25/12/2026, o vencimento base é 04/01/2027; se já foi paga, avança para fev e mar.
    assert vencimentos(date(2026, 12, 25), "2027-01-04") == (date(2027, 2, 1), date(2027, 3, 1))
    # Após passar 04/01/2027, o registro antigo expira automaticamente.
    assert vencimentos(date(2027, 1, 5), "2027-01-04") == (date(2027, 2, 1), date(2027, 3, 1))


def test_valores():
    assert ler_valor("R$ 8.709,23") == 8709.23
    assert ler_valor("1.234") == 1234
    assert ler_valor("1234.5") == 1234.5
    assert ler_valor("") == 0
    assert brl(-1947.79) == "-R$ 1.947,79"
    for ruim in ("abc", "nan", "1,2,3"):
        with pytest.raises(ValueError):
            ler_valor(ruim)
    with pytest.raises(ValueError):
        validar({"cartao": {}})


def test_fluxo_no_app(tmp_path, monkeypatch):
    arq = tmp_path / "d.json"
    monkeypatch.setenv("DADOS_PATH", str(arq))
    import storage
    storage.ArquivoLocal(str(arq)).salvar(planilha(), None)
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    assert at.metric[0].value == "R$ 775,64"
    assert at.metric[1].value == "R$ 3.991,64"
    next(t for t in at.text_input if t.label.startswith("Fatura atual")).set_value("5.000,00")
    next(b for b in at.button if "Salvar" in b.label and b.proto.is_form_submitter).click().run()
    assert not at.exception
    d = storage.ArquivoLocal(str(arq)).carregar()[0]
    assert d["cartao"]["fatura_atual"] == 5000 and len(d["historico"]) == 1
    # fatura menor aumenta o saldo na mesma proporção (despesas fixas não depende da fatura atual)
    assert calcular(d)["saldo"] == 849.30
    next(t for t in at.text_input if t.label == "Nome do novo item").set_value("Gás")
    next(b for b in at.button if "Adicionar" in b.label).click().run()
    assert not at.exception
    assert storage.ArquivoLocal(str(arq)).carregar()[0]["disponibilidades"][-1]["nome"] == "Gás"


def test_senha_obrigatoria_no_render(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    at = AppTest.from_file("../app.py").run()
    assert at.error and not at.metric


@pytest.mark.parametrize("valor", [
    "dono/dados", "dono/dados.git", "https://github.com/dono/dados.git",
    "git@github.com:dono/dados.git", " https://github.com/dono/dados/ ",
])
def test_nome_repo(valor):
    from storage import nome_repo
    assert nome_repo(valor) == "dono/dados"


def test_filtrar_historico_30_dias():
    ref = date(2026, 12, 24)
    hist = [
        {"data": (ref - timedelta(days=30)).isoformat(), "ativos": 100, "passivos": 50, "saldo": 50},
        {"data": (ref - timedelta(days=29)).isoformat(), "ativos": 110, "passivos": 50, "saldo": 60},
        {"data": (ref - timedelta(days=5)).isoformat(), "ativos": 120, "passivos": 50, "saldo": 70},
        {"data": ref.isoformat(), "ativos": 130, "passivos": 50, "saldo": 80},
    ]
    filtrado = filtrar_historico(hist, dias=30, ref=ref)
    assert [h["data"] for h in filtrado] == [
        (ref - timedelta(days=29)).isoformat(),
        (ref - timedelta(days=5)).isoformat(),
        ref.isoformat(),
    ]
    fig = charts.evolucao(hist, ref=ref)
    assert list(fig.data[0].x) == [h["data"] for h in filtrado]


def test_apagar_tudo_e_restaurar_campo(tmp_path, monkeypatch):
    arq = tmp_path / "d.json"
    monkeypatch.setenv("DADOS_PATH", str(arq))
    import storage
    exemplo = planilha()
    storage.ArquivoLocal(str(arq)).salvar(exemplo, None)

    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception

    next(b for b in at.button if "Apagar tudo" in b.label).click().run()
    assert not at.exception
    fatura_input = next(t for t in at.text_input if t.label.startswith("Fatura atual"))
    proxima_input = next(t for t in at.text_input if t.label.startswith("Próxima fatura"))
    assert fatura_input.value == ""
    assert proxima_input.value == ""
    # Limpar campos não deve alterar o arquivo salvo.
    assert storage.ArquivoLocal(str(arq)).carregar()[0]["cartao"]["fatura_atual"] == 5073.66

    # Restaura apenas o campo "Fatura atual".
    next(b for b in at.button if b.key and b.key.endswith("_fa")).click().run()
    assert not at.exception
    fatura_input = next(t for t in at.text_input if t.label.startswith("Fatura atual"))
    proxima_input = next(t for t in at.text_input if t.label.startswith("Próxima fatura"))
    assert fatura_input.value == "5.073,66"
    assert proxima_input.value == ""

    # Salva: campo restaurado mantém valor e campo vazio vira 0.
    next(b for b in at.button if "Salvar" in b.label and b.proto.is_form_submitter).click().run()
    assert not at.exception
    salvo = storage.ArquivoLocal(str(arq)).carregar()[0]
    assert salvo["cartao"]["fatura_atual"] == 5073.66
    assert salvo["cartao"]["proxima_fatura"] == 0.0


def test_evolucao_sem_dados_recentes(tmp_path, monkeypatch):
    arq = tmp_path / "d.json"
    monkeypatch.setenv("DADOS_PATH", str(arq))
    import storage
    d = planilha()
    ref = hoje()
    d["historico"] = [
        {"data": (ref - timedelta(days=45)).isoformat(), "ativos": 100, "passivos": 50, "saldo": 50},
        {"data": (ref - timedelta(days=40)).isoformat(), "ativos": 120, "passivos": 50, "saldo": 70},
    ]
    storage.ArquivoLocal(str(arq)).salvar(d, None)

    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    assert any("últimos 30 dias" in info.value for info in at.info)
