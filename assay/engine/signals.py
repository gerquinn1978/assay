"""Signal handling for pause and stop control (ADR-007).

PauseController provides an asyncio-compatible mechanism for the generator
dispatch loop to check whether to continue, pause, or stop.

Signal wiring (SIGINT/SIGTERM) is handled separately at the CLI level —
this module provides the coordination primitive only.
"""

import asyncio


class PauseController:
    """Controls pause/stop state for experiment execution.

    The generator dispatch loop checks `is_paused` or `is_stopped` before
    dispatching each new task. In-flight tasks complete naturally on pause;
    on stop, the caller cancels the TaskGroup.
    """

    def __init__(self) -> None:
        self._paused = False
        self._stopped = False
        self._pause_event = asyncio.Event()
        self._pause_event.set()  # not paused initially — event is "clear to proceed"

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def is_stopped(self) -> bool:
        return self._stopped

    def pause(self) -> None:
        """Signal a graceful pause. In-flight calls complete, no new ones start."""
        self._paused = True
        self._pause_event.clear()

    def stop(self) -> None:
        """Signal an immediate stop. Caller should cancel in-flight tasks."""
        self._stopped = True
        self._pause_event.clear()

    def resume(self) -> None:
        """Clear the pause state and allow dispatch to continue."""
        self._paused = False
        self._stopped = False
        self._pause_event.set()

    async def wait_if_paused(self) -> None:
        """Block until the pause is cleared (used for programmatic resume)."""
        await self._pause_event.wait()
