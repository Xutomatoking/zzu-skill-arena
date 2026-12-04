"""Verify evidence by re-slicing, adapted from Reading 01 verify_quotes.py."""


def exact_slice(text, start, end, quote):
    return (
        isinstance(text, str)
        and type(start) is int and type(end) is int
        and isinstance(quote, str) and bool(quote.strip())
        and 0 <= start < end <= len(text)
        and text[start:end] == quote
    )
