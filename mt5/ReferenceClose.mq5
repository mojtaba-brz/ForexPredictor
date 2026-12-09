#property strict
#property version "1.000"
#property indicator_separate_window
#property indicator_buffers 1
#property indicator_plots 1
#property indicator_label1 "Reference completed close"
#property indicator_type1 DRAW_LINE
#property indicator_color1 clrSteelBlue
// This supplied reference has no parameters and no shift. Its closed buffer
// must equal CopyRates.close exactly. The forming candle is intentionally empty.
double values[];
int OnInit()
  {
   SetIndexBuffer(0,values,INDICATOR_DATA);
   ArraySetAsSeries(values,false);
   PlotIndexSetDouble(0,PLOT_EMPTY_VALUE,EMPTY_VALUE);
   return INIT_SUCCEEDED;
  }
int OnCalculate(const int rates_total,const int prev_calculated,const datetime &time[],
                const double &open[],const double &high[],const double &low[],const double &close[],
                const long &tick_volume[],const long &volume[],const int &spread[])
  {
   ArraySetAsSeries(close,false);
   for(int i=0;i<rates_total-1;i++) values[i]=close[i];
   if(rates_total>0) values[rates_total-1]=EMPTY_VALUE;
   return rates_total;
  }
