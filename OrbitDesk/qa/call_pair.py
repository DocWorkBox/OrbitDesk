"""Read-only two-turn check. No connections, audio capture, GUI or writes."""
import argparse, json, os, time
from pathlib import Path
from OrbitDesk.qa.call_trial import Trial, COUNTERS, MAX_AGE, STATES, ready, fresh, load_fresh
REARM_STATES=('ENDED','CONNECTING_DOT','LOCAL_KEYWORD','BUTTON_READY')
TRIGGERS=('KEYWORD','KEY')

def counts(row):return tuple(row[k]for k in COUNTERS)

def key_context(row):
    # Compare only the previous control evidence. Changes to setup clocks
    # or heartbeat timestamps are expected while media owns the button.
    a=row.get('attempt')
    return (row.get('state'),row.get('last_trigger'),row.get('last_result'),
            row.get('call_ui_and_audio'),tuple(a.get(k) for k in
            ('dial','capture','duplex','ui','signal','finish','result')) if type(a)is dict else None)

class Pair:
    """Count two fresh, consecutive, normally ended calls and two re-arms."""
    def __init__(self,trigger='KEYWORD'):
        if trigger not in TRIGGERS:raise ValueError('KEYWORD or KEY required')
        self.trigger=trigger
        self.trial=Trial(trigger)
        self.phase="UNAVAILABLE";self.step="WAIT";self.done=False;self.cause=None
        self.stamp=None;self.previous=None;self.hold=None;self.context=None;self.pending=None
        self.attempts=[];self.resumes=[]
    def report(self):
        return dict(step=self.step,phase=self.phase,trigger=self.trigger,completed=len(self.attempts),
                    cause=self.cause,attempts=[dict(a)for a in self.attempts],resumes=list(self.resumes))
    def end(self,step,cause=None):
        self.step=step;self.cause=cause;self.done=True
        return self.report()
    def expire(self):
        if self.done:return self.report()
        return self.end('NOT_READY' if self.step=='WAIT' or (self.step=='WAIT_MEDIA' and not self.attempts) else 'NO_TRIGGER' if self.step=='READY' else 'TIMEOUT')
    def unchanged(self,row):
        raw=row.get('attempt')
        return (type(raw)is dict and raw.get('result')=='ENDED'
          and row.get('call_ui_and_audio')is True and row.get('last_trigger')==self.trigger
          and all(type(raw.get(k))is int and raw[k]==v for k,v in self.attempts[-1].items()))
    def feed(self,row,now):
        if self.done:return self.report()
        if self.stamp is not None and (not 0<=now-self.stamp<MAX_AGE or
                fresh(row,now) and row['at']<self.stamp):return self.end('BROKEN','GAP')
        if not fresh(row,now):
            self.phase='UNAVAILABLE'
            return self.report()
        p=row.get('state')
        self.phase=p if type(p)is str and p in STATES else 'UNKNOWN'
        if self.step=='WAIT' and not ready(row,self.trigger):return self.report()
        if row.get('web')is not True or row.get('panel_only')is not False:
            return self.end('BROKEN','HOST')
        self.stamp=row['at']
        cur=counts(row)
        if self.step in ('RETURN','HOLD'):
            if cur!=self.previous or not self.unchanged(row):return self.end('BROKEN','NEW_OR_CHANGED_ATTEMPT')
            if self.phase not in REARM_STATES:return self.end('BROKEN','NOT_READY_AFTER_CALL')
            if not ready(row,self.trigger):
                if self.step=='HOLD':return self.end('BROKEN','LOST_STANDBY')
                return self.report()
            if self.step=='HOLD':
                if self.stamp-self.hold>=10:return self.end('PASSED')
                return self.report()
            setup=row.get('setup')
            ms=setup.get('resume') if type(setup)is dict else None
            self.resumes.append(ms if type(ms)is int and 0<=ms<=90000 else None)
            if len(self.attempts)==2:
                self.hold=self.stamp;self.step='HOLD'
                return self.report()
            self.trial=Trial(self.trigger)
            self.step='AGAIN'
        if (self.step=='AGAIN' and cur==self.previous and not self.unchanged(row)):
            return self.end('BROKEN','CHANGED_RESULT')
        # The station may publish PRESSED one tick before counting a
        # trigger. Keep the same baseline. This event alone proves nothing.
        if self.trigger=='KEY' and self.step in ('READY','AGAIN','KEY_PENDING'):
            pressed=(self.phase in ('BUTTON_READY','LOCAL_KEYWORD') and row.get('key_action')=='call'
                     and row.get('key_status')=='PRESSED' and key_context(row)==self.context)
            if self.step=='KEY_PENDING':
                if self.stamp-self.pending>3 or (cur==self.previous and (not pressed or now-self.pending>3)):
                    return self.end('BROKEN','UNCONFIRMED_PRESS')
                if cur==self.previous:return self.report()
            elif pressed and cur==self.previous:
                self.pending=self.stamp
                self.step='KEY_PENDING'
                return self.report()
        if self.trigger=='KEY' and self.step in ('READY','AGAIN','WAIT_MEDIA'):
            standby=self.phase in ('BUTTON_READY','LOCAL_KEYWORD')
            waiting=standby and row.get('key_action')=='call' and row.get('key_status') in ('ARMING','WAIT_MEDIA')
            if self.step=='WAIT_MEDIA' or waiting:
                if (cur!=self.previous or not standby or key_context(row)!=self.context
                    or (self.attempts and not self.unchanged(row))):
                    return self.end('BROKEN','CHANGED_DURING_YIELD')
                if waiting:
                    self.step='WAIT_MEDIA'
                    return self.report()
                if not ready(row,self.trigger):return self.end('BROKEN','LOST_STANDBY')
                # Start the timing horizon at the new READY. A missed or
                # changed counter during the whole pause was rejected above.
                self.trial=Trial(self.trigger)
        if self.step=='READY' and cur==self.previous and self.phase in ('ROTATE','CONNECTING_DOT'):
            self.trial=Trial(self.trigger)
            self.step='WAIT';self.stamp=None;self.previous=None
            return self.report()
        verdict=self.trial.feed(row,now)
        self.previous=cur
        if self.trigger=='KEY' and ready(row,self.trigger):self.context=key_context(row)
        if self.trial.done:
            if not verdict['clean_end'] or not verdict['signal_confirmed'] or verdict['result']!='ENDED':
                return self.end('BROKEN',verdict['result'] or verdict['step'])
            self.attempts.append(verdict['timing_ms'])
            self.step='RETURN'
            return self.feed(row,now)
        if self.trial.seen:self.step='IN_CALL_2' if self.attempts else 'IN_CALL_1'
        elif self.trial.baseline:self.step='AGAIN' if self.attempts else 'READY'
        return self.report()

def observe(seconds,trigger):
    if os.name!='nt':raise SystemExit("Windows required")
    base=Path(os.environ.get("LOCALAPPDATA",""))
    if not base.is_absolute()or base.resolve()!=base:raise SystemExit("Profile unavailable")
    folder=base/"OrbitDesk"/"standby-state"
    if folder.resolve()!=folder:raise SystemExit("Unexpected data location")
    f=folder/"status.json"
    pair=Pair(trigger);until=time.monotonic()+seconds;last=None
    while not pair.done and time.monotonic()<until:
        now=int(time.time())
        row=load_fresh(f,now) if folder.resolve()==folder else None
        data=pair.feed(row,now)
        short=data['step'],data['phase'],data['completed']
        if short!=last:
            print(json.dumps(data,separators=(',',':')),flush=True)
            last=short
        if not pair.done:time.sleep(.22 if pair.step!='WAIT' else .86)
    if not pair.done:print(json.dumps(pair.expire(),separators=(',',':')),flush=True)
    return 0 if pair.step=='PASSED' else 2

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--observe",action="store_true")
    cli.add_argument("--trigger",choices=TRIGGERS,default="KEYWORD")
    cli.add_argument("--seconds",type=int,default=240)
    opts=cli.parse_args()
    if not opts.observe or not 1<=opts.seconds<=1800:cli.error("Specify --observe and 1-1800 seconds")
    return observe(opts.seconds,opts.trigger)
if __name__=='__main__':raise SystemExit(main())
