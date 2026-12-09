# ADR 0001: integrated Qt desktop, independent Python engine

Date: 2026-12-08. Status: accepted as provisional by owner.

Use PySide6/Qt Widgets for the Windows-first desktop shell, with background
bounded I/O/calculation and a GUI-independent pandas/NumPy engine. Keep a CLI
for reproducibility and automation. No required web service or separate dashboard.

The owner accepted this recommendation. The pilot has actual data/return tables
and visibly unfinished tabs. Embedded chart library selection is still open;
do not claim Plotly/WebEngine integration.

Qt for Python offers commercial and community licensing options; distribution
must preserve applicable component licences and obligations. Packaging and
WebEngine footprint/licensing are reviewed in Phase 7, before distribution.
Primary reference: https://doc.qt.io/qtforpython-6/licenses.html

Consequence: Qt is a sizable development dependency, so offline domain APIs and
tests remain independent of it. Headless Qt tests do not establish interactive
Windows user acceptance or installer compatibility.
