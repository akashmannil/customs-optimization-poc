"""The rule-update layer.

A local model reads customs instruments and *proposes* structured rule changes;
people review them; activation writes them into date-versioned rate tables.

The invariant that makes this safe is the same one that governs recommendations:
the model never produces a number that is used. It produces a proposal, which is
schema-validated (`schemas.py`), checked against the source text it quoted, and
scored on structural evidence alone. A human approves it. Only then does
`registry.activate_version` write a row — closing what it replaces rather than
overwriting it, so every past duty figure remains reproducible and every
activation is reversible.
"""
from . import guidance, ingest, registry, schemas

__all__ = ["guidance", "ingest", "registry", "schemas"]
