# © 2018 Gerard Marull-Paretas <gerard@teslabs.com>
# © 2014 Mark Harviston <mark.harviston@gmail.com>
# © 2014 Arve Knudsen <arve.knudsen@gmail.com>
# BSD License

import asyncio
import contextvars
import ctypes
import gc
import logging
import multiprocessing
import os
import socket
import subprocess
import sys
import threading
import time
import weakref
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from unittest import mock

import pytest

import qasync
from qasync import QtCore


@pytest.fixture
def loop(request, application):
    lp = qasync.QEventLoop(application)
    asyncio.set_event_loop(lp)

    additional_exceptions = []

    def fin():
        sys.excepthook = orig_excepthook

        try:
            lp.close()
        finally:
            asyncio.set_event_loop(None)

        for exc in additional_exceptions:
            if (
                os.name == "nt"
                and isinstance(exc["exception"], WindowsError)
                and exc["exception"].winerror == 6
            ):
                # ignore Invalid Handle Errors
                continue
            raise exc["exception"]

    def except_handler(loop, ctx):
        additional_exceptions.append(ctx)

    def excepthook(type, *args):
        lp.stop()
        orig_excepthook(type, *args)

    orig_excepthook = sys.excepthook
    sys.excepthook = excepthook
    lp.set_exception_handler(except_handler)

    request.addfinalizer(fin)
    return lp


@pytest.fixture(
    params=[None, qasync.QThreadExecutor, ThreadPoolExecutor, ProcessPoolExecutor],
)
def executor(request):
    exc_cls = request.param
    if exc_cls is None:
        return None

    exc = exc_cls(1)  # FIXME? fixed number of workers?
    request.addfinalizer(exc.shutdown)
    return exc


ExceptionTester = type(
    "ExceptionTester", (Exception,), {}
)  # to make flake8 not complain


class TestCanRunTasksInExecutor:
    """
    Test Cases Concerning running jobs in Executors.

    This needs to be a class because pickle can't serialize closures,
    but can serialize bound methods.
    multiprocessing can only handle pickleable functions.
    """

    def test_can_run_tasks_in_executor(self, loop, executor):
        """Verify that tasks can be run in an executor."""
        logging.debug("Loop: {!r}".format(loop))
        logging.debug("Executor: {!r}".format(executor))

        manager = multiprocessing.Manager()
        was_invoked = manager.Value(ctypes.c_int, 0)
        logging.debug("running until complete")
        loop.run_until_complete(self.blocking_task(loop, executor, was_invoked))
        logging.debug("ran")

        assert was_invoked.value == 1

    def test_can_handle_exception_in_executor(self, loop, executor):
        with pytest.raises(ExceptionTester) as excinfo:
            loop.run_until_complete(
                asyncio.wait_for(
                    loop.run_in_executor(executor, self.blocking_failure),
                    timeout=10.0,
                )
            )

        assert str(excinfo.value) == "Testing"

    def blocking_failure(self):
        logging.debug("raising")
        try:
            raise ExceptionTester("Testing")
        finally:
            logging.debug("raised!")

    def blocking_func(self, was_invoked):
        logging.debug("start blocking_func()")
        was_invoked.value = 1
        logging.debug("end blocking_func()")

    async def blocking_task(self, loop, executor, was_invoked):
        logging.debug("start blocking task()")
        fut = loop.run_in_executor(executor, self.blocking_func, was_invoked)
        await asyncio.wait_for(fut, timeout=10.0)
        logging.debug("start blocking task()")


def test_can_execute_subprocess(loop):
    """Verify that a subprocess can be executed."""

    async def mycoro():
        process = await asyncio.create_subprocess_exec(
            sys.executable or "python", "-c", "import sys; sys.exit(5)"
        )
        await process.wait()
        assert process.returncode == 5

    loop.run_until_complete(asyncio.wait_for(mycoro(), timeout=10.0))


def test_can_read_subprocess(loop):
    """Verify that a subprocess's data can be read from stdout."""

    async def mycoro():
        process = await asyncio.create_subprocess_exec(
            sys.executable or "python",
            "-c",
            'print("Hello async world!")',
            stdout=subprocess.PIPE,
        )
        if process.stdout is None:
            raise Exception("Output from the process is none")
        received_stdout = await process.stdout.readexactly(len(b"Hello async world!\n"))
        await process.wait()
        assert process.returncode == 0
        assert received_stdout.strip() == b"Hello async world!"

    loop.run_until_complete(asyncio.wait_for(mycoro(), timeout=10.0))


def test_can_communicate_subprocess(loop):
    """Verify that a subprocess's data can be passed in/out via stdin/stdout."""

    async def mycoro():
        process = await asyncio.create_subprocess_exec(
            sys.executable or "python",
            "-c",
            "print(input())",
            stdout=subprocess.PIPE,
            stdin=subprocess.PIPE,
        )
        received_stdout, received_stderr = await process.communicate(
            b"Hello async world!\n"
        )
        await process.wait()
        assert process.returncode == 0
        assert received_stdout.strip() == b"Hello async world!"

    loop.run_until_complete(asyncio.wait_for(mycoro(), timeout=10.0))


def test_can_terminate_subprocess(loop):
    """Verify that a subprocess can be terminated."""

    # Start a never-ending process
    async def mycoro():
        process = await asyncio.create_subprocess_exec(
            sys.executable or "python", "-c", "import time\nwhile True: time.sleep(1)"
        )
        process.terminate()
        await process.wait()
        assert process.returncode != 0

    loop.run_until_complete(mycoro())


@pytest.mark.raises(ExceptionTester)
def test_loop_callback_exceptions_bubble_up(loop):
    """Verify that test exceptions raised in event loop callbacks bubble up."""

    def raise_test_exception():
        raise ExceptionTester("Test Message")

    loop.call_soon(raise_test_exception)
    loop.run_until_complete(asyncio.sleep(0.1))


def test_loop_running(loop):
    """Verify that loop.is_running returns True when running."""

    async def is_running():
        nonlocal loop
        assert loop.is_running()

    loop.run_until_complete(is_running())


def test_loop_not_running(loop):
    """Verify that loop.is_running returns False when not running."""
    assert not loop.is_running()


def test_get_running_loop_fails_after_completion(loop):
    """Verify that after loop stops, asyncio._get_running_loop() correctly returns None."""

    async def is_running_loop():
        nonlocal loop
        assert asyncio._get_running_loop() == loop

    loop.run_until_complete(is_running_loop())
    assert asyncio._get_running_loop() is None


def test_loop_can_run_twice(loop):
    """Verify that loop is correctly reset as asyncio._get_running_loop() when restarted."""

    async def is_running_loop():
        nonlocal loop
        assert asyncio._get_running_loop() == loop

    loop.run_until_complete(is_running_loop())
    loop.run_until_complete(is_running_loop())


def test_can_function_as_context_manager(application):
    """Verify that a QEventLoop can function as its own context manager."""
    with qasync.QEventLoop(application) as loop:
        assert isinstance(loop, qasync.QEventLoop)
        loop.call_soon(loop.stop)
        loop.run_forever()


def test_future_not_done_on_loop_shutdown(loop):
    """Verify RuntimError occurs when loop stopped before Future completed with run_until_complete."""
    loop.call_later(0.1, loop.stop)
    fut = asyncio.Future()
    with pytest.raises(RuntimeError):
        loop.run_until_complete(fut)


def test_call_later_must_not_coroutine(loop):
    """Verify TypeError occurs call_later is given a coroutine."""

    async def mycoro():
        pass

    with pytest.raises(TypeError):
        loop.call_soon(mycoro)


def test_call_later_must_be_callable(loop):
    """Verify TypeError occurs call_later is not given a callable."""
    not_callable = object()
    with pytest.raises(TypeError):
        loop.call_soon(not_callable)


def test_call_at(loop):
    """Verify that loop.call_at works as expected."""

    def mycallback():
        nonlocal was_invoked
        was_invoked = True

    was_invoked = False

    loop.call_at(loop.time() + 0.05, mycallback)
    loop.run_until_complete(asyncio.sleep(0.1))

    assert was_invoked


def test_get_set_debug(loop):
    """Verify get_debug and set_debug work as expected."""
    loop.set_debug(True)
    assert loop.get_debug()
    loop.set_debug(False)
    assert not loop.get_debug()


@pytest.fixture
def sock_pair(request):
    """Create socket pair.

    If socket.socketpair isn't available, we emulate it.
    """

    def fin():
        if client_sock is not None:
            client_sock.close()
        if srv_sock is not None:
            srv_sock.close()

    client_sock = srv_sock = None
    request.addfinalizer(fin)

    # See if socketpair() is available.
    have_socketpair = hasattr(socket, "socketpair")
    if have_socketpair:
        client_sock, srv_sock = socket.socketpair()
        return client_sock, srv_sock

    # Create a non-blocking temporary server socket
    temp_srv_sock = socket.socket()
    temp_srv_sock.setblocking(False)
    temp_srv_sock.bind(("", 0))
    port = temp_srv_sock.getsockname()[1]
    temp_srv_sock.listen(1)

    # Create non-blocking client socket
    client_sock = socket.socket()
    client_sock.setblocking(False)
    try:
        client_sock.connect(("localhost", port))
    except socket.error as err:
        # Error 10035 (operation would block) is not an error, as we're doing this with a
        # non-blocking socket.
        if err.errno != 10035:
            raise

    # Use select to wait for connect() to succeed.
    import select

    timeout = 1
    readable = select.select([temp_srv_sock], [], [], timeout)[0]
    if temp_srv_sock not in readable:
        raise Exception("Client socket not connected in {} second(s)".format(timeout))
    srv_sock, _ = temp_srv_sock.accept()

    return client_sock, srv_sock


def test_can_add_reader(loop, sock_pair):
    """Verify that we can add a reader callback to an event loop."""

    def can_read():
        if fut.done():
            return

        data = srv_sock.recv(1)
        if len(data) != 1:
            return

        nonlocal got_msg
        got_msg = data
        # Indicate that we're done
        fut.set_result(None)
        srv_sock.close()

    def write():
        client_sock.send(ref_msg)
        client_sock.close()

    ref_msg = b"a"
    client_sock, srv_sock = sock_pair
    loop.call_soon(write)

    exp_num_notifiers = len(loop._read_notifiers) + 1
    got_msg = None
    fut = asyncio.Future()
    loop._add_reader(srv_sock.fileno(), can_read)
    assert len(loop._read_notifiers) == exp_num_notifiers, "Notifier should be added"
    loop.run_until_complete(asyncio.wait_for(fut, timeout=1.0))

    assert got_msg == ref_msg


def test_can_remove_reader(loop, sock_pair):
    """Verify that we can remove a reader callback from an event loop."""

    def can_read():
        data = srv_sock.recv(1)
        if len(data) != 1:
            return

        nonlocal got_msg
        got_msg = data

    client_sock, srv_sock = sock_pair

    got_msg = None
    loop._add_reader(srv_sock.fileno(), can_read)
    exp_num_notifiers = len(loop._read_notifiers) - 1
    loop._remove_reader(srv_sock.fileno())
    assert len(loop._read_notifiers) == exp_num_notifiers, "Notifier should be removed"
    client_sock.send(b"a")
    client_sock.close()
    # Run for a short while to see if we get a read notification
    loop.call_later(0.1, loop.stop)
    loop.run_forever()

    assert got_msg is None, "Should not have received a read notification"


def test_remove_reader_after_closing(loop, sock_pair):
    """Verify that we can remove a reader callback from an event loop."""
    client_sock, srv_sock = sock_pair

    loop._add_reader(srv_sock.fileno(), lambda: None)
    loop.close()
    loop._remove_reader(srv_sock.fileno())


def test_remove_writer_after_closing(loop, sock_pair):
    """Verify that we can remove a reader callback from an event loop."""
    client_sock, srv_sock = sock_pair

    loop._add_writer(client_sock.fileno(), lambda: None)
    loop.close()
    loop._remove_writer(client_sock.fileno())


def test_add_reader_after_closing(loop, sock_pair):
    """Verify that we can remove a reader callback from an event loop."""
    client_sock, srv_sock = sock_pair

    loop.close()
    with pytest.raises(RuntimeError):
        loop._add_reader(srv_sock.fileno(), lambda: None)


def test_add_writer_after_closing(loop, sock_pair):
    """Verify that we can remove a reader callback from an event loop."""
    client_sock, srv_sock = sock_pair

    loop.close()
    with pytest.raises(RuntimeError):
        loop._add_writer(client_sock.fileno(), lambda: None)


def test_can_add_writer(loop, sock_pair):
    """Verify that we can add a writer callback to an event loop."""

    def can_write():
        if not fut.done():
            # Indicate that we're done
            fut.set_result(None)
            client_sock.close()

    client_sock, _ = sock_pair
    fut = asyncio.Future()
    loop._add_writer(client_sock.fileno(), can_write)
    assert len(loop._write_notifiers) == 1, "Notifier should be added"
    loop.run_until_complete(asyncio.wait_for(fut, timeout=1.0))


def test_can_remove_writer(loop, sock_pair):
    """Verify that we can remove a writer callback from an event loop."""
    client_sock, _ = sock_pair
    loop._add_writer(client_sock.fileno(), lambda: None)
    loop._remove_writer(client_sock.fileno())
    assert not loop._write_notifiers, "Notifier should be removed"


def test_add_reader_should_disable_qsocket_notifier_on_callback(loop, sock_pair):
    """Verify that add_reader disables QSocketNotifier during callback."""

    def can_read():
        nonlocal num_calls
        num_calls += 1

        if num_calls == 2:
            # Since we get called again, the QSocketNotifier should've been re-enabled before
            # this call (although disabled during)
            assert not notifier.isEnabled()
            srv_sock.recv(1)
            fut.set_result(None)
            srv_sock.close()
            return

        assert not notifier.isEnabled()

    def write():
        client_sock.send(b"a")
        client_sock.close()

    num_calls = 0
    client_sock, srv_sock = sock_pair
    loop.call_soon(write)

    fut = asyncio.Future()
    loop._add_reader(srv_sock.fileno(), can_read)
    notifier = loop._read_notifiers[srv_sock.fileno()]
    loop.run_until_complete(asyncio.wait_for(fut, timeout=1.0))


def test_add_writer_should_disable_qsocket_notifier_on_callback(loop, sock_pair):
    """Verify that add_writer disables QSocketNotifier during callback."""

    def can_write():
        nonlocal num_calls
        num_calls += 1

        if num_calls == 2:
            # Since we get called again, the QSocketNotifier should've been re-enabled before
            # this call (although disabled during)
            assert not notifier.isEnabled()
            fut.set_result(None)
            client_sock.close()
            return

        assert not notifier.isEnabled()

    num_calls = 0
    client_sock, _ = sock_pair
    fut = asyncio.Future()
    loop._add_writer(client_sock.fileno(), can_write)
    notifier = loop._write_notifiers[client_sock.fileno()]
    loop.run_until_complete(asyncio.wait_for(fut, timeout=1.0))


def test_reader_writer_echo(loop, sock_pair):
    """Verify readers and writers can send data to each other."""
    c_sock, s_sock = sock_pair

    async def mycoro():
        c_reader, c_writer = await asyncio.open_connection(sock=c_sock)
        s_reader, s_writer = await asyncio.open_connection(sock=s_sock)

        data = b"Echo... Echo... Echo..."
        s_writer.write(data)
        await s_writer.drain()
        read_data = await c_reader.readexactly(len(data))
        assert data == read_data
        s_writer.close()

    loop.run_until_complete(asyncio.wait_for(mycoro(), timeout=1.0))


def test_regression_bug13(loop, sock_pair):
    """Verify that a simple handshake between client and server works as expected."""
    c_sock, s_sock = sock_pair
    client_done, server_done = asyncio.Future(), asyncio.Future()

    async def server_coro():
        s_reader, s_writer = await asyncio.open_connection(sock=s_sock)

        s_writer.write(b"1")
        await s_writer.drain()
        assert (await s_reader.readexactly(1)) == b"2"
        s_writer.write(b"3")
        await s_writer.drain()
        server_done.set_result(True)

    result1 = None
    result3 = None

    async def client_coro():
        def cb1():
            nonlocal result1
            assert result1 is None
            loop._remove_reader(c_sock.fileno())
            result1 = c_sock.recv(1)
            loop._add_writer(c_sock.fileno(), cb2)

        def cb2():
            nonlocal result3
            assert result3 is None
            c_sock.send(b"2")
            loop._remove_writer(c_sock.fileno())
            loop._add_reader(c_sock.fileno(), cb3)

        def cb3():
            nonlocal result3
            assert result3 is None
            result3 = c_sock.recv(1)
            loop._remove_reader(c_sock.fileno())
            client_done.set_result(True)

        loop._add_reader(c_sock.fileno(), cb1)

    _client_task = loop.create_task(client_coro())
    _server_task = loop.create_task(server_coro())

    both_done = asyncio.gather(client_done, server_done)
    loop.run_until_complete(asyncio.wait_for(both_done, timeout=1.0))
    assert result1 == b"1"
    assert result3 == b"3"


def test_add_reader_replace(loop, sock_pair):
    c_sock, s_sock = sock_pair
    callback_invoked = asyncio.Future()

    called1 = False
    called2 = False

    def any_callback():
        if not callback_invoked.done():
            callback_invoked.set_result(True)
        loop._remove_reader(c_sock.fileno())

    def callback1():
        # the "bad" callback: if this gets invoked, something went wrong
        nonlocal called1
        called1 = True
        any_callback()

    def callback2():
        # the "good" callback: this is the one which should get called
        nonlocal called2
        called2 = True
        any_callback()

    async def server_coro():
        s_reader, s_writer = await asyncio.open_connection(sock=s_sock)
        s_writer.write(b"foo")
        await s_writer.drain()

    async def client_coro():
        loop._add_reader(c_sock.fileno(), callback1)
        loop._add_reader(c_sock.fileno(), callback2)
        await callback_invoked
        loop._remove_reader(c_sock.fileno())
        assert (await loop.sock_recv(c_sock, 3)) == b"foo"

    client_done = loop.create_task(client_coro())
    server_done = loop.create_task(server_coro())

    both_done = asyncio.wait(
        [server_done, client_done], return_when=asyncio.FIRST_EXCEPTION
    )
    loop.run_until_complete(asyncio.wait_for(both_done, timeout=0.1))
    assert not called1
    assert called2


def test_add_writer_replace(loop, sock_pair):
    c_sock, s_sock = sock_pair
    callback_invoked = asyncio.Future()

    called1 = False
    called2 = False

    def any_callback():
        if not callback_invoked.done():
            callback_invoked.set_result(True)
        loop._remove_writer(c_sock.fileno())

    def callback1():
        # the "bad" callback: if this gets invoked, something went wrong
        nonlocal called1
        called1 = True
        any_callback()

    def callback2():
        # the "good" callback: this is the one which should get called
        nonlocal called2
        called2 = True
        any_callback()

    async def client_coro():
        loop._add_writer(c_sock.fileno(), callback1)
        loop._add_writer(c_sock.fileno(), callback2)
        await callback_invoked
        loop._remove_writer(c_sock.fileno())

    loop.run_until_complete(asyncio.wait_for(client_coro(), timeout=0.1))
    assert not called1
    assert called2


@pytest.mark.parametrize("kind", ["reader", "writer"])
def test_reader_writer_context(loop, sock_pair, kind):
    """Verify that reader and writer callbacks run in the context they are given."""
    c_sock, s_sock = sock_pair
    var = contextvars.ContextVar("var", default="unset")
    context = contextvars.copy_context()
    context.run(var.set, "given")
    result = loop.create_future()

    def callback():
        getattr(loop, f"_remove_{kind}")(c_sock.fileno())
        result.set_result(var.get())

    getattr(loop, f"_add_{kind}")(c_sock.fileno(), callback, context=context)
    s_sock.send(b"1")
    value = loop.run_until_complete(asyncio.wait_for(result, timeout=1.0))
    assert value == "given"


@pytest.mark.parametrize("kind", ["reader", "writer"])
def test_reader_writer_default_context(loop, sock_pair, kind):
    """Verify that callbacks run in the context they were registered in by default."""
    c_sock, s_sock = sock_pair
    var = contextvars.ContextVar("var", default="unset")
    result = loop.create_future()

    def callback():
        getattr(loop, f"_remove_{kind}")(c_sock.fileno())
        result.set_result(var.get())

    def register():
        var.set("registered")
        getattr(loop, f"_add_{kind}")(c_sock.fileno(), callback)

    contextvars.copy_context().run(register)
    s_sock.send(b"1")
    value = loop.run_until_complete(asyncio.wait_for(result, timeout=1.0))
    assert value == "registered"


def test_remove_reader_idempotence(loop, sock_pair):
    fd = sock_pair[0].fileno()

    def cb():
        pass

    removed0 = loop._remove_reader(fd)
    loop._add_reader(fd, cb)
    removed1 = loop._remove_reader(fd)
    removed2 = loop._remove_reader(fd)

    assert not removed0
    assert removed1
    assert not removed2


def test_remove_writer_idempotence(loop, sock_pair):
    fd = sock_pair[0].fileno()

    def cb():
        pass

    removed0 = loop._remove_writer(fd)
    loop._add_writer(fd, cb)
    removed1 = loop._remove_writer(fd)
    removed2 = loop._remove_writer(fd)

    assert not removed0
    assert removed1
    assert not removed2


def test_scheduling(loop, sock_pair):
    s1, s2 = sock_pair
    fd = s1.fileno()
    cb_called = asyncio.Future()

    def writer_cb(fut):
        if fut.done():
            cb_called.set_exception(ValueError("writer_cb called twice"))
        fut.set_result(None)

    def fut_cb(fut):
        loop._remove_writer(fd)
        cb_called.set_result(None)

    fut = asyncio.Future()
    fut.add_done_callback(fut_cb)
    loop._add_writer(fd, writer_cb, fut)
    loop.run_until_complete(cb_called)


@pytest.mark.xfail(
    "sys.version_info < (3,4)",
    reason="Doesn't work on python older than 3.4",
)
def test_exception_handler(loop):
    handler_called = False
    coro_run = False
    loop.set_debug(False)

    async def future_except():
        nonlocal coro_run
        coro_run = True
        loop.stop()
        raise ExceptionTester()

    def exct_handler(loop, data):
        nonlocal handler_called
        handler_called = True

    loop.set_exception_handler(exct_handler)
    loop.create_task(future_except())
    loop.run_forever()

    assert coro_run
    assert handler_called


def test_exception_handler_simple(loop):
    handler_called = False

    def exct_handler(loop, data):
        nonlocal handler_called
        handler_called = True

    loop.set_exception_handler(exct_handler)
    fut1 = asyncio.Future()
    fut1.set_exception(ExceptionTester())

    async def coro(future):
        await future

    loop.create_task(coro(fut1))
    del fut1
    loop.call_later(0.1, loop.stop)
    loop.run_forever()
    assert handler_called


def test_not_running_immediately_after_stopped(loop):
    async def mycoro():
        assert loop.is_running()
        await asyncio.sleep(0)
        loop.stop()
        assert not loop.is_running()

    assert not loop.is_running()
    loop.run_until_complete(mycoro())
    assert not loop.is_running()


def test_async_slot(loop):
    no_args_called = asyncio.Event()
    with_args_called = asyncio.Event()
    trailing_args_called = asyncio.Event()
    error_called = asyncio.Event()
    cancel_called = asyncio.Event()

    async def slot_no_args():
        no_args_called.set()

    async def slot_with_args(flag: bool):
        assert flag
        with_args_called.set()

    async def slot_trailing_args(flag: bool):
        assert flag
        trailing_args_called.set()

    async def slot_signature_mismatch(_: bool): ...

    async def slot_with_error():
        error_called.set()
        raise ValueError("Test")

    async def slot_with_cancel():
        cancel_called.set()
        raise asyncio.CancelledError()

    async def main():
        # passing kwargs to the underlying Slot such as name, arguments, return
        sig = qasync._make_signaller(qasync.QtCore)
        sig.signal.connect(qasync.asyncSlot(name="slot")(slot_no_args))
        sig.signal.emit()

        sig1 = qasync._make_signaller(qasync.QtCore, bool)
        sig1.signal.connect(qasync.asyncSlot(bool)(slot_with_args))
        sig1.signal.emit(True)

        # when a signal produces more arguments than a slot, trailing args are removed
        sig2 = qasync._make_signaller(qasync.QtCore, bool, bool)
        sig2.signal.connect(qasync.asyncSlot()(slot_trailing_args))
        sig2.signal.emit(True, False)

        # signature mismatch when called
        with pytest.raises(TypeError):
            qasync.asyncSlot(bool)(slot_signature_mismatch)()

        all_done = asyncio.gather(
            no_args_called.wait(), with_args_called.wait(), trailing_args_called.wait()
        )
        await asyncio.wait_for(all_done, timeout=1.0)

        with mock.patch.object(sys, "excepthook") as excepthook:
            sig3 = qasync._make_signaller(qasync.QtCore)
            sig3.signal.connect(qasync.asyncSlot()(slot_with_error))
            sig3.signal.emit()
            await asyncio.wait_for(error_called.wait(), timeout=1.0)
            excepthook.assert_called_once()
            assert isinstance(excepthook.call_args[0][1], ValueError)

        with mock.patch.object(sys, "excepthook") as excepthook:
            sig4 = qasync._make_signaller(qasync.QtCore)
            sig4.signal.connect(qasync.asyncSlot()(slot_with_cancel))
            sig4.signal.emit()
            await asyncio.wait_for(cancel_called.wait(), timeout=1.0)
            excepthook.assert_not_called()

    loop.run_until_complete(main())


def test_async_slot_direct_call(loop):
    started = asyncio.Event()

    class Receiver(QtCore.QObject):
        @qasync.asyncSlot(int)
        async def slot(self, value):
            if value < 0:
                raise ValueError(value)
            if value == 0:
                started.set()
                await loop.create_future()
            return 2 * value

    async def main():
        receiver = Receiver()
        assert await receiver.slot(21) == 42
        with mock.patch.object(sys, "excepthook") as hook:
            task = receiver.slot(0)
            await started.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            hook.assert_not_called()

            with pytest.raises(ValueError) as error:
                await receiver.slot(-1)
            hook.assert_called_once()
            assert hook.call_args[0][1] is error.value

            results = await asyncio.gather(
                receiver.slot(1), receiver.slot(-2), return_exceptions=True
            )
            assert results[0] == 2
            assert isinstance(results[1], ValueError)
            assert hook.call_count == 2

            hook.side_effect = RuntimeError("broken hook")
            with mock.patch.object(loop, "call_exception_handler") as handler:
                with pytest.raises(ValueError):
                    await receiver.slot(-3)
                handler.assert_called_once()
                assert handler.call_args[0][0]["exception"] is hook.side_effect

    loop.run_until_complete(asyncio.wait_for(main(), timeout=1))


def test_async_slot_signal_keeps_task_alive(loop):
    started = loop.create_future()

    @qasync.asyncSlot()
    async def slot():
        started.set_result(weakref.ref(asyncio.current_task()))
        # No external reference to the future should keep this task alive.
        await loop.create_future()

    async def main():
        sig = qasync._make_signaller(QtCore)
        sig.signal.connect(slot)
        sig.signal.emit()
        task_ref = await started
        gc.collect()
        task = task_ref()
        assert task is not None
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task not in qasync.background_tasks

    loop.run_until_complete(asyncio.wait_for(main(), timeout=1))


@pytest.mark.parametrize(
    "cancel", [False, True], ids=["wrapped-signal", "cancel-cleanup"]
)
def test_async_slot_task_factory(loop, monkeypatch, cancel):
    ready = asyncio.Event()
    refs, hooks, diagnostics, calls = [], [], [], []
    monkeypatch.setattr(sys, "excepthook", lambda kind, *_: hooks.append(kind))
    loop.set_exception_handler(lambda _, ctx: diagnostics.append(ctx["message"]))

    @qasync.asyncSlot()
    async def slot():
        calls.append(1)
        raise ValueError("slot failed")

    def factory(loop, coro, **kwargs):
        async def forward():
            return await inner

        async def cleanup():
            try:
                return await coro
            finally:
                ready.set()
                await loop.create_future()

        if cancel:
            task = asyncio.Task(cleanup(), loop=loop, **kwargs)
        else:
            inner = asyncio.Task(coro, loop=loop, **kwargs)
            task = asyncio.Task(forward(), loop=loop, **kwargs)
            task.add_done_callback(lambda _: ready.set())
        refs.append(weakref.ref(task))
        return task

    async def main():
        button = qasync.QtWidgets.QPushButton()
        button.clicked.connect(slot)
        previous = loop.get_task_factory()
        loop.set_task_factory(factory)
        try:
            if cancel:
                task = slot()
            else:
                button.click()
        finally:
            loop.set_task_factory(previous)
        await ready.wait()
        if cancel:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    loop.run_until_complete(asyncio.wait_for(main(), timeout=1))
    # The callback resuming main() may itself hold the cancelled task.
    gc.collect()
    assert calls == [1]
    assert hooks == [ValueError]
    assert not diagnostics
    assert len(refs) == 1 and refs[0]() is None


def test_async_close(loop, application):
    close_called = asyncio.Event()
    close_err_called = asyncio.Event()
    close_hang_called = asyncio.Event()

    @qasync.asyncClose
    async def close():
        close_called.set()
        return 33

    @qasync.asyncClose
    async def close_err():
        close_err_called.set()
        raise ValueError("Test")

    @qasync.asyncClose
    async def close_hang():
        # do an actual cancel instead of directly raising, for completeness.
        current = asyncio.current_task()
        assert current is not None

        async def killer():
            await asyncio.sleep(0.001)
            current.cancel()

        asyncio.create_task(killer())
        close_hang_called.set()
        await asyncio.Event().wait()
        assert False, "Should have been cancelled"

    # need to run in async context to have a running event loop
    async def main():
        # close() is a synchronous top level call, need
        # to wrap it to be able to enter event loop

        # test that a regular close works
        assert await qasync.asyncWrap(close) == 33
        assert close_called.is_set()

        # test that an exception in the async close is propagated
        with pytest.raises(ValueError) as err:
            await qasync.asyncWrap(close_err)
        assert err.value.args[0] == "Test"
        assert close_err_called.is_set()

        # test that a CancelledError is not propagated
        assert await qasync.asyncWrap(close_hang) is None
        assert close_hang_called.is_set()

    loop.run_until_complete(main())


@pytest.mark.parametrize(
    "async_wrap, expect_async_called, expect_exception",
    [(False, False, True), (True, True, False)],
)
def test_async_wrap(
    loop, application, async_wrap, expect_async_called, expect_exception
):
    """
    Re-entering the event loop from a Task will fail if there is another
    runnable task.
    """
    async_called = False
    main_called = False

    async def async_job():
        nonlocal async_called
        async_called = True

    def sync_callback():
        coro = async_job()
        asyncio.create_task(coro)
        assert not async_called
        application.processEvents()
        assert async_called if expect_async_called else not async_called
        return 1, coro

    async def main():
        nonlocal main_called
        if async_wrap:
            res, coro = await qasync.asyncWrap(sync_callback)
        else:
            res, coro = sync_callback()
            if expect_exception:
                await coro  # avoid warnings about unawaited coroutines
        assert res == 1
        main_called = True

    exceptions = []
    loop.set_exception_handler(lambda loop, context: exceptions.append(context))

    loop.run_until_complete(main())
    assert main_called, "The main function should have been called"

    if expect_exception:
        # We will now have an error in there, because the task 'async_job' could not
        # be entered, because the task 'main' was still being executed by the event loop.
        assert len(exceptions) == 1
        assert isinstance(exceptions[0]["exception"], RuntimeError)
    else:
        assert len(exceptions) == 0


def test_slow_callback_duration_logging(loop, caplog):
    async def mycoro():
        time.sleep(1)

    caplog.clear()
    loop.set_debug(True)
    loop.slow_callback_duration = 0.1
    with caplog.at_level(logging.WARNING):
        loop.run_until_complete(mycoro())
    assert len(caplog.records) == 1
    msg = caplog.records[0].message
    assert "Executing" in msg
    assert "took" in msg
    assert "seconds" in msg


def test_run_until_complete_returns_future_result(loop):
    async def coro():
        await asyncio.sleep(0)
        return 42

    assert loop.run_until_complete(asyncio.wait_for(coro(), timeout=1)) == 42


def test_run_until_complete_future(loop):
    """Test that run_until_complete accepts futures"""

    fut = asyncio.Future()
    loop.call_soon(lambda: fut.set_result(42))
    assert loop.run_until_complete(fut) == 42


def test_run_until_complete_resumes_task_on_quit(loop, application):
    """Verify that a task woken by aboutToQuit resumes while the loop is running."""

    async def coro():
        quitting = asyncio.Event()
        application.aboutToQuit.connect(quitting.set)
        try:
            loop.call_soon(application.quit)
            await quitting.wait()
            return asyncio.get_running_loop()
        finally:
            application.aboutToQuit.disconnect(quitting.set)

    assert loop.run_until_complete(coro()) is loop


def test_run_forever_custom_exit_code(loop, application):
    if hasattr(application, "exec"):
        orig_exec = application.exec
        application.exec = lambda: 42
        try:
            assert loop.run_forever() == 42
        finally:
            application.exec = orig_exec
    else:
        orig_exec = application.exec_
        application.exec_ = lambda: 42
        try:
            assert loop.run_forever() == 42
        finally:
            application.exec_ = orig_exec


def test_loop_non_reentrant(loop):
    async def noop():
        pass

    async def task():
        t = loop.create_task(noop())
        with pytest.raises(RuntimeError):
            loop.run_forever()

        with pytest.raises(RuntimeError):
            loop.run_until_complete(t)
        return 43

    t = loop.create_task(task())
    loop.run_until_complete(t)
    assert t.result() == 43


@pytest.mark.parametrize("qtparent", [False, True])
def test_qeventloop_in_qthread(qtparent):
    class CoroutineExecutorThread(qasync.QtCore.QThread):
        def __init__(self, coro):
            super().__init__()
            self.coro = coro
            self.loop = None
            self.owner = None

        def run(self):
            # provide a parent object for temporary objects that belongs
            # to the thread
            self.owner = QtCore.QObject()
            parent = self.owner if qtparent else None
            if not qtparent:
                with pytest.raises(RuntimeError):
                    self.loop = qasync.QEventLoop(self, qtparent=parent)
                return
            else:
                self.loop = qasync.QEventLoop(self, qtparent=parent)
            asyncio.set_event_loop(self.loop)
            asyncio.run(self.coro)

        def join(self):
            if self.loop:
                self.loop.stop()
                self.loop.close()
            self.wait()

    event = threading.Event()

    async def coro():
        await asyncio.sleep(0.1)
        event.set()

    thread = CoroutineExecutorThread(coro())
    thread.start()

    if qtparent:
        assert event.wait(timeout=1), "Coroutine did not execute successfully"

    thread.join()  # Ensure thread cleanup


def teardown_module(module):
    """
    Remove handlers from all loggers
    See: https://github.com/pytest-dev/pytest/issues/5502
    """
    loggers = [logging.getLogger()] + list(logging.Logger.manager.loggerDict.values())
    for logger in loggers:
        handlers = getattr(logger, "handlers", [])
        for handler in handlers:
            if isinstance(logger, logging.Logger):
                logger.removeHandler(handler)
