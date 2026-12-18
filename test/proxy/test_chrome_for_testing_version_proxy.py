import json
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from n_user_agent.core.proxy.chrome_for_testing_version_proxy import (
    ChromeForTestingVersionProxy,
    ChromeForTestingVersionProxyError,
)


class ChromeForTestingVersionProxyTest(unittest.TestCase):
    def testExtractChromeVersionListMapsBuildPayload(self) -> None:
        proxy = ChromeForTestingVersionProxy()
        resultList = proxy.extractChromeVersionList(
            {
                "builds": {
                    "150.0.7871": {"version": "150.0.7871.46", "revision": "1"},
                    "151.0.7922": {"version": "151.0.7922.10", "revision": "2"},
                }
            }
        )
        self.assertEqual(["150.0.7871.46", "151.0.7922.10"], resultList)

    def testExtractChromeVersionListRejectsMissingBuilds(self) -> None:
        proxy = ChromeForTestingVersionProxy()
        with self.assertRaises(ChromeForTestingVersionProxyError):
            proxy.extractChromeVersionList({})

    def testExtractChannelVersionMapMapsChannelPayload(self) -> None:
        proxy = ChromeForTestingVersionProxy()
        resultMap = proxy.extractChannelVersionMap(
            {
                "channels": {
                    "Stable": {"version": "150.0.7871.46"},
                    "Beta": {"version": "151.0.7922.10"},
                }
            }
        )
        self.assertEqual(
            {"Stable": "150.0.7871.46", "Beta": "151.0.7922.10"},
            resultMap,
        )


    def testFetchLatestChannelVersionMapReadsAnHttpFeed(self) -> None:
        payloadByte = json.dumps({"channels": {"Stable": {"version": "150.0.7871.46"}}}).encode()

        class FeedHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", str(len(payloadByte)))
                self.end_headers()
                self.wfile.write(payloadByte)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), FeedHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        proxy = ChromeForTestingVersionProxy(
            lastKnownGoodVersionUrlStr=f"http://localhost:{server.server_address[1]}/channels.json",
            timeoutSecondInt=5,
        )
        self.assertEqual({"Stable": "150.0.7871.46"}, proxy.fetchLatestChannelVersionMap())

    def testUnreachableFeedRaisesProxyError(self) -> None:
        unusedSocket = socket.socket()
        unusedSocket.bind(("127.0.0.1", 0))
        portInt = unusedSocket.getsockname()[1]
        unusedSocket.close()

        proxy = ChromeForTestingVersionProxy(
            lastKnownGoodVersionUrlStr=f"http://127.0.0.1:{portInt}/channels.json",
            timeoutSecondInt=5,
        )
        with self.assertRaises(ChromeForTestingVersionProxyError):
            proxy.fetchLatestChannelVersionMap()


if __name__ == "__main__":
    unittest.main()
