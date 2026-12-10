// Protocol-2 helpers. One IND_CUSTOM handle, explicit inputs, selected buffers.
int protocol_version=1;
int selected_indices[];
int selected_plot_shifts[];
string configuration_id="", configuration_json="{}", buffers_json="[]";
string parameters_hash="", buffers_hash="";
MqlParam supplied_parameters[];

bool DecodeHex(string text,string &decoded)
  {
   decoded="";
   if(text=="-") return true;
   int length=StringLen(text);
   if(length>32768 || length%2!=0 || !IsHex(text,length)) return false;
   uchar bytes[];
   ArrayResize(bytes,length/2);
   for(int i=0;i<length;i+=2)
     {
      int value=0;
      for(int j=0;j<2;j++)
        {
         ushort c=StringGetCharacter(text,i+j);
         value=value*16+(c<='9' ? c-'0' : c-'a'+10);
        }
      if(value==0) return false;
      bytes[i/2]=(uchar)value;
     }
   decoded=CharArrayToString(bytes,0,WHOLE_ARRAY,CP_UTF8);
   uchar roundtrip[];
   int count=StringToCharArray(decoded,roundtrip,0,WHOLE_ARRAY,CP_UTF8)-1;
   if(count!=ArraySize(bytes)) return false;
   for(int i=0;i<count;i++) if(bytes[i]!=roundtrip[i]) return false;
   return true;
  }

bool ValidReal(string text)
  {
   int i=0,n=StringLen(text),digits=0;
   if(n==0) return false;
   if(StringGetCharacter(text,i)=='-' || StringGetCharacter(text,i)=='+') i++;
   while(i<n && StringGetCharacter(text,i)>='0' && StringGetCharacter(text,i)<='9') { i++; digits++; }
   if(i<n && StringGetCharacter(text,i)=='.')
     {
      i++;
      while(i<n && StringGetCharacter(text,i)>='0' && StringGetCharacter(text,i)<='9') { i++; digits++; }
     }
   if(digits==0) return false;
   if(i<n && (StringGetCharacter(text,i)=='e' || StringGetCharacter(text,i)=='E'))
     {
      i++; digits=0;
      if(i<n && (StringGetCharacter(text,i)=='-' || StringGetCharacter(text,i)=='+')) i++;
      while(i<n && StringGetCharacter(text,i)>='0' && StringGetCharacter(text,i)<='9') { i++; digits++; }
      if(digits==0) return false;
     }
   return i==n && MathIsValidNumber(StringToDouble(text));
  }

bool ReadTypedParameter(int type,string text,MqlParam &parameter)
  {
   if(type<1 || type>14) return false;
   parameter.type=(ENUM_DATATYPE)type;
   if(type==TYPE_STRING) { parameter.string_value=text; return true; }
   if(type==TYPE_DOUBLE || type==TYPE_FLOAT)
     {
      if(!ValidReal(text)) return false;
      parameter.double_value=StringToDouble(text);
      if(type==TYPE_FLOAT) parameter.double_value=(double)(float)parameter.double_value;
      return MathIsValidNumber(parameter.double_value);
     }
   bool negative=StringSubstr(text,0,1)=="-";
   string digits=negative ? StringSubstr(text,1) : text;
   if(StringLen(digits)>20 || !IsInteger(digits)) return false;
   ulong magnitude=0,limit=(ulong)-1;
   for(int i=0;i<StringLen(digits);i++)
     {
      ulong digit=(ulong)(StringGetCharacter(digits,i)-'0');
      if(magnitude>(limit-digit)/10) return false;
      magnitude=magnitude*10+digit;
     }
   if(type==TYPE_ULONG)
     {
      if(negative) return false;
      parameter.integer_value=(long)magnitude;
      return true;
     }
   ulong signed_max=9223372036854775807;
   if((!negative && magnitude>signed_max) || (negative && magnitude>signed_max+1)) return false;
   long value=(long)magnitude;
   if(negative) value=(magnitude==signed_max+1 ? (long)(signed_max+1) : -value);
   if(type==TYPE_BOOL && value!=0 && value!=1) return false;
   if(type==TYPE_CHAR && (value<-128 || value>127)) return false;
   if(type==TYPE_UCHAR && (value<0 || value>255)) return false;
   if(type==TYPE_SHORT && (value<-32768 || value>32767)) return false;
   if(type==TYPE_USHORT && (value<0 || value>65535)) return false;
   if(type==TYPE_COLOR && (value<-1 || value>4294967295)) return false;
   if(type==TYPE_INT && (value<-2147483648 || value>2147483647)) return false;
   if(type==TYPE_UINT && (value<0 || value>4294967295)) return false;
   if(type==TYPE_DATETIME && (value<0 || value>32503680000)) return false;
   parameter.integer_value=value;
   return true;
  }

bool ReadConfigured(string &fields[])
  {
   configuration_id=fields[14]; parameters_hash=fields[15]; buffers_hash=fields[16];
   if(!IsHex(configuration_id,64) || !IsHex(parameters_hash,64) || !IsHex(buffers_hash,64)) return false;
   string path=JobPath();
   if(ShaFile(path+"configuration.json")!=configuration_id || ShaFile(path+"parameters.csv")!=parameters_hash
      || ShaFile(path+"buffers.csv")!=buffers_hash) return false;
   int config=FileOpen(path+"configuration.json",FILE_READ|FILE_BIN);
   if(config==INVALID_HANDLE) return false;
   ulong size=FileSize(config);
   if(size>1048576) { FileClose(config); return false; }
   uchar document[];
   ArrayResize(document,(int)size);
   uint read=FileReadArray(config,document);
   FileClose(config);
   if(read!=(uint)size) return false;
   configuration_json=CharArrayToString(document,0,WHOLE_ARRAY,CP_UTF8);
   if(ShaText(configuration_json)!=configuration_id) return false;
   int file=FileOpen(path+"parameters.csv",FILE_READ|FILE_TXT|FILE_ANSI,0,CP_UTF8);
   if(file==INVALID_HANDLE) return false;
   bool valid=FileReadString(file)=="position,mql_type,value_utf8_hex";
   ArrayResize(supplied_parameters,1);
   supplied_parameters[0].type=TYPE_STRING;
   supplied_parameters[0].string_value="\\Indicators\\"+indicator_path;
   while(valid && !FileIsEnding(file))
     {
      string line=FileReadString(file);
      if(line=="") continue;
      string values[],decoded;
      int position=ArraySize(supplied_parameters)-1;
      if(position>=63 || StringSplit(line,',',values)!=3 || values[0]!=(string)position
         || !IsInteger(values[1]) || !DecodeHex(values[2],decoded)) { valid=false; break; }
      ArrayResize(supplied_parameters,position+2);
      valid=ReadTypedParameter((int)StringToInteger(values[1]),decoded,supplied_parameters[position+1]);
     }
   FileClose(file);
   if(!valid || ShaFile(path+"parameters.csv")!=parameters_hash) return false;
   string indices[];
   int count=StringSplit(fields[9],';',indices);
   if(count<1 || count>32) return false;
   ArrayResize(selected_indices,count);
   ArrayResize(selected_plot_shifts,count);
   for(int i=0;i<count;i++)
     {
      if(!IsInteger(indices[i])) return false;
      selected_indices[i]=(int)StringToInteger(indices[i]);
      if(selected_indices[i]<0 || selected_indices[i]>511 || indices[i]!=(string)selected_indices[i]) return false;
      for(int j=0;j<i;j++) if(selected_indices[i]==selected_indices[j]) return false;
     }
   buffer_index=selected_indices[0];
   file=FileOpen(path+"buffers.csv",FILE_READ|FILE_TXT|FILE_ANSI,0,CP_UTF8);
   if(file==INVALID_HANDLE) return false;
   valid=FileReadString(file)=="index,name_utf8_hex,role,plot_shift,availability_lag_bars,sentinels";
   buffers_json="[";
   int row=0;
   while(valid && !FileIsEnding(file))
     {
      string line=FileReadString(file);
      if(line=="") continue;
      string values[],name;
      if(row>=count || StringSplit(line,',',values)!=6 || values[0]!=(string)selected_indices[row]
         || !DecodeHex(values[1],name)
         || StringFind("|numeric_line|numeric_histogram|band|color_index|arrow|auxiliary|unknown_numeric|","|"+values[2]+"|")<0)
        { valid=false; break; }
      MqlParam shift,lag;
      if(!ReadTypedParameter(TYPE_INT,values[3],shift) || !ReadTypedParameter(TYPE_INT,values[4],lag)
         || shift.integer_value<-100000 || shift.integer_value>100000 || lag.integer_value<0 || lag.integer_value>100000
         || values[3]!=(string)shift.integer_value || values[4]!=(string)lag.integer_value)
        { valid=false; break; }
      selected_plot_shifts[row]=(int)shift.integer_value;
      string sentinels="[";
      if(values[5]!="-")
        {
         string numbers[];
         int ns=StringSplit(values[5],'|',numbers);
         if(ns<1 || ns>16) { valid=false; break; }
         for(int k=0;k<ns;k++)
           {
            if(!ValidReal(numbers[k])) { valid=false; break; }
            if(k>0) sentinels+=",";
            sentinels+=StringFormat("%.17g",StringToDouble(numbers[k]));
           }
        }
      sentinels+="]";
      if(row>0) buffers_json+=",";
      buffers_json+="{\"configuration_id\":"+Quote(configuration_id)+",\"index\":"+values[0]+",\"name\":"+Quote(name)
                   +",\"role\":"+Quote(values[2])+",\"plot_shift\":"+values[3]+",\"availability_lag_bars\":"+values[4]+",\"sentinels\":"+sentinels+"}";
      row++;
     }
   FileClose(file);
   buffers_json+="]";
   return valid && row==count && ShaFile(path+"buffers.csv")==buffers_hash;
  }
