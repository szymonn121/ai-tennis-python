"""Flat color tokens for the approved direction B game interface."""


def color(hex_value: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    value = hex_value.lstrip("#")
    return (
        int(value[0:2], 16) / 255.0,
        int(value[2:4], 16) / 255.0,
        int(value[4:6], 16) / 255.0,
        alpha,
    )


INK = color("#073C40")
TEAL = color("#0E5554")
DEEP = color("#0A3439")
COURT = color("#21878A")
YELLOW = color("#F6D84A")
CREAM = color("#FFF4D8")
MINT = color("#B6D7CD")
CORAL = color("#EF8158")
PANEL = color("#0A3439", 0.97)
OVERLAY = color("#073C40", 0.88)
