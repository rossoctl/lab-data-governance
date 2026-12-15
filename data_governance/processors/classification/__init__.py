"""P-classification processor.

A Layer-2 processor (sibling of ``interactions``) that consumes the
``interaction_payloads`` stream by ``seq`` and derives each **Payload**'s
**Classification** — the data-governance sensitivity verdict — writing one
write-once row per payload into ``payload_classifications`` (CONTEXT.md,
ADR-0024).

The classification itself is sentry's :mod:`sentry.classification`
(s-and-p-team/sentry#13): the **Text projection rule**, the narrow
text-in/findings-out **Detector** seam, the logic ported from the reference batch
tool (``classification/process_entities_enhanced.py``) and the verdict that wires
them, with the in-process NER model (``sentry.classification.model``, the
``classification`` extra) shipped in a separate image (ADR-0022/0023). The old
module paths here (:mod:`.projection`, :mod:`.detector`, :mod:`.logic`,
:mod:`.config`, :mod:`.verdict`, :mod:`.model`) re-export sentry's.

What stays in dg is the processor: :mod:`.driver` (the stream spec and the
write), :mod:`.__main__` (the entry point, loading the model once at startup and
stamping its ``model_version``) and :mod:`.metrics`.

Run as ``python -m data_governance.processors.classification``.
"""
