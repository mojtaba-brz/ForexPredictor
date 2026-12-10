#property strict
#property version "1.000"
#property indicator_separate_window
#property indicator_buffers 2
#property indicator_plots 2
#property indicator_type1 DRAW_LINE
#property indicator_type2 DRAW_LINE
#property indicator_label1 "Declared shifted close"
#property indicator_label2 "Declared delayed confirmation"
// Test-only deterministic timing fixture. Buffer 1 is historically backfilled
// after InpConfirmationBars future source closes; its declared lag is mandatory.
input int InpPlotShift=0;
input int InpConfirmationBars=2;
double shifted[],confirmed[];
int OnInit()
  {
   if(InpPlotShift<-100000 || InpPlotShift>100000 || InpConfirmationBars<0 || InpConfirmationBars>100000)
      return INIT_PARAMETERS_INCORRECT;
   SetIndexBuffer(0,shifted,INDICATOR_DATA);
   SetIndexBuffer(1,confirmed,INDICATOR_DATA);
   ArraySetAsSeries(shifted,false); ArraySetAsSeries(confirmed,false);
   PlotIndexSetInteger(0,PLOT_SHIFT,InpPlotShift);
   PlotIndexSetInteger(1,PLOT_SHIFT,-InpPlotShift);
   PlotIndexSetDouble(0,PLOT_EMPTY_VALUE,EMPTY_VALUE);
   PlotIndexSetDouble(1,PLOT_EMPTY_VALUE,EMPTY_VALUE);
   return INIT_SUCCEEDED;
  }
int OnCalculate(const int rates_total,const int prev_calculated,const datetime &time[],
                const double &open[],const double &high[],const double &low[],const double &close[],
                const long &tick_volume[],const long &volume[],const int &spread[])
  {
   ArraySetAsSeries(close,false);
   for(int i=0;i<rates_total;i++)
     {
      shifted[i]=(i<rates_total-1 ? close[i] : EMPTY_VALUE);
      confirmed[i]=(i+InpConfirmationBars<rates_total-1 ? close[i+InpConfirmationBars] : EMPTY_VALUE);
     }
   return rates_total;
  }
