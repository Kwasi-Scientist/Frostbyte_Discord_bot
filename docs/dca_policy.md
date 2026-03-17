# DCA Policy

## Official mode

Official mode is conservative by design.

- Only explicit filled DCA or add events can change official average entry.
- Unknown-size adds are stored, but they do not change official average entry.
- Potential DCA zones such as `can DCA 95` or `DCA zone 95-96` are preserved as raw text and marked as potential only.
- Simulated assumptions never flow into official monthly win rates.

The schema stores:

- raw analyst message text
- parsed `fill_certainty`
- parsed `size_basis`
- parsed `dca_interpretation`

## Research mode

Research mode can apply configurable assumptions such as equal-lot sizing for unknown-size adds. Those simulated results are stored separately under `trade_outcomes.mode = research`.

## Reporting

Every report must state whether it is `official` or `research`. The Make target defaults to official mode.
