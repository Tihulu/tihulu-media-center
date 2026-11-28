"""File playback boundary tests: real audio/container and seekable cue clock.

No owner media/settings, model downloads, hardware, or inference calls.
"""
import json
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'source/installed-package'))
from kaffeine_next.captions_overlay import CaptionTap
from kaffeine_next.caption_timing import CaptionConfig, FileCueQueue
from kaffeine_next.caption_control import CaptionServiceControl


def wait_for(predicate, timeout=5):
    until = time.monotonic()+timeout
    while time.monotonic() < until:
        if predicate():
            return
        time.sleep(.03)
    raise AssertionError('condition timed out')


def test_real_feeder_container_bounded_pause_and_both_seek_directions(tmp_path):
    runtime = tmp_path/'run'
    runtime.mkdir(mode=0o700)
    media = tmp_path/'tone.wav'
    subprocess.run(['/usr/bin/ffmpeg', '-v', 'error', '-f', 'lavfi',
                    '-i', 'sine=frequency=440', '-t', '40', str(media)], check=True)
    state = tmp_path/'position.json'

    def position(seconds):
        temp = state.with_suffix('.tmp')
        temp.write_text(json.dumps({'path':str(media), 'position_ms':seconds*1000,
                                    'playing':False}))
        temp.replace(state)

    position(10)
    with patch.dict(os.environ, {'XDG_RUNTIME_DIR':str(runtime)}):
        tap = CaptionTap(str(runtime/'tihulu-file-999.sock'),
                         lambda:{'mode':'asr', 'revision':1}, queue.Queue())
        tap.start_file(media, state, window=2, feed_only=True)
        try:
            wait_for(lambda:tap.file_last_end == 14)
            time.sleep(.4)
            clips = list(tap.work_queue.items)
            assert [(c.started,c.ended) for c in clips] == [(10,12),(12,14)]
            assert clips[0].data.startswith(b'RIFF')
            container = tmp_path/'clip.ts'  # shared decoder uses this suffix
            container.write_bytes(clips[0].data)
            probe = subprocess.run(['/usr/bin/ffprobe', '-v', 'error',
                '-show_entries', 'stream=codec_name,sample_rate,channels',
                '-of','json',str(container)], capture_output=True, check=True)
            stream = json.loads(probe.stdout)['streams'][0]
            assert stream['codec_name'] == 'pcm_s16le'
            assert stream['sample_rate'] == '32000'
            assert stream['channels'] == 1
            # Exercise the actual shared probe/extract path as well. Only
            # model inference is stubbed; FFmpeg and audio selection are real.
            from tv_center.captions import asr_from_clip
            model = tmp_path/'dummy-model.bin'
            model.write_bytes(b'test only; never loaded')
            with patch('textcenter.compute.detect_devices', return_value={'speech':{}}), \
                 patch('textcenter.compute.choose_backend', return_value={'selected':'cpu','ready':True}), \
                 patch('textcenter.speech.transcribe_pcm', return_value='Test speech.') as recognize:
                assert asr_from_clip(container, 'de', str(model)) == 'Test speech.'
                assert len(recognize.call_args.args[0]) == 2*64000
            position(25)
            wait_for(lambda:tap.file_generation == 1 and tap.file_last_end == 29)
            assert all(c.started >= 25 for c in tap.work_queue.items)
            position(3)
            wait_for(lambda:tap.file_generation == 2 and tap.file_last_end == 7)
            assert all(3 <= c.started < 7 for c in tap.work_queue.items)
        finally:
            tap.close()


def test_file_queue_ignores_host_uptime_and_freezes_with_media():
    cues = FileCueQueue()
    config = CaptionConfig(mode='asr', readable_pacing=False)
    result = {'original':'a genuinely timed word', 'source':'local_asr',
              'word_progress':True}
    cue = cues.add(result,config,600,602,9_000_000)
    assert 600 <= cue['due'] < 601
    assert cues.poll(599,config.revision) is None
    assert cues.poll(599,config.revision) is None  # paused
    assert cues.poll(601,config.revision)['result'] == result
    cues.add(result,config,620,622,9_000_100)
    assert cues.poll(650,config.revision) is None  # no stale-scene catch-up


def test_real_control_datagram_receives_stop(tmp_path):
    events = queue.Queue()
    with patch.dict(os.environ, {'XDG_RUNTIME_DIR':str(tmp_path)}):
        control = CaptionServiceControl(tmp_path, 999, events, 'file')
        control.start()
        try:
            with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as sender:
                sender.sendto(b'STOP', str(control.path))
            assert events.get(timeout=2) == ('stop_service',None)
        finally:
            control.close()
    assert not control.path.exists()


def test_native_stop_code_reaches_python_datagram_controller(tmp_path):
    """Compile the actual C++ send block, not a Python replacement sender."""
    root = Path(__file__).resolve().parents[1]
    header = (root/'source/installed-package/kaffeine_next/native_media_panel.h').read_text()
    start = header.index('        const QByteArray address=QFile::encodeName(ctl);')
    end = header.index('        if(sent!=4)return;', start) + len('        if(sent!=4)return;')
    block = header[start:end]
    source = tmp_path/'stop.cpp'
    source.write_text('''#include <QFile>
#include <QString>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#include <cstring>
static void sendStop(const QString &ctl) {
''' + block + '''
}
int main(int argc,char **argv) {
    if(argc!=2)return 2;
    sendStop(QString::fromLocal8Bit(argv[1]));
}
''')
    import shlex
    flags = subprocess.check_output(['/usr/bin/pkg-config','--cflags','--libs','Qt5Core'],text=True)
    binary = tmp_path/'stop'
    subprocess.run(['/usr/bin/g++','-fPIC',str(source),'-o',str(binary),
                    *shlex.split(flags)],check=True,capture_output=True)
    events = queue.Queue()
    with patch.dict(os.environ, {'XDG_RUNTIME_DIR':str(tmp_path)}):
        control = CaptionServiceControl(tmp_path,999,events,'file')
        control.start()
        try:
            subprocess.run([str(binary),str(control.path)],check=True)
            assert events.get(timeout=2) == ('stop_service',None)
        finally:
            control.close()


def test_file_srt_preserves_absolute_position_after_backward_seek(tmp_path):
    from kaffeine_next.live_srt import LiveSRTRecorder
    recorder = LiveSRTRecorder()
    recorder.start(tmp_path, now=9_000_000)
    cues = FileCueQueue()
    config = CaptionConfig(mode='asr',show_original=True)
    for start in (600,100):
        cue = cues.add({'original':f'Speech at {start}', 'source':'local_asr',
                        'word_progress':True},config,start,start+2,9_000_001)
        recorder.append(cue,config)
    path = recorder.paths[0]
    recorder.stop()
    text = path.read_text()
    assert '00:10:00,' in text
    assert '00:01:40,' in text  # not moved after the 10-minute segment


def test_full_caption_window_with_real_feeder_clock_and_stop(tmp_path, request):
    """Full Qt/service path; stub ONLY ASR, never synthesize IPC JSON.

    Owner-model inference quality is deliberately outside this test.
    """
    runtime_dir = tempfile.TemporaryDirectory(
        prefix='fc-', dir='/tmp/opencode' if Path('/tmp/opencode').is_dir() else None)
    request.addfinalizer(runtime_dir.cleanup)
    runtime = Path(runtime_dir.name)
    media = tmp_path/'tone.wav'
    subprocess.run(['/usr/bin/ffmpeg','-v','error','-f','lavfi','-i',
                    'sine=frequency=440','-t','20',str(media)],check=True)
    package = Path(os.environ.get('TIHULU_TEST_PACKAGE',
        Path(__file__).resolve().parents[1]/'source/installed-package'))
    script = r'''
import json, os, sys
from pathlib import Path
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication, QSpinBox, QCheckBox, QPushButton
from tv_center.ai_settings import AISettings
from tv_center import captions
from kaffeine_next.captions_overlay import main
from kaffeine_next.caption_control import CaptionServiceControl
runtime=Path(os.environ['XDG_RUNTIME_DIR']); pid=os.getpid()
media=sys.argv[1]
settings=AISettings(); settings.values['asr_enabled']=True; settings.save()
seen_priority=[]
def recognize(*args, **kwargs):
    seen_priority.append(kwargs.get('speech_priority'))
    return {'original':'Test recognized speech.', 'source':'local_asr',
            'source_language':'de','translations':{},
            'word_timing_source':'test_only',
            'words':[{'word':'Test recognized speech.','start':0,'end':1}]}
captions.decode_segment=recognize
state=runtime/f'tihulu-file-position-{pid}.json'
def position(seconds):
    state.write_text(json.dumps({'path':media,'position_ms':seconds*1000,'playing':False}))
position(10)
app=QApplication([])
failures=[]
def advance():
    position(11)
    controls = [w for top in app.topLevelWidgets()
                for w in top.findChildren(QSpinBox)
                if w.objectName() == 'captionBackgroundOpacity']
    assert len(controls) == 1
    priority = next(w for top in app.topLevelWidgets() for w in top.findChildren(QCheckBox)
                    if w.objectName() == 'captionSpeechPriority')
    priority.setChecked(True)  # still a PENDING processing setting
    controls[0].setValue(43)  # must NOT silently apply pending Whisper choices
    video = next(w for top in app.topLevelWidgets() for w in top.findChildren(QCheckBox)
                 if w.objectName() == 'captionOnVideo')
    video.setChecked(False)
    data=json.loads((runtime/f'tihulu-caption-{pid}.json').read_text())
    assert data['enabled'] is False,data
    video.setChecked(True)
    data=json.loads((runtime/f'tihulu-caption-{pid}.json').read_text())
    assert data['enabled'] is True,data
    assert not any(seen_priority)
def apply_whisper():
    button = next(w for top in app.topLevelWidgets() for w in top.findChildren(QPushButton)
                  if w.objectName() == 'apply')
    button.click()
def check_and_stop():
    try:
        data=json.loads((runtime/f'tihulu-caption-{pid}.json').read_text())
        assert 'Test recognized speech.' in data['text'],data
        assert data['buffer_ready'] is True,data
        assert data['opacity'] == 43,data
        assert any(seen_priority),seen_priority
        assert data['file_epoch'] == 0,data
        assert data['analyzed_start_ms'] <= 12000 < data['analyzed_end_ms'],data
        assert CaptionServiceControl.request_stop(runtime,pid,'file')
    except Exception as exc:
        failures.append(repr(exc)); app.quit()
QTimer.singleShot(1800,advance)
QTimer.singleShot(2100,apply_whisper)
QTimer.singleShot(2500,lambda:position(12))
QTimer.singleShot(3300,check_and_stop)
QTimer.singleShot(7000,lambda:(failures.append('STOP did not exit Qt'),app.quit()))
rc=main(['--socket',str(runtime/f'tihulu-file-{pid}.sock'),'--file',media,'--window','2'])
assert not failures,failures
assert not (runtime/f'tihulu-captions-control-{pid}-file.sock').exists()
print('FULL WINDOW: real feeder + media clock + IPC + STOP PASS (ASR stubbed)')
'''
    env = os.environ.copy()
    env.update(HOME=str(tmp_path),XDG_CONFIG_HOME=str(tmp_path/'config'),
               XDG_DATA_HOME=str(tmp_path/'data'),XDG_CACHE_HOME=str(tmp_path/'cache'),
               XDG_RUNTIME_DIR=str(runtime),QT_QPA_PLATFORM='offscreen',PYTHONPATH=str(package))
    result = subprocess.run(['/usr/bin/python3','-c',script,str(media)],env=env,
                            capture_output=True,text=True,timeout=15)
    assert result.returncode == 0, result.stdout+'\n'+result.stderr
    assert 'FULL WINDOW:' in result.stdout


def test_actual_native_hold_block_requires_current_seek_ack(tmp_path):
    """Compile/execute production hold logic, not a Python model of it."""
    import ast
    import shlex
    patcher = Path(__file__).resolve().parents[1]/'source/installed-package/kaffeine_next/patch_upstream.py'
    tree = ast.parse(patcher.read_text())
    generated = next(n.value for n in ast.walk(tree)
        if isinstance(n,ast.Constant) and isinstance(n.value,str)
        and 'const bool localFile=source->getType()' in n.value)
    start = generated.index('const bool localFile=source->getType()')
    end = generated.index('const QString text = obj.value', start)
    block = generated[start:end]
    code = r'''
#include <QCoreApplication>
#include <QJsonObject>
#include <QString>
#include <QUrl>
#include <cassert>
class MediaSource {
public:
    enum Type {Url,Dvb};
    Type getType() const {return Url;}
    QUrl getUrl() const {return QUrl::fromLocalFile("/tmp/test.mp4");}
};
class MediaWidget {
public:
    enum Status {Playing,Paused,Idle};
    MediaSource input;MediaSource *source=&input;
    bool tihuluFileCaptionHoldEnabled=true,tihuluBufferSessionDone_=false;
    bool tihuluBufferHolding_=false,cleared=false,display=false;
    qint64 tihuluBufferHoldStart_=0,position=600000;
    int tihuluFileEpoch=1,toggles=0;
    QString tihuluBufferGeneration_;
    Status status=Playing;
    Status getPlaybackStatus() const {return status;}
    qint64 getPosition() const {return position;}
    void togglePause(){++toggles;status=status==Playing?Paused:Playing;}
    void clearCaption(){cleared=true;}
    void poll(const QJsonObject &obj,qint64 now) {
''' + block + r'''
        display=true;
    }
};
int main(int argc,char**argv) {
    QCoreApplication app(argc,argv);
    MediaWidget p;
    QJsonObject obj{{"file_path","/tmp/test.mp4"},{"file_epoch",1},
        {"buffer_generation","worker:0"},{"buffer_ready",false},
        {"analyzed_start_ms",-1},{"analyzed_end_ms",-1}};
    p.poll(obj,1000);
    assert(p.status==MediaWidget::Paused && p.toggles==1 && p.position==600000);
    p.poll(obj,21000);
    assert(p.status==MediaWidget::Paused && p.toggles==1); // no timeout resume
    obj["buffer_ready"]=true;obj["analyzed_start_ms"]=600000;obj["analyzed_end_ms"]=608000;
    p.poll(obj,21001);
    assert(p.status==MediaWidget::Playing && p.toggles==2 && p.position==600000);
    p.position=1200000;++p.tihuluFileEpoch;p.tihuluBufferSessionDone_=false;
    p.poll(obj,22000); // old successful ASR is NOT a valid seek ACK
    assert(p.status==MediaWidget::Paused && p.toggles==3 && p.cleared);
    obj["file_epoch"]=2;obj["buffer_generation"]="worker:1";
    obj["analyzed_start_ms"]=1190000;obj["analyzed_end_ms"]=1198000;
    p.poll(obj,23000);
    assert(p.status==MediaWidget::Paused && p.toggles==3); // wrong interval
    obj["analyzed_start_ms"]=1200000;obj["analyzed_end_ms"]=1208000;
    p.poll(obj,24000);
    assert(p.status==MediaWidget::Playing && p.toggles==4 && p.position==1200000);
    p.status=MediaWidget::Paused;p.tihuluBufferSessionDone_=false;
    p.poll(obj,25000);
    assert(p.status==MediaWidget::Paused && p.toggles==4); // user pause preserved
}
'''
    source = tmp_path/'hold.cpp'
    source.write_text(code)
    binary = tmp_path/'hold'
    flags = subprocess.check_output(['/usr/bin/pkg-config','--cflags','--libs','Qt5Core'],text=True)
    subprocess.run(['/usr/bin/g++','-fPIC',str(source),'-o',str(binary),
                    *shlex.split(flags)],check=True,capture_output=True)
    subprocess.run([str(binary)],check=True,capture_output=True)
