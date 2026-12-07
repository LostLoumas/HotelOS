def safe_cell(value) -> str:
    """Spreadsheets must not read typed text as a formula."""
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text
