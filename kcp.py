import ctypes
import os
import platform
from typing import Callable

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LIB_DIR = os.path.join(BASE_DIR, "lib")


def get_lib_filename() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()

    if machine in ("amd64", "x86_64"):
        arch = "x64"
    elif machine in ("arm64", "aarch64"):
        arch = "arm64"
    else:
        raise RuntimeError(f"unsupported arch: {machine}")

    if system == "windows":
        return f"ikcp_windows_{arch}.dll"
    elif system == "linux":
        return f"libikcp_linux_{arch}.so"
    elif system == "darwin":
        return f"libikcp_macos_{arch}.dylib"
    else:
        raise RuntimeError(f"unsupported os: {system}")


def load_ikcp() -> ctypes.CDLL:
    try:
        lib_name = get_lib_filename()
        lib_path = os.path.join(LIB_DIR, lib_name)
        dll = ctypes.CDLL(lib_path)
        print(f"successfully loaded {lib_path}")
        return dll
    except Exception as e:
        raise RuntimeError(f"failed to load ikcp: {e}")


IKCP = load_ikcp()
IUINT32 = ctypes.c_uint32
IINT32 = ctypes.c_int32

OUTPUT_CALLBACK = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.POINTER(ctypes.c_char),
    ctypes.c_int,
    ctypes.c_void_p,
    ctypes.c_void_p,
)

IKCP.ikcp_create.argtypes = [IUINT32, IUINT32, ctypes.c_void_p]
IKCP.ikcp_create.restype = ctypes.c_void_p

IKCP.ikcp_release.argtypes = [ctypes.c_void_p]

IKCP.ikcp_setoutput.argtypes = [ctypes.c_void_p, OUTPUT_CALLBACK]

IKCP.ikcp_recv.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_char),
    ctypes.c_int,
]
IKCP.ikcp_recv.restype = ctypes.c_int

IKCP.ikcp_send.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_char),
    ctypes.c_int,
]
IKCP.ikcp_send.restype = ctypes.c_int

IKCP.ikcp_update.argtypes = [ctypes.c_void_p, IUINT32]

IKCP.ikcp_check.argtypes = [ctypes.c_void_p, IUINT32]
IKCP.ikcp_check.restype = IUINT32

IKCP.ikcp_input.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_char),
    ctypes.c_long,
]
IKCP.ikcp_input.restype = ctypes.c_int

IKCP.ikcp_setmtu.argtypes = [ctypes.c_void_p, ctypes.c_int]
IKCP.ikcp_setmtu.restype = ctypes.c_int

IKCP.ikcp_wndsize.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
IKCP.ikcp_wndsize.restype = ctypes.c_int

IKCP.ikcp_nodelay.argtypes = [
    ctypes.c_void_p,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
]
IKCP.ikcp_nodelay.restype = ctypes.c_int

IKCP.ikcp_peeksize.argtypes = [ctypes.c_void_p]
IKCP.ikcp_peeksize.restype = ctypes.c_int


class Kcp:
    def __init__(self, session_id: int, output: Callable[[bytes], None]):
        self.conv = session_id >> 32
        self.token = session_id & 0xFFFFFFFF
        self.output_func = output

        self._callback = OUTPUT_CALLBACK(self._output_wrapper)
        self._kcp = IKCP.ikcp_create(self.conv, self.token, None)
        IKCP.ikcp_setoutput(self._kcp, self._callback)

        self._recv_buffer = ctypes.create_string_buffer(65536)

    def _output_wrapper(self, buf, length, _kcp, _user):
        data = ctypes.string_at(buf, length)
        self.output_func(data)
        return 0

    def input(self, data: bytes):
        IKCP.ikcp_input(self._kcp, data, len(data))

    def recv(self) -> bytes | None:
        peeksize = IKCP.ikcp_peeksize(self._kcp)
        if peeksize < 0:
            return None

        n = IKCP.ikcp_recv(self._kcp, self._recv_buffer, len(self._recv_buffer))
        if n > 0:
            return self._recv_buffer.raw[:n]
        return None

    def send(self, data: bytes):
        IKCP.ikcp_send(self._kcp, data, len(data))

    def update(self, current: int):
        IKCP.ikcp_update(self._kcp, current)

    def check(self, current: int) -> int:
        return IKCP.ikcp_check(self._kcp, current)

    def set_mtu(self, mtu: int):
        IKCP.ikcp_setmtu(self._kcp, mtu)

    def set_nodelay(self, nodelay: int, interval: int, resend: int, nc: int):
        IKCP.ikcp_nodelay(self._kcp, nodelay, interval, resend, nc)

    def set_wndsize(self, sndwnd: int, rcvwnd: int):
        IKCP.ikcp_wndsize(self._kcp, sndwnd, rcvwnd)

    @property
    def state(self):
        return ctypes.cast(
            self._kcp + 16, ctypes.POINTER(ctypes.c_uint32)
        ).contents.value

    def __del__(self):
        if hasattr(self, "_kcp") and self._kcp:
            IKCP.ikcp_release(self._kcp)
            self._kcp = None
