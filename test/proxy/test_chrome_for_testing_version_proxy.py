import gzip
import json
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from n_user_agent.core.proxy.chrome_for_testing_version_proxy import (
    ChromeForTestingVersionProxy,
    ChromeForTestingVersionProxyError,
)


class FeedServer:
    """Serves the scripted (body, headers) pairs in order, then repeats the last one."""

    def __init__(self, testCase, *responseList):
        self.requestHeaderList = []
        feedServer = self

        class FeedHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                indexInt = min(len(feedServer.requestHeaderList), len(responseList) - 1)
                feedServer.requestHeaderList.append(self.headers)
                bodyByte, headerDict = responseList[indexInt]
                self.send_response(200)
                self.send_header("Content-Length", str(len(bodyByte)))
                for nameStr, valueStr in headerDict.items():
                    self.send_header(nameStr, valueStr)
                self.end_headers()
                self.wfile.write(bodyByte)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), FeedHandler)
        # Stopping the server waits for its next poll, by default up to 0.5 seconds.
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        testCase.addCleanup(server.server_close)
        testCase.addCleanup(server.shutdown)
        self.urlStr = f"http://localhost:{server.server_address[1]}/feed.json"


def buildChannelBody(versionStr="150.0.7871.46"):
    return json.dumps({"channels": {"Stable": {"version": versionStr}}}).encode()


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
        feedServer = FeedServer(self, (buildChannelBody(), {}))
        proxy = ChromeForTestingVersionProxy(
            lastKnownGoodVersionUrlStr=feedServer.urlStr,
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


class ChromeForTestingFeedDownloadTest(unittest.TestCase):
    def setUp(self) -> None:
        self.nowSecondFloat = 1_000_000.0

    def buildProxy(self, feedServer):
        return ChromeForTestingVersionProxy(
            latestPatchVersionUrlStr=feedServer.urlStr,
            lastKnownGoodVersionUrlStr=feedServer.urlStr,
            timeoutSecondInt=5,
            currentTimeFunc=lambda: self.nowSecondFloat,
        )

    def testCompressedFeedIsRequestedAndRead(self) -> None:
        feedServer = FeedServer(
            self, (gzip.compress(buildChannelBody()), {"Content-Encoding": "gzip"})
        )
        proxy = self.buildProxy(feedServer)
        self.assertEqual({"Stable": "150.0.7871.46"}, proxy.fetchLatestChannelVersionMap())
        self.assertEqual("gzip", feedServer.requestHeaderList[0]["Accept-Encoding"])

    def testDamagedCompressedFeedRaisesProxyError(self) -> None:
        damagedByte = gzip.compress(buildChannelBody())[:-9]
        feedServer = FeedServer(self, (damagedByte, {"Content-Encoding": "gzip"}))
        with self.assertRaises(ChromeForTestingVersionProxyError):
            self.buildProxy(feedServer).fetchLatestChannelVersionMap()

    def testResponseIsReusedUntilItsLifetimeEnds(self) -> None:
        feedServer = FeedServer(
            self,
            (buildChannelBody("150.0.0.1"), {"Cache-Control": "max-age=600", "Age": "590"}),
            (buildChannelBody("151.0.0.1"), {"Cache-Control": "max-age=600"}),
        )
        proxy = self.buildProxy(feedServer)
        for secondFloat, expectedVersionStr, expectedRequestCount in (
            (0, "150.0.0.1", 1),
            (9, "150.0.0.1", 1),
            (10, "151.0.0.1", 2),
            (609, "151.0.0.1", 2),
            (610, "151.0.0.1", 3),
        ):
            with self.subTest(second=secondFloat):
                self.nowSecondFloat = 1_000_000.0 + secondFloat
                self.assertEqual(
                    {"Stable": expectedVersionStr}, proxy.fetchLatestChannelVersionMap()
                )
                self.assertEqual(expectedRequestCount, len(feedServer.requestHeaderList))

    def testReuseIsCappedAndEndsWhenTheClockIsSetBack(self) -> None:
        feedServer = FeedServer(self, (buildChannelBody(), {"Cache-Control": "max-age=86400"}))
        proxy = self.buildProxy(feedServer)
        for secondFloat, expectedRequestCount in ((0, 1), (599, 1), (600, 2), (-3600, 3)):
            with self.subTest(second=secondFloat):
                self.nowSecondFloat = 1_000_000.0 + secondFloat
                proxy.fetchLatestChannelVersionMap()
                self.assertEqual(expectedRequestCount, len(feedServer.requestHeaderList))

    def testResponseWithoutLifetimeAndNewProxyAlwaysDownload(self) -> None:
        feedServer = FeedServer(self, (buildChannelBody(), {}))
        proxy = self.buildProxy(feedServer)
        proxy.fetchLatestChannelVersionMap()
        proxy.fetchLatestChannelVersionMap()
        self.assertEqual(2, len(feedServer.requestHeaderList))

        feedServer = FeedServer(self, (buildChannelBody(), {"Cache-Control": "max-age=600"}))
        self.buildProxy(feedServer).fetchLatestChannelVersionMap()
        self.buildProxy(feedServer).fetchLatestChannelVersionMap()
        self.assertEqual(2, len(feedServer.requestHeaderList))

    def testUnreadableResponseIsNotReused(self) -> None:
        feedServer = FeedServer(
            self,
            (b"<html>", {"Cache-Control": "max-age=600"}),
            (buildChannelBody(), {"Cache-Control": "max-age=600"}),
        )
        proxy = self.buildProxy(feedServer)
        with self.assertRaises(ChromeForTestingVersionProxyError):
            proxy.fetchLatestChannelVersionMap()
        self.assertEqual({"Stable": "150.0.7871.46"}, proxy.fetchLatestChannelVersionMap())

    def testChangingAPayloadDoesNotChangeTheReusedOne(self) -> None:
        feedServer = FeedServer(self, (buildChannelBody(), {"Cache-Control": "max-age=600"}))
        proxy = self.buildProxy(feedServer)
        proxy.fetchJsonPayload(feedServer.urlStr)["channels"].clear()
        self.assertEqual({"Stable": "150.0.7871.46"}, proxy.fetchLatestChannelVersionMap())
        self.assertEqual(1, len(feedServer.requestHeaderList))

    def testReusedResponseIsParsedOnceForEachFeed(self) -> None:
        bodyByte = json.dumps(
            {
                "builds": {"150.0.7871": {"version": "150.0.7871.46"}},
                "channels": {"Stable": {"version": "150.0.7871.46"}},
            }
        ).encode()
        feedServer = FeedServer(self, (bodyByte, {"Cache-Control": "max-age=600"}))
        proxy = self.buildProxy(feedServer)
        with patch(
            "n_user_agent.core.proxy.chrome_for_testing_version_proxy.json.loads",
            wraps=json.loads,
        ) as loadsMock:
            for _ in range(3):
                versionList = proxy.fetchLatestChromeVersionList()
                channelVersionMap = proxy.fetchLatestChannelVersionMap()
                self.assertEqual(["150.0.7871.46"], versionList)
                self.assertEqual({"Stable": "150.0.7871.46"}, channelVersionMap)
                # A caller may change what it gets.
                versionList.clear()
                channelVersionMap.clear()
        # Both feeds come from one address here, and each is parsed for its own part.
        self.assertEqual(2, loadsMock.call_count)
        self.assertEqual(1, len(feedServer.requestHeaderList))

    def testResponseWithoutLifetimeIsParsedOnEveryLookup(self) -> None:
        feedServer = FeedServer(
            self, (buildChannelBody("150.0.0.1"), {}), (buildChannelBody("151.0.0.1"), {})
        )
        proxy = self.buildProxy(feedServer)
        self.assertEqual({"Stable": "150.0.0.1"}, proxy.fetchLatestChannelVersionMap())
        self.assertEqual({"Stable": "151.0.0.1"}, proxy.fetchLatestChannelVersionMap())

    def testReplacedFeedReaderIsAskedOnEveryLookup(self) -> None:
        feedServer = FeedServer(self, (buildChannelBody(), {"Cache-Control": "max-age=600"}))

        class CountingProxy(ChromeForTestingVersionProxy):
            callCountInt = 0

            def fetchJsonPayload(self, urlStr):
                self.callCountInt += 1
                return super().fetchJsonPayload(urlStr)

        countingProxy = CountingProxy(
            lastKnownGoodVersionUrlStr=feedServer.urlStr, timeoutSecondInt=5
        )
        for _ in range(3):
            self.assertEqual(
                {"Stable": "150.0.7871.46"}, countingProxy.fetchLatestChannelVersionMap()
            )
        self.assertEqual(3, countingProxy.callCountInt)
        self.assertEqual(1, len(feedServer.requestHeaderList))

        # The same holds for a reader replaced on one proxy, as a test does.
        proxy = self.buildProxy(feedServer)
        proxy.fetchLatestChannelVersionMap()
        replacedPayloadDict = {"channels": {"Stable": {"version": "151.0.0.1"}}}
        with patch.object(
            proxy, "fetchJsonPayload", return_value=replacedPayloadDict
        ) as readMock:
            for _ in range(2):
                self.assertEqual({"Stable": "151.0.0.1"}, proxy.fetchLatestChannelVersionMap())
        self.assertEqual(2, readMock.call_count)
        # Its value is not kept for the proxy's own reader.
        self.assertEqual({"Stable": "150.0.7871.46"}, proxy.fetchLatestChannelVersionMap())

        # And for a reader replaced on the class, which serves every proxy.
        def readReplacedPayload(proxyObject, urlStr):
            return replacedPayloadDict

        with patch.object(ChromeForTestingVersionProxy, "fetchJsonPayload", readReplacedPayload):
            for replacedProxy in (proxy, self.buildProxy(feedServer)):
                self.assertEqual(
                    {"Stable": "151.0.0.1"}, replacedProxy.fetchLatestChannelVersionMap()
                )
        self.assertEqual({"Stable": "150.0.7871.46"}, proxy.fetchLatestChannelVersionMap())
        self.assertEqual(2, len(feedServer.requestHeaderList))


if __name__ == "__main__":
    unittest.main()
