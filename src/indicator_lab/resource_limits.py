"""Windows-only bounded child processes; no handle is assigned to MT5 or the GUI."""
from dataclasses import dataclass,asdict
import os,ctypes
from ctypes import wintypes


@dataclass(frozen=True)
class ExecutionLimits:
    mode:str='inline'
    workers:int=1
    worker_memory_mib:int=512
    total_memory_mib:int=1024

    def __post_init__(self):
        if self.mode not in ('inline','process'):raise ValueError('Choose inline serial or bounded Windows processes')
        if type(self.workers) is not int or not 1<=self.workers<=min(8,os.cpu_count() or 1):raise ValueError('CPU workers exceed the supported 1-8 / available CPU budget')
        if self.mode=='inline' and self.workers!=1:raise ValueError('Inline execution is serial; choose process mode for multiple workers')
        if any(type(n) is not int or not 256<=n<=8192 for n in (self.worker_memory_mib,self.total_memory_mib)):raise ValueError('Worker memory budgets must be 256-8192 MiB')
        if self.mode=='process' and self.worker_memory_mib*self.workers>self.total_memory_mib:raise ValueError('Worker count x per-worker memory exceeds the total worker budget')
        if self.mode=='process' and os.name!='nt':raise ValueError('OS-bounded process execution currently requires Windows')

    def to_dict(self):return asdict(self)

    @classmethod
    def from_dict(cls,value):
        if value is None:return cls()
        if not isinstance(value,dict) or set(value)!=set(cls.__dataclass_fields__):raise ValueError('Declare the complete execution mode/worker/memory policy')
        return cls(**value)


class BasicLimits(ctypes.Structure):
    _fields_=[('PerProcessUserTimeLimit',ctypes.c_int64),('PerJobUserTimeLimit',ctypes.c_int64),('LimitFlags',wintypes.DWORD),
        ('MinimumWorkingSetSize',ctypes.c_size_t),('MaximumWorkingSetSize',ctypes.c_size_t),('ActiveProcessLimit',wintypes.DWORD),
        ('Affinity',ctypes.c_size_t),('PriorityClass',wintypes.DWORD),('SchedulingClass',wintypes.DWORD)]


class IoCounters(ctypes.Structure):
    _fields_=[(name,ctypes.c_uint64) for name in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]


class ExtendedLimits(ctypes.Structure):
    _fields_=[('BasicLimitInformation',BasicLimits),('IoInfo',IoCounters)]+[(name,ctypes.c_size_t) for name in ('ProcessMemoryLimit','JobMemoryLimit','PeakProcessMemoryUsed','PeakJobMemoryUsed')]


class WorkerJob:
    def __init__(self,limits):
        if os.name!='nt':raise ValueError('Windows Job Objects are required for bounded CPU workers')
        self.api=ctypes.WinDLL('kernel32',use_last_error=True);self.handle=None
        signatures={'CreateJobObjectW':([ctypes.c_void_p,wintypes.LPCWSTR],wintypes.HANDLE),
            'SetInformationJobObject':([wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD],wintypes.BOOL),
            'QueryInformationJobObject':([wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD,ctypes.c_void_p],wintypes.BOOL),
            'OpenProcess':([wintypes.DWORD,wintypes.BOOL,wintypes.DWORD],wintypes.HANDLE),
            'AssignProcessToJobObject':([wintypes.HANDLE,wintypes.HANDLE],wintypes.BOOL),
            'TerminateProcess':([wintypes.HANDLE,wintypes.UINT],wintypes.BOOL),
            'WaitForSingleObject':([wintypes.HANDLE,wintypes.DWORD],wintypes.DWORD),
            'CloseHandle':([wintypes.HANDLE],wintypes.BOOL)}
        for name,(arguments,result) in signatures.items():function=getattr(self.api,name);function.argtypes=arguments;function.restype=result
        self.handle=self.api.CreateJobObjectW(None,None)
        if not self.handle:raise ctypes.WinError(ctypes.get_last_error())
        info=ExtendedLimits();info.BasicLimitInformation.LimitFlags=0x2000|0x100|0x200|0x8  # kill on last close, process/job commit, active-process budget
        info.BasicLimitInformation.ActiveProcessLimit=limits.workers;info.ProcessMemoryLimit=limits.worker_memory_mib*1024**2;info.JobMemoryLimit=limits.total_memory_mib*1024**2
        if not self.api.SetInformationJobObject(self.handle,9,ctypes.byref(info),ctypes.sizeof(info)):
            error=ctypes.WinError(ctypes.get_last_error());self.close();raise error

    def assign(self,pid):
        process=self.api.OpenProcess(0x100|0x1|0x100000,False,pid)  # SET_QUOTA | TERMINATE | SYNCHRONIZE
        if not process:raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not self.api.AssignProcessToJobObject(self.handle,process):raise ctypes.WinError(ctypes.get_last_error())
            return process
        except BaseException:self.api.CloseHandle(process);raise

    def close_worker(self,process):
        try:
            if self.api.WaitForSingleObject(process,0)==258:
                # Job close and explicit termination can race on an already
                # exiting process. Its signalled handle is authoritative.
                if not self.api.TerminateProcess(process,1) and self.api.WaitForSingleObject(process,5000)!=0:raise ctypes.WinError(ctypes.get_last_error())
            if self.api.WaitForSingleObject(process,5000)!=0:raise ValueError('Owned CPU worker has not exited; retain its lease and wait')
        finally:self.api.CloseHandle(process)

    def usage(self):
        info=ExtendedLimits()
        if not self.api.QueryInformationJobObject(self.handle,9,ctypes.byref(info),ctypes.sizeof(info),None):raise ctypes.WinError(ctypes.get_last_error())
        return {'peak_worker_commit_bytes':info.PeakProcessMemoryUsed,'peak_pool_commit_bytes':info.PeakJobMemoryUsed,
            'per_worker_limit_bytes':info.ProcessMemoryLimit,'pool_limit_bytes':info.JobMemoryLimit}

    def close(self):
        if self.handle:self.api.CloseHandle(self.handle);self.handle=None
