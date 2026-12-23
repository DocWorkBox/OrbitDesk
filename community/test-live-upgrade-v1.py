"""Offline V1.0.1 to V1.0.2 QA for the trusted 1.0.0 source and unpacked release.
Run from the source root with Python 3.12 and Node installed:
    python -I -B -X utf8 community/test-live-upgrade-v1.py path/to/portable
The only positional argument is an unpacked 1.0.0 directory.
Run in a fresh process. The source tree must be trusted. The script uses a
pinned app bundle, simulated radio and isolated settings. It never dials or
opens a real device. A passed result cannot prove a physical screen is lit.
"""
import io,os,sys,tempfile,time,json,threading
from pathlib import Path
from zipfile import ZipFile
from unittest.mock import Mock,patch
from dataclasses import replace
ROOT=Path.cwd().resolve()
sys.path.insert(0,str(ROOT))
def exercise(area):
    from OrbitDesk import worker as w
    from OrbitDesk.band import __main__ as cli,link,transport,verified_bundle,dry_run
    from OrbitDesk.band.test_band import D,REQ,PACKAGE,SimulatedPeer
    from OrbitDesk.creator.test_compiled import Feed
    from OrbitDesk.creator.loopback import PagePeer
    from OrbitDesk.faces import facepacks as fp
    live=w.live
    assert w.ROOT.is_relative_to(area) and fp.Library().root.is_relative_to(area)
    live.HOME.mkdir(parents=True,exist_ok=True)
    blob=verified_bundle()
    blocks=dry_run()["blocks"]
    assert blocks==1944
    ui=Path(sys.argv[1]).resolve(strict=True)/'ui'
    assert (ui.parent/'engine/_internal/OrbitDesk/band/assets/OrbitPet-V1.rpk').read_bytes()==blob
    script=area/'orbit-v1.js'
    frames=set()
    folders=['frames']+['theme'+str(i) for i in range(1,8)]
    with ZipFile(io.BytesIO(blob)) as z:
        script.write_bytes(z.read('pages/Face/index.js'))
        for sub in folders:
            for state in fp.STATES:
                for j in range(8):
                    name=f'{sub}/{state}-{j}.png'
                    data=z.read('common/'+name)
                    assert (ui/name).read_bytes()==data,name
                    frames.add(name)
    assert len(frames)==384
    from OrbitDesk.band import windows
    from OrbitDesk.band.test_health import ack
    from OrbitDesk.band.windows import Device
    approved=dict(REQ,confirmed=True,link_after=True,pause_current=True)
    acquired=threading.Event()
    old_stopped=threading.Event()
    def old_link(act,args,*,stream,emit):
        assert act=='link' and stream.join and args["device_id"]==REQ["device_id"]
        emit(dict(event="requested",authenticated=True,open_requested=True,installed_version=18))
        emit(dict(event="ack",receipt=ack(v=10,build=18,skin=0)))
        emit(dict(event="ack",receipt=ack(v=10,build=18,skin=0,seq=17,frames=103,ms=5655)))
        acquired.set()
        while stream.readline(257):pass
        old_stopped.set()
        return dict(reason='input_closed')
    def old_session():
        live.serve(io.BytesIO(json.dumps(dict(REQ,join=True)).encode()+b'\n'))
    old_thread=threading.Thread(target=old_session,daemon=True)
    def phase():
        assert old_stopped.is_set() and not live.running()
        assert not list(live.HOME.glob('*.pause'))
        assert live.load(live.STATUS).get("handoff") is None
        return [D]
    logs=[]
    old=SimulatedPeer(present=True,version=18)
    progress=[]
    requested=[]
    def start(options,*,join):
        assert join and options['confirmed'] is True
        assert options['device_id']==REQ['device_id'] and old.version==19 and old.closed
        peer=PagePeer(script)
        peer.version=19
        # The upload is already complete. Two connection attempts time out
        # before any bytes are sent. Windows briefly advertises a busy port.
        early=SimulatedPeer(present=True,version=19)
        late=SimulatedPeer(present=True,version=19)
        for p in (early,late):p.connect=Mock(side_effect=TimeoutError())
        sock.side_effect=[early,late,peer]
        reader=Feed()
        reader.join=True
        chooser=live.FaceFeed()
        reader.command_book=chooser.command_book=live.receipts.Direct()
        ids=[]
        chooser.join=True
        reader.wait_for_port=chooser.wait_for_port
        samples=[]
        def ports():
            assert early.closed and old.closed
            phase()
            samples.append(True)
            return [replace(D,connected=len(samples) in (1,2,4))]
        cases=[(i,s) for i in [1,2,4,5,6,7,8,0] for s in fp.STATES]
        seq=-1
        prior=-1
        def issue():
            nonlocal seq
            seq+=1
            if seq>=len(cases):
                peer.finish=True
                return
            slot,state=cases[seq]
            name=live.SLOT_NAMES[slot]
            if seq%6==0:
                saved=w.dispatch("choose",{"id":name})
                assert saved["selected"]==name and saved["applied_to_device"] is False
            ids.append(live.receipts.new_id())
            w.atomic(live.FACE,dict(state=state,at=time.time(),cid=ids[-1]))
            reply=chooser.readline(4096)
            assert json.loads(reply)==dict(skin=slot,state=state)
            reader.command_meta=chooser.command_meta
            assert reader.command_meta==(ids[-1],False)
            reader.commands.put(reply)
        def observe(row):
            nonlocal prior
            if row['event']=='requested':
                assert row['installed_version']==19 and row['authenticated'] and row['screen_verified'] is False
                requested.append(row['installed_version'])
            if row['event']!='ack':return
            a=row['receipt']
            assert a['v']==10 and a['build']==19
            chooser.build=a['build']
            if a['event']=='exit' or a['light']!='held' or a['frames']<=prior:return
            if seq==-1:issue()
            elif seq<len(cases) and cases[seq]==(a['skin'],a['state']):
                assert a['fail']==0
                assert reader.command_book.command(ids[seq])['stage']=='device_confirmed'
                logs.append((a['skin'],a['state'],a['frames']))
                prior=a['frames']
                issue()
        with patch.object(link,'time',peer.clock),patch.object(windows,"paired_devices",ports):
            try:r=cli.execute("link",dict(REQ,confirm=PACKAGE,allow_session="SPP"),stream=reader,emit=observe)
            finally:reader.commands.put(b'{"stop":"yes"}\n')
        assert r['reason']=='exit' and r['screen_verified'] is False
        assert peer.closed and peer.last['timers']==0 and peer.last['ended']
        assert peer.commands.count((20,4))==1 and peer.last['writes']==0
        assert len(samples)==8 and sock.call_count==4
        assert all(q.closed and not q.commands and not q.authenticated and not q.parts for q in (early,late))
        assert [(i,s)for i,s,n in logs]==cases
        book=live.receipts.snapshot()
        assert len(set(ids))==48
        for key,(_,face) in zip(ids,cases):
            receipt=book.command(key)
            assert receipt["stage"]=="device_confirmed" and receipt["device_reported_face"]==face
            assert receipt["displayed_face"] is None and receipt["screen_verified"] is False
        reader.command_book.close()
        assert live.receipts.snapshot().command() is None
        return dict(authenticated=True,installed=True,link=dict(running=True,route='direct',state='ACK'))
    with patch.object(transport.socket,'socket') as sock,patch.object(cli,'paired_devices',lambda:[D]),\
            patch.object(transport._Session,'_pace'),patch.object(windows,'paired_devices',phase),\
            patch.object(live,'start',side_effect=start),patch.object(live,'execute',old_link):
        sock.return_value=old
        old_thread.start()
        try:
            assert acquired.wait(5)
            view=live.info()
            assert live.update_matches(D.identifier,view) and not live.update_matches("1"*16,view)
            assert not old_stopped.is_set()
            answer=w.dispatch('updateBand',approved,progress=lambda n,total:progress.append((n,total)))
        finally:
            if not old_stopped.is_set():live.stop()
            old_thread.join(5)
        assert old_stopped.is_set() and not old_thread.is_alive()
    assert answer['installed_version']==19 and answer['link']['state']=='ACK'
    assert len(old.parts)==blocks and requested==[19]
    assert progress[0]==(0,blocks) and progress[-1]==(blocks,blocks)
    print('PASS fixture only',json.dumps(dict(automatic_handoff=old_stopped.is_set(),upgrade='V1.0.1-V1.0.2',progress=progress[-1],frames=len(frames),state_checks=len(logs),exact_ids=len(logs),opens=len(requested),initial_dial_timeouts=2,uploads=1,v=19,screen_verified=False,evidence=logs)))
if __name__=='__main__':
    if len(sys.argv)!=2 or not __debug__:raise SystemExit("use python -I -B -X utf8 test-live-upgrade-v1.py <portable> without -O")
    with tempfile.TemporaryDirectory() as temp,patch.dict(os.environ,dict(LOCALAPPDATA=temp,APPDATA=temp,HOME=temp,USERPROFILE=temp)):
        exercise(Path(temp).resolve())
