from decimal import Decimal,localcontext
import warnings

import numpy as np
import pytest
from scipy import stats

from indicator_lab.statistics import ordinary_mean_reference,ordinary_paired_reference


def decimal_moments(a,b):
    with localcontext() as context:
        context.prec=80
        values=[Decimal.from_float(float(x))-Decimal.from_float(float(y)) for x,y in zip(a,b)]
        mean=sum(values)/len(values)
        variance=sum((v-mean)**2 for v in values)/(len(values)-1)
        return float(mean),float((variance/len(values)).sqrt()),max(values)-min(values)


def test_observed_frozen_log_loss_exact_constancy_does_not_create_spurious_pvalue():
    a=np.full(6,0.6931471805599453);b=np.full(6,0.20480473784362876)
    mean,se,extent=decimal_moments(a,b)
    assert extent==se==0 and mean>0
    # This array formerly passed the std>0 guard solely because its rounded mean
    # created a fictitious 1.2e-16 standard deviation despite identical pairs.
    assert np.std(a/max(a)-b/max(a),ddof=1)>0
    with warnings.catch_warnings():
        warnings.simplefilter('error',RuntimeWarning)
        actual=ordinary_paired_reference(a,b)
    assert actual['p_value'] is actual['low'] is actual['high'] is actual['standard_error'] is None
    assert actual['reason']=='Degenerate paired differences'


def test_near_constant_pair_differences_are_explicitly_unavailable():
    a=np.ones(6);a[-1]=np.nextafter(1.,2.);b=np.zeros(6)
    assert decimal_moments(a,b)[1]>0
    with warnings.catch_warnings():
        warnings.simplefilter('error',RuntimeWarning)
        for result in (ordinary_mean_reference(a),ordinary_paired_reference(a,b)):
            assert result['p_value'] is None and 'precision diagnostic' in result['reason']


@pytest.mark.parametrize('scale',[1.,2.**500,2.**-500])
def test_nonconstant_pair_reference_matches_independent_decimal_moments(scale):
    a=np.array([4.,9.,2.,8.,12.])*scale;b=np.array([1.,7.,3.,5.,8.])*scale
    mean,se,_=decimal_moments(a,b);critical=stats.t.ppf(.975,len(a)-1)
    result=ordinary_paired_reference(a,b)
    assert result['reason'] is None
    assert result['standard_error']==pytest.approx(se,rel=1e-14,abs=0.)
    assert result['low']==pytest.approx(mean-critical*se,rel=1e-14,abs=0.)
    assert result['high']==pytest.approx(mean+critical*se,rel=1e-14,abs=0.)
    # Independent closed-form two-sided Student t tail for df=4.
    with localcontext() as context:
        context.prec=80
        t=Decimal.from_float(abs(mean/se));u=t/(t*t+4).sqrt()
        probability=float(1-Decimal('1.5')*u+Decimal('.5')*u**3)
    assert result['p_value']==pytest.approx(probability,rel=1e-14)
