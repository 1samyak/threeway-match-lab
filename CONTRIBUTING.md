# Contributing

Use Python 3.11+ and run `python -m unittest discover -s tests -v`. Include a minimal synthetic failing case for fixes; never add private invoice data. Preserve exact integer arithmetic, all-or-nothing invoice matching and deterministic output. Document any altered matching semantics and test boundary cases. Keep runtime dependencies at zero unless a design proposal justifies a change. Contributions are accepted under Apache-2.0.
