# Scoring Strategy

The repository stores three scoring axes and uses them conservatively.

## A. Message-to-trade linkage confidence

- `L1` perfect, score `1.00`
- `L2` strong, score `0.90`
- `L3` moderate, score `0.70`
- `L4` weak, score `0.30`

Auto-linking is only allowed when the best candidate is strong enough and clearly better than the next candidate.

## B. Signal completeness

- `Gold`, score `1.00`: symbol, direction, entry, stop, and target
- `Silver`, score `0.80`: symbol, direction, entry, and one of stop or target
- `Bronze`, score `0.45`: symbol and directional intent or symbol plus entry
- `Dust`, score `0.10`: commentary or fragmentary context

## C. Outcome certainty

- `O1`, score `1.00`: explicit and complete lifecycle
- `O2`, score `0.85`: strong inference with limited assumptions
- `O3`, score `0.55`: partial lifecycle or conservative exclusions
- `O4`, score `0.20`: ambiguous or unusable

## Composite framework

Composite score:

`0.40 * Linkage + 0.35 * SignalCompleteness + 0.25 * OutcomeCertainty`

Thresholds:

- auto-include only when the linkage decision itself is high confidence
- queue for review when linkage is weak, parser confidence is low, or the lifecycle is incomplete
- exclude ambiguous and cancelled outcomes from official win rate
