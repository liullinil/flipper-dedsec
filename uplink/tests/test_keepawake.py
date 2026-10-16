"""KeepAwake: hold the PC awake while the key is connected, let it sleep again when it is gone."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from uplink import keepawake as ka  # noqa: E402


class Recorder:
    """Stands in for SetThreadExecutionState; remembers the flags it was asked for."""

    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def __call__(self, flags):
        if self.fail:
            raise OSError("no")
        self.calls.append(flags)
        return 0x80000000   # a non-zero previous state, as the real call returns


def test_awake_flags_cover_system_and_display():
    assert ka.AWAKE & ka.ES_CONTINUOUS
    assert ka.AWAKE & ka.ES_SYSTEM_REQUIRED      # no sleep
    assert ka.AWAKE & ka.ES_DISPLAY_REQUIRED     # no display-off / screensaver (so no idle lock)
    assert ka.RELEASE == ka.ES_CONTINUOUS        # clears the request without forcing sleep


def test_connect_holds_awake_then_release_on_disconnect():
    rec = Recorder()
    k = ka.KeepAwake(apply_state=rec)
    assert not k.active

    k.set_linked(True)
    assert k.active and rec.calls == [ka.AWAKE]

    k.set_linked(True)                           # already awake: nothing happens twice
    assert rec.calls == [ka.AWAKE]

    k.set_linked(False)
    assert not k.active and rec.calls == [ka.AWAKE, ka.RELEASE]

    k.set_linked(False)                          # already released: idempotent
    assert rec.calls == [ka.AWAKE, ka.RELEASE]


def test_reconnect_reasserts_the_request():
    rec = Recorder()
    k = ka.KeepAwake(apply_state=rec)
    k.set_linked(True)
    k.set_linked(False)
    k.set_linked(True)
    assert k.active and rec.calls == [ka.AWAKE, ka.RELEASE, ka.AWAKE]


def test_release_helper_lets_the_pc_sleep_again():
    rec = Recorder()
    k = ka.KeepAwake(apply_state=rec)
    k.set_linked(True)
    k.release()
    assert not k.active and rec.calls[-1] == ka.RELEASE


def test_disabled_never_touches_the_os():
    rec = Recorder()
    k = ka.KeepAwake(enabled=False, apply_state=rec)
    k.set_linked(True)
    k.set_linked(False)
    k.release()
    assert not k.active and rec.calls == []


def test_a_failed_syscall_does_not_flip_state_or_raise():
    k = ka.KeepAwake(apply_state=Recorder(fail=True))
    k.set_linked(True)                           # swallows the error
    assert not k.active                          # so the next connect still tries again
