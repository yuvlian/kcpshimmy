import ctypes
from typing import Callable

try:
    ikcp = ctypes.CDLL("./ikcp.dll")
except Exception as e:
    print(f"failed to load ikcp.dll: {e}")
    ikcp = None

if ikcp:
    IUINT32 = ctypes.c_uint32
    IINT32 = ctypes.c_int32

    OUTPUT_CALLBACK = ctypes.CFUNCTYPE(
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_char),
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_void_p,
    )

    ikcp.ikcp_create.argtypes = [IUINT32, IUINT32, ctypes.c_void_p]
    ikcp.ikcp_create.restype = ctypes.c_void_p

    ikcp.ikcp_release.argtypes = [ctypes.c_void_p]

    ikcp.ikcp_setoutput.argtypes = [ctypes.c_void_p, OUTPUT_CALLBACK]

    ikcp.ikcp_recv.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char),
        ctypes.c_int,
    ]
    ikcp.ikcp_recv.restype = ctypes.c_int

    ikcp.ikcp_send.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char),
        ctypes.c_int,
    ]
    ikcp.ikcp_send.restype = ctypes.c_int

    ikcp.ikcp_update.argtypes = [ctypes.c_void_p, IUINT32]

    ikcp.ikcp_check.argtypes = [ctypes.c_void_p, IUINT32]
    ikcp.ikcp_check.restype = IUINT32

    ikcp.ikcp_input.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char),
        ctypes.c_long,
    ]
    ikcp.ikcp_input.restype = ctypes.c_int

    ikcp.ikcp_setmtu.argtypes = [ctypes.c_void_p, ctypes.c_int]
    ikcp.ikcp_setmtu.restype = ctypes.c_int

    ikcp.ikcp_wndsize.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    ikcp.ikcp_wndsize.restype = ctypes.c_int

    ikcp.ikcp_nodelay.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
    ]
    ikcp.ikcp_nodelay.restype = ctypes.c_int

    ikcp.ikcp_peeksize.argtypes = [ctypes.c_void_p]
    ikcp.ikcp_peeksize.restype = ctypes.c_int


class Kcp:
    def __init__(self, session_id: int, output: Callable[[bytes], None]):
        if not ikcp:
            raise RuntimeError("ikcp.dll not loaded")

        self.conv = session_id >> 32
        self.token = session_id & 0xFFFFFFFF
        self.output_func = output

        self._callback = OUTPUT_CALLBACK(self._output_wrapper)
        self._kcp = ikcp.ikcp_create(self.conv, self.token, None)
        ikcp.ikcp_setoutput(self._kcp, self._callback)

        self._recv_buffer = ctypes.create_string_buffer(65536)

    def _output_wrapper(self, buf, length, _kcp, _user):
        data = ctypes.string_at(buf, length)
        self.output_func(data)
        return 0

    def input(self, data: bytes):
        ikcp.ikcp_input(self._kcp, data, len(data))

    def recv(self) -> bytes | None:
        peeksize = ikcp.ikcp_peeksize(self._kcp)
        if peeksize < 0:
            return None

        n = ikcp.ikcp_recv(self._kcp, self._recv_buffer, len(self._recv_buffer))
        if n > 0:
            return self._recv_buffer.raw[:n]
        return None

    def send(self, data: bytes):
        ikcp.ikcp_send(self._kcp, data, len(data))

    def update(self, current: int):
        ikcp.ikcp_update(self._kcp, current)

    def check(self, current: int) -> int:
        return ikcp.ikcp_check(self._kcp, current)

    def set_mtu(self, mtu: int):
        ikcp.ikcp_setmtu(self._kcp, mtu)

    def set_nodelay(self, nodelay: int, interval: int, resend: int, nc: int):
        ikcp.ikcp_nodelay(self._kcp, nodelay, interval, resend, nc)

    def set_wndsize(self, sndwnd: int, rcvwnd: int):
        ikcp.ikcp_wndsize(self._kcp, sndwnd, rcvwnd)

    @property
    def state(self):
        return ctypes.cast(
            self._kcp + 16, ctypes.POINTER(ctypes.c_uint32)
        ).contents.value

    def __del__(self):
        if hasattr(self, "_kcp") and self._kcp:
            ikcp.ikcp_release(self._kcp)
            self._kcp = None
