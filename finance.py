"""Regras de cálculo (iguais à planilha), vencimentos e histórico. Sem dependência de Streamlit."""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

FUSO = ZoneInfo("America/Sao_Paulo")


def hoje() -> date:
    return datetime.now(FUSO).date()


# ---------------------------------------------------------------- dinheiro
def centavos(v) -> int:
    return int(round(float(v) * 100))


def brl(v: float) -> str:
    c = centavos(v)
    s = f"{abs(c) // 100:,}".replace(",", ".") + f",{abs(c) % 100:02d}"
    return ("-" if c < 0 else "") + "R$ " + s


def ler_valor(texto: str) -> float:
    """Aceita 1.234,56 | 1234,56 | 1234.56 | R$ 1.234 | -50. Vazio = 0."""
    t = re.sub(r"[R$\s\u00a0]", "", str(texto or ""))
    if not t:
        return 0.0
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t):
        # Milhar no padrão brasileiro sem centavos (ex.: "1.234").
        t = t.replace(".", "")
    if not re.fullmatch(r"-?(\d+(\.\d*)?|\.\d+)", t):
        raise ValueError(f"valor inválido: {texto!r}")
    return round(float(t), 2)


# ---------------------------------------------------------------- calendário
def pascoa(ano: int) -> date:
    """Data da Páscoa pelo algoritmo de Meeus/Jones/Butcher (calendário gregoriano)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 19 * l) // 433
    mes = (h + l - 7 * m + 90) // 25
    return date(ano, mes, (h + l - 7 * m + 33 * mes + 19) % 32)


def feriados_bancarios(ano: int) -> set[date]:
    fixos = [(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25)]
    p = pascoa(ano)
    # Carnaval (seg e ter), Sexta-feira Santa e Corpus Christi: não há compensação bancária.
    moveis = [p + timedelta(days=n) for n in (-48, -47, -2, 60)]
    return {date(ano, m, d) for m, d in fixos} | set(moveis)


def dia_util(d: date) -> date:
    while d.weekday() >= 5 or d in feriados_bancarios(d.year):
        d += timedelta(days=1)
    return d


def _mes_seguinte(ano: int, mes: int) -> tuple[int, int]:
    return (ano + 1, 1) if mes == 12 else (ano, mes + 1)


def vencimentos(ref: date, pago_ate: str | None = None) -> tuple[date, date]:
    """(vencimento da fatura atual, vencimento da próxima fatura).

    Vence no dia 01 de cada mês, ou no próximo dia útil bancário.
    Se ``pago_ate`` cobrir o vencimento atual (YYYY-MM-DD), avança um mês.
    """
    ano, mes = ref.year, ref.month
    if dia_util(date(ano, mes, 1)) < ref:
        ano, mes = _mes_seguinte(ano, mes)
    atual = dia_util(date(ano, mes, 1))
    if pago_ate and atual.isoformat() <= str(pago_ate):
        ano, mes = _mes_seguinte(ano, mes)
        atual = dia_util(date(ano, mes, 1))
    ano, mes = _mes_seguinte(ano, mes)
    return atual, dia_util(date(ano, mes, 1))


def data_br(d: date) -> str:
    return f"{['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom'][d.weekday()]} {d:%d/%m/%Y}"


def fechamento_fatura(ref: date) -> date:
    """Data do próximo fechamento da fatura (dia 25 de cada mês)."""
    ano, mes = (ref.year, ref.month) if ref.day < 25 else _mes_seguinte(ref.year, ref.month)
    return date(ano, mes, 25)


def orcamento_fds(folga: float, ref: date | None = None) -> dict:
    """Distribui a folga da fatura pelos sábados e domingos até o próximo dia 25."""
    if ref is None:
        ref = hoje()
    fechamento = fechamento_fatura(ref)
    total_dias = (fechamento - ref).days + 1
    dias_fds = [
        d for i in range(total_dias)
        if (d := ref + timedelta(days=i)).weekday() in (5, 6)
    ]
    qtd = len(dias_fds)
    disponivel = max(0.0, folga)
    por_dia = round(disponivel / qtd, 2) if qtd > 0 else 0.0
    return {
        "fechamento": fechamento,
        "dias_fds": dias_fds,
        "qtd_dias": qtd,
        "por_dia": por_dia,
        "por_fds": round(por_dia * 2, 2),
    }


# ---------------------------------------------------------------- dados
def item(nome: str, valor: float = 0.0, **extra) -> dict:
    return {"id": uuid.uuid4().hex[:8], "nome": nome, "valor": valor, **extra}


def dados_iniciais() -> dict:
    """Estrutura da planilha com valores zerados (os reais entram pela importação do JSON)."""
    return {
        "versao": 1,
        "atualizado_em": None,
        "provisionado_mes": None,
        "reiniciado_mes": None,
        "cartao": {
            "total_pendente": 0.0,
            "fatura_atual": 0.0,
            "proxima_fatura": 0.0,
            "fatura_paga_ate": None,
            "fechado_mes": None,
        },
        "ajustes": [item("Condomínio CSB"), item("Prestação Connect Square")],
        "disponibilidades": [
            item("Próximo Salário", a_receber=True),
            item("Caixinha Fatura do Cartão", a_receber=False),
            item("Caixinha Lavanderia", a_receber=False),
            item("Caixinha Turbo NuCel", a_receber=False),
        ],
        "contas": [
            item("Outras despesas a pagar", tipo="conta"),
            item("Caixinha Connect Square", tipo="investimento"),
            item("Caixinha Lavanderia", tipo="reserva"),
            item("Caixinha NTN-B 2032", tipo="investimento"),
            item("Caixinha Fatura do Cartão", tipo="reserva"),
            item("Conta de Luz Light", tipo="conta"),
            item("Telefone Fixo", tipo="conta"),
            item("Internet", tipo="conta"),
        ],
        "historico": [],
    }


def validar(d) -> dict:
    """Confere um JSON importado; devolve cópia normalizada ou levanta ValueError."""
    try:
        def lista(nome):
            saida = []
            for x in d[nome]:
                y = {"id": str(x.get("id") or uuid.uuid4().hex[:8]),
                     "nome": str(x["nome"]), "valor": round(float(x["valor"]), 2)}
                if nome == "disponibilidades":
                    y["a_receber"] = bool(x.get("a_receber", False))
                    if y["a_receber"]:
                        y["recebido"] = bool(x.get("recebido", False))
                if nome == "contas":
                    t = x.get("tipo")
                    y["tipo"] = t if t in ("reserva", "investimento") else "conta"
                    y["pago"] = bool(x.get("pago", False))
                saida.append(y)
            if len({y["id"] for y in saida}) != len(saida):
                raise ValueError(f"ids repetidos em {nome}")
            return saida

        cartao = {k: round(float(d["cartao"][k]), 2)
                  for k in ("total_pendente", "fatura_atual", "proxima_fatura")}
        if d["cartao"].get("fatura_paga_ate"):
            cartao["fatura_paga_ate"] = str(d["cartao"]["fatura_paga_ate"])
        if d["cartao"].get("fechado_mes"):
            cartao["fechado_mes"] = str(d["cartao"]["fechado_mes"])
        return {
            "versao": 1,
            "atualizado_em": d.get("atualizado_em"),
            "provisionado_mes": d.get("provisionado_mes"),
            "reiniciado_mes": d.get("reiniciado_mes"),
            "cartao": cartao,
            "ajustes": lista("ajustes"),
            "disponibilidades": lista("disponibilidades"),
            "contas": lista("contas"),
            "historico": [
                {"data": str(h["data"]), **{k: float(h[k]) for k in ("ativos", "passivos", "saldo")}}
                for h in d.get("historico", [])
            ],
        }
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"JSON fora do formato esperado ({e})") from e


# ---------------------------------------------------------------- cálculo
def calcular(d: dict) -> dict:
    """Mesmas fórmulas da planilha, em centavos para não haver erro de arredondamento.

    No JSON os valores do cartão e das contas são positivos quando há algo a pagar;
    na planilha aparecem com sinal negativo.
    """
    c = d["cartao"]
    pendente = centavos(c["total_pendente"])
    fatura = centavos(c["fatura_atual"])
    proxima = centavos(c["proxima_fatura"])
    ajustes = sum(centavos(x["valor"]) for x in d["ajustes"])

    fixas = max(0, pendente - ajustes)                     # B16 = max(0, total pendente − ajustes)
    total_b5 = -fixas                                     # B5 = -B16

    disp = d["disponibilidades"]
    a_receber = sum(centavos(x["valor"]) for x in disp
                    if x["a_receber"] and not x.get("recebido"))
    em_caixa = sum(centavos(x["valor"]) for x in disp if not x["a_receber"])
    contas = sum(centavos(x["valor"]) for x in d["contas"]
                 if x["tipo"] == "conta" and not x.get("pago"))
    contas_pagas = sum(centavos(x["valor"]) for x in d["contas"]
                       if x["tipo"] == "conta" and x.get("pago"))
    reservas = sum(centavos(x["valor"]) for x in d["contas"]
                   if x["tipo"] == "reserva" and not x.get("pago"))
    investimentos = sum(centavos(x["valor"]) for x in d["contas"]
                        if x["tipo"] == "investimento" and not x.get("pago"))

    ativos = a_receber + em_caixa
    cartao = fatura + fixas
    passivos = cartao + contas + reservas + investimentos
    saldo = ativos - passivos                             # B25 = SOMA(B8:B24)

    r = dict(total_b5=total_b5, despesas_fixas=fixas, ajustes=ajustes, a_receber=a_receber,
             em_caixa=em_caixa, ativos=ativos, cartao=cartao, contas=contas,
             contas_pagas=contas_pagas, reservas=reservas, investimentos=investimentos,
             passivos=passivos, saldo=saldo)
    return {k: v / 100 for k, v in r.items()}


def provisionado_cartao(d: dict) -> float:
    """Valor total provisionado para a Caixinha Fatura do Cartão (em caixa + a provisionar)."""
    chave = "fatura do cartão"
    em_caixa = sum(
        centavos(x["valor"]) for x in d["disponibilidades"]
        if chave in x["nome"].strip().lower()
    )
    a_provisionar = sum(
        centavos(x["valor"]) for x in d["contas"]
        if chave in x["nome"].strip().lower() and not x.get("pago")
    )
    return (em_caixa + a_provisionar) / 100


def aplicar_provisionamento_mensal(d: dict, ref: date | None = None) -> bool:
    """A partir do dia 01 de cada mês, move reservas líquidas para o ativo (em caixa)
    e marca as caixinhas como provisionadas para não descontarem mais do saldo.

    Retorna True se houve alteração em ``d``.
    """
    if ref is None:
        ref = hoje()
    mes_atual = f"{ref.year:04d}-{ref.month:02d}"
    anterior = d.get("provisionado_mes")
    if not anterior:
        d["provisionado_mes"] = mes_atual
        return True
    if mes_atual <= str(anterior):
        return False

    disp_por_nome = {
        x["nome"].strip().lower(): x
        for x in d["disponibilidades"]
        if not x.get("a_receber")
    }
    for x in d["contas"]:
        if x.get("pago"):
            continue
        if x["tipo"] == "reserva" and centavos(x["valor"]) > 0:
            alvo = disp_por_nome.get(x["nome"].strip().lower())
            if alvo is not None:
                alvo["valor"] = round((centavos(alvo["valor"]) + centavos(x["valor"])) / 100, 2)
        if x["tipo"] in ("reserva", "investimento"):
            x["pago"] = True

    for x in d["disponibilidades"]:
        if x.get("a_receber"):
            x["recebido"] = True
    d["cartao"]["total_pendente"] = 0.0
    d["provisionado_mes"] = mes_atual
    return True


def reiniciar_pagamentos_mensal(d: dict, ref: date | None = None) -> bool:
    """A partir do dia 15 de cada mês, desmarca contas e caixinhas pagas/provisionadas
    para que voltem a ser computadas no próximo ciclo.

    Retorna True se houve alteração em ``d``.
    """
    if ref is None:
        ref = hoje()
    mes_atual = f"{ref.year:04d}-{ref.month:02d}"
    anterior = d.get("reiniciado_mes")
    if not anterior:
        if ref.day < 15:
            ano, mes = (ref.year - 1, 12) if ref.month == 1 else (ref.year, ref.month - 1)
            d["reiniciado_mes"] = f"{ano:04d}-{mes:02d}"
        else:
            d["reiniciado_mes"] = mes_atual
        return True
    if ref.day < 15 or mes_atual <= str(anterior):
        return False

    for x in d["contas"]:
        x["pago"] = False
    for x in d["disponibilidades"]:
        if x.get("a_receber"):
            x["recebido"] = False
    d["reiniciado_mes"] = mes_atual
    return True


def fechar_fatura_mensal(d: dict, ref: date | None = None) -> bool:
    """Após o dia 25 de cada mês, promove ``proxima_fatura`` para ``fatura_atual``
    e zera ``proxima_fatura`` para o novo ciclo.

    Retorna True se houve alteração em ``d``.
    """
    if ref is None:
        ref = hoje()
    mes_atual = f"{ref.year:04d}-{ref.month:02d}"
    cartao = d["cartao"]
    anterior = cartao.get("fechado_mes")
    if not anterior:
        if ref.day <= 25:
            ano, mes = (ref.year - 1, 12) if ref.month == 1 else (ref.year, ref.month - 1)
            cartao["fechado_mes"] = f"{ano:04d}-{mes:02d}"
        else:
            cartao["fechado_mes"] = mes_atual
        return True
    if ref.day <= 25 or mes_atual <= str(anterior):
        return False

    if centavos(cartao["proxima_fatura"]) > 0:
        cartao["fatura_atual"] = cartao["proxima_fatura"]
        cartao["proxima_fatura"] = 0.0
    cartao["fechado_mes"] = mes_atual
    return True


def registrar_historico(d: dict, ref: date) -> None:
    """Registra um retrato por dia (o último salvamento do dia prevalece, até 730 dias)."""
    r = calcular(d)
    h = [x for x in d["historico"] if x["data"] != ref.isoformat()]
    h.append({"data": ref.isoformat(), **{k: r[k] for k in ("ativos", "passivos", "saldo")}})
    d["historico"] = sorted(h, key=lambda x: x["data"])[-730:]


def filtrar_historico(historico: list[dict], dias: int = 30, ref: date | None = None) -> list[dict]:
    """Filtra o histórico para manter apenas os últimos ``dias`` dias (incluindo ``ref``)."""
    if dias < 1:
        return []
    if ref is None:
        ref = hoje()
    # Datas estão em ISO-8601 (YYYY-MM-DD), então a comparação textual preserva a ordem.
    limite = (ref - timedelta(days=dias - 1)).isoformat()
    return [h for h in historico if h["data"] >= limite]
