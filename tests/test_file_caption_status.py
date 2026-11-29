"""File-only readiness messages must not promise guessed progress or TV state."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'source/installed-package'))
from kaffeine_next.file_caption_status import file_analysis_status,media_time


@pytest.mark.parametrize('seconds,expected',[(0,'00:00:00.000'),
    (12.3,'00:00:12.300'),(3601.125,'01:00:01.125'),(-2,'00:00:00.000')])
def test_media_time(seconds,expected):
    assert media_time(seconds)==expected


def test_current_position_coverage_not_just_some_analyzed_audio():
    status=file_analysis_status(position=600,analyzed_start=10,analyzed_end=30,
                                epoch_matches=True,active_seconds=2.5,queued=1)
    assert status['phase']=='analysing' and not status['ready']
    assert '00:10:00.000' in status['message']
    assert '2.5s' in status['message']
    assert '%' not in status['message']
    assert 'Stop AI' in status['message']


@pytest.mark.parametrize('epoch_matches,start,end',[(False,600,608),
    (True,601,608),(True,590,600),(True,None,None)])
def test_stale_or_wrong_interval_is_never_ready(epoch_matches,start,end):
    status=file_analysis_status(position=600,analyzed_start=start,analyzed_end=end,
                                epoch_matches=epoch_matches)
    assert not status['ready']


def test_ready_shows_measured_lookahead_not_fake_eta():
    status=file_analysis_status(position=600,analyzed_start=600,analyzed_end=608,
                                epoch_matches=True)
    assert status['ready'] and status['phase']=='ready'
    assert '8.0s ahead' in status['message']
    assert '00:10:08.000' in status['message']


def test_error_gives_recovery_actions_not_silence_claim():
    status=file_analysis_status(position=600,error='Whisper disabled')
    assert status['phase']=='error' and not status['ready']
    assert 'Whisper disabled' in status['message']
    assert 'AI Caption Refresh' in status['message']
    assert 'Stop AI' in status['message']


def test_prefetch_end_of_file_error_does_not_hide_valid_current_coverage():
    status=file_analysis_status(position=600,analyzed_start=600,analyzed_end=602,
                                epoch_matches=True,error='No more audio')
    assert status['phase']=='ready' and status['ready']


@pytest.mark.parametrize('running,expected',[(False,'stopped'),(True,'waiting')])
def test_waiting_and_stopped_do_not_suggest_resuming_before_analysis(running,expected):
    status=file_analysis_status(position=None,running=running)
    assert status['phase']==expected and not status['ready']
    assert 'resume' not in status['message'].lower()
