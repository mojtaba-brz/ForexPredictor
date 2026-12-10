// Payload 3: bounded same-grid calculation DAG; handles live only in this EA.
struct LabSourceNode
  {
   string kind,contract,path,hash;
   ENUM_INDICATOR indicator_type;
   MqlParam inputs[];
   int parents[];
   int handle,depth;
  };
LabSourceNode source_nodes[];
string sources_hash="",source_records_json="[]",source_cleanup_json="[]";

bool BuiltinType(string source_kind,ENUM_INDICATOR &value)
  {
   if(source_kind=="CUSTOM") { value=IND_CUSTOM; return true; }
   if(source_kind=="AC") value=IND_AC;
   else if(source_kind=="AD") value=IND_AD;
   else if(source_kind=="ADX") value=IND_ADX;
   else if(source_kind=="ADXW") value=IND_ADXW;
   else if(source_kind=="ALLIGATOR") value=IND_ALLIGATOR;
   else if(source_kind=="AMA") value=IND_AMA;
   else if(source_kind=="AO") value=IND_AO;
   else if(source_kind=="ATR") value=IND_ATR;
   else if(source_kind=="BANDS") value=IND_BANDS;
   else if(source_kind=="BEARS") value=IND_BEARS;
   else if(source_kind=="BULLS") value=IND_BULLS;
   else if(source_kind=="BWMFI") value=IND_BWMFI;
   else if(source_kind=="CCI") value=IND_CCI;
   else if(source_kind=="CHAIKIN") value=IND_CHAIKIN;
   else if(source_kind=="DEMA") value=IND_DEMA;
   else if(source_kind=="DEMARKER") value=IND_DEMARKER;
   else if(source_kind=="ENVELOPES") value=IND_ENVELOPES;
   else if(source_kind=="FORCE") value=IND_FORCE;
   else if(source_kind=="FRACTALS") value=IND_FRACTALS;
   else if(source_kind=="FRAMA") value=IND_FRAMA;
   else if(source_kind=="GATOR") value=IND_GATOR;
   else if(source_kind=="ICHIMOKU") value=IND_ICHIMOKU;
   else if(source_kind=="MA") value=IND_MA;
   else if(source_kind=="MACD") value=IND_MACD;
   else if(source_kind=="MFI") value=IND_MFI;
   else if(source_kind=="MOMENTUM") value=IND_MOMENTUM;
   else if(source_kind=="OBV") value=IND_OBV;
   else if(source_kind=="OSMA") value=IND_OSMA;
   else if(source_kind=="RSI") value=IND_RSI;
   else if(source_kind=="RVI") value=IND_RVI;
   else if(source_kind=="SAR") value=IND_SAR;
   else if(source_kind=="STDDEV") value=IND_STDDEV;
   else if(source_kind=="STOCHASTIC") value=IND_STOCHASTIC;
   else if(source_kind=="TEMA") value=IND_TEMA;
   else if(source_kind=="TRIX") value=IND_TRIX;
   else if(source_kind=="VIDYA") value=IND_VIDYA;
   else if(source_kind=="VOLUMES") value=IND_VOLUMES;
   else if(source_kind=="WPR") value=IND_WPR;
   else return false;
   return true;
  }

bool SameParameter(MqlParam &declared,MqlParam &actual)
  {
   ENUM_DATATYPE type=declared.type;
   bool compatible=actual.type==type || (type==TYPE_COLOR && actual.type==TYPE_UINT)
      || (type==TYPE_DATETIME && actual.type==TYPE_LONG) || (type==TYPE_FLOAT && actual.type==TYPE_DOUBLE);
   long expected=declared.integer_value;
   if(type==TYPE_COLOR && actual.type==TYPE_UINT) expected=(long)(uint)expected;
   return compatible && (type==TYPE_STRING ? actual.string_value==declared.string_value
      : (type==TYPE_FLOAT || type==TYPE_DOUBLE ? actual.double_value==declared.double_value : actual.integer_value==expected));
  }

string ParametersJson(MqlParam &values[])
  {
   string result="[";
   for(int i=0;i<ArraySize(values);i++)
     {
      if(i>0) result+=",";
      string value;
      if(values[i].type==TYPE_STRING) value=Quote(values[i].string_value);
      else if(values[i].type==TYPE_FLOAT || values[i].type==TYPE_DOUBLE) value=StringFormat("%.17g",values[i].double_value);
      else if(values[i].type==TYPE_ULONG) value=(string)(ulong)values[i].integer_value;
      else value=(string)values[i].integer_value;
      result+="{\"position\":"+(string)i+",\"mql_type\":"+(string)values[i].type+",\"value\":"+value+"}";
     }
   return result+"]";
  }

void ReleaseCalculationHandles()
  {
   int released[];
   // Parents outlive their consumers. Cached identical nodes share one handle.
   for(int i=ArraySize(source_nodes)-1;i>=0;i--)
     {
      int handle=source_nodes[i].handle;
      if(handle==INVALID_HANDLE) continue;
      bool duplicate=false;
      for(int j=0;j<ArraySize(released);j++) if(released[j]==handle) duplicate=true;
      if(!duplicate)
        {
         ResetLastError(); bool ok=IndicatorRelease(handle); int error=GetLastError();
         if(source_cleanup_json!="[]") source_cleanup_json=StringSubstr(source_cleanup_json,0,StringLen(source_cleanup_json)-1)+",";
         else source_cleanup_json="[";
         source_cleanup_json+="{\"attempt\":"+(string)attempt+",\"handle\":"+(string)handle
            +",\"success\":"+(ok ? "true" : "false")+",\"error\":"+(string)error+"}]";
         int n=ArraySize(released); ArrayResize(released,n+1); released[n]=handle;
        }
      source_nodes[i].handle=INVALID_HANDLE;
     }
   bool duplicate=false;
   for(int j=0;j<ArraySize(released);j++) if(released[j]==indicator_handle) duplicate=true;
   if(indicator_handle!=INVALID_HANDLE && !duplicate) IndicatorRelease(indicator_handle);
   indicator_handle=INVALID_HANDLE;
   if(protocol_version==3 && job!="" && ArraySize(released)>0)
      WriteAtomic(JobPath()+"handle_cleanup.json",source_cleanup_json+"\n");
  }

bool ReadSourceGraph(string hash)
  {
   sources_hash=hash;
   string path=JobPath()+"sources.csv";
   if(!IsHex(hash,64) || ShaFile(path)!=hash) return false;
   int file=FileOpen(path,FILE_READ|FILE_TXT|FILE_ANSI,0,CP_UTF8);
   if(file==INVALID_HANDLE) return false;
   bool valid=FileSize(file)<=1048576 && FileReadString(file)=="record,node,position,type,value_utf8_hex";
   while(valid && !FileIsEnding(file))
     {
      string line=FileReadString(file),v[],decoded;
      if(line=="") continue;
      if(StringSplit(line,',',v)!=5 || !IsInteger(v[1])) { valid=false; break; }
      int index=(int)StringToInteger(v[1]),count=ArraySize(source_nodes);
      if(v[1]!=(string)index || index<0 || index>16) { valid=false; break; }
      if(v[0]=="node")
        {
         if(index!=count || !DecodeHex(v[4],decoded)) { valid=false; break; }
         ArrayResize(source_nodes,count+1);
         source_nodes[index].kind=v[2]; source_nodes[index].contract=v[3]; source_nodes[index].path=decoded;
         source_nodes[index].hash=""; source_nodes[index].handle=INVALID_HANDLE; source_nodes[index].depth=1;
         ArrayResize(source_nodes[index].inputs,0); ArrayResize(source_nodes[index].parents,0);
         if(!BuiltinType(v[2],source_nodes[index].indicator_type)
            || (v[3]!="explicit_inputs" && v[3]!="short_apply_to" && v[3]!="declared_handle_inputs")
            || (v[2]!="CUSTOM" && (decoded!="" || v[3]=="short_apply_to"))
            || (v[2]=="CUSTOM" && (decoded=="" || StringFind(decoded,"..")>=0 || StringFind(decoded,":")>=0
               || StringFind(decoded,"\"")>=0 || StringFind(decoded,",")>=0
               || StringSubstr(decoded,0,1)=="\\" || StringSubstr(decoded,0,1)=="/"))) valid=false;
         continue;
        }
      if(index!=count-1) { valid=false; break; }
      int position=(int)StringToInteger(v[2]);
      int n=ArraySize(source_nodes[index].inputs);
      if(v[0]=="sha256")
        {
         if(source_nodes[index].kind!="CUSTOM" || source_nodes[index].hash!="" || v[2]!="-" || v[3]!="-" || !IsHex(v[4],64)) valid=false;
         else source_nodes[index].hash=v[4];
        }
      else if(!IsInteger(v[2]) || v[2]!=(string)position) valid=false;
      else if(v[0]=="parameter")
        {
         int maximum=(source_nodes[index].kind=="CUSTOM" ? 63 : 64);
         if(position!=n || n>=maximum || !IsInteger(v[3]) || !DecodeHex(v[4],decoded)) { valid=false; break; }
         ArrayResize(source_nodes[index].inputs,n+1); ArrayResize(source_nodes[index].parents,n+1);
         source_nodes[index].parents[n]=-1;
         valid=ReadTypedParameter((int)StringToInteger(v[3]),decoded,source_nodes[index].inputs[n]);
        }
      else if(v[0]=="link")
        {
         int parent=(int)StringToInteger(v[3]);
         if(!IsInteger(v[3]) || v[3]!=(string)parent || parent<0 || parent>=index || v[4]!="0"
            || position<0 || position>=n || source_nodes[index].parents[position]!=-1
            || source_nodes[index].inputs[position].type!=TYPE_INT || source_nodes[index].inputs[position].integer_value!=0
            || source_nodes[index].contract=="explicit_inputs"
            || (source_nodes[index].contract=="short_apply_to" && position!=n-1)) { valid=false; break; }
         source_nodes[index].parents[position]=parent;
        }
      else valid=false;
     }
   FileClose(file);
   int count=ArraySize(source_nodes);
   if(!valid || count<1 || ShaFile(path)!=hash) return false;
   bool reachable[]; ArrayResize(reachable,count); ArrayInitialize(reachable,false); reachable[count-1]=true;
   for(int i=0;i<count;i++)
     {
      int n=ArraySize(source_nodes[i].inputs);
      if(source_nodes[i].kind=="CUSTOM" && !IsHex(source_nodes[i].hash,64)) return false;
      if(source_nodes[i].kind=="MA" && n>1 && source_nodes[i].inputs[1].integer_value!=0) return false;
      if(source_nodes[i].contract=="short_apply_to"
         && (n<1 || source_nodes[i].inputs[n-1].type!=TYPE_INT
             || (source_nodes[i].parents[n-1]<0 && (source_nodes[i].inputs[n-1].integer_value<1 || source_nodes[i].inputs[n-1].integer_value>7)))) return false;
      for(int j=0;j<n;j++)
        {
         int parent=source_nodes[i].parents[j];
         if(parent>=0)
           {
            if(source_nodes[i].kind=="CUSTOM" && source_nodes[i].contract!="short_apply_to") return false;
            if(source_nodes[i].contract=="short_apply_to" && j!=n-1) return false;
            source_nodes[i].depth=MathMax(source_nodes[i].depth,source_nodes[parent].depth+1);
           }
        }
      if(source_nodes[i].depth>8) return false;
     }
   for(int i=count-1;i>=0;i--)
     {
      if(!reachable[i]) return false;
      for(int j=0;j<ArraySize(source_nodes[i].parents);j++)
         if(source_nodes[i].parents[j]>=0) reachable[source_nodes[i].parents[j]]=true;
     }
   int last=count-1;
   if(source_nodes[last].kind!="CUSTOM" || source_nodes[last].path!=indicator_path || source_nodes[last].hash!=indicator_hash
      || ArraySize(source_nodes[last].inputs)+1!=ArraySize(supplied_parameters)) return false;
   for(int j=0;j<ArraySize(source_nodes[last].inputs);j++)
      if(!SameParameter(source_nodes[last].inputs[j],supplied_parameters[j+1])) return false;
   return true;
  }

bool CreateSourceHandles()
  {
   source_records_json="[";
   int count=ArraySize(source_nodes);
   for(int i=0;i<count;i++)
     {
      if(FileIsExist(JobPath()+"cancel")) { failure="cancel requested during source creation"; return false; }
      int n=ArraySize(source_nodes[i].inputs),offset=(source_nodes[i].kind=="CUSTOM" ? 1 : 0);
      MqlParam effective[]; ArrayResize(effective,n+offset);
      if(offset==1) { effective[0].type=TYPE_STRING; effective[0].string_value="\\Indicators\\"+source_nodes[i].path; }
      for(int j=0;j<n;j++)
        {
         effective[j+offset]=source_nodes[i].inputs[j];
         int parent=source_nodes[i].parents[j];
         if(parent>=0) effective[j+offset].integer_value=source_nodes[parent].handle;
        }
      ResetLastError();
      source_nodes[i].handle=IndicatorCreate(symbol,timeframe,source_nodes[i].indicator_type,n+offset,effective);
      if(source_nodes[i].handle==INVALID_HANDLE)
        { failure="source node "+(string)i+" handle unavailable: "+(string)GetLastError(); return false; }
      MqlParam actual[]; ENUM_INDICATOR actual_type;
      int returned=IndicatorParameters(source_nodes[i].handle,actual_type,actual);
      if(returned!=n+offset || actual_type!=source_nodes[i].indicator_type)
        { failure="source node "+(string)i+" returned input count/type differs"; return false; }
      for(int j=0;j<returned;j++)
        {
         // Observed build 6380: native source inputs return selector 8 for an
         // explicitly supplied handle. Keep BOTH arrays, and accept this alias
         // only at declared bound source slots. It does not expose
         // the parent identity; that identity comes from creation arguments.
         bool declared_source_alias=j>=offset && source_nodes[i].parents[j-offset]>=0
            && (source_nodes[i].contract=="short_apply_to" || source_nodes[i].kind!="CUSTOM")
            && actual[j].type==TYPE_INT && actual[j].integer_value==8;
         if(SameParameter(effective[j],actual[j]) || declared_source_alias) continue;
         WriteAtomic(JobPath()+"source_descriptor_failure.json","{\"node\":"+(string)i
            +",\"handle\":"+(string)source_nodes[i].handle+",\"effective\":"+ParametersJson(effective)
            +",\"returned\":"+ParametersJson(actual)+"}\n");
         failure="source node "+(string)i+" returned input differs at "+(string)j; return false;
        }
      string values=ParametersJson(actual);
      if(i>0) source_records_json+=",";
      source_records_json+="{\"node\":"+(string)i+",\"indicator_type\":"+Quote(source_nodes[i].kind)
         +",\"handle\":"+(string)source_nodes[i].handle+",\"effective_parameters\":"+ParametersJson(effective)
         +",\"typed_parameters\":"+values+"}";
      if(i==count-1) { indicator_handle=source_nodes[i].handle; parameters_json=values; }
     }
   source_records_json+="]";
   return true;
  }
