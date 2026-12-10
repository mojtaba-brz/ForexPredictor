#property strict
#property version "1.000"
#property indicator_separate_window
#property indicator_buffers 4
#property indicator_plots 3
#property indicator_type1 DRAW_LINE
#property indicator_type2 DRAW_LINE
#property indicator_type3 DRAW_LINE
// Source-available research examples, not trading recommendations.
enum ENUM_PROFILE_FAMILY { FAMILY_MA=0,FAMILY_OSCILLATOR=1,FAMILY_CROSSOVER=2,FAMILY_COLOR=3,FAMILY_BANDS=4 };
input ENUM_PROFILE_FAMILY InpFamily=FAMILY_MA;
input int InpFastPeriod=5;
input int InpSlowPeriod=10;
input double InpBandWidth=2.0;
input ENUM_APPLIED_PRICE InpPrice=PRICE_CLOSE;
double first[],second[],third[],unused[];

int OnInit()
  {
   if(InpFamily<0 || InpFamily>4 || InpFastPeriod<1 || InpFastPeriod>5000
      || InpSlowPeriod<1 || InpSlowPeriod>5000 || !MathIsValidNumber(InpBandWidth)
      || InpBandWidth<0 || InpBandWidth>20 || InpPrice<PRICE_CLOSE || InpPrice>PRICE_WEIGHTED)
      return INIT_PARAMETERS_INCORRECT;
   SetIndexBuffer(0,first,INDICATOR_DATA);
   SetIndexBuffer(1,second,InpFamily==FAMILY_COLOR ? INDICATOR_COLOR_INDEX : INDICATOR_DATA);
   SetIndexBuffer(2,third,INDICATOR_DATA); SetIndexBuffer(3,unused,INDICATOR_DATA);
   ArraySetAsSeries(first,false);ArraySetAsSeries(second,false);ArraySetAsSeries(third,false);ArraySetAsSeries(unused,false);
   PlotIndexSetInteger(0,PLOT_DRAW_TYPE,InpFamily==FAMILY_COLOR ? DRAW_COLOR_HISTOGRAM : InpFamily==FAMILY_OSCILLATOR ? DRAW_HISTOGRAM : DRAW_LINE);
   PlotIndexSetInteger(1,PLOT_DRAW_TYPE,InpFamily==FAMILY_CROSSOVER || InpFamily==FAMILY_BANDS ? DRAW_LINE : DRAW_NONE);
   PlotIndexSetInteger(2,PLOT_DRAW_TYPE,InpFamily==FAMILY_BANDS ? DRAW_LINE : DRAW_NONE);
   if(InpFamily==FAMILY_COLOR)
     {
      PlotIndexSetInteger(0,PLOT_COLOR_INDEXES,3);
      PlotIndexSetInteger(0,PLOT_LINE_COLOR,0,clrLime);
      PlotIndexSetInteger(0,PLOT_LINE_COLOR,1,clrMagenta);
      PlotIndexSetInteger(0,PLOT_LINE_COLOR,2,clrGray);
     }
   for(int i=0;i<3;i++) PlotIndexSetDouble(i,PLOT_EMPTY_VALUE,EMPTY_VALUE);
   return INIT_SUCCEEDED;
  }

void UpdateWindow(double &source[],int i,int period,double &mean,double &m2)
  {
   if(i>=period-1 && i%512==0)
     {
      mean=0;m2=0;int n=0;
      for(int j=i-period+1;j<=i;j++) { n++;double delta=source[j]-mean;mean+=delta/n;m2+=delta*(source[j]-mean); }
     }
   else if(i<period)
     {
      double delta=source[i]-mean;mean+=delta/(i+1);m2+=delta*(source[i]-mean);
     }
   else if(period==1) { mean=source[i];m2=0; }
   else
     {
      double old=source[i-period],previous=mean;
      mean=(period*mean-old)/(period-1);m2-=(old-previous)*(old-mean);
      double delta=source[i]-mean;mean+=delta/period;m2+=delta*(source[i]-mean);
     }
  }

int OnCalculate(const int rates_total,const int prev_calculated,const datetime &time[],
                const double &open[],const double &high[],const double &low[],const double &close[],
                const long &tick_volume[],const long &volume[],const int &spread[])
  {
   ArraySetAsSeries(open,false);ArraySetAsSeries(high,false);ArraySetAsSeries(low,false);ArraySetAsSeries(close,false);
   double source[];ArrayResize(source,rates_total);
   double fast=0,slow=0,fast_m2=0,slow_m2=0;
   for(int i=0;i<rates_total;i++)
     {
      first[i]=EMPTY_VALUE;second[i]=EMPTY_VALUE;third[i]=EMPTY_VALUE;unused[i]=EMPTY_VALUE;
      source[i]=(InpPrice==PRICE_OPEN ? open[i] : InpPrice==PRICE_HIGH ? high[i] : InpPrice==PRICE_LOW ? low[i]
                 : InpPrice==PRICE_MEDIAN ? (high[i]+low[i])/2 : InpPrice==PRICE_TYPICAL ? (high[i]+low[i]+close[i])/3
                 : InpPrice==PRICE_WEIGHTED ? (high[i]+low[i]+2*close[i])/4 : close[i]);
      if(i==rates_total-1) break; // current forming observation is never published
      UpdateWindow(source,i,InpFastPeriod,fast,fast_m2);UpdateWindow(source,i,InpSlowPeriod,slow,slow_m2);
      if(InpFamily==FAMILY_COLOR && i>0)
        { first[i]=source[i]-source[i-1];second[i]=(first[i]>0 ? 0 : first[i]<0 ? 1 : 2); }
      else if(InpFamily==FAMILY_MA && i>=InpFastPeriod-1) first[i]=fast;
      else if(InpFamily==FAMILY_OSCILLATOR && i>=MathMax(InpFastPeriod,InpSlowPeriod)-1) first[i]=fast-slow;
      else if(InpFamily==FAMILY_CROSSOVER)
        { if(i>=InpFastPeriod-1) first[i]=fast;if(i>=InpSlowPeriod-1) second[i]=slow; }
      else if(InpFamily==FAMILY_BANDS && i>=InpFastPeriod-1)
        { double width=InpBandWidth*MathSqrt(MathMax(0,fast_m2)/InpFastPeriod);first[i]=fast;second[i]=fast+width;third[i]=fast-width; }
     }
   return rates_total;
  }
