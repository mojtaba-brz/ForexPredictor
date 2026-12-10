#property strict
#property version "1.000"
#property indicator_separate_window
#property indicator_buffers 2
#property indicator_plots 2
#property indicator_type1 DRAW_LINE
#property indicator_type2 DRAW_LINE
#property indicator_label1 "Typed affine close"
#property indicator_label2 "Typed string length"
// Test fixture: all primitive MQL input types, plus an enum represented as INT.
input bool InpFlag=false;
input char InpChar=0;
input uchar InpUChar=0;
input short InpShort=0;
input ushort InpUShort=0;
input color InpColor=clrNONE;
input int InpOffset=0;
input uint InpUInt=0;
input datetime InpDate=0;
input long InpLong=0;
input ulong InpULong=0;
input float InpFloat=0;
input double InpScale=1;
input string InpText="default";
input ENUM_APPLIED_PRICE InpEnum=PRICE_CLOSE;
double affine[],length[];
int OnInit()
  {
   SetIndexBuffer(0,affine,INDICATOR_DATA);
   SetIndexBuffer(1,length,INDICATOR_DATA);
   ArraySetAsSeries(affine,false);
   ArraySetAsSeries(length,false);
   return INIT_SUCCEEDED;
  }
int OnCalculate(const int rates_total,const int prev_calculated,const datetime &time[],
                const double &open[],const double &high[],const double &low[],const double &close[],
                const long &tick_volume[],const long &volume[],const int &spread[])
  {
   ArraySetAsSeries(close,false);
   for(int i=0;i<rates_total-1;i++)
     {
      affine[i]=close[i]*InpScale+InpOffset+(InpFlag ? 1.0 : 0.0);
      length[i]=(double)StringLen(InpText);
     }
   if(rates_total>0) { affine[rates_total-1]=EMPTY_VALUE; length[rates_total-1]=EMPTY_VALUE; }
   return rates_total;
  }
