"""Declared calculation-bar indexing and causal publication delays.

A plot shift is a display displacement, not a feature lag. The native worker
compensates CopyBuffer addressing; this module delays only declared availability.
Offsets count actual source bars, preserving gaps and raw extracted values.
"""
from __future__ import annotations

import numpy as np


NATIVE_TIMING_CONTRACT = {
    'schema_version': 1,
    'raw_buffer_indexing': 'calculation_bar',
    'plot_shift_policy': 'subtract_declared_plot_shift_from_CopyBuffer_start_pos',
    'availability_lag_policy': 'delay_by_actual_extracted_source_bars',
    'pre_range_policy': 'unknown',
}


def validate_native_timing(definitions, provenance):
    declared = provenance.get('buffer_alignment')
    required = any(b.plot_shift or b.availability_lag_bars for b in definitions)
    if (required or declared is not None) and declared != NATIVE_TIMING_CONTRACT:
        raise ValueError('Shifted/delayed buffers require the validated calculation-bar timing contract')
    if declared is not None and type(declared.get('schema_version')) is not int:
        raise ValueError('Invalid native buffer timing version')


def causal_buffer_view(bars, definitions):
    """Return a derived copy with sentinels excluded and publication delays.

    No values from before the extraction are invented. The first L rows of an
    L-bar delayed buffer are unknown, even when the terminal holds older history.
    Metadata records the source bar and when its delayed observation is usable.
    """
    frame = bars.copy()
    for definition in definitions:
        column = 'buffer_'+str(definition.index)
        known = bars[column].mask(bars[column].isin(definition.sentinels))
        lag = definition.availability_lag_bars
        frame[column] = known.shift(lag)
        if lag:
            if 'is_warmup' in bars:
                frame['is_warmup']=frame.is_warmup | bars.is_warmup.shift(lag,fill_value=False)
            source = bars.bar_open_timestamp.shift(lag)
            frame[column+'_source_timestamp'] = source
            frame[column+'_availability_timestamp'] = bars.decision_timestamp.where(source.notna(), np.nan)
    return frame
