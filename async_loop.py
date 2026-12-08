# ##### BEGIN GPL LICENSE BLOCK #####
#
#  This program is free software; you can redistribute it and/or
#  modify it under the terms of the GNU General Public License
#  as published by the Free Software Foundation; either version 2
#  of the License, or (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program; if not, write to the Free Software Foundation,
#  Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301, USA.
#
# ##### END GPL LICENSE BLOCK #####

"""Manages the asyncio loop."""

import asyncio
import traceback
import concurrent.futures
import logging
import gc
import sys
import typing

import bpy

log = logging.getLogger(__name__)

_loop: typing.Optional[asyncio.AbstractEventLoop] = None


def get_loop() -> asyncio.AbstractEventLoop:
    """The event loop driven by Blender's timer.

    ``asyncio.get_event_loop()`` no longer creates a loop implicitly in newer Python versions
    (deprecated in 3.12, Blender 5.1+ ships 3.13), so the loop is created explicitly once.
    """
    global _loop
    if _loop is None or _loop.is_closed():
        if sys.platform == "win32":
            # The default SelectorEventLoop does not support subprocesses on Windows.
            _loop = asyncio.ProactorEventLoop()
        else:
            _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
    return _loop


def setup_asyncio_executor():
    """Sets up AsyncIO to run properly on each platform."""
    loop = get_loop()
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=10)
    loop.set_default_executor(executor)


def kick_async_loop(*args) -> bool:
    """Performs a single iteration of the asyncio event loop.

    :return: whether the asyncio loop should stop after this kick.
    """

    loop = get_loop()

    # Even when we want to stop, we always need to do one more
    # 'kick' to handle task-done callbacks.
    stop_after_this_kick = False

    if loop.is_closed():
        log.warning("loop closed, stopping immediately.")
        return True

    # Passing an explicit loop is required. Without it, the function uses
    # asyncio.get_running_loop(), which raises a RuntimeError as the current
    # loop isn't running.
    all_tasks = asyncio.all_tasks(loop=loop)

    if not len(all_tasks):
        log.debug("no more scheduled tasks, stopping after this kick.")
        stop_after_this_kick = True

    elif all(task.done() for task in all_tasks):
        log.debug(
            "all %i tasks are done, fetching results and stopping after this kick.",
            len(all_tasks),
        )
        stop_after_this_kick = True

        # Clean up circular references between tasks.
        gc.collect()

        for task_idx, task in enumerate(all_tasks):
            if not task.done():
                continue

            # noinspection PyBroadException
            try:
                res = task.result()
                log.debug("   task #%i: result=%r", task_idx, res)
            except asyncio.CancelledError:
                # No problem, we want to stop anyway.
                log.debug("   task #%i: cancelled", task_idx)
            except Exception:
                log.warning("{}: resulted in exception".format(task))
                traceback.print_exc()

            # for ref in gc.get_referrers(task):
            #     log.debug('      - referred by %s', ref)

    loop.stop()
    loop.run_forever()

    return stop_after_this_kick


# Seconds between two iterations of the event loop while tasks are pending.
KICK_INTERVAL = 0.01


def _timer_kick():
    """``bpy.app.timers`` callback driving the event loop until no task is pending.

    A timer does not belong to any window or region. The modal operator used before was dropped
    by Blender when it had been started from a popup (color picker, dropdown menu), the pending
    tasks then stalled until something else started the loop again.
    """
    try:
        stop = kick_async_loop()
    except Exception:  # noqa: BLE001 - never let the timer die silently
        log.exception("Error while running the asyncio loop")
        stop = True
    if stop:
        loop = get_loop()
        # A task may have been created by a callback during the last iteration
        if loop.is_closed() or all(task.done() for task in asyncio.all_tasks(loop=loop)):
            log.debug("Stopped asyncio loop kicking")
            return None
    return KICK_INTERVAL


def ensure_async_loop():
    if not bpy.app.timers.is_registered(_timer_kick):
        log.debug("Starting asyncio loop")
        bpy.app.timers.register(_timer_kick, first_interval=0.0)


def cancel_all_tasks(timeout: float = 2.0):
    """Cancel every pending task and let them finish, e.g. before another file is opened.

    Cancelled renders kill their sbsrender process instead of writing into the next file.
    """
    loop = get_loop()
    if loop.is_closed() or loop.is_running():
        return
    tasks = [task for task in asyncio.all_tasks(loop=loop) if not task.done()]
    if not tasks:
        return
    for task in tasks:
        task.cancel()
    loop.run_until_complete(asyncio.wait(tasks, timeout=timeout))


def erase_async_loop():
    log.debug("Erasing async loop")
    if bpy.app.timers.is_registered(_timer_kick):
        bpy.app.timers.unregister(_timer_kick)
    loop = get_loop()
    # stop() on a loop which is not running makes the next run stop right away
    if loop.is_running():
        loop.stop()


def call_operator_later(context, operator_id: str, **operator_kwargs):
    """Run an (asynchronous) operator from a property update callback.

    Update callbacks also run inside popups (color picker, dropdown menus, file browser). A modal
    operator started there is dropped by Blender together with the popup, so the operator is
    started by a timer, outside of the popup, in the window the change was made in.
    """
    window = getattr(context, "window", None)
    category, name = operator_id.split(".")

    def start():
        wm = bpy.context.window_manager
        target = window if window is not None and window in wm.windows[:] else None
        if target is None and len(wm.windows) > 0:
            target = wm.windows[0]
        if target is None:
            return None
        operator = getattr(getattr(bpy.ops, category), name)
        try:
            with bpy.context.temp_override(window=target):
                operator(**operator_kwargs)
        except Exception:  # noqa: BLE001 - a timer must not raise
            log.exception("Failed to run %s", operator_id)
        return None

    bpy.app.timers.register(start, first_interval=0.0)


# noinspection PyAttributeOutsideInit
class AsyncModalOperatorMixin:
    async_task = None  # asyncio task for fetching thumbnails
    signalling_future = (
        None  # asyncio future for signalling that we want to cancel everything.
    )
    log = logging.getLogger("%s.AsyncModalOperatorMixin" % __name__)

    _state = "INITIALIZING"
    stop_upon_exception = False
    timer = None

    def invoke(self, context, event):
        context.window_manager.modal_handler_add(self)
        self.timer = context.window_manager.event_timer_add(
            1 / 15, window=context.window
        )

        self.log.info("Starting")
        self._new_async_task(self.async_execute(context))
        return {"RUNNING_MODAL"}

    async def async_execute(self, context):
        """Entry point of the asynchronous operator.

        Implement in a subclass.
        """
        return

    def quit(self):
        """Signals the state machine to stop this operator from running."""
        self._state = "QUIT"

    def execute(self, context):
        return self.invoke(context, None)

    def modal(self, context, event):
        task = self.async_task

        if self._state == "QUIT":
            self._finish(context)
            return {"FINISHED"}

        if task is not None and task.done():
            # The operator must end with its task, otherwise every run leaves a modal
            # handler and a timer behind.
            if not task.cancelled():
                ex = task.exception()
                if ex is not None:
                    self._state = "EXCEPTION"
                    self.log.error(
                        "Exception while running task: %s",
                        "".join(traceback.format_exception(type(ex), ex, ex.__traceback__)),
                    )
            self._finish(context)
            return {"FINISHED"}

        return {"PASS_THROUGH"}

    def _finish(self, context):
        self._stop_async_task()
        if self.timer is not None:
            context.window_manager.event_timer_remove(self.timer)
            self.timer = None

    def _new_async_task(
            self, async_task: typing.Coroutine, future: asyncio.Future = None
    ):
        """Stops the currently running async task, and starts another one."""

        self.log.debug(
            "Setting up a new task %r, so any existing task must be stopped", async_task
        )
        self._stop_async_task()

        loop = get_loop()
        self.signalling_future = future or loop.create_future()
        self.async_task = asyncio.ensure_future(async_task, loop=loop)
        self.log.debug("Created new task %r", self.async_task)

        # Start the async manager so everything happens.
        ensure_async_loop()

    def _stop_async_task(self):
        self.log.debug("Stopping async task")
        if self.async_task is None:
            self.log.debug("No async task, trivially stopped")
            return

        # Signal that we want to stop.
        self.async_task.cancel()
        if not self.signalling_future.done():
            self.log.info("Signalling that we want to cancel anything that's running.")
            self.signalling_future.cancel()

        # Wait until the asynchronous task is done.
        if not self.async_task.done():
            self.log.info("blocking until async task is done.")
            loop = get_loop()
            try:
                loop.run_until_complete(self.async_task)
            except asyncio.CancelledError:
                self.log.info("Asynchronous task was cancelled")
                return

        # noinspection PyBroadException
        try:
            self.async_task.result()  # This re-raises any exception of the task.
        except asyncio.CancelledError:
            self.log.info("Asynchronous task was cancelled")
        except Exception:
            # Already logged by modal()
            pass
        finally:
            self.async_task = None


def register():
    pass


def unregister():
    cancel_all_tasks()
    erase_async_loop()
