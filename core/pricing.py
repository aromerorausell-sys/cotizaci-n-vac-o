"""Motor de precios: 100 % determinista, sin IA.

Regla: neto = round(PVP × Π(1 − dᵢ), 2), con redondeo comercial (0,005 → 0,01).
Se usa Decimal para evitar errores de coma flotante (0,1 + 0,2 ≠ 0,3).
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable

from core import config

CENT = Decimal("0.01")


class DiscountError(ValueError):
    """Descuento no válido (negativo, ≥100 % o demasiados escalones)."""


def _d(x) -> Decimal:
    # str() evita arrastrar la imprecisión binaria del float (p. ej. 0.1)
    return x if isinstance(x, Decimal) else Decimal(str(x))


def validate_discounts(discounts: Iterable[float]) -> list[Decimal]:
    steps = [_d(d) for d in discounts]
    if len(steps) > config.MAX_DISCOUNT_STEPS:
        raise DiscountError(
            f"Máximo {config.MAX_DISCOUNT_STEPS} escalones de descuento (recibidos {len(steps)})"
        )
    for d in steps:
        if d < 0 or d >= 100:
            raise DiscountError(f"Descuento fuera de rango: {d} % (debe estar entre 0 y 99,99)")
    return steps


def multiplier(discounts: Iterable[float]) -> Decimal:
    """Factor neto/PVP. [40, 24] → 0,60 × 0,76 = 0,456."""
    m = Decimal("1")
    for d in validate_discounts(discounts):
        m *= (Decimal("1") - d / Decimal("100"))
    return m


def effective_discount(discounts: Iterable[float]) -> Decimal:
    """Descuento total equivalente. [40, 24] → 0,544 (54,4 %)."""
    return Decimal("1") - multiplier(discounts)


def net_unit(rrp, discounts: Iterable[float]) -> Decimal:
    """Precio neto unitario redondeado a 2 decimales."""
    if _d(rrp) < 0:
        raise ValueError(f"PVP negativo: {rrp}")
    return (_d(rrp) * multiplier(discounts)).quantize(CENT, rounding=ROUND_HALF_UP)


def line_total(net: Decimal, qty: int) -> Decimal:
    if qty < 1:
        raise ValueError(f"Cantidad no válida: {qty}")
    return (net * qty).quantize(CENT, rounding=ROUND_HALF_UP)


def discount_warnings(discounts: Iterable[float]) -> list[str]:
    """Avisos (no bloquean: el comercial decide)."""
    steps = list(discounts)
    out = []
    if not steps:
        out.append("Sin descuento: se cotiza a PVP.")
    elif steps[0] != float(config.BASE_DISCOUNT):
        out.append(f"El primer descuento es −{steps[0]:g} % (lo habitual es −{config.BASE_DISCOUNT} %).")
    eff = effective_discount(steps)
    if eff > config.WARN_EFFECTIVE_DISCOUNT:
        out.append(
            f"Descuento efectivo {eff * 100:.1f} %: supera el de −40 −32 "
            f"({config.WARN_EFFECTIVE_DISCOUNT * 100:.1f} %). Revísalo."
        )
    return out


def format_discounts(discounts: Iterable[float]) -> str:
    return " ".join(f"−{d:g}%" for d in discounts) or "—"
