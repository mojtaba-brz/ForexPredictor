"""Independent Bartlett/Wilson/block-index references for the retained null design."""
import argparse
import json
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd
from arch.bootstrap import MovingBlockBootstrap
from indicator_lab.statistics import InferenceSample,influence,hac_interval


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reports',type=Path,nargs='+',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
    records=[];z=NormalDist().inv_cdf(.975)
    for path in args.reports:
        report=json.loads(path.read_text());plan=report['plan'];n=plan['rows']
        for row in report['results']:
            count=row['valid_trials'];p=row['rejections']/count
            denominator=1+z*z/count;center=(p+z*z/(2*count))/denominator
            half=z*np.sqrt(p*(1-p)/count+z*z/(4*count*count))/denominator
            assert np.allclose([center-half,center+half],[row['mc95_low'],row['mc95_high']],rtol=1e-13,atol=1e-15)
        rng=np.random.default_rng(plan['seed'])
        for trial in range(3):
            size=n+plan['burn_in']+max(plan['horizons'])+1
            eps=rng.normal(0,plan['innovation_std_pct'],size);eta=rng.normal(size=size)
            returns=np.zeros(size);signal=np.zeros(size)
            for i in range(1,size):
                returns[i]=plan['return_ar']*returns[i-1]+eps[i]
                signal[i]=plan['signal_ar']*signal[i-1]+eta[i]
            close=100*np.cumprod(1+returns/100);origin=np.arange(plan['burn_in'],plan['burn_in']+n)
            mask=signal[origin]>0
            for case in plan['cases']:
                length=case['block_length'];arch=MovingBlockBootstrap(length,np.arange(n),seed=plan['seed']+trial)
                independent=np.random.default_rng(plan['seed']+trial)
                for draw in range(5):
                    starts=independent.integers(n-length+1,size=int(np.ceil(n/length)))
                    expected=(starts[:,None]+np.arange(length)).reshape(-1)[:n]
                    assert np.array_equal(arch.update_indices(),expected)
                for horizon in plan['horizons']:
                    y=100*(close[origin+horizon]/close[origin]-1);up=(y>0).astype(float)
                    conditional=up[mask].mean();baseline=up.mean();point=100*(conditional-baseline)
                    expected=100*(np.where(mask,up-conditional,0)*n/mask.sum()-(up-baseline))
                    frame=pd.DataFrame({'decision_timestamp':100000+np.arange(n)*60,'outcome':y,'direction':np.sign(y),
                        'feature':signal[origin],'eligible':True,'condition':mask})
                    sample=InferenceSample.from_frame(frame,{'cohort_id':'independent-reference','horizon':horizon})
                    actual,reason=influence(sample,'lift_up_pp');assert reason is None
                    np.testing.assert_allclose(actual,expected,rtol=1e-13,atol=1e-12)
                    centered=expected-expected.mean();lags=max(case['hac_lags'],horizon-1)
                    numerator=float(centered@centered)
                    for lag in range(1,lags+1):
                        numerator+=2*(1-lag/(lags+1))*float(centered[lag:]@centered[:-lag])
                    se=np.sqrt(numerator/(n*(n-1)))
                    interval=hac_interval(point,actual,lags,null=0.)
                    assert np.isclose(interval['standard_error'],se,rtol=1e-12)
                    assert np.allclose([interval['low'],interval['high']],[point-z*se,point+z*se],rtol=1e-12,atol=1e-12)
                    records.append({'rows':n,'trial':trial,'horizon':horizon,'lags':lags,'block_length':length,'manual_se':se})
    result={'passed':True,'reference_checks':records,'wilson_counts_checked':sum(len(json.loads(p.read_text())['results']) for p in args.reports),
        'methods':'Direct masked-ratio influence; explicit Bartlett autocovariance sum with n/(n-1) correction; standard-library normal quantile; independent moving-block integer draws; direct Wilson formula',
        'nominal_coverage_claim':False,'monte_carlo_intervals':'Pointwise, not simultaneous; grid cells share trials'}
    (args.output/'results.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'passed':True,'bartlett_cases':len(records),'wilson_counts':result['wilson_counts_checked']}))


if __name__=='__main__':main()
