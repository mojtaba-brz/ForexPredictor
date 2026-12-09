#property strict
#property version "1.001"
#property description "Research-only file extraction worker. No order submission."
// Attach ONE worker to an ordinary chart in the explicitly selected terminal.
// Historical, zero-shift, same-timeframe, one-buffer extraction only.
// Dynamic custom paths are NOT supported in the Strategy Tester by this pilot.

const string ROOT="IndicatorLab\\v1\\";
const string HEADER="protocol_version,job_id,terminal_id,symbol,timeframe_code,start,stop,kind,indicator_path,buffer_index,ma_period,warmup_rows,max_attempts,indicator_sha256";
int worker_lock=INVALID_HANDLE, indicator_handle=INVALID_HANDLE, attempt=0;
string job="", terminal_id="", symbol="", kind="", indicator_path="", indicator_hash="";
string failure="", parameters_json="[]";
ENUM_TIMEFRAMES timeframe=PERIOD_H1;
datetime range_start=0,range_stop=0;
int buffer_index=0,ma_period=14,warmup_rows=20,max_attempts=30;

string Quote(string value)
  {
   StringReplace(value,"\\","\\\\");
   StringReplace(value,"\"","\\\"");
   StringReplace(value,"\r","\\r");
   StringReplace(value,"\n","\\n");
   StringReplace(value,"\t","\\t");
   return "\""+value+"\"";
  }

string ShaBytes(uchar &data[])
  {
   uchar key[],result[];
   if(CryptEncode(CRYPT_HASH_SHA256,data,key,result)!=32) return "";
   string hash="";
   for(int i=0;i<ArraySize(result);i++) hash+=StringFormat("%02x",(uint)result[i]);
   return hash;
  }

string ShaText(string value)
  {
   uchar bytes[];
   int count=StringToCharArray(value,bytes,0,WHOLE_ARRAY,CP_UTF8);
   if(count<=0) return "";
   ArrayResize(bytes,count-1);
   return ShaBytes(bytes);
  }

string ShaFile(string path)
  {
   int file=FileOpen(path,FILE_READ|FILE_BIN);
   if(file==INVALID_HANDLE) return "";
   ulong size=FileSize(file);
   if(size<1 || size>268435456) { FileClose(file); return ""; }
   uchar bytes[];
   ArrayResize(bytes,(int)size);
   uint read=FileReadArray(file,bytes);
   FileClose(file);
   if(read!=(uint)size) return "";
   return ShaBytes(bytes);
  }

bool WriteAtomic(string path,string content)
  {
   int file=FileOpen(path+".tmp",FILE_WRITE|FILE_TXT|FILE_ANSI,0,CP_UTF8);
   if(file==INVALID_HANDLE) return false;
   uint written=FileWriteString(file,content);
   FileFlush(file);
   FileClose(file);
   if(written==0) return false;
   return FileMove(path+".tmp",0,path,FILE_REWRITE);
  }

string JobPath() { return ROOT+"jobs\\"+job+"\\"; }

bool Status(string state,string detail)
  {
   return WriteAtomic(JobPath()+"status.json","{\"protocol_version\":1,\"job_id\":"+Quote(job)
                      +",\"state\":"+Quote(state)+",\"attempt\":"+(string)attempt
                      +",\"max_attempts\":"+(string)max_attempts+",\"detail\":"+Quote(detail)+"}\n");
  }

void ReleaseJob()
  {
   if(indicator_handle!=INVALID_HANDLE) IndicatorRelease(indicator_handle);
   indicator_handle=INVALID_HANDLE;
   job="";
   attempt=0;
   parameters_json="[]";
  }

void Finish(string state,string detail)
  {
   if(!Status(state,detail))
     {
      Print("IndicatorLab: failed to persist final status; mailbox retained. ",detail);
      EventKillTimer();
      return;
     }
   Print("IndicatorLab job ",job," ",state,": ",detail);
   if(!FileDelete(ROOT+"request.csv"))
     {
      Print("IndicatorLab: request cleanup failed; detach worker and inspect mailbox.");
      EventKillTimer();
      return;
     }
   ReleaseJob();
  }

bool IsHex(string value,int length)
  {
   if(StringLen(value)!=length) return false;
   for(int i=0;i<length;i++)
     {
      ushort c=StringGetCharacter(value,i);
      if(!((c>='0' && c<='9') || (c>='a' && c<='f'))) return false;
     }
   return true;
  }

bool IsInteger(string value)
  {
   if(StringLen(value)==0) return false;
   for(int i=0;i<StringLen(value);i++)
     {
      ushort c=StringGetCharacter(value,i);
      if(c<'0' || c>'9') return false;
     }
   return true;
  }

// Flat, headered CSV protocol. Python rejects commas/quotes in these fields.
bool ReadRequest()
  {
   int file=FileOpen(ROOT+"request.csv",FILE_READ|FILE_TXT|FILE_ANSI,0,CP_UTF8);
   if(file==INVALID_HANDLE) return false;
   string header=FileReadString(file),line=FileReadString(file);
   bool extra=false;
   while(!FileIsEnding(file)) if(StringLen(FileReadString(file))>0) extra=true;
   FileClose(file);
   string fields[];
   int n=StringSplit(line,',',fields);
   if(header!=HEADER || n!=14 || extra || !IsHex(fields[1],32))
     {
      Print("IndicatorLab: malformed request; retained for inspection (not executed).");
      return false;
     }
   job=fields[1];
   int integer_fields[]={0,4,5,6,9,10,11,12};
   for(int i=0;i<ArraySize(integer_fields);i++)
      if(!IsInteger(fields[integer_fields[i]])) { Finish("failed","invalid integer field"); return false; }
   terminal_id=fields[2];
   symbol=fields[3];
   timeframe=(ENUM_TIMEFRAMES)StringToInteger(fields[4]);
   range_start=(datetime)StringToInteger(fields[5]);
   range_stop=(datetime)StringToInteger(fields[6]);
   kind=fields[7];
   indicator_path=fields[8];
   buffer_index=(int)StringToInteger(fields[9]);
   ma_period=(int)StringToInteger(fields[10]);
   warmup_rows=(int)StringToInteger(fields[11]);
   max_attempts=(int)StringToInteger(fields[12]);
   indicator_hash=fields[13];
   string data_path=TerminalInfoString(TERMINAL_DATA_PATH);
   StringToLower(data_path);
   string expected_id=StringSubstr(ShaText(data_path),0,16);
   if(fields[0]!="1" || terminal_id!=expected_id || PeriodSeconds(timeframe)<=0
      || timeframe==PERIOD_CURRENT || timeframe==PERIOD_MN1 || range_start<=0 || range_stop<=range_start
      || StringLen(symbol)==0 || warmup_rows<0 || warmup_rows>100000 || max_attempts<1 || max_attempts>300
      || buffer_index<0 || buffer_index>511 || ma_period<1 || ma_period>10000)
     { Finish("failed","unsupported version, terminal identity, timeframe, range or bounds"); return false; }
   if(kind!="builtin_ma" && kind!="custom_default")
     { Finish("failed","unsupported indicator kind"); return false; }
   if(kind=="builtin_ma" && (buffer_index!=0 || indicator_path!=""))
     { Finish("failed","built-in MA requires buffer 0 and no custom path"); return false; }
   if(kind=="custom_default" && (!IsHex(indicator_hash,64) || StringLen(indicator_path)==0
      || StringFind(indicator_path,"..")>=0 || StringFind(indicator_path,":")>=0
      || StringFind(indicator_path,"\"")>=0 || StringSubstr(indicator_path,0,1)=="\\"
      || StringSubstr(indicator_path,0,1)=="/"))
     { Finish("failed","unsafe or unhashed custom indicator path"); return false; }
   if(!Status("acknowledged","worker accepted protocol v1 request")) { EventKillTimer(); return false; }
   return true;
  }

bool CreateHandle()
  {
   if(!SymbolSelect(symbol,true)) { failure="SymbolSelect failed: "+(string)GetLastError(); return false; }
   ResetLastError();
   if(kind=="builtin_ma") indicator_handle=iMA(symbol,timeframe,ma_period,0,MODE_SMA,PRICE_CLOSE);
   // The profile/hash is relative to Indicators, not to the worker's directory.
   // Avoid iCustom's caller-directory-first fallback and EX5 name shadowing.
   else indicator_handle=iCustom(symbol,timeframe,"\\Indicators\\"+indicator_path);
   if(indicator_handle==INVALID_HANDLE)
     { failure="indicator handle unavailable: "+(string)GetLastError(); return false; }
   MqlParam parameters[];
   ENUM_INDICATOR indicator_type;
   int n=IndicatorParameters(indicator_handle,indicator_type,parameters);
   if(n<0)
     { failure="IndicatorParameters failed: "+(string)GetLastError(); return false; }
   parameters_json="[";
   for(int i=0;i<n;i++)
     {
      if(i>0) parameters_json+=",";
      string value;
      if(parameters[i].type==TYPE_STRING) value=Quote(parameters[i].string_value);
      else if(parameters[i].type==TYPE_DOUBLE || parameters[i].type==TYPE_FLOAT)
         value=StringFormat("%.17g",parameters[i].double_value);
      else value=(string)parameters[i].integer_value;
      parameters_json+="{\"position\":"+(string)i+",\"mql_type\":"+(string)parameters[i].type+",\"value\":"+value+"}";
     }
   parameters_json+="]";
   return true;
  }

bool EqualRates(MqlRates &a,MqlRates &b)
  {
   return a.time==b.time && a.open==b.open && a.high==b.high && a.low==b.low && a.close==b.close
          && a.tick_volume==b.tick_volume && a.real_volume==b.real_volume && a.spread==b.spread;
  }

bool Extract()
  {
   ResetLastError();
   // Trigger asynchronous history requests even if the series is not ready yet.
   datetime forming=iTime(symbol,timeframe,0);
   if(forming<=0) { failure="no current bar/history: "+(string)GetLastError(); return false; }
   datetime stop=(datetime)MathMin((long)range_stop,(long)forming-1);
   MqlRates rates[];
   ArraySetAsSeries(rates,false);
   int n=CopyRates(symbol,timeframe,range_start,stop,rates);
   if(n<=warmup_rows || n>100000)
     { failure="insufficient or oversized history: count="+(string)n+", error="+(string)GetLastError(); return false; }
   if(!SeriesInfoInteger(symbol,timeframe,SERIES_SYNCHRONIZED))
     { failure="price series not synchronized"; return false; }
   if(BarsCalculated(indicator_handle)<n)
     { failure="indicator calculation pending: "+(string)GetLastError(); return false; }
   datetime times[];
   ArraySetAsSeries(times,false);
   int nt=CopyTime(symbol,timeframe,rates[0].time,rates[n-1].time,times);
   double values[];
   ArraySetAsSeries(values,false);
   int nv=CopyBuffer(indicator_handle,buffer_index,rates[0].time,rates[n-1].time,values);
   if(nt!=n || nv!=n)
     { failure="CopyTime/CopyBuffer incomplete; not proof of absent buffer: times="+(string)nt
               +", values="+(string)nv+", expected="+(string)n+", error="+(string)GetLastError(); return false; }
   MqlRates checked[];
   ArraySetAsSeries(checked,false);
   if(CopyRates(symbol,timeframe,rates[0].time,rates[n-1].time,checked)!=n
      || iTime(symbol,timeframe,0)!=forming)
     { failure="history/current bar changed during extraction"; return false; }
   for(int i=0;i<n;i++)
     {
      if(times[i]!=rates[i].time || !EqualRates(rates[i],checked[i])
         || (i>0 && rates[i].time<=rates[i-1].time))
        { failure="timestamp/OHLC alignment changed"; return false; }
     }
   int last_shift=iBarShift(symbol,timeframe,rates[n-1].time,true);
   if(last_shift<1) { failure="latest extracted bar is not a verified closed bar"; return false; }
   datetime next_open=iTime(symbol,timeframe,last_shift-1);
   datetime snapshot=TimeCurrent();
   if(next_open<=rates[n-1].time || next_open>snapshot)
     { failure="next actual open/decision time unavailable"; return false; }
   string path=JobPath();
   int file=FileOpen(path+"data.csv.tmp",FILE_WRITE|FILE_TXT|FILE_ANSI,0,CP_UTF8);
   if(file==INVALID_HANDLE) { failure="cannot open output: "+(string)GetLastError(); return false; }
   bool written=FileWriteString(file,"bar_open_timestamp,decision_timestamp,open,high,low,close,tick_volume,real_volume,spread_points,buffer_0\n")>0;
   int missing=0;
   for(int i=0;i<n;i++)
     {
      if(IsStopped() || FileIsExist(path+"cancel"))
        { FileClose(file); failure="cancel requested during output"; return false; }
      datetime decision=(i+1<n ? rates[i+1].time : next_open);
      string value;
      if(values[i]==EMPTY_VALUE || !MathIsValidNumber(values[i]))
        { value="NA"; missing++; }
      else value=StringFormat("%.17g",values[i]);
      string row=(string)(long)rates[i].time+","+(string)(long)decision+","
                 +StringFormat("%.17g,%.17g,%.17g,%.17g",rates[i].open,rates[i].high,rates[i].low,rates[i].close)
                 +","+(string)rates[i].tick_volume+","+(string)rates[i].real_volume+","
                 +(string)rates[i].spread+","+value+"\n";
      if(FileWriteString(file,row)==0) written=false;
     }
   FileFlush(file);
   FileClose(file);
   if(!written || !FileMove(path+"data.csv.tmp",0,path+"data.csv",FILE_REWRITE))
     { failure="output write/rename failed"; return false; }
   string data_hash=ShaFile(path+"data.csv");
   if(data_hash=="") { failure="data checksum failed"; return false; }
   string tf=EnumToString(timeframe);
   StringReplace(tf,"PERIOD_","");
   string feed=AccountInfoString(ACCOUNT_SERVER)+"|"+AccountInfoString(ACCOUNT_COMPANY);
   string source_id=ShaText(terminal_id+"|"+feed);
   string manifest="{\"protocol_version\":1,\"job_id\":"+Quote(job)+",\"source_id\":"+Quote(source_id)
      +",\"symbol\":"+Quote(symbol)+",\"timeframe\":"+Quote(tf)
      +",\"clock_semantics\":\"MQL5 raw source datetime; broker wall-clock/UTC mapping UNVERIFIED\""
      +",\"snapshot_time\":"+(string)(long)snapshot+",\"synthetic\":false,\"extracted_at\":"
      +Quote(TimeToString(TimeGMT(),TIME_DATE|TIME_SECONDS)+" GMT")
      +",\"warmup_rows\":"+(string)warmup_rows+",\"row_count\":"+(string)n+",\"data_sha256\":"+Quote(data_hash)
      +",\"indicator\":{\"kind\":"+Quote(kind)+",\"relative_path\":"+Quote(indicator_path)
      +",\"buffer_index\":"+(string)buffer_index+",\"role\":\"unknown_numeric\",\"plot_shift\":0"
      +",\"availability_lag_bars\":0,\"sha256\":"+(kind=="builtin_ma" ? "null" : Quote(indicator_hash))+",\"typed_parameters\":"+parameters_json
      +",\"extraction_mode\":\"historical_non_repainting_assumed\"}"
      +",\"provenance\":{\"terminal_build\":"+(string)TerminalInfoInteger(TERMINAL_BUILD)
      +",\"server\":"+Quote(AccountInfoString(ACCOUNT_SERVER))+",\"bridge_version\":\"0.11\""
      +",\"terminal_id\":"+Quote(terminal_id)
      +",\"utc_mapping_verified\":false,\"custom_zero_shift_is_user_declaration\":true"
      +",\"indicator_hash_verification\":\"python_pre_submission_only\""
      +",\"requested_start\":"+(string)(long)range_start+",\"requested_stop\":"+(string)(long)range_stop
      +",\"actual_first\":"+(string)(long)rates[0].time+",\"actual_last\":"+(string)(long)rates[n-1].time
      +",\"range_coverage\":\"observed bars only; requested boundary coverage unverified\""
      +",\"missing_buffer_rows\":"+(string)missing+",\"warmup_policy\":\"exclude first requested rows; terminal may hold more prehistory\""
      +",\"point\":"+StringFormat("%.17g",SymbolInfoDouble(symbol,SYMBOL_POINT))
      +",\"digits\":"+(string)SymbolInfoInteger(symbol,SYMBOL_DIGITS)
      +",\"tick_size\":"+StringFormat("%.17g",SymbolInfoDouble(symbol,SYMBOL_TRADE_TICK_SIZE))
      +",\"tick_value\":"+StringFormat("%.17g",SymbolInfoDouble(symbol,SYMBOL_TRADE_TICK_VALUE))
      +",\"contract_size\":"+StringFormat("%.17g",SymbolInfoDouble(symbol,SYMBOL_TRADE_CONTRACT_SIZE))
      +"}}\n";
   if(!WriteAtomic(path+"manifest.json",manifest)) { failure="manifest commit failed"; return false; }
   string manifest_hash=ShaFile(path+"manifest.json");
   if(manifest_hash=="" || !WriteAtomic(path+"COMPLETE",manifest_hash+"\n"))
     { failure="completion marker commit failed"; return false; }
   return true;
  }

int OnInit()
  {
   if(MQLInfoInteger(MQL_TESTER)) { Print("IndicatorLab: dynamic pilot worker requires an ordinary chart."); return INIT_FAILED; }
   FolderCreate("IndicatorLab");
   FolderCreate("IndicatorLab\\v1");
   // No FILE_SHARE flags: the file handle is an exclusive per-terminal worker lock.
   worker_lock=FileOpen(ROOT+"worker.lock",FILE_WRITE|FILE_BIN);
   if(worker_lock==INVALID_HANDLE) { Print("IndicatorLab: another worker or a permissions problem."); return INIT_FAILED; }
   if(!EventSetTimer(2)) return INIT_FAILED;
   Print("IndicatorLab: research-only worker ready; bridge 0.11; sandbox ",TerminalInfoString(TERMINAL_DATA_PATH),"\\MQL5\\Files\\",ROOT);
   return INIT_SUCCEEDED;
  }

void OnTimer()
  {
   if(job=="")
     {
      if(!FileIsExist(ROOT+"request.csv") || !ReadRequest()) return;
     }
   if(FileIsExist(JobPath()+"COMPLETE")) { Finish("complete","existing committed result retained"); return; }
   if(FileIsExist(JobPath()+"cancel")) { Finish("cancelled","cancel requested"); return; }
   attempt++;
   if(!Status("running","loading history or extracting one aligned buffer")) return;
   if(indicator_handle==INVALID_HANDLE && !CreateHandle())
     {
      // A partially created handle must not survive failed metadata retrieval.
      if(indicator_handle!=INVALID_HANDLE) IndicatorRelease(indicator_handle);
      indicator_handle=INVALID_HANDLE;
     }
   else if(Extract()) { Finish("complete","committed data, provenance and SHA-256 checksums"); return; }
   if(attempt>=max_attempts) Finish("failed",failure);
   else Status("waiting_history",failure);
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   if(job!="") Status("interrupted","worker detached; request retained for explicit restart/retry");
   ReleaseJob();
   if(worker_lock!=INVALID_HANDLE) FileClose(worker_lock);
  }
