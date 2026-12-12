"""`tm-control seal`: return a tested unit to its as-installed state before it ships. Root only; no route, job, or
polkit rule starts it."""


class SealError(Exception):
    """A step that couldn't be done. Its text is fixed: it may name a file the seal looked for or an entry of the list,
    and never quotes a file's content, a secret, or a value from the card."""
