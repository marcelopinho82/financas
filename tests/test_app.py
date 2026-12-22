from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from finance import (brl, calcular, dados_iniciais, ler_valor, validar, vencimentos)


def planilha():
    """Valores de exemplo com o mesmo desenho da planilha."""
    d = dados_iniciais()
    d["cartao"] = dict(total_pendente=8709.23, fatura_atual=5073.66, proxima_fatura=442.61)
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
    assert r["saldo"] == 333.03


@pytest.mark.parametrize("ref,atual,prox", [
    (date(2026, 12, 22), date(2027, 1, 4), date(2027, 2, 1)),
    (date(2027, 1, 4), date(2027, 1, 4), date(2027, 2, 1)),
    (date(2027, 1, 5), date(2027, 2, 1), date(2027, 3, 1)),
    (date(2027, 4, 2), date(2027, 5, 3), date(2027, 6, 1)),
])
def test_vencimentos(ref, atual, prox):
    assert vencimentos(ref) == (atual, prox)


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
    assert at.metric[0].value == "R$ 333,03"
    next(t for t in at.text_input if t.label.startswith("Fatura atual")).set_value("5.000,00")
    next(b for b in at.button if "Salvar" in b.label and b.proto.is_form_submitter).click().run()
    assert not at.exception
    d = storage.ArquivoLocal(str(arq)).carregar()[0]
    assert d["cartao"]["fatura_atual"] == 5000 and len(d["historico"]) == 1
    # fatura menor aumenta "despesas fixas" na mesma proporção: saldo não muda
    assert calcular(d)["saldo"] == 333.03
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
