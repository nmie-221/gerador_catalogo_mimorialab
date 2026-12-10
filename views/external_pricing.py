"""Precificação de projetos externos: só cálculo, nada é salvo.

Usa as matérias-primas, o valor da hora, os perfis de impressão e as taxas das
plataformas já cadastrados como ponto de partida, mas todos os valores podem
ser alterados na própria tela. Os campos ficam em session state com o prefixo
`ext_` até a pessoa clicar em "Limpar cálculo".
"""
from uuid import uuid4

import pandas as pd
import streamlit as st

from repositories import production as repo
from services import dynamodb as store
from utils.external_quote import calculate
from views.production import money

FK = "ext"
MANUAL = "__manual__"
DIRECT = "Venda direta (sem plataforma)"


def _k(name):
    return f"{FK}_{name}"


def _add(group, **values):
    rid = uuid4().hex[:8]
    st.session_state[_k(group)] = [*st.session_state.get(_k(group), []), rid]
    for name, value in values.items():
        st.session_state[f"{FK}_{name}_{rid}"] = value


def _remove(group, rid):
    st.session_state[_k(group)] = [r for r in st.session_state[_k(group)] if r != rid]


def _reset():
    for key in [k for k in st.session_state if str(k).startswith(FK + "_")]:
        del st.session_state[key]


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _settings():
    """Registered settings and materials; the calculator still works without them."""
    try:
        config, items = repo.settings(), repo.materials()
    except store.StorageError as exc:
        st.info("Não foi possível carregar os cadastros de custos. Informe os valores manualmente. " + str(exc))
        return dict(hour_mode="direct", hourly=0, monthly=0, hours=1, prints=[], marketplace_defaults=[]), []
    return config, items


def _start(config):
    ss = st.session_state
    try:
        hourly = float(repo.hourly(config))
    except ValueError:
        hourly = 0.0
    ss.update({_k("name"): "", _k("quantity"): 1, _k("hourly"): hourly, _k("minutes"): 0.0, _k("project_hours"): 0.0,
               _k("print_id"): "", _k("sides"): 0, _k("channel"): DIRECT, _k("commission"): 0.0, _k("tax"): 0.0,
               _k("fixed"): 0.0, _k("freight"): 0.0, _k("margin"): 30.0, _k("price"): "",
               _k("materials"): [], _k("extras"): [], _k("project"): [], _k("ready"): True})


def _apply_channel(platforms):
    ss = st.session_state
    p = platforms.get(ss[_k("channel")], {})
    ss[_k("commission")] = _float(p.get("commission"))
    ss[_k("fixed")] = _float(p.get("fixed"))
    ss[_k("freight")] = _float(p.get("freight"))


def _materials(items):
    ss = st.session_state
    known = {m["SK"]: m for m in items if m["active"]}
    options = [*known, MANUAL]
    st.markdown("**Matérias-primas por unidade**")
    st.caption("Escolha do estoque cadastrado ou digite um item que não está no estoque. Nada é baixado do estoque.")
    lines = []
    for rid in ss[_k("materials")]:
        mat_key = f"{FK}_mat_{rid}"
        if ss.get(mat_key) not in options:
            ss[mat_key] = None
        c1, c2, c3, c4 = st.columns([3, 1.3, 1.3, .6], vertical_alignment="bottom")
        mid = c1.selectbox("Matéria-prima", options, key=mat_key, index=None, placeholder="Selecione",
                           format_func=lambda i: "Outro item (digitar nome e preço)" if i == MANUAL
                           else f"{known[i]['name']} · {known[i]['brand']} ({known[i]['unit']})")
        if mid == MANUAL:
            c2.number_input("Preço por unidade de uso (R$)", min_value=0.0, step=.01, format="%.4f", key=f"{FK}_mprice_{rid}")
            price = ss[f"{FK}_mprice_{rid}"]
        else:
            price = repo.unit_cost(known[mid]) if mid else 0
            c2.caption(f"{money(price)} por {known[mid]['unit']}" if mid else "")
        c3.number_input("Consumo por unidade", min_value=0.0, format="%g", key=f"{FK}_mqty_{rid}")
        c4.button("✕", key=f"{FK}_rm_mat_{rid}", help="Remover", on_click=_remove, args=("materials", rid))
        if mid == MANUAL:
            st.text_input("Nome do item", key=f"{FK}_mname_{rid}", placeholder="Ex.: papel perolado do cliente")
        if mid:
            lines.append(dict(price=price, quantity=ss[f"{FK}_mqty_{rid}"]))
    st.button("＋ Adicionar matéria-prima", key=_k("add_mat"), on_click=_add, args=("materials",),
              kwargs=dict(mat=None, mqty=1.0, mprice=0.0, mname=""))
    return lines


def _money_lines(group, label, help_text, button):
    ss = st.session_state
    st.markdown(f"**{label}**")
    st.caption(help_text)
    lines = []
    for rid in ss[_k(group)]:
        c1, c2, c3 = st.columns([3, 1.6, .6], vertical_alignment="bottom")
        c1.text_input("Descrição", key=f"{FK}_{group}_name_{rid}")
        c2.number_input("Valor (R$)", min_value=0.0, format="%.2f", key=f"{FK}_{group}_value_{rid}")
        c3.button("✕", key=f"{FK}_rm_{group}_{rid}", help="Remover", on_click=_remove, args=(group, rid))
        lines.append(dict(price=ss[f"{FK}_{group}_value_{rid}"], quantity=1))
    st.button(button, key=_k(f"add_{group}"), on_click=_add, args=(group,),
              kwargs={f"{group}_name": "", f"{group}_value": 0.0})
    return lines


def _row(label, value, note=""):
    return {"Item": label, "Valor": money(value), "Observação": note}


def _results(result, name):
    n = int(result["quantity"])
    unit, project, suggested = result["unit"], result["project"], result["suggested"]

    with st.container(border=True, key="card_ext_cost"):
        st.subheader("Custo do projeto")
        cols = st.columns(4)
        cols[0].metric("Custo por unidade", money(result["unit_cost"]))
        cols[1].metric("Custos do projeto", money(project["labor"] + project["other"]))
        cols[2].metric("Custo de produção", money(result["production"]))
        cols[3].metric("Tarifa fixa + frete", money(result["fixed_fee"] + result["freight"]))

    with st.container(border=True, key="card_ext_price"):
        st.subheader("Preço sugerido")
        cols = st.columns(4)
        cols[0].metric("Por unidade", money(result["suggested_unit"]))
        cols[1].metric(f"Total ({n} un.)", money(suggested["total"]))
        cols[2].metric("Lucro", money(suggested["profit"]))
        cols[3].metric("Margem", f"{float(suggested['margin']):.1f}%")
        st.caption(f"Preço mínimo para não ter prejuízo: {money(result['minimum_unit'])} por unidade "
                   f"({money(result['minimum_unit'] * n)} no total). O preço é arredondado para cima no centavo.")
        rows = [
            _row("Matérias-primas", unit["materials"] * n, f"{money(unit['materials'])} × {n}"),
            _row("Mão de obra de produção", unit["labor"] * n, f"{money(unit['labor'])} × {n}"),
            _row("Impressão", unit["printing"] * n, f"{money(unit['printing'])} × {n}"),
            _row("Outros custos por unidade", unit["other"] * n, f"{money(unit['other'])} × {n}"),
            _row("Horas de criação do projeto", project["labor"], "uma vez no projeto"),
            _row("Custos do projeto", project["other"], "uma vez no projeto"),
            _row("Comissão da plataforma", suggested["commission"], "% sobre o preço"),
            _row("Impostos", suggested["tax"], "% sobre o preço"),
            _row("Tarifa fixa", result["fixed_fee"], "por pedido"),
            _row("Frete", result["freight"], "por pedido"),
            _row("Lucro", suggested["profit"], f"{float(suggested['margin']):.1f}% do preço"),
            _row("Preço total", suggested["total"], ""),
        ]
        st.dataframe(pd.DataFrame([r for r in rows if r["Valor"] != money(0) or r["Item"] in ("Lucro", "Preço total")]),
                     hide_index=True, width="stretch")

    with st.container(border=True, key="card_ext_check"):
        st.subheader("Conferir um preço")
        st.text_input("Preço que pretende cobrar por unidade (R$)", key=_k("price"), placeholder="Ex.: 12,90",
                      help="Aceita 12,90 ou 12.90. Deixe em branco para ver só o preço sugerido.")
        chosen = result["chosen"]
        if chosen:
            cols = st.columns(3)
            cols[0].metric(f"Total ({n} un.)", money(chosen["total"]))
            cols[1].metric("Lucro", money(chosen["profit"]))
            cols[2].metric("Margem", f"{float(chosen['margin']):.1f}%")
            if chosen["profit"] < 0:
                st.error("Neste preço o projeto dá prejuízo.")
            elif result["chosen_unit"] < result["suggested_unit"]:
                st.warning("Abaixo do preço sugerido para a margem desejada.")

    unit_price = result["chosen_unit"] or result["suggested_unit"]
    summary = "\n".join(filter(None, [
        f"Orçamento — {name}" if name.strip() else "Orçamento",
        f"Quantidade: {n} unidade(s)",
        f"Valor por unidade: {money(unit_price)}",
        f"Valor total: {money(unit_price * n)}",
    ]))
    with st.expander("📋 Texto do orçamento para enviar ao cliente"):
        st.code(summary, language=None)
        st.caption("Use o ícone de copiar no canto do quadro.")


def external_pricing_page():
    st.caption("ORÇAMENTOS")
    st.title("Precificação de projetos externos")
    st.caption("Calcule o preço de um projeto sob medida sem cadastrar produto. Nada desta tela é salvo.")
    config, items = _settings()
    if not st.session_state.get(_k("ready")):
        _start(config)
    ss = st.session_state

    with st.container(border=True, key="card_ext_project"):
        st.subheader("Projeto")
        c1, c2 = st.columns([3, 1])
        c1.text_input("Nome do projeto ou cliente (opcional)", key=_k("name"))
        c2.number_input("Quantidade de unidades", min_value=1, step=1, key=_k("quantity"))

    with st.container(border=True, key="card_ext_unit"):
        st.subheader("Custos por unidade")
        materials = _materials(items)
        st.markdown("**Mão de obra e impressão**")
        c1, c2, c3, c4 = st.columns(4)
        c1.number_input("Valor da hora (R$)", min_value=0.0, format="%.2f", key=_k("hourly"),
                        help="Começa com o valor de Custos de produção. Alterar aqui vale só para este cálculo.")
        c2.number_input("Tempo por unidade (min)", min_value=0.0, key=_k("minutes"))
        profiles = {"": "Sem impressão", **{p["id"]: p["name"] for p in config["prints"]}}
        if ss.get(_k("print_id")) not in profiles:
            ss[_k("print_id")] = ""
        c3.selectbox("Perfil de impressão", list(profiles), format_func=profiles.get, key=_k("print_id"))
        c4.number_input("Lados impressos por unidade", min_value=0, step=1, key=_k("sides"))
        profile = next((p for p in config["prints"] if p["id"] == ss[_k("print_id")]), None)
        print_rate = repo.print_rate(profile) if profile else 0
        if profile:
            st.caption(f"Custo por lado impresso: {money(print_rate)}")
        extras = _money_lines("extras", "Outros custos por unidade", "Ex.: embalagem, fita, etiqueta, tag personalizada.",
                              "＋ Adicionar custo por unidade")

    with st.container(border=True, key="card_ext_once"):
        st.subheader("Custos do projeto (uma vez)")
        st.number_input("Horas de criação, arte e ajustes", min_value=0.0, step=.5, key=_k("project_hours"),
                        help="Tempo gasto no projeto como um todo, cobrado pelo valor da hora.")
        project = _money_lines("project", "Outros custos do projeto",
                               "Ex.: arte terceirizada, prova de impressão, faca de corte, deslocamento.",
                               "＋ Adicionar custo do projeto")

    with st.container(border=True, key="card_ext_sale"):
        st.subheader("Venda")
        platforms = {p["name"]: p for p in config.get("marketplace_defaults", [])}
        if ss.get(_k("channel")) not in [DIRECT, *platforms]:
            ss[_k("channel")] = DIRECT
        st.selectbox("Canal de venda", [DIRECT, *platforms], key=_k("channel"), on_change=_apply_channel, args=(platforms,),
                     help="As plataformas trazem as taxas de Custos de produção › Taxas das plataformas.")
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.number_input("Comissão (%)", min_value=0.0, max_value=99.99, key=_k("commission"))
        c2.number_input("Impostos (%)", min_value=0.0, max_value=99.99, key=_k("tax"),
                        help="Percentual sobre o preço, se houver (ex.: Simples Nacional, taxa da maquininha).")
        c3.number_input("Tarifa fixa (R$)", min_value=0.0, key=_k("fixed"), help="Cobrada uma vez no pedido.")
        c4.number_input("Frete (R$)", min_value=0.0, key=_k("freight"), help="Valor que você paga pelo envio do pedido.")
        c5.number_input("Margem desejada (%)", min_value=0.0, max_value=99.0, key=_k("margin"),
                        help="Percentual de lucro sobre o preço de venda.")

    inputs = dict(
        materials=materials, unit_extras=extras, hourly=ss[_k("hourly")], minutes=ss[_k("minutes")],
        print_rate=print_rate, sides=ss[_k("sides")], project_hours=ss[_k("project_hours")], project_extras=project,
        commission=ss[_k("commission")], tax=ss[_k("tax")], fixed_fee=ss[_k("fixed")], freight=ss[_k("freight")],
        margin=ss[_k("margin")],
    )
    try:
        result = calculate(ss[_k("quantity")], **inputs)
    except ValueError as exc:
        st.error(str(exc))
    else:
        price_text = str(ss.get(_k("price")) or "").strip()
        if price_text:
            try:
                result = calculate(ss[_k("quantity")], unit_price=price_text, **inputs)
            except ValueError as exc:
                # Keep the suggested price visible when only the typed price is invalid.
                st.error(str(exc))
        _results(result, ss[_k("name")])
    st.button("🧹 Limpar cálculo", key=_k("clear"), on_click=_reset)
