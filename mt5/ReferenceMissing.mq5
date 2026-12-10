#property strict
#property version "1.000"
#property indicator_separate_window
#property indicator_buffers 1
#property indicator_plots 1
#property indicator_label1 "Reference missing/zero/sentinel"
#property indicator_type1 DRAW_LINE
#property indicator_color1 clrSteelBlue
// Deterministic research fixture, independent of history-array starting index.
// For closed bars, (bar timestamp / PeriodSeconds) % 5 selects:
// 0 EMPTY_VALUE, 1 valid zero, 2 custom sentinel -999, 3 close, 4 -close.
// The custom sentinel is a plot policy; raw extraction must preserve -999.
double values[];
int OnInit()
  {
   if(PeriodSeconds(_Period)<=0) return INIT_FAILED;
   SetIndexBuffer(0,values,INDICATOR_DATA);
   ArraySetAsSeries(values,false);
   PlotIndexSetDouble(0,PLOT_EMPTY_VALUE,-999.0);
   IndicatorSetString(INDICATOR_SHORTNAME,"IndicatorLab ReferenceMissing");
   IndicatorSetInteger(INDICATOR_DIGITS,_Digits);
   return INIT_SUCCEEDED;
  }
int OnCalculate(const int rates_total,const int prev_calculated,const datetime &time[],
                const double &open[],const double &high[],const double &low[],const double &close[],
                const long &tick_volume[],const long &volume[],const int &spread[])
  {
   ArraySetAsSeries(time,false);
   ArraySetAsSeries(close,false);
   int seconds=PeriodSeconds(_Period);
   for(int i=0;i<rates_total-1;i++)
     {
      int code=(int)(((long)time[i]/seconds)%5);
      if(code==0) values[i]=EMPTY_VALUE;
      else if(code==1) values[i]=0.0;
      else if(code==2) values[i]=-999.0;
      else if(code==3) values[i]=close[i];
      else values[i]=-close[i];
     }
   if(rates_total>0) values[rates_total-1]=EMPTY_VALUE;
   return rates_total;
  }
