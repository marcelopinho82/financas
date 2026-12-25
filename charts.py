"""Gráficos Plotly e o balanço em HTML."""
from datetime import date, timedelta
from html import escape
from textwrap import wrap

import plotly.graph_objects as go

from finance import brl, filtrar_historico

AZUL, LARANJA, VERDE_AGUA, AMBAR = "#2a78d6", "#eb6834", "#1baa7a", "#e5a000"
TINTA, CINZA, GRADE = "#1d1d1b", "#6b6a66", "#e8e7e3"


def _layout(fig, altura):
    """Configuração visual comum: padrão numérico BR e zoom/arraste desativados (melhor no celular)."""
    fig.update_layout(
        height=altura, margin=dict(l=4, r=4, t=24, b=4), showlegend=False,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=TINTA, size=13), separators=",.", dragmode=False,
    )
    fig.update_xaxes(fixedrange=True, gridcolor=GRADE, zeroline=False, automargin=True)
    fig.update_yaxes(fixedrange=True, gridcolor=GRADE, zeroline=False, automargin=True)
    return fig


def cascata(r):
    """Do que você tem até o que sobra."""
    etapas = [
        ("Ativos", r["ativos"], AZUL),
        ("Cartão", -r["cartao"], LARANJA),
        ("Contas", -r["contas"], LARANJA),
    ]
    if r.get("investimentos"):
        etapas.append(("Aplicações", -r["investimentos"], LARANJA))
    etapas.extend([
        ("Reservas", -r["reservas"], VERDE_AGUA),
        ("Saldo", r["saldo"], AZUL if r["saldo"] >= 0 else LARANJA),
    ])
    nomes = [n for n, _, _ in etapas]
    valores = [v for _, v, _ in etapas]
    # Cada barra intermediária parte do saldo acumulado (base) com altura absoluta.
    bases, alturas, corrente = [], [], 0.0
    for i, v in enumerate(valores):
        if i in (0, len(valores) - 1):
            bases.append(min(v, 0)); alturas.append(abs(v)); corrente = v if i == 0 else corrente
        else:
            novo = corrente + v
            bases.append(min(corrente, novo)); alturas.append(abs(v)); corrente = novo
    ativos = r["ativos"]

    def fmt_cascata(i, v, curto=True):
        val = brl(v).replace("R$ ", "") if curto else brl(v)
        if ativos <= 0:
            return val
        pct = (v / ativos) if i in (0, len(valores) - 1) else (abs(v) / ativos)
        sep = "<br>" if curto else " "
        return f"{val}{sep}({pct:.0%})" if curto else f"{val} ({pct:.1%})"

    cores = [c for _, _, c in etapas]
    fig = go.Figure(go.Bar(
        x=nomes, y=alturas, base=bases, marker=dict(color=cores, cornerradius=4),
        text=[fmt_cascata(i, v, curto=True) for i, v in enumerate(valores)],
        textposition="outside",
        cliponaxis=False,
        customdata=[fmt_cascata(i, v, curto=False) for i, v in enumerate(valores)],
        hovertemplate="%{x}: %{customdata}<extra></extra>",
    ))
    fig.update_yaxes(showticklabels=False, showgrid=False)
    fig.update_xaxes(showgrid=False)
    fig.add_hline(y=0, line_color=CINZA, line_width=1)
    return _layout(fig, 340)


def limite_cartao(fatura_atual: float, provisionado: float):
    """Compara a fatura atual com o valor provisionado na Caixinha Fatura do Cartão."""
    if provisionado <= 0:
        cor = LARANJA if fatura_atual > 0 else VERDE_AGUA
    elif fatura_atual > provisionado:
        cor = LARANJA
    elif fatura_atual >= 0.8 * provisionado:
        cor = AMBAR
    else:
        cor = VERDE_AGUA

    fig = go.Figure()
    fig.add_trace(go.Bar(
        orientation="h",
        y=["Caixinha", "Fatura atual"],
        x=[provisionado, fatura_atual],
        marker=dict(color=[AZUL, cor], cornerradius=4),
        text=[brl(provisionado), brl(fatura_atual)],
        textposition="outside",
        cliponaxis=False,
        hovertemplate="%{y}: %{text}<extra></extra>",
    ))
    if provisionado > 0:
        fig.add_vline(x=provisionado, line_dash="dash", line_color=CINZA, line_width=1.5)
    maior = max(provisionado, fatura_atual, 1)
    fig.update_xaxes(range=[0, maior * 1.45], showticklabels=False, showgrid=False)
    fig.update_yaxes(showgrid=False)
    return _layout(fig, 130)


CAL_CSS = """<style>
.cal{border:1px solid #e1e0da;border-radius:12px;background:#fff;padding:10px;color:#1d1d1b;font-variant-numeric:tabular-nums}
.cal-grid{display:grid;grid-template-columns:repeat(5,minmax(24px,1fr)) repeat(2,minmax(74px,1.9fr));gap:4px}
.cal-h{font-size:.7rem;text-transform:uppercase;letter-spacing:.05em;color:#6b6a66;text-align:center;padding:2px 0 4px}
.cal-d{border-radius:8px;padding:5px 3px;text-align:center;font-size:.78rem;background:#f7f6f2;min-height:42px;display:flex;flex-direction:column;justify-content:center;align-items:center}
.cal-d.off{opacity:.35}
.cal-d.fds{background:#eaf7f2;border:1px solid #bce4d4}
.cal-d.fds.zero{background:#fdf0ea;border:1px solid #f4c5b2}
.cal-d .num{font-weight:600;line-height:1.1}
.cal-d .val{font-size:.74rem;font-weight:700;color:#127855;margin-top:2px;white-space:nowrap}
.cal-d.fds.zero .val{color:#c94d1e}
.cal-d .tag{font-size:.62rem;color:#2a78d6;font-weight:700;margin-top:1px}
</style>"""


def calendario_fds(folga: float, ref: date, fechamento: date,
                   dias_fds: list[date], por_dia: float) -> str:
    """Calendário semanal destacando quanto pode ser gasto em cada sábado e domingo até o dia 25."""
    fds_set = set(dias_fds)
    inicio = ref - timedelta(days=ref.weekday())
    fim = fechamento + timedelta(days=6 - fechamento.weekday())
    cab = "".join(f'<div class="cal-h">{d}</div>' for d in ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"))
    celulas = []
    cur = inicio
    zero_cls = " zero" if folga <= 0 else ""
    while cur <= fim:
        fora = cur < ref or cur > fechamento
        if cur in fds_set:
            cls = f"cal-d fds{zero_cls}"
            extra = f'<span class="val">{escape(brl(por_dia))}</span>'
        else:
            cls = "cal-d off" if fora else "cal-d"
            if cur == ref:
                extra = '<span class="tag">Hoje</span>'
            elif cur == fechamento:
                extra = '<span class="tag">Fecha</span>'
            else:
                extra = ""
        rotulo = f"{cur:%d/%m}" if cur in fds_set or cur in (ref, fechamento) else f"{cur.day}"
        celulas.append(f'<div class="{cls}"><span class="num">{rotulo}</span>{extra}</div>')
        cur += timedelta(days=1)
    return f'{CAL_CSS}<div class="cal"><div class="cal-grid">{cab}{"".join(celulas)}</div></div>'


def compromissos(linhas):
    """linhas = [(nome, valor, é_reserva)] — barras ordenadas."""
    linhas = sorted([x for x in linhas if x[1] > 0], key=lambda x: x[1])
    total = sum(v for _, v, _ in linhas)
    nomes = ["<br>".join(wrap(n + (" (reserva)" if res else ""), 22)) for n, _, res in linhas]
    maior = max((v for _, v, _ in linhas), default=1)
    textos = [
        f"{brl(v).replace('R$ ', '')} ({v / total:.0%})" if total > 0 else brl(v).replace("R$ ", "")
        for _, v, _ in linhas
    ]
    fig = go.Figure(go.Bar(
        orientation="h", y=nomes, x=[v for _, v, _ in linhas],
        marker=dict(color=[VERDE_AGUA if res else LARANJA for *_, res in linhas], cornerradius=4),
        text=textos, textposition="outside",
        cliponaxis=False,
        customdata=[f"{brl(v)} ({v / total:.1%})" if total > 0 else brl(v) for _, v, _ in linhas],
        hovertemplate="%{y}: %{customdata}<extra></extra>",
    ))
    # Folga à direita para que os rótulos externos não fiquem cortados.
    fig.update_xaxes(range=[0, maior * 1.7], showticklabels=False, showgrid=False)
    return _layout(fig, 60 + 44 * len(linhas))


def evolucao(historico, dias=30, ref=None):
    """Linha do saldo diário limitada aos últimos ``dias`` dias (``None`` desativa o corte)."""
    if dias is not None:
        historico = filtrar_historico(historico, dias=dias, ref=ref)
    fig = go.Figure(go.Scatter(
        x=[h["data"] for h in historico], y=[h["saldo"] for h in historico],
        mode="lines+markers", line=dict(color=AZUL, width=2), marker=dict(size=8),
        customdata=[brl(h["saldo"]) for h in historico],
        hovertemplate="%{x|%d/%m/%Y}: %{customdata}<extra></extra>",
    ))
    fig.add_hline(y=0, line_color=CINZA, line_width=1)
    fig.update_xaxes(tickformat="%d/%m", type="date")
    fig.update_yaxes(tickformat=",.0f")
    return _layout(fig, 280)


CSS = """<style>
.bal{display:grid;grid-template-columns:1fr 1fr;gap:12px;color:#1d1d1b;font-variant-numeric:tabular-nums}
@media (max-width:640px){.bal{grid-template-columns:1fr}}
.col{border:1px solid #e1e0da;border-radius:12px;background:#fff;display:flex;flex-direction:column;overflow:hidden}
.col h3{margin:0;padding:12px 14px;font-size:1rem;border-top:4px solid var(--c)}
.g{padding:6px 14px 2px;font-size:.72rem;letter-spacing:.06em;text-transform:uppercase;color:#6b6a66}
.l{display:flex;justify-content:space-between;gap:10px;padding:5px 14px;font-size:.92rem}
.l small{display:block;color:#6b6a66}
.l b{white-space:nowrap;font-weight:500}
.t{margin-top:auto;border-top:2px solid #1d1d1b;font-weight:700;padding:10px 14px}
.t b{font-weight:700}
</style>"""


def _linha(nome, valor, nota=""):
    n = f"<small>{escape(nota)}</small>" if nota else ""
    return f'<div class="l"><span>{escape(nome)}{n}</span><b>{brl(valor)}</b></div>'


def balanco(ativos, passivos, r):
    """ativos/passivos = [(grupo, [(nome, valor, nota)])]. Os dois lados fecham no mesmo total."""
    def corpo(grupos):
        h = ""
        for grupo, linhas in grupos:
            if linhas:
                h += f'<div class="g">{escape(grupo)} · {brl(sum(x[1] for x in linhas))}</div>'
                h += "".join(_linha(*x) for x in linhas)
        return h

    esq, dir_ = corpo(ativos), corpo(passivos)
    if r["saldo"] >= 0:
        dir_ += '<div class="g">Resultado</div>' + _linha("Sobra (saldo atual)", r["saldo"])
    else:
        esq += '<div class="g">Resultado</div>' + _linha("Falta para fechar", -r["saldo"])
    total = max(r["ativos"], r["passivos"])
    rodape = f'<div class="l t"><span>Total</span><b>{brl(total)}</b></div>'
    return (CSS + '<div class="bal">'
            f'<div class="col" style="--c:{AZUL}"><h3>Ativos · o que eu tenho</h3>{esq}{rodape}</div>'
            f'<div class="col" style="--c:{LARANJA}"><h3>Passivos · o que tenho a pagar</h3>{dir_}{rodape}</div>'
            "</div>")
