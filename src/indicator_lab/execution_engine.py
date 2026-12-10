"""Chronological OHLC policy loop; no terminal access and no order submission."""
import math
from decimal import Decimal,ROUND_FLOOR

import numpy as np
import pandas as pd


def simulate_policy(dataset,trace,summary,spec,bars,opens,decisions,prices,schedule,events,cancelled,progress):
    from .profitability import Financing,execution_recipe
    from .domain import canonical_json,digest
    c=spec.contract;costs=spec.costs;n=len(bars)
    independent=spec.overlap_policy=='independent'
    if independent and len(events)*min(n,spec.horizon)>4000000:raise ValueError('Independent holding paths exceed the four-million position/bar work budget')
    spread=costs.spread_points*c.point;slip=costs.slippage_points_per_side*c.point
    financing=Financing(costs,int(opens[0]),int(decisions[-1]))
    if spec.fx_quotes is not None:
        spec.fx_quotes.require_clock(dataset.manifest.get('clock_semantics'))
    def fx_at(timestamp,amount):
        return c.fx if spec.fx_quotes is None else spec.fx_quotes.rate(int(timestamp),c.profit_currency,c.account_currency,amount)
    balance=spec.initial_equity;active=[];trades=[];curve=[];unresolved=False;halted=False
    def mark(p,bid,end,lower=None):
        fill=float(bid)+(spread if p['direction']==-1 else 0)-p['direction']*slip
        charge_time=lower if lower is not None and financing.rate(p['direction'])>0 else end
        carry=financing.amount(p,charge_time);raw=p['direction']*(fill-p['entry_price'])*p['lots']*c.multiplier
        pnl=raw*fx_at(lower if lower is not None else end,raw)
        if fill<=0 or not all(math.isfinite(v) for v in (fill,pnl,carry)):raise ValueError('Nonfinite or nonpositive execution valuation')
        return pnl,carry,fill
    def excursion(p,pnl):
        p['known_path_mfe_account']=max(p['known_path_mfe_account'],pnl)
        p['known_path_mae_account']=min(p['known_path_mae_account'],pnl)
    def close(p,bid,i,end,reason,*,lower=None):
        nonlocal balance
        pnl,carry,fill=mark(p,bid,end,lower);exit_fee=costs.commission_account_per_lot_per_side*p['lots']
        excursion(p,pnl);gross_raw=p['direction']*(float(bid)-p['reference_entry_bid'])*p['lots']*c.multiplier
        valuation_fx=fx_at(lower if lower is not None else end,gross_raw);gross=gross_raw*valuation_fx
        balance+=pnl+carry-exit_fee
        p.update(status='closed',exit_index=i,exit_timestamp=int(end),exit_time_lower=int(lower if lower is not None else end),
            exit_time_upper=int(end),exit_price=fill,reference_exit_bid=float(bid),exit_reason=reason,
            exit_time_kind='unknown within bar; timestamp is upper bound' if lower is not None else 'observed open' if reason!='horizon_bar_close' else 'bar-close execution approximation',
            gross_pnl=gross,spread_cost=spread*p['lots']*c.multiplier*valuation_fx,slippage_cost=2*slip*p['lots']*c.multiplier*valuation_fx,
            commission=p['entry_commission']+exit_fee,exit_commission=exit_fee,financing=carry,
            net_pnl=pnl+carry-p['entry_commission']-exit_fee,
            mfe_account=None if lower is not None else p['known_path_mfe_account'],
            mae_account=None if lower is not None else p['known_path_mae_account'],
            excursion_reason='Exit-bar order unknown; only prior full bars and actual assumed fill give known-path bounds' if lower is not None else None)
        p['fx_conversion_effect']=pnl-(gross-p['spread_cost']-p['slippage_cost'])
        p['fx_valuation_timestamp']=int(lower if lower is not None else end)
        p['fx_valuation_policy']='bar-open quote for unknown intrabar exit' if lower is not None else 'latest available quote at valuation'
        p['exit_notional_account']=abs(fill*p['lots']*c.multiplier*fx_at(p['fx_valuation_timestamp'],-1.))
        p['net_return_pct_notional']=100*p['net_pnl']/p['entry_notional_account']
        active.remove(p)
    def trigger(p,bid,i,*,at_open):
        nonlocal unresolved,halted
        stop=p['stop_price'];take=p['take_price'];direction=p['direction']
        quote=float(bid)+(spread if direction==-1 else 0)
        low=quote if at_open else float(prices[i,2])+(spread if direction==-1 else 0)
        high=quote if at_open else float(prices[i,1])+(spread if direction==-1 else 0)
        stopped=stop is not None and (low<=stop if direction==1 else high>=stop)
        taken=take is not None and (high>=take if direction==1 else low<=take)
        if not (stopped or taken):return False
        ambiguous=stopped and taken;p['ambiguous_exit']=ambiguous
        if ambiguous and spec.ambiguous_exit_policy=='require_ticks':
            p.update(status='ambiguous_unresolved',exit_index=i,exit_time_lower=int(opens[i]),exit_time_upper=int(decisions[i]),
                exit_reason='SL and TP both reached; ticks/order required',excursion_reason='Intrabar path unresolved')
            active.remove(p);unresolved=True;halted=not independent;return True
        choose_stop=stopped and (not taken or spec.ambiguous_exit_policy=='stop_first')
        level=stop if choose_stop else take
        exit_bid=float(bid) if at_open else level-(spread if direction==-1 else 0)
        close(p,exit_bid,i,int(opens[i] if at_open else decisions[i]),
            ('entry_' if at_open and p['entry_index']==i else 'gap_' if at_open else '')+('stop_loss' if choose_stop else 'take_profit'),lower=None if at_open else int(opens[i]))
        return True
    def quantity(bid,direction,timestamp):
        capital=spec.initial_equity if independent else balance
        entry=float(bid)+(spread if direction==1 else 0)+direction*slip
        if spec.sizing_policy=='fixed_lots':return spec.lots,entry,None
        if capital<=0:return None,entry,'insufficient_equity'
        sizing_fx=fx_at(timestamp,-1.)
        if spec.sizing_policy=='equity_notional':requested=capital*spec.equity_fraction/(entry*c.multiplier*sizing_fx)
        else:
            per_lot=(spec.stop_loss_points*c.point+slip)*c.multiplier*sizing_fx+2*costs.commission_account_per_lot_per_side
            requested=capital*spec.risk_fraction/per_lot
        requested=min(requested,c.volume_max)
        if requested<c.volume_min:return None,entry,'below_contract_minimum_volume'
        steps=((Decimal(str(requested))-Decimal(str(c.volume_min)))/Decimal(str(c.volume_step))).to_integral_value(rounding=ROUND_FLOOR)
        return float(Decimal(str(c.volume_min))+steps*Decimal(str(c.volume_step))),entry,None
    for i in range(n):
        if cancelled():raise RuntimeError('Execution simulation cancelled')
        if not halted:
            for p in list(active):
                if trigger(p,prices[i,0],i,at_open=True):continue
                if spec.exit_policy=='next_open_after_holding_bars' and i==p['planned_exit_index']:close(p,prices[i,0],i,int(opens[i]),'horizon_next_open')
        for event in schedule.get(i,[]):
            if halted:event['status']='not_simulated_after_unresolved_exit';continue
            direction=event['action']
            if active and not independent:
                if spec.overlap_policy=='reverse' and active[0]['direction']!=direction:close(active[0],prices[i,0],i,int(opens[i]),'opposite_signal_reversal')
                else:event['status']='skipped_open_position';continue
            lots,entry,reason=quantity(prices[i,0],direction,opens[i])
            if reason:event['status']=reason;continue
            units=lots*c.multiplier*fx_at(opens[i],-1.);entry_fee=costs.commission_account_per_lot_per_side*lots
            stop=entry-direction*spec.stop_loss_points*c.point if spec.stop_loss_points is not None else None
            take=entry+direction*spec.take_profit_points*c.point if spec.take_profit_points is not None else None
            if entry<=0 or units<=0 or not all(math.isfinite(v) for v in (entry,units,entry_fee,entry*units)) or any(v is not None and (not math.isfinite(v) or v<=0) for v in (stop,take)):
                raise ValueError('Nonpositive/nonfinite execution fill, size or stop/target price')
            p={'trade_number':len(trades)+1,'origin_index':event['origin_index'],'decision_timestamp':event['decision_timestamp'],
                'entry_index':i,'entry_timestamp':int(opens[i]),'direction':direction,'lots':lots,'entry_price':entry,
                'reference_entry_bid':float(prices[i,0]),'account_units_per_price':units,'entry_notional_account':entry*units,
                'planned_exit_index':i+spec.horizon,'stop_price':stop,'take_price':take,'status':'open_at_end',
                'exit_index':None,'exit_timestamp':None,'exit_time_lower':None,'exit_time_upper':None,'exit_time_kind':None,
                'exit_price':None,'reference_exit_bid':None,'exit_reason':None,'gross_pnl':None,'net_pnl':None,'net_return_pct_notional':None,
                'commission':entry_fee,'entry_commission':entry_fee,'exit_commission':None,'financing':None,
                'spread_cost':None,'slippage_cost':None,'ambiguous_exit':False,'known_path_mfe_account':0.,'known_path_mae_account':0.,
                'mfe_account':None,'mae_account':None,'excursion_reason':None}
            trades.append(p);active.append(p);balance-=entry_fee;event['status']='entered'
            trigger(p,prices[i,0],i,at_open=True)
        if not halted:
            for p in list(active):
                if trigger(p,prices[i,0],i,at_open=False):continue
                for bid in (prices[i,1],prices[i,2]):excursion(p,mark(p,bid,int(decisions[i]))[0])
                if spec.exit_policy=='horizon_bar_close' and i-p['entry_index']+1==spec.horizon:close(p,prices[i,3],i,int(decisions[i]),'horizon_bar_close')
        unrealized=carry=exit_fees=0.
        for p in active:
            pnl,fin,_=mark(p,prices[i,3],int(decisions[i]));unrealized+=pnl;carry+=fin;exit_fees+=costs.commission_account_per_lot_per_side*p['lots']
        value=balance+unrealized+carry-exit_fees
        if not all(math.isfinite(v) for v in (value,balance)):raise ValueError('Nonfinite execution valuation')
        curve.append({'bar_open_timestamp':int(opens[i]),'decision_timestamp':int(decisions[i]),
            'balance':balance if not independent and not unresolved else np.nan,'liquidation_equity':value if not independent and not unresolved else np.nan,
            'hypothetical_pnl_sum':value-spec.initial_equity if not unresolved else np.nan,'unrealized_price_pnl':unrealized,
            'accrued_financing':carry,'estimated_exit_commission':exit_fees,'position':sum(p['direction'] for p in active) if not unresolved else np.nan})
        if i%100==0:progress(i+1,n)
    for p in active:
        p['mfe_account']=p['known_path_mfe_account'];p['mae_account']=p['known_path_mae_account'];p['excursion_reason']='Observed held path to data end; trade remains open'
    equity=pd.DataFrame(curve);valid_portfolio=not independent and not unresolved
    peaks=np.maximum.accumulate(np.r_[spec.initial_equity,equity.liquidation_equity])[1:]
    equity['drawdown_account']=equity.liquidation_equity-peaks;equity['drawdown_pct']=100*(equity.liquidation_equity/peaks-1)
    closed=[p for p in trades if p['status']=='closed'];net=np.array([p['net_pnl'] for p in closed]);wins=net[net>0];losses=net[net<0]
    gross_net_known=float(net.sum());loss=-losses.sum();gain=wins.sum()
    warmup=bars.is_warmup.to_numpy(dtype=bool) if 'is_warmup' in bars else np.zeros(n,dtype=bool)
    research=np.flatnonzero(~warmup);coverage=int(decisions[-1]-opens[research[0]]) if len(research) else 0
    held_low=held_high=0
    for p in trades:
        lower=p['exit_time_lower'] if p['exit_time_lower'] is not None else int(decisions[-1])
        upper=p['exit_time_upper'] if p['exit_time_upper'] is not None else int(decisions[-1])
        held_low+=lower-p['entry_timestamp'];held_high+=upper-p['entry_timestamp']
    metrics={'signals':len(events),'entries':len(trades),'closed_trades':len(closed),'open_trades':len(active),
        'unresolved_trades':sum(p['status']=='ambiguous_unresolved' for p in trades),'skipped_open_position':sum(e['status']=='skipped_open_position' for e in events),
        'initial_equity':spec.initial_equity,'final_liquidation_equity':float(equity.liquidation_equity.iloc[-1]) if valid_portfolio else None,
        'realized_balance':balance if valid_portfolio else None,'entry_commission_open_positions':sum(p['entry_commission'] for p in active),
        'gross_closed_pnl':sum(p['gross_pnl'] for p in closed) if not unresolved else None,'known_net_closed_pnl':gross_net_known,
        'net_closed_pnl':gross_net_known if not unresolved else None,'win_rate':float(np.mean(net>0)) if len(net) and not unresolved else None,
        'expectancy_account':float(net.mean()) if len(net) and not unresolved else None,'median_trade_account':float(np.median(net)) if len(net) and not unresolved else None,
        'profit_factor':float(gain/loss) if loss and not unresolved else None,'profit_factor_reason':None if loss and not unresolved else 'No closed losses or unresolved outcomes; ratio unavailable',
        'payoff_ratio':float(wins.mean()/abs(losses.mean())) if len(wins) and len(losses) and not unresolved else None,
        'max_drawdown_account':float(-equity.drawdown_account.min()) if valid_portfolio else None,'max_drawdown_pct':float(-equity.drawdown_pct.min()) if valid_portfolio else None,
        'turnover_account_notional':sum(p['entry_notional_account'] for p in trades)+sum(p['exit_notional_account'] for p in closed),
        'long_closed_trades':sum(p['direction']==1 for p in closed),'short_closed_trades':sum(p['direction']==-1 for p in closed),
        'coverage_source_seconds':coverage,'observed_holding_source_seconds_lower':held_low,'observed_holding_source_seconds_upper':held_high,
        'exposure_fraction_lower':held_low/coverage if valid_portfolio and coverage else None,'exposure_fraction_upper':held_high/coverage if valid_portfolio and coverage else None,
        'long_net_closed_pnl':sum(p['net_pnl'] for p in closed if p['direction']==1),'short_net_closed_pnl':sum(p['net_pnl'] for p in closed if p['direction']==-1),
        'sharpe':None,'sortino':None,'annualization_reason':'No justified regular portfolio-return spacing/annualization declared',
        'equity_reason':None if valid_portfolio else 'Independent hypothetical events are not portfolio equity' if independent else 'Intrabar outcomes unresolved; full portfolio equity withheld'}
    recipe=execution_recipe(dataset,(trace,summary),spec)
    metadata={**recipe,'simulation_id':digest(canonical_json(recipe)),'source_manifest':dataset.manifest,'portfolio_curve':not independent,
        'assumptions':['Research-only bid-OHLC linear-contract cost scenario; no orders or tick-fill evidence',
            'Signals enter at first observed open at/after availability; actual-bar gaps are retained',
            'SL/TP gap exits use first available open; intrabar exits use declared ordering and adverse slippage',
            'Intrabar exit timestamps are upper bounds, not known tick times; negative financing uses upper time, positive credits lower time',
            'Unknown exit-bar paths withhold exact MFE/MAE; known full-bar/assumed-fill excursion bounds remain exported',
            'Calendar rollovers use declared source-clock hour and weekday weights, entry < rollover <= exit; historical broker mapping/rates unverified',
            'Spread once through bid/ask fills; no second spread deduction; exit commission included in liquidation marks',
            'Sizing is fixed lots, equity notional or nominal stop risk; volume rounded down/capped to contract limits; gaps/fees/carry can exceed nominal stop risk; no margin model',
            'Exposure uses source-clock duration bounds after leading warm-up, including gaps; independent holding sums are not portfolio exposure',
            'Independent events use initial scenario capital for sizing; no compounded tradable equity/drawdown is produced',
            ('Historical FX uses the latest available declared quote; intrabar exits use the bar-open quote, an approximation, and account-denominated financing is unchanged' if spec.fx_quotes is not None else 'Constant FX conversion is a declared scenario, not historical FX evidence; robust uncertainty and OOS acceptance remain separate')]}
    metadata['fx_quote_id']=spec.fx_quotes.quote_id if spec.fx_quotes is not None else None
    base_fields=['trade_number','origin_index','decision_timestamp','entry_index','entry_timestamp','direction','lots','entry_price','status','net_pnl','entry_commission','exit_commission']
    progress(n,n)
    return {'trades':pd.DataFrame(trades) if trades else pd.DataFrame(columns=base_fields),
        'events':pd.DataFrame(events,columns=['origin_index','decision_timestamp','action','entry_index','status']),
        'equity':equity,'summary':metrics,'metadata':metadata,'input_bars':bars.copy(deep=True),
        'input_signals':trace[['bar_open_timestamp','signal_action','signal_eligible']].copy(deep=True)}
