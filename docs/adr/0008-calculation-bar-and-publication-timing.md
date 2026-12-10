# ADR 0008: separate display shifts from publication delays

Accepted for the Phase 2 timing increment, 2026-12-09.

CopyBuffer addresses plotted values, so a timestamp match to CopyRates alone
cannot establish calculation-bar alignment for a shifted plot. The native
extractor uses verified actual-bar positions and subtracts each explicitly
declared plot shift from its CopyBuffer starting position. Raw CSV therefore
records calculation-bar values. This supports different shifts on multiple
buffers of the same handle without moving their source observations into the
future. It does not infer a third-party plot shift or calculation semantics.

A versioned provenance contract makes this interpretation explicit. Any nonzero
offset requires that exact contract at load time; old zero-offset bundles remain
compatible. No alternate interpretation of the same raw dataset is silently
introduced. Buffer definitions and dataset identity include the declared policy.

Additional publication lag is applied in a derived copy using actual source
bar positions. Missing/sentinel data stays missing, valid zero stays valid,
and leading lag rows remain unknown rather than inventing older observations.
Source and delayed availability timestamps accompany these values. The Data tab
is raw; return analysis, features and rules consume the derived availability view.
Targets remain defined relative to the decision row's prices.

This calculation-bar policy differs from studying an indicator at its shifted
chart location. A user seeking an extra analytical lag must use availability or
a causal feature lag explicitly, rather than misdeclaring the plot shift. Hidden
future dependencies still need known publication metadata/adapters; this is not
a general repainting or black-box leakage guarantee.

The next adapter must align fully closed source-timeframe observations to target
decision times using verified actual timestamps, retaining source/availability
provenance and explicitly declared hold/missing/coverage behavior. It must not
reuse the still-forming higher-timeframe candle or combine other indicator
instances. MTF and source-handle dependencies remain required, unimplemented work.

Native opposite-shift fixtures, delayed-confirmation references, Waddah exact
regression and existing configured failure/cancellation checks validate this
increment. See PHASE_2_TIMING.md for actual evidence and limits.
