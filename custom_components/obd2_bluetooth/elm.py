"""Minimal async ELM327/STN command layer over a raw RFCOMM file descriptor."""

from __future__ import annotations

import asyncio
import logging
import os

from .pids import parse_support_bitmap

_LOGGER = logging.getLogger(__name__)


def _strip_can_dlc(frame: bytes) -> bytes:
    """Remove an ELM-rendered CAN DLC byte when it precedes ISO-TP data.

    With headers enabled, some ELM firmware emits the DLC as a separate byte
    (for example, 7E8 08 03 62 F4 0C ...). ATS0 removes spaces but not the
    DLC, so normalize each frame before interpreting its ISO-TP PCI byte.
    """
    if (
        len(frame) >= 3
        and frame[0] <= 8
        and frame[0] == len(frame) - 1
        and frame[1] >> 4 in (0, 1, 2)
    ):
        return frame[1:]
    return frame


class ElmError(Exception):
    """Link dropped, timed out, or the adapter misbehaved."""


class ElmTimeout(ElmError):
    """The adapter didn't finish a reply in time (link may still be fine)."""


class ElmLink:
    """Request/response over the adapter's '>' prompt protocol."""

    def __init__(self, fd: int) -> None:
        self._fd = fd
        os.set_blocking(fd, False)
        self._loop = asyncio.get_running_loop()
        self._buf = bytearray()
        self._lock = asyncio.Lock()
        self._request_lock = asyncio.Lock()
        self._closed = False
        self.version: str | None = None  # ATI, e.g. "ELM327 v1.3a"
        self.device: str | None = None  # STI, e.g. "STN1110 v4.x"

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            os.close(self._fd)
        except OSError:
            pass

    @property
    def identity(self) -> str:
        return self.device or self.version or "ELM327 adapter"

    async def initialize(self) -> None:
        await self.command("ATZ", timeout=5)
        for cmd in ("ATE0", "ATL0", "ATS0", "ATH0", "ATSP0", "ATAT2"):
            await self.command(cmd)
        self.version = " ".join(await self.command("ATI")) or None
        try:
            sti = " ".join(await self.command("STI"))
            self.device = sti if sti and "?" not in sti else None
        except ElmError:
            self.device = None

    async def voltage(self) -> float | None:
        """Adapter-measured voltage on OBD pin 16 (the starter battery)."""
        async with self._request_lock:
            for line in await self.command("ATRV"):
                try:
                    return float(line.upper().rstrip("V"))
                except ValueError:
                    continue
        return None

    async def query_all(self, pid: int, timeout: float = 5.0) -> list[bytes]:
        """Mode 01 request; one payload per ECU that answered (CAN buses
        often have the engine and transmission modules both reply)."""
        async with self._request_lock:
            lines = await self.command(f"01{pid:02X}", timeout)
            prefix = f"41{pid:02X}"
            out: list[bytes] = []
            for line in lines:
                hexstr = line.replace(" ", "")
                if hexstr.startswith(prefix):
                    try:
                        out.append(bytes.fromhex(hexstr[4:]))
                    except ValueError:
                        continue
            return out

    async def query(self, pid: int, timeout: float = 5.0) -> bytes | None:
        """Mode 01 request; first answer, or None if no ECU answered."""
        answers = await self.query_all(pid, timeout)
        return answers[0] if answers else None

    async def query_custom(
        self, mode: str, pid: str, header: str = "", timeout: float = 5.0
    ) -> bytes | None:
        """Query a configured mode/PID, optionally addressing one CAN ECU."""
        mode = mode.upper()
        pid = pid.upper()
        response_prefix = f"{int(mode, 16) + 0x40:02X}{pid}"
        selected_header = bool(header)
        # For 11-bit CAN, the ECU response arbitration ID is normally
        # request ID + 8 (e.g. APIM request 7D0 replies on 7D8).
        response_header = header.upper()
        if selected_header and len(response_header) == 3:
            response_header = f"{(int(response_header, 16) + 8) & 0x7FF:03X}"
        async with self._request_lock:
            try:
                if selected_header:
                    await self.command("ATH1")
                    await self.command(f"ATSH{header.upper()}")
                request = f"{mode}{pid}"
                lines = await self.command(request, timeout)
                _LOGGER.debug(
                    "Custom OBD request: mode=%s pid=%s request_header=%s "
                    "expected_response_header=%s raw_lines=%s",
                    mode, pid, header.upper() if selected_header else "functional",
                    response_header if selected_header else "any", lines,
                )
                frames: list[bytes] = []
                prefix = bytes.fromhex(response_prefix)
                for line in lines:
                    compact = line.replace(" ", "").upper()
                    if selected_header:
                        if not compact.startswith(response_header):
                            _LOGGER.debug(
                                "Ignoring custom OBD response with unexpected "
                                "header: expected=%s line=%s",
                                response_header, line,
                            )
                            continue
                        frame_hex = compact[len(response_header):]
                        if len(frame_hex) < 2 or len(frame_hex) % 2:
                            _LOGGER.debug("Ignoring malformed CAN frame: %s", line)
                            continue
                        try:
                            frames.append(_strip_can_dlc(bytes.fromhex(frame_hex)))
                        except ValueError:
                            _LOGGER.debug("Ignoring non-hex CAN frame: %s", line)
                    else:
                        index = compact.find(response_prefix)
                        if index < 0:
                            _LOGGER.debug("No %s payload in custom response: %s", response_prefix, line)
                            continue
                        try:
                            payload = bytes.fromhex(compact[index + len(response_prefix):])
                        except ValueError:
                            _LOGGER.debug("Malformed custom OBD payload: %s", line)
                            continue
                        _LOGGER.debug("Custom OBD single-line payload: %s", payload.hex(" "))
                        return payload

                # Frames are normalized individually before ISO-TP assembly.
                # This is important for consecutive frames too: some ELM
                # adapters include a DLC byte on every CAN line.
                for frame_index, frame in enumerate(frames):
                    if not frame:
                        continue
                    frame_type = frame[0] >> 4
                    if frame_type == 0:
                        length = frame[0] & 0x0F
                        payload = frame[1:1 + length]
                        if len(payload) != length:
                            _LOGGER.debug(
                                "Incomplete ISO-TP single frame: expected=%s got=%s",
                                length, len(payload),
                            )
                            continue
                        if payload.startswith(prefix):
                            result = payload[len(prefix):]
                            _LOGGER.debug("Custom OBD ISO-TP single-frame payload: %s", result.hex(" "))
                            return result
                    elif frame_type == 1 and len(frame) >= 2:
                        total_length = ((frame[0] & 0x0F) << 8) | frame[1]
                        payload = bytearray(frame[2:])
                        expected_sequence = 1
                        for consecutive in frames[frame_index + 1:]:
                            if not consecutive or consecutive[0] >> 4 != 2:
                                continue
                            sequence = consecutive[0] & 0x0F
                            if sequence != expected_sequence:
                                _LOGGER.debug(
                                    "ISO-TP sequence mismatch: expected=%X received=%X",
                                    expected_sequence, sequence,
                                )
                                break
                            payload.extend(consecutive[1:])
                            expected_sequence = (expected_sequence + 1) & 0x0F
                            if len(payload) >= total_length:
                                break
                        if len(payload) < total_length:
                            _LOGGER.debug(
                                "Incomplete ISO-TP multi-frame response: expected=%s got=%s frames=%s",
                                total_length, len(payload),
                                [part.hex(" ") for part in frames],
                            )
                            continue
                        payload = bytes(payload[:total_length])
                        if payload.startswith(prefix):
                            result = payload[len(prefix):]
                            _LOGGER.debug("Custom OBD ISO-TP multi-frame payload: %s", result.hex(" "))
                            return result
                _LOGGER.debug(
                    "No valid Mode %s PID %s response found; response frames=%s",
                    mode, pid, [frame.hex(" ") for frame in frames],
                )
                return None
            finally:
                if selected_header and not self._closed:
                    # Restore functional CAN addressing and normal display.
                    try:
                        await self.command("ATSH7DF")
                        await self.command("ATH0")
                    except ElmError as err:
                        _LOGGER.debug("Could not restore ELM header/display settings: %s", err)

    async def monitor_focus_door_frame(self, duration: float = 0.65) -> bytes | None:
        """Listen briefly for a broadcast 0x360 frame; never transmit CAN data.

        Focus MK3 reference only. This is a passive bus observation, not
        a Mode 22 PID request. Restore normal OBD settings after monitoring.
        """
        async with self._request_lock:
            try:
                await self.command("ATH1")
                await self.command("ATCRA360")
                # ATMA streams without a prompt. Capture its output directly:
                # command() would discard it when issuing the next command.
                async with self._lock:
                    self._drain()
                    self._write(b"ATMA\\r")
                    deadline = self._loop.time() + duration
                    while self._loop.time() < deadline:
                        try:
                            self._buf += await self._read_some(
                                deadline - self._loop.time(), "ATMA"
                            )
                        except ElmTimeout:
                            break
                    self._write(b"\\r")  # Stop monitoring.
                    try:
                        self._buf += await self._read_some(0.5, "stop ATMA")
                    except ElmTimeout:
                        pass
                    captured = bytes(self._buf)
                    self._buf.clear()
                lines = captured.decode("ascii", "ignore").replace("\\n", "\\r").split("\\r")
                for line in reversed(lines):
                    compact = line.replace(" ", "").upper()
                    if not compact.startswith("360"):
                        continue
                    try:
                        data = bytes.fromhex(compact[3:])
                    except ValueError:
                        continue
                    if len(data) == 9 and data[0] == 8:
                        data = data[1:]
                    if len(data) == 8:
                        return data
                return None
            finally:
                if not self._closed:
                    await self.command("ATCRA")
                    await self.command("ATH0")

    async def supported_pids(self) -> set[int]:
        supported: set[int] = set()
        for base in (0x00, 0x20, 0x40):
            # First call may search protocols. Union every ECU's bitmap: which
            # module answers first varies between boots.
            answers = await self.query_all(base, timeout=10)
            if not answers:
                break
            for raw in answers:
                supported |= parse_support_bitmap(base, raw)
            if base + 0x20 not in supported:
                break
        return supported

    async def command(self, cmd: str, timeout: float = 3.0) -> list[str]:
        async with self._lock:
            if self._closed:
                raise ElmError("link closed")
            self._drain()
            self._write((cmd + "\r").encode())
            deadline = self._loop.time() + timeout
            while b">" not in self._buf:
                remaining = deadline - self._loop.time()
                if remaining <= 0:
                    raise ElmTimeout(f"timeout waiting for reply to {cmd}")
                self._buf += await self._read_some(remaining, cmd)
            raw = bytes(self._buf[: self._buf.index(b">")])
            self._buf.clear()
        text = raw.decode("ascii", "ignore").replace("\x00", "")
        lines = [ln.strip() for ln in text.replace("\n", "\r").split("\r")]
        return [ln for ln in lines if ln and ln != cmd and ln != "SEARCHING..."]

    def _write(self, data: bytes) -> None:
        try:
            while data:
                sent = os.write(self._fd, data)
                data = data[sent:]
        except OSError as err:
            self.close()
            raise ElmError(f"write failed: {err}") from err

    def _drain(self) -> None:
        """Discard late bytes from a previously timed-out command."""
        self._buf.clear()
        while True:
            try:
                chunk = os.read(self._fd, 1024)
            except BlockingIOError:
                return
            except OSError as err:
                self.close()
                raise ElmError(f"read failed: {err}") from err
            if not chunk:
                self.close()
                raise ElmError("link closed by adapter")

    async def _read_some(self, timeout: float, cmd: str) -> bytes:
        fut: asyncio.Future[None] = self._loop.create_future()

        def _ready() -> None:
            if not fut.done():
                fut.set_result(None)

        self._loop.add_reader(self._fd, _ready)
        try:
            await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError as err:
            raise ElmTimeout(f"timeout waiting for reply to {cmd}") from err
        finally:
            self._loop.remove_reader(self._fd)
        try:
            data = os.read(self._fd, 1024)
        except BlockingIOError:
            return b""
        except OSError as err:
            self.close()
            raise ElmError(f"read failed: {err}") from err
        if not data:
            self.close()
            raise ElmError("link closed by adapter")
        return data
