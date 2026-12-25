"""Test-only Windows loop for restricted machines where socketpair cannot connect."""

import sys, unittest, asyncio


def configure():
    if sys.platform != "win32":
        return
    from asyncio.windows_utils import pipe, PipeHandle
    import _winapi

    class Writer(PipeHandle):
        def send(self, b):
            return _winapi.WriteFile(self.fileno(), b)[0]

    class PipeLoop(asyncio.ProactorEventLoop):
        def _make_self_pipe(self):
            r, w = pipe(overlapped=(True, False))
            self._ssock, self._csock = PipeHandle(r), Writer(w)
            self._internal_fds += 1

    class Policy(asyncio.WindowsProactorEventLoopPolicy):
        _loop_factory = PipeLoop

    asyncio.set_event_loop_policy(Policy())


if __name__ == "__main__":
    configure()
    unittest.main(module=None, argv=["", "discover", "-v"])
