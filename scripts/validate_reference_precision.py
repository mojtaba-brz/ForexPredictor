"""Reproduce ordinary-reference precision checks using independent Decimal moments."""
import argparse
from decimal import Decimal,localcontext
import json
from pathlib import Path
import warnings

import numpy as np
from indicator_lab.statistics import ordinary_mean_reference,ordinary_paired_reference,ORDINARY_REFERENCE_POLICY


def reference(a,b):
    with localcontext() as context:
        context.prec=100
        differences=[Decimal.from_float(float(x))-Decimal.from_float(float(y)) for x,y in zip(a,b)]
        mean=sum(differences)/len(differences)
        variance=sum((v-mean)**2 for v in differences)/(len(differences)-1)
        se=(variance/len(differences)).sqrt()
        result={'mean':str(mean),'variance':str(variance),'standard_error':str(se),
                'range':str(max(differences)-min(differences))}
        if se and len(differences)==5:
            t=abs(mean/se);u=t/(t*t+4).sqrt()
            result['independent_df4_two_sided_p']=str(1-Decimal('1.5')*u+Decimal('.5')*u**3)
        return result


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
    result={'precision':100,'policy':ORDINARY_REFERENCE_POLICY,'cases':[],'market_data':False}
    cases=[('observed_exact_constant_log_loss',np.full(6,.6931471805599453),np.full(6,.20480473784362876)),
           ('one_ulp_variation',np.array([1.,1.,1.,1.,1.,np.nextafter(1.,2.)]),np.zeros(6))]
    for scale in (1.,2.**500,2.**-500):
        cases.append(('nonconstant_scale_'+str(scale),np.array([4.,9.,2.,8.,12.])*scale,np.array([1.,7.,3.,5.,8.])*scale))
    with warnings.catch_warnings():
        warnings.simplefilter('error',RuntimeWarning)
        for name,a,b in cases:
            expected=reference(a,b);actual=ordinary_paired_reference(a,b)
            if name.startswith('nonconstant'):
                assert np.isclose(actual['standard_error'],float(expected['standard_error']),rtol=1e-14,atol=0.)
                assert np.isclose(actual['p_value'],float(expected['independent_df4_two_sided_p']),rtol=1e-14,atol=0.)
            else:assert actual['p_value'] is None and actual['reason']
            result['cases'].append({'name':name,'selection':a.tolist(),'reference':b.tolist(),'decimal':expected,'actual':actual})
        assert ordinary_mean_reference(cases[1][1])['p_value'] is None
    result['passed']=True
    (args.output/'results.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'passed':True,'cases':len(cases)}))


if __name__=='__main__':main()
