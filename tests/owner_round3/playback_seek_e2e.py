"""Real native player + full caption service; ASR only is stubbed.

Player runs with private HOME and /dev containing no DVB devices.
"""
import json,os,subprocess,sys,tempfile,time
from pathlib import Path
root=Path(sys.argv[1]).resolve(); package=Path(sys.argv[2]).resolve()
with tempfile.TemporaryDirectory(prefix='pv3-',dir='/tmp/opencode') as folder:
    folder=Path(folder); runtime=folder/'run';runtime.mkdir(mode=0o700)
    media=folder/'fixture.mp4'
    subprocess.run(['/usr/bin/ffmpeg','-v','error','-f','lavfi','-i','color=black:s=640x360:r=25',
        '-f','lavfi','-i','sine=frequency=440','-t','55','-c:v','libx264','-preset','ultrafast',
        '-c:a','aac',str(media)],check=True)
    env=os.environ.copy()
    for k in ('LD_LIBRARY_PATH','QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH','WAYLAND_DISPLAY'):
        env.pop(k,None)
    env.update(HOME=str(folder),XDG_CONFIG_HOME=str(folder/'config'),XDG_DATA_HOME=str(folder/'data'),
        XDG_CACHE_HOME=str(folder/'cache'),XDG_RUNTIME_DIR=str(runtime),QT_QPA_PLATFORM='xcb',
        PYTHONPATH=str(package),PATH='/usr/bin:/bin',TIHULU_VLC_PROFILE='software')
    def call(path,method,*args):
        return subprocess.check_output(['/usr/bin/gdbus','call','--session','--dest',
            'org.mpris.MediaPlayer2.tihulu_media_center','--object-path',path,'--method',
            'org.freedesktop.MediaPlayer.'+method,*map(str,args)],text=True,timeout=5,stderr=subprocess.DEVNULL).strip()
    def wait(fn,timeout=15):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            try:
                value=fn()
                if value:return value
            except (subprocess.CalledProcessError,FileNotFoundError,ValueError):pass
            time.sleep(.08)
        raise AssertionError('wait timed out')
    def status():return int(call('/Player','GetStatus').split('((')[1].split(',')[0])
    def pos():return int(call('/Player','PositionGet').strip('(), '))
    processes=[]
    log=(root/'visual-test/native-e2e.log').open('w')
    try:
        player=subprocess.Popen(['/usr/bin/bwrap','--ro-bind','/','/','--dev','/dev',
            '--bind',str(folder),str(folder),'--',str(root/'AppDir/usr/bin/tihulu-media-center')],
            env=env,stdout=log,stderr=log);processes.append(player)
        wait(lambda:call('/Player','GetStatus'))
        wid=subprocess.check_output(['/usr/bin/xdotool','search','--onlyvisible','--name','TIHULU Media Center'],text=True).splitlines()[0]
        subprocess.run(['/usr/bin/xdotool','windowmove',wid,'0','0','windowsize',wid,'1240','760','windowfocus',wid,'mousemove','20','160','click','1'],check=True)
        call('/TrackList','AddTrack',media.as_uri(),'true')
        wait(lambda:status()==0 and pos()>600)
        call('/Player','PositionSet',12300)
        wait(lambda:12000<=pos()<14500)
        state=wait(lambda:next(iter(runtime.glob('tihulu-file-position-*.json')),None))
        owner=int(state.stem.rsplit('-',1)[1])
        script=r'''
import json,os,sys,time
from pathlib import Path
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication,QSpinBox,QComboBox
from tv_center.ai_settings import AISettings
from tv_center import captions
from kaffeine_next.captions_overlay import main
app=QApplication([])
QTimer.singleShot(1000,lambda:[w.hide() for w in app.topLevelWidgets()])
def appearance():
    for top in app.topLevelWidgets():
        for w in top.findChildren(QSpinBox):
            if w.objectName()=='captionBackgroundOpacity':w.setValue(70)
            if w.objectName()=='captionFontSize':w.setValue(34)
        for w in top.findChildren(QComboBox):
            if w.objectName()=='captionPosition':w.setCurrentText('top')
QTimer.singleShot(5000,appearance)
settings=AISettings();settings.values['asr_enabled']=True;settings.save()
def recognize(*args,**kwargs):
    time.sleep(2.5)
    return {'original':'TEST real caption service.', 'source':'local_asr',
        'source_language':'de','translations':{},'word_timing_source':'test_only',
        'words':[{'word':'TEST real caption service.','start':0.1,'end':1.0}]}
captions.decode_segment=recognize
sys.exit(main(sys.argv[1:]))
'''
        service=subprocess.Popen(['/usr/bin/python3','-c',script,'--socket',
            str(runtime/f'tihulu-file-{owner}.sock'),'--file',str(media),'--window','4'],
            env=env,stdout=log,stderr=log);processes.append(service)
        wait(lambda:status()==1)
        first=pos();time.sleep(.6)
        assert abs(pos()-first)<150,(first,pos())
        wait(lambda:status()==0,12)
        assert pos()>=first-150 and pos()<first+2500,(first,pos())
        print('MIDDLE: paused for analysis and resumed at same position',first,flush=True)
        wait(lambda:pos()>first+1100)
        subprocess.run(['/usr/bin/scrot','--overwrite',str(root/'visual-test/native-caption.png')],check=True)
        caption_path=runtime/f'tihulu-caption-{owner}.json'
        wait(lambda:json.loads(caption_path.read_text()).get('position')=='top')
        data=json.loads(caption_path.read_text())
        assert data['opacity']==70 and data['size']==34,data
        time.sleep(.5)
        subprocess.run(['/usr/bin/scrot','--overwrite',str(root/'visual-test/native-appearance.png')],check=True)
        print('APPEARANCE: live top / 34px / 70% backing reached native renderer',flush=True)
        old_epoch=json.loads(state.read_text())['epoch']
        call('/Player','PositionSet',30000)
        wait(lambda:json.loads(state.read_text())['epoch']>old_epoch)
        wait(lambda:status()==1)
        frozen=pos();time.sleep(.6)
        assert abs(frozen-30000)<1500 and abs(pos()-frozen)<150,(frozen,pos())
        wait(lambda:status()==0,15)
        clock=json.loads(state.read_text());data=json.loads((runtime/f'tihulu-caption-{owner}.json').read_text())
        assert data['file_epoch']==clock['epoch'],(data,clock)
        assert data['analyzed_start_ms']<=frozen<data['analyzed_end_ms'],(data,frozen)
        assert frozen-150<=pos()<frozen+2500,(frozen,pos())
        print('FORWARD SEEK: new pause, matching epoch/interval ACK, same-position resume',frozen,flush=True)
        old_epoch=clock['epoch']
        call('/Player','PositionSet',5000)
        wait(lambda:json.loads(state.read_text())['epoch']>old_epoch)
        wait(lambda:status()==1)
        frozen=pos();time.sleep(.6)
        assert abs(frozen-5000)<1500 and abs(pos()-frozen)<150,(frozen,pos())
        wait(lambda:status()==0,15)
        clock=json.loads(state.read_text());data=json.loads((runtime/f'tihulu-caption-{owner}.json').read_text())
        assert data['file_epoch']==clock['epoch']
        assert data['analyzed_start_ms']<=frozen<data['analyzed_end_ms']
        print('BACKWARD SEEK: new pause and correct-position ACK',frozen,flush=True)
        call('/Player','PositionSet',40000)
        wait(lambda:status()==1)
        service.terminate()
        service.wait(timeout=10)
        wait(lambda:status()==0,10)
        print('SERVICE STOP DURING ANALYSIS: owned pause released',flush=True)
        print('NATIVE E2E PASS — ASR stubbed; no DVB devices exposed',flush=True)
    finally:
        for proc in reversed(processes):
            if proc.poll() is None:proc.terminate()
        for proc in processes:
            try:proc.wait(timeout=8)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        log.close()
