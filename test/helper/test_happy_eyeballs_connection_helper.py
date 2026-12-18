import json
import socket
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from n_user_agent.core.helper.happy_eyeballs_connection_helper import (
    createHappyEyeballsConnection,
    interleaveAddressFamilyList,
    openHappyEyeballsUrl,
)


def addressInfo(familyInt, hostStr):
    return (familyInt, socket.SOCK_STREAM, 6, "", (hostStr, 443))


IPV6_A = addressInfo(socket.AF_INET6, "2001:db8::a")
IPV6_B = addressInfo(socket.AF_INET6, "2001:db8::b")
IPV4_A = addressInfo(socket.AF_INET, "192.0.2.1")
IPV4_B = addressInfo(socket.AF_INET, "192.0.2.2")


class FakeSocketFactory:
    """Each address connects, fails, or hangs then times out, as scripted."""

    def __init__(self, behaviorByHost):
        self.behaviorByHost = behaviorByHost
        self.socketList = []

    def __call__(self, familyInt, typeInt, protocolInt):
        fakeSocket = FakeSocket(self.behaviorByHost)
        self.socketList.append(fakeSocket)
        return fakeSocket

    def socketFor(self, hostStr):
        return next(item for item in self.socketList if item.hostStr == hostStr)


class FakeSocket:
    def __init__(self, behaviorByHost):
        self.behaviorByHost = behaviorByHost
        self.hostStr = None
        self.timeout = None
        self.closed = threading.Event()

    def settimeout(self, timeout):
        self.timeout = timeout

    def connect(self, socketAddress):
        self.hostStr = socketAddress[0]
        behaviorStr, delaySecondFloat = self.behaviorByHost[self.hostStr]
        time.sleep(delaySecondFloat)
        if behaviorStr == "fail":
            raise OSError(51, "Network is unreachable")
        if behaviorStr == "timeout":
            raise TimeoutError("timed out")

    def close(self):
        self.closed.set()


def connect(addressInfoList, behaviorByHost, attemptDelaySecondFloat=0.1):
    socketFactory = FakeSocketFactory(behaviorByHost)
    startedFloat = time.monotonic()
    try:
        connectedSocket = createHappyEyeballsConnection(
            ("example.test", 443),
            5,
            attemptDelaySecondFloat=attemptDelaySecondFloat,
            addressInfoResolver=lambda *args: addressInfoList,
            socketFactory=socketFactory,
        )
    finally:
        elapsedFloat = time.monotonic() - startedFloat
    return connectedSocket, elapsedFloat, socketFactory


class HappyEyeballsConnectionHelperTest(unittest.TestCase):
    def testInterleaveAlternatesFamiliesFromTheResolversFirst(self) -> None:
        self.assertEqual(
            [IPV6_A, IPV4_A, IPV6_B, IPV4_B],
            interleaveAddressFamilyList([IPV6_A, IPV6_B, IPV4_A, IPV4_B]),
        )
        self.assertEqual([IPV4_A, IPV6_A, IPV4_B], interleaveAddressFamilyList([IPV4_A, IPV4_B, IPV6_A]))
        self.assertEqual([], interleaveAddressFamilyList([]))

    def testHangingAddressDoesNotDelayTheNextOne(self) -> None:
        connectedSocket, elapsedFloat, socketFactory = connect(
            [IPV6_A, IPV4_A],
            {"2001:db8::a": ("timeout", 1.0), "192.0.2.1": ("ok", 0)},
        )
        self.assertEqual("192.0.2.1", connectedSocket.hostStr)
        self.assertEqual(5, connectedSocket.timeout)
        self.assertLess(elapsedFloat, 0.6)
        self.assertTrue(socketFactory.socketFor("2001:db8::a").closed.wait(2))
        self.assertFalse(connectedSocket.closed.is_set())

    def testFailedAddressStartsTheNextOneWithoutWaiting(self) -> None:
        connectedSocket, elapsedFloat, _ = connect(
            [IPV6_A, IPV4_A],
            {"2001:db8::a": ("fail", 0), "192.0.2.1": ("ok", 0)},
            attemptDelaySecondFloat=5,
        )
        self.assertEqual("192.0.2.1", connectedSocket.hostStr)
        self.assertLess(elapsedFloat, 1)

    def testLateSuccessAfterAWinnerIsClosed(self) -> None:
        connectedSocket, _, socketFactory = connect(
            [IPV6_A, IPV4_A],
            {"2001:db8::a": ("ok", 0.3), "192.0.2.1": ("ok", 0)},
        )
        self.assertEqual("192.0.2.1", connectedSocket.hostStr)
        self.assertTrue(socketFactory.socketFor("2001:db8::a").closed.wait(2))

    def testAllFailuresRaiseAnOsError(self) -> None:
        with self.assertRaises(OSError):
            connect(
                [IPV6_A, IPV4_A],
                {"2001:db8::a": ("fail", 0), "192.0.2.1": ("timeout", 0)},
            )

    def testNoAddressRaisesAnOsError(self) -> None:
        with self.assertRaises(OSError):
            connect([], {})


class JsonHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        bodyByte = json.dumps({"path": self.path}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(bodyByte)))
        self.end_headers()
        self.wfile.write(bodyByte)

    def log_message(self, *args):
        pass


class HappyEyeballsUrlOpenTest(unittest.TestCase):
    def testOpensALocalUrl(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), JsonHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        urlStr = f"http://localhost:{server.server_address[1]}/feed.json"
        with openHappyEyeballsUrl(urlStr, timeout=5) as responseObject:
            self.assertEqual({"path": "/feed.json"}, json.loads(responseObject.read()))


if __name__ == "__main__":
    unittest.main()
