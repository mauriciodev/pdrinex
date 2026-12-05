import pandas as pd
import re,time
from datetime import datetime



class pdrinex:
    """Splits a string in fixed parts."""
    def __init__(self):
        pass
    def chunks(self,l, n):
        return [l[i:i+n].strip() for i in range(0, len(l), n)]

    """Reads up to `count` 19-char nav fields starting at column `start`, by fixed position.
    Blank fields inside a line are kept as '' so positions don't shift; trailing blanks dropped."""
    def navFields(self,line,start,count):
        line=line.rstrip('\r\n')
        values=[line[start+19*k:start+19*(k+1)].strip() for k in range(count)]
        while values and values[-1]=='':
            values.pop()
        return values

    """Creates a pandas dataframe with columns: observable,observableid,satellite and epoch."""
    def readRinexObs(self,fileName):
        obs={} #epoch, sat, obsvector
        currentEpoch=None
        pos=None
        obsIds={} #this will represent the observables on each system. Ex.: 'C': ['C2I', 'C6I', 'C7I', 'L2I', 'L6I', 'L7I', 'S2I', 'S6I', 'S7I']
        data = {'observable':  [],
            'observableid': [],
            'satellite': [],
            'epoch':[]
            }
        with open(fileName) as f:
            header=[]
            headerEnded=False
            for line in f:
                if not headerEnded:
                    if not "END OF HEADER" in line:
                        header.append(line)
                        if "SYS / # / OBS TYPES" in line:
                            line= line.partition('SYS')[0]
                            if not line[0]==' ': #if we have a system on first digit, it's the first line of measures.
                                system=line[0]
                                obsIds[system]=re.split(' +', line)[2:-1]
                            else:
                                obsIds[system]+=re.split(' +', line)[1:-1]
                        if "APPROX POSITION XYZ" in line:
                            values=re.split(' +', line.strip())
                            pos=[float(v) for v in values[0:3]]
                    else:
                        headerEnded=True
                else:
                    if line[0]==">": #new epoch
                        values = re.split(' +', line)                
                        values[6]="{:.6f}". format(float(values[6])) #reducing second decimal places
                        epoch=' '.join(values[1:7])
                        currentEpoch=datetime.strptime(epoch, "%Y %m %d %H %M %S.%f")
                    else:
                        sat=line[:3].strip()
                        # Fixed columns: field i is a 14-char value at 3+16*i (then LLI, SSI).
                        # Never strip the line first: that shifts every field after a blank one.
                        for i,obsId in enumerate(obsIds[sat[0]]):
                            observable=line[3+16*i:3+16*i+14].strip()
                            if observable!='':
                                data['satellite'].append(sat) #first val ex.:'C19'
                                data['observable'].append(float(observable))
                                data['observableid'].append(obsId)
                                data['epoch'].append(currentEpoch)
        obs=pd.DataFrame(data)
        return obs,header,pos

    """Creates a pandas dataframe with columns: satellite, epoch and navigation values."""
    def readRinexNav(self,fileName):
        eph={} #epoch, sat, obsvector
        currentEpoch=None
        
        obsIds={} #this will represent the observables on each system. Ex.: 'C': ['C2I', 'C6I', 'C7I', 'L2I', 'L6I', 'L7I', 'S2I', 'S6I', 'S7I']
        data = {'ephemeris':  [],
            'satellite': [],
            'epoch':[]
            }
        with open(fileName) as f:
            header=[]
            headerEnded=False
            for line in f:
                if not headerEnded:
                    if not "END OF HEADER" in line:
                        header.append(line)
                    else:
                        headerEnded=True
                else:
                    if line[0]!=" ": #new ephemeris
                        values=self.navFields(line,23,3)
                        sat=line[:4].strip()
                        
                        epoch=line[4:23]
                        currentEpoch=datetime.strptime(epoch, "%Y %m %d %H %M %S")
                        data['satellite'].append(sat)
                        data['epoch'].append(currentEpoch)
                        data['ephemeris'].append(values)
                        
                    else:
                        values=self.navFields(line,4,4)
                        data['ephemeris'][-1]+=values
        obs=pd.DataFrame(data)
        return obs,header

    """Creates a pandas dataframe with columns: satellite, epoch and navigation values."""
    def readSP3(self,fileName):
        eph={} #epoch, sat, obsvector
        currentEpoch=None
        
        obsIds={} #this will represent the observables on each system. Ex.: 'C': ['C2I', 'C6I', 'C7I', 'L2I', 'L6I', 'L7I', 'S2I', 'S6I', 'S7I']
        data = {
            'satellite': [],
            'epoch':[],
            'X':[],
            'Y':[],
            'Z':[],
            'dt_s':[]
            }
        with open(fileName) as f:
            header=[]
            headerEnded=False
            for line in f:
                if not headerEnded and line[0]=='*':
                    headerEnded=True
                if not headerEnded:
                        header.append(line)
                else:
                    if line[0]=="*": #new epoch
                        values = re.split(' +', line)                
                        values[6]="{:.6f}". format(float(values[6])) #reducing second decimal places
                        epoch=' '.join(values[1:7])
                        currentEpoch=datetime.strptime(epoch, "%Y %m %d %H %M %S.%f")
                    elif line[0]=='P':
                        sat=line[1:5].strip()
                        data['satellite'].append(sat)
                        values=re.split(' +', line[5:].strip())
                        data['epoch'].append(currentEpoch)
                        data['X'].append(float(values[0])*1000)
                        data['Y'].append(float(values[1])*1000)
                        data['Z'].append(float(values[2])*1000)
                        data['dt_s'].append(float(values[3])*0.000001)
                        

        obs=pd.DataFrame(data)
        return obs,header
