import argparse
import asyncio
import struct
import time
from kcp import Kcp

DEFAULT_BIND_ADDRESS = "127.0.0.1"
DEFAULT_BIND_PORT = 23301
DEFAULT_CONNECT_ADDRESS = "127.0.0.1"
DEFAULT_CONNECT_PORT = 23301
MTU = 1400

HANDSHAKE_REQ_HEAD = b"\x00\x00\x00\xff"
HANDSHAKE_REQ_TAIL = b"\xff\xff\xff\xff"
HANDSHAKE_RESP_MAGIC_HEAD = 0x145
HANDSHAKE_RESP_MAGIC_TAIL = 0x14514545


def current_ms():
    return int(time.perf_counter() * 1000) & 0xFFFFFFFF


class KcpShimSession:
    def __init__(
        self, conv_id, token, peer_addr, udp_transport, shim, connect_addr, connect_port
    ):
        self.conv_id = conv_id
        self.token = token
        self.peer_addr = peer_addr
        self.udp_transport = udp_transport
        self.shim = shim
        self.connect_addr = connect_addr
        self.connect_port = connect_port

        session_id = (conv_id << 32) | token
        self.kcp = Kcp(session_id, self.kcp_output)
        self.kcp.set_mtu(MTU)
        self.kcp.set_nodelay(1, 10, 2, 1)

        self.tcp_reader = None
        self.tcp_writer = None
        self.start_time = current_ms()
        self.last_active = time.time()

        self.is_closing = False

    def kcp_output(self, data):
        if not self.is_closing:
            self.udp_transport.sendto(data, self.peer_addr)

    async def start(self):
        print(
            f"{self.conv_id:08x} connecting to tcp {self.connect_addr}:{self.connect_port}"
        )
        try:
            self.tcp_reader, self.tcp_writer = await asyncio.open_connection(
                self.connect_addr, self.connect_port
            )
            print(f"{self.conv_id:08x} connected")

            asyncio.create_task(self.tcp_read_loop())
            asyncio.create_task(self.update_loop())

        except Exception as e:
            print(f"{self.conv_id:08x} failed to connect: {e}")
            self.close()

    def handle_udp_data(self, data):
        self.last_active = time.time()
        try:
            self.kcp.input(data)
            while True:
                packet = self.kcp.recv()
                if packet is None:
                    break
                if self.tcp_writer:
                    self.tcp_writer.write(packet)
        except Exception as e:
            print(f"{self.conv_id:08x} got kcp input error: {e}")

    async def tcp_read_loop(self):
        try:
            while not self.is_closing:
                metadata = await self.tcp_reader.readexactly(12)
                head_len = struct.unpack(">H", metadata[6:8])[0]
                body_len = struct.unpack(">I", metadata[8:12])[0]
                remaining_len = head_len + body_len + 4
                payload_and_tail = await self.tcp_reader.readexactly(remaining_len)
                full_packet = metadata + payload_and_tail
                self.kcp.send(full_packet)
                self.last_active = time.time()

        except asyncio.IncompleteReadError:
            print(f"{self.conv_id:08x} connection closed by server")
        except Exception as e:
            print(f"{self.conv_id:08x} tcp read error: {e}")
        finally:
            self.close()

    async def update_loop(self):
        while not self.is_closing:
            now = (current_ms() - self.start_time) & 0xFFFFFFFF
            self.kcp.update(now)

            if self.kcp.state == -1:
                print(f"{self.conv_id:08x} kcp link dead")
                self.close()
                break

            wait_ts = self.kcp.check(now)
            delay = max(1, wait_ts - now)
            await asyncio.sleep(delay / 1000.0)

    def close(self):
        if self.is_closing:
            return
        self.is_closing = True
        print(f"closing {self.conv_id:08x}")
        if self.tcp_writer:
            self.tcp_writer.close()
        self.shim.remove_session(self.conv_id)


class KcpShimProtocol(asyncio.DatagramProtocol):
    def __init__(self, connect_addr, connect_port):
        self.transport = None
        self.sessions = {}  # conv_id -> KcpShimSession
        self.conv_counter = 0
        self.connect_addr = connect_addr
        self.connect_port = connect_port

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        if len(data) == 20:
            if data.startswith(HANDSHAKE_REQ_HEAD) and data.endswith(
                HANDSHAKE_REQ_TAIL
            ):
                self.handle_handshake(data, addr)
                return

        if len(data) >= 28:
            conv_id = struct.unpack("<I", data[:4])[0]
            session = self.sessions.get(conv_id)
            if session:
                session.handle_udp_data(data)
            else:
                print(f"{addr} invalid conv_id: {conv_id:08x}")

    def handle_handshake(self, data, addr):
        self.conv_counter += 1
        conv_id = self.conv_counter
        token = 0x67676767

        print(f"new conn: {addr}, conv_id: {conv_id:08x}")

        resp = struct.pack(
            ">IIIII",
            HANDSHAKE_RESP_MAGIC_HEAD,
            conv_id,
            token,
            0,
            HANDSHAKE_RESP_MAGIC_TAIL,
        )
        self.transport.sendto(resp, addr)
        session = KcpShimSession(
            conv_id,
            token,
            addr,
            self.transport,
            self,
            self.connect_addr,
            self.connect_port,
        )
        self.sessions[conv_id] = session
        asyncio.create_task(session.start())

    def remove_session(self, conv_id):
        if conv_id in self.sessions:
            del self.sessions[conv_id]


def parse_hostport(value: str):
    host, port = value.rsplit(":", 1)
    return host, int(port)


async def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--listen",
        type=parse_hostport,
        default=(DEFAULT_BIND_ADDRESS, DEFAULT_BIND_PORT),
        metavar="HOST:PORT",
        help=f"UDP listen address (default: {DEFAULT_BIND_ADDRESS}:{DEFAULT_BIND_PORT})",
    )

    parser.add_argument(
        "--target",
        type=parse_hostport,
        default=(DEFAULT_CONNECT_ADDRESS, DEFAULT_CONNECT_PORT),
        metavar="HOST:PORT",
        help=f"TCP target address (default: {DEFAULT_CONNECT_ADDRESS}:{DEFAULT_CONNECT_PORT})",
    )

    args = parser.parse_args()
    listen_host, listen_port = args.listen
    target_host, target_port = args.target
    print(f"udp: {listen_host}:{listen_port}")
    print(f"tcp target: {target_host}:{target_port}")

    loop = asyncio.get_running_loop()
    transport, protocol = await loop.create_datagram_endpoint(
        lambda: KcpShimProtocol(target_host, target_port),
        local_addr=(listen_host, listen_port),
    )

    try:
        while True:
            await asyncio.sleep(3600)
    except asyncio.CancelledError:
        pass
    finally:
        transport.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
