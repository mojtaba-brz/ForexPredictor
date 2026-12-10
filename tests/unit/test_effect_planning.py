import numpy as np
import pandas as pd
import pytest
from statsmodels.stats.power import NormalIndPower
from indicator_lab.effect_planning import effect_plan,location_power


def result(se=.1):
 return {'summary':pd.DataFrame([{'trial_id':'one','metric':'mean_return_pct','group':'test','horizon':5,'units':'%','timeline_n':800,'n':250}]),
  'intervals':pd.DataFrame([{'trial_id':'one','method':'HAC (Bartlett, normal approximation)','standard_error':se}]),
  'metadata':{'family':{'planned':10},'preview_id':'fixture','specification':{'alpha':.05}}}


def test_power_and_mde_match_reference_without_independent_sample_assumption():
 r=result();frame,metadata=effect_plan(r,effect=.2,power=.8,multiplicity='unadjusted')
 row=frame.iloc[0];reference=NormalIndPower()
 assert row.hypothetical_power==pytest.approx(reference.power(2,1,.05,ratio=0))
 expected=reference.solve_power(nobs1=1,alpha=.05,power=.8,ratio=0)*.1
 assert row.approximate_mde==pytest.approx(expected,abs=1e-7)
 assert location_power(row.approximate_mde,.1,.05)==pytest.approx(.8)
 assert reference.power(row.approximate_mde/.1,1,.05,ratio=0)==pytest.approx(.8,abs=1e-12)
 assert row.approximate_required_timeline_rows==np.ceil(800*(expected/.2)**2)
 assert row.n==250 and row.timeline_n==800
 r['summary']['estimate']=9999
 after,_=effect_plan(r,effect=.2,power=.8,multiplicity='unadjusted')
 pd.testing.assert_frame_equal(frame,after)


def test_family_denominator_se_scaling_and_undefined_values():
 r=result();first,_=effect_plan(r,effect=.2);other,_=effect_plan(result(.2),effect=.2)
 assert first.iloc[0].per_test_alpha==.005
 assert other.iloc[0].approximate_mde==pytest.approx(first.iloc[0].approximate_mde*2)
 assert other.iloc[0].timeline_multiplier==pytest.approx(first.iloc[0].timeline_multiplier*4)
 bad,_=effect_plan(result(np.nan));assert pd.isna(bad.iloc[0].approximate_mde) and bad.iloc[0].reason
 r['summary']['metric']='correlation';bad,_=effect_plan(r);assert bad.iloc[0].reason
 for effect in [0,-1,np.inf]:
  with pytest.raises(ValueError):effect_plan(result(),effect=effect)


def test_gui_effect_planning_export_preserves_original_results(tmp_path):
 from PySide6.QtWidgets import QApplication
 from indicator_lab.effect_planning_gui import EffectPlanningPage
 app=QApplication.instance() or QApplication([]);page=EffectPlanningPage();page.show()
 try:
  r=result();page.set_result(r);before=r['summary'].copy(deep=True)
  assert page.frame.iloc[0].practical_effect_magnitude is None
  page.effect.setValue(.2);page.power.setValue(.9);app.processEvents()
  assert page.frame.iloc[0].target_power==.9 and page.frame.iloc[0].hypothetical_power is not None
  assert page.metadata['original_family_planned']==10
  pd.testing.assert_frame_equal(r['summary'],before)
 finally:page.close();app.processEvents()
