"""Modelos de datos (Pydantic) compartidos por la IA, el motor y los tests.

Flujo:  texto del email ──IA──▶ QuoteRequest ──resolver──▶ QuoteLine[] ──pricing──▶ Quote
La IA solo produce QuoteRequest. Precios y códigos los pone siempre el código.
"""
from __future__ import annotations

import datetime as dt
from typing import Literal, Optional

from pydantic import BaseModel, Field

QuoteMode = Literal["folleto", "catalogo", "tarifa"]
ItemType = Literal["set", "mueble", "lavabo", "espejo", "luminaria", "otro"]


# ── Lo que devuelve la IA (o el parser de respaldo) ──────────────────────────
class RequestedLine(BaseModel):
    """Una línea tal como la pide el cliente, todavía sin código ni precio."""

    code: Optional[str] = Field(None, description="Código exacto si el email lo trae (p. ej. DS-5001)")
    series: Optional[str] = Field(None, description="Nombre de la serie, tal cual aparece en la lista de series")
    item_type: ItemType = Field("set", description="Qué pide: un set (conjunto) o una pieza suelta")
    set_type: Optional[str] = Field(None, description="Tipo de set si se indica: MLV+LAV, BASIC, COMPLETO, PREMIUM…")
    size_cm: Optional[int] = Field(None, description="Medida nominal en cm (60, 80, 100…)")
    finish: Optional[str] = Field(None, description="Acabado, usando el nombre de la lista de acabados")
    details: Optional[str] = Field(
        None, description="Otras palabras que distinguen la variante: modelo de lavabo, cajones (2C), fondo…")
    qty: int = Field(1, ge=1, description="Cantidad")
    group: Optional[str] = Field(
        None, description="Composición a la que pertenece (mismo valor = mueble + lavabo + espejo juntos)")
    line_discounts: Optional[list[float]] = Field(
        None, description="Descuentos solo para esta línea si el texto los da distintos; si no, null")
    net_price: Optional[float] = Field(None, description="Neto unitario fijado a mano (precio especial)")
    description: Optional[str] = Field(None, description="Solo para líneas manuales que no están en la tarifa")


class QuoteRequest(BaseModel):
    """Petición estructurada. Es lo único que produce la IA."""

    client_name: Optional[str] = None
    country: Optional[str] = None
    title: Optional[str] = Field(None, description="Título corto de la oferta, p. ej. 'PROMO ARIA + WORKTOP'")
    mode: QuoteMode = "folleto"
    discounts: list[float] = Field(default_factory=list, description="Escalones en %, p. ej. [40, 24]")
    lines: list[RequestedLine] = Field(default_factory=list)
    clarification_question: Optional[str] = Field(
        None, description="UNA pregunta si falta un dato imprescindible; si no, null"
    )


# ── Lo que produce el motor ──────────────────────────────────────────────────
class Component(BaseModel):
    code: str
    description: str
    qty: int = 1
    image: Optional[str] = None


class Candidate(BaseModel):
    """Opción a elegir cuando una línea es ambigua."""

    code: str
    label: str


class QuoteLine(BaseModel):
    code: str
    catalog: str
    series: str
    description: str
    finish: str = ""
    qty: int = 1
    rrp: float
    discounts: list[float] = Field(default_factory=list)
    net_unit: float = 0.0
    net_total: float = 0.0
    is_set: bool = False
    components: list[Component] = Field(default_factory=list)
    image: Optional[str] = None
    group: str = ""
    manual: bool = False          # línea escrita a mano (no está en la tarifa)
    net_override: bool = False    # neto fijado a mano
    features: str = ""            # texto comercial de la serie (inglés)
    warnings: list[str] = Field(default_factory=list)


class LineIssue(BaseModel):
    """Línea pedida que no se ha podido resolver a un único código."""

    index: int
    requested: RequestedLine
    message: str
    candidates: list[Candidate] = Field(default_factory=list)


class Quote(BaseModel):
    quote_no: str = ""
    issue_date: dt.date = Field(default_factory=dt.date.today)
    client_name: str = ""
    country: str = ""
    title: str = ""
    mode: QuoteMode = "folleto"
    discounts: list[float] = Field(default_factory=list)
    lines: list[QuoteLine] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    show_rrp: bool = False  # el cliente normalmente solo ve el neto (como en las cotizaciones reales)

    def group_totals(self) -> dict[str, float]:
        """Total neto por composición, en el orden en que aparecen."""
        out: dict[str, float] = {}
        for l in self.lines:
            if l.group:
                out[l.group] = round(out.get(l.group, 0.0) + l.net_total, 2)
        return out

    @property
    def total_rrp(self) -> float:
        return round(sum(l.rrp * l.qty for l in self.lines), 2)

    @property
    def total_net(self) -> float:
        # Los totales se suman con los netos YA redondeados (regla de negocio 3)
        return round(sum(l.net_total for l in self.lines), 2)
