#property strict
#property version "1.000"
#property indicator_separate_window
#property indicator_buffers 1
#property indicator_plots 1
#property indicator_type1 DRAW_LINE
#property indicator_label1 "Source affine transform"
// Short OnCalculate fixture. Native Apply to may be price or a parent handle.
input double InpScale=2.0;
input double InpOffset=1.0;
double values[];
int OnInit()
  {
   SetIndexBuffer(0,values,INDICATOR_DATA);ArraySetAsSeries(values,false);
   PlotIndexSetDouble(0,PLOT_EMPTY_VALUE,EMPTY_VALUE);
   return INIT_SUCCEEDED;
  }
int OnCalculate(const int rates_total,const int prev_calculated,const int begin,const double &price[])
  {
   ArraySetAsSeries(price,false);
   PlotIndexSetInteger(0,PLOT_DRAW_BEGIN,begin);
   for(int i=0;i<rates_total;i++)
      values[i]=(i<begin || i==rates_total-1 || price[i]==EMPTY_VALUE || !MathIsValidNumber(price[i])
                 ? EMPTY_VALUE : price[i]*InpScale+InpOffset);
   return rates_total;
  }
