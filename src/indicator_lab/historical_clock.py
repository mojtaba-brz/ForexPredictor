"""Explicit historical source-clock mappings; never infer UTC from MT5 integer agreement.

This evidence tool does not rewrite a dataset or mark a broker clock verified.
Intervals and independent UTC anchors must be supplied by the researcher.
"""
from bisect import bisect_right
from dataclasses import dataclass
from .domain import canonical_json,digest


@dataclass(frozen=True)
class ClockInterval:
    start: int
    end: int
    offset_seconds: int
    anchors: tuple
    evidence: str

    def __post_init__(self):
        if (type(self.start) is not int or type(self.end) is not int or not 0<self.start<self.end
                or type(self.offset_seconds) is not int or abs(self.offset_seconds)>14*3600
                or self.start-self.offset_seconds<=0):
            raise ValueError("Invalid clock interval or UTC offset")
        if not isinstance(self.evidence,str) or not self.evidence.strip() or len(self.evidence)>4096:
            raise ValueError("Independent UTC evidence is required")
        if not isinstance(self.anchors,tuple) or len(self.anchors)<2:
            raise ValueError("At least two independent UTC anchors per interval are required")
        times=[]
        for pair in self.anchors:
            if (not isinstance(pair,tuple) or len(pair)!=2 or any(type(t) is not int for t in pair)
                    or not self.start<=pair[0]<self.end or pair[1]!=pair[0]-self.offset_seconds):
                raise ValueError("UTC anchor contradicts declared offset or coverage")
            times.append(pair[0])
        if times!=sorted(set(times)):
            raise ValueError("UTC anchors must be distinct and ordered")
        # Never extrapolate beyond the actual anchor span.
        if times[0]!=self.start or times[-1]!=self.end-1:
            raise ValueError("Anchor evidence must bound the declared interval")

    def as_dict(self):
        return {"start":self.start,"end":self.end,"offset_seconds":self.offset_seconds,
                "anchors":[list(pair) for pair in self.anchors],"evidence":self.evidence}


class HistoricalClockMap:
    def __init__(self,source_id,clock_semantics,intervals):
        if any(not isinstance(value,str) or not value.strip() for value in (source_id,clock_semantics)):
            raise ValueError("Declare the exact source identity and clock semantics")
        if not isinstance(intervals,(list,tuple)) or not 1<=len(intervals)<=10000:
            raise ValueError("Declare a bounded set of clock intervals")
        if any(not isinstance(item,ClockInterval) for item in intervals):
            raise ValueError("Invalid clock interval")
        self.source_id=source_id;self.clock_semantics=clock_semantics
        self.intervals=tuple(intervals);self.starts=tuple(item.start for item in intervals)
        for previous,current in zip(self.intervals,self.intervals[1:]):
            if previous.end>current.start:
                raise ValueError("Overlapping source intervals are ambiguous")
            if previous.end-previous.offset_seconds>current.start-current.offset_seconds:
                raise ValueError("Mapped UTC intervals overlap or move backwards")

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,dict) or set(value)!={"source_id","clock_semantics","intervals"}:
            raise ValueError("Invalid clock mapping document")
        records=value["intervals"]
        if not isinstance(records,list) or not 1<=len(records)<=10000:
            raise ValueError("Declare a bounded set of clock intervals")
        intervals=[]
        for row in records:
            if not isinstance(row,dict) or set(row)!={"start","end","offset_seconds","anchors","evidence"}:
                raise ValueError("Invalid clock interval fields")
            anchors=row["anchors"]
            if not isinstance(anchors,list) or len(anchors)>10000 or any(not isinstance(pair,list) for pair in anchors):
                raise ValueError("Invalid UTC anchor records")
            intervals.append(ClockInterval(row["start"],row["end"],row["offset_seconds"],tuple(tuple(pair) for pair in anchors),row["evidence"]))
        return cls(value["source_id"],value["clock_semantics"],intervals)

    def as_dict(self):
        return {"source_id":self.source_id,"clock_semantics":self.clock_semantics,
                "intervals":[item.as_dict() for item in self.intervals]}

    def to_utc(self,timestamp):
        if type(timestamp) is not int:
            raise ValueError("Clock coordinates must be integer seconds")
        index=bisect_right(self.starts,timestamp)-1
        if index<0 or timestamp>=self.intervals[index].end:
            raise ValueError("Timestamp outside declared UTC evidence coverage")
        return timestamp-self.intervals[index].offset_seconds

    def assess(self,source_id,clock_semantics,timestamps):
        if (source_id,clock_semantics)!=(self.source_id,self.clock_semantics):
            raise ValueError("Clock mapping belongs to a different source")
        result=[];previous=None
        for timestamp in timestamps:
            if len(result)>=200000:raise ValueError("Clock assessment exceeds valuation budget")
            utc=self.to_utc(timestamp)
            if previous is not None and utc<=previous:raise ValueError("Mapped UTC timeline is not strictly increasing")
            result.append({"source_timestamp":timestamp,"utc_timestamp":utc});previous=utc
        if not result:raise ValueError("Provide a nonempty clock timeline")
        return {"mapping_id":digest(canonical_json(self.as_dict())),"source_id":source_id,
                "clock_semantics":clock_semantics,"rows":result,"mapping_coverage_complete":True,
                "native_utc_verified":False,"note":"Declared independent evidence has not been independently authenticated; no dataset or FX gate was changed."}
