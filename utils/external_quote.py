"""Price an external (one-off) project without saving anything.

Costs are split in two groups:
- per unit: materials, labor minutes, printed sides and other unit costs,
  multiplied by the quantity of the project;
- per project: creation hours (design, tests, meetings) and fixed costs such
  as artwork or delivery, counted once.

Sale costs (commission and taxes, as % of the price, plus a fixed fee and
freight per order) are added on top. The suggested price follows the same rule
as `utils.pricing.quote`: margin is a percentage of the selling price.
"""
from decimal import Decimal, ROUND_CEILING

from utils.pricing import decimal

CENT = Decimal(".01")


def _sum_lines(lines, label):
    total = Decimal(0)
    for line in lines or []:
        total += decimal(line.get("price", 0), f"{label}: preço") * decimal(line.get("quantity", 0), f"{label}: quantidade")
    return total


def _ceil(value):
    return value.quantize(CENT, rounding=ROUND_CEILING)


def _evaluate(total_price, base, commission, tax):
    fee = total_price * commission / 100
    taxes = total_price * tax / 100
    profit = total_price - base - fee - taxes
    return dict(total=total_price, commission=fee, tax=taxes, profit=profit,
                margin=profit / total_price * 100 if total_price else Decimal(0))


def calculate(quantity, materials=(), unit_extras=(), hourly=0, minutes=0, print_rate=0, sides=0,
              project_hours=0, project_extras=(), commission=0, tax=0, fixed_fee=0, freight=0,
              margin=0, unit_price=None):
    """Return the cost breakdown, suggested price and, if given, the result at `unit_price`.

    `materials` and `unit_extras` are lists of dicts with `price` and `quantity`
    per unit of product. `project_extras` are dicts with `price` (counted once,
    `quantity` defaults to 1).
    """
    count = decimal(quantity, "Quantidade", positive=True)
    if count != count.to_integral_value():
        raise ValueError("Quantidade: informe um número inteiro.")
    hourly, minutes, print_rate, sides, project_hours = [
        decimal(v, label) for v, label in [(hourly, "Valor da hora"), (minutes, "Tempo por unidade"),
                                           (print_rate, "Custo por lado"), (sides, "Lados impressos"),
                                           (project_hours, "Horas do projeto")]]
    commission, tax, fixed_fee, freight, margin = [
        decimal(v, label) for v, label in [(commission, "Comissão"), (tax, "Impostos"), (fixed_fee, "Tarifa fixa"),
                                           (freight, "Frete"), (margin, "Margem")]]
    if commission + tax + margin >= 100:
        raise ValueError("Comissão + impostos + margem devem somar menos de 100%.")

    unit = dict(
        materials=_sum_lines(materials, "Matéria-prima"),
        labor=hourly * minutes / 60,
        printing=print_rate * sides,
        other=_sum_lines(unit_extras, "Outro custo"),
    )
    unit_cost = sum(unit.values(), Decimal(0))
    project = dict(
        labor=hourly * project_hours,
        other=sum((decimal(line.get("price", 0), "Custo do projeto") * decimal(line.get("quantity", 1), "Custo do projeto")
                   for line in project_extras or []), Decimal(0)),
    )
    production = unit_cost * count + project["labor"] + project["other"]
    order = fixed_fee + freight
    base = production + order

    def price_for(rate):
        # Round the unit price up to the cent, so total = unit × quantity exactly.
        return _ceil(base / (1 - rate / 100) / count) if base else Decimal(0)

    suggested_unit = price_for(commission + tax + margin)
    result = dict(
        quantity=count, unit=unit, unit_cost=unit_cost, project=project, production=production,
        fixed_fee=fixed_fee, freight=freight, base=base,
        suggested_unit=suggested_unit, suggested=_evaluate(suggested_unit * count, base, commission, tax),
        minimum_unit=price_for(commission + tax),
        chosen_unit=None, chosen=None,
    )
    if unit_price not in (None, ""):
        chosen = decimal(unit_price, "Preço por unidade")
        result.update(chosen_unit=chosen, chosen=_evaluate(chosen * count, base, commission, tax))
    return result
