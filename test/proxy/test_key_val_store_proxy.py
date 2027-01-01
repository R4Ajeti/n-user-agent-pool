import json
import threading
import unittest
from http.client import BadStatusLine, IncompleteRead
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from n_user_agent.core.constant.chrome_user_agent_pool_constant import (
    CORE_LOGGER_NAME_STR,
    KEY_VAL_DEFAULT_BASE_URL_STR,
    KEY_VAL_PUBLIC_BASE_URL_STR,
)
from n_user_agent.core.helper.key_val_key_hash_helper import hashKeyValKey
from n_user_agent.core.proxy.key_val_store_proxy import KeyValStoreProxy, KeyValStoreProxyError


class FakeHttpResponse:
    def __init__(self, payloadStr: str) -> None:
        self.payloadStr = payloadStr

    def __enter__(self):
        return self

    def __exit__(self, excType, excValue, tracebackObject) -> None:
        return None

    def read(self) -> bytes:
        return self.payloadStr.encode("utf-8")


class RecordingPublicKeyValStoreProxy(KeyValStoreProxy):
    def __init__(self) -> None:
        super().__init__(
            baseUrlStr=KEY_VAL_PUBLIC_BASE_URL_STR,
            authTokenStr="",
            namespaceStr="unit-test",
        )
        self.valueByKeyDict: dict[str, str] = {}

    def setValue(self, keyStr: str, valueStr: str) -> bool:
        self.valueByKeyDict[keyStr] = valueStr
        return True

    def getValue(self, keyStr: str) -> str | None:
        return self.valueByKeyDict.get(keyStr)


class KeyValStoreProxyTest(unittest.TestCase):
    def testGetValueWithoutBaseUrlReturnsNone(self) -> None:
        proxy = KeyValStoreProxy(baseUrlStr="", authTokenStr="")
        self.assertIsNone(proxy.getValue("user_agent_pool_latest_user_agent_list"))

    def testSetValueWithoutBaseUrlReturnsFalse(self) -> None:
        proxy = KeyValStoreProxy(baseUrlStr="", authTokenStr="")
        self.assertFalse(proxy.setValue("user_agent_pool_latest_user_agent_list", "[]"))

    def testBuildKeyUrlUsesHashedKey(self) -> None:
        # An empty namespace, so one set in the environment does not change the hash.
        proxy = KeyValStoreProxy(
            baseUrlStr="https://keyval.example.invalid/store", authTokenStr="", namespaceStr=""
        )
        keyStr = "user_agent_pool_last_random_user_agent"
        self.assertEqual(
            f"https://keyval.example.invalid/store/{hashKeyValKey(keyStr)}",
            proxy.buildKeyUrl(keyStr),
        )

    def testBuildSafeKeyUrlForLogRemovesQueryString(self) -> None:
        proxy = KeyValStoreProxy(
            baseUrlStr="https://keyval.example.invalid/store?token=fake-token",
            authTokenStr="",
            namespaceStr="",
        )
        keyStr = "user_agent_pool_last_random_user_agent"
        self.assertEqual(
            f"https://keyval.example.invalid/store/{hashKeyValKey(keyStr)}",
            proxy.buildSafeKeyUrlForLog(keyStr),
        )

    @patch("n_user_agent.core.proxy.key_val_store_proxy.configureLoggingFromEnv")
    @patch("n_user_agent.core.proxy.key_val_store_proxy.openHappyEyeballsUrl")
    def testKeyvalLogsOmitUrlCredentials(self, urlOpenMock, configureMock) -> None:
        urlOpenMock.return_value = FakeHttpResponse("cached")
        keyStr = "user_agent_pool_last_random_user_agent"
        safeBaseUrlStr = "https://[2001:db8::1]:8443/store"
        baseUrlStr = (
            "https://sample-user:sample%40password@[2001:db8::1]:8443/store"
            "?token=sample-query#sample-fragment"
        )
        with self.assertLogs(
            f"{CORE_LOGGER_NAME_STR}.core.proxy.key_val_store_proxy", level="DEBUG"
        ) as capturedLogs:
            proxy = KeyValStoreProxy(baseUrlStr=baseUrlStr, namespaceStr="")
            self.assertEqual("cached", proxy.getValue(keyStr))
            self.assertTrue(proxy.setValue(keyStr, "new"))

        logText = "\n".join(capturedLogs.output)
        for secret in ("sample-user", "sample%40password", "sample-query", "sample-fragment"):
            self.assertNotIn(secret, logText)
        safeKeyUrlStr = f"{safeBaseUrlStr}/{hashKeyValKey(keyStr)}"
        self.assertIn(f"safeBaseUrl={safeBaseUrlStr}", logText)
        self.assertIn(f"getUrl={safeKeyUrlStr}", logText)
        self.assertIn(f"setUrl={safeKeyUrlStr}", logText)

    def testDiagnosticUrlsOmitBaseWithoutHost(self) -> None:
        proxy = KeyValStoreProxy(baseUrlStr="store?token=sample-query")
        self.assertIsNone(proxy.getSafeBaseUrlForLog())
        self.assertIsNone(proxy.buildSafeGetUrlForLog("key"))
        self.assertIsNone(proxy.buildSafeSetUrlForLog("key"))

    def testDefaultKeyValBaseUrlIsDisabled(self) -> None:
        proxy = KeyValStoreProxy(baseUrlStr=KEY_VAL_DEFAULT_BASE_URL_STR)
        self.assertFalse(proxy.baseUrlStr)

    def testPublicKeyValBuildsNamespacedPublicGetUrl(self) -> None:
        namespaceStr = "unit-test"
        proxy = KeyValStoreProxy(
            baseUrlStr=KEY_VAL_PUBLIC_BASE_URL_STR,
            namespaceStr=namespaceStr,
        )
        keyStr = "user_agent_pool_last_random_user_agent"
        hashedKeyStr = hashKeyValKey(keyStr, namespaceStr=namespaceStr)
        self.assertEqual(
            f"https://api.keyval.org/get/{hashedKeyStr}",
            proxy.buildGetUrl(keyStr),
        )
        self.assertEqual(
            f"https://api.keyval.org/get/{hashedKeyStr}",
            proxy.buildSafeGetUrlForLog(keyStr),
        )

    def testPublicKeyValBuildsPostSetUrlForSafeLog(self) -> None:
        proxy = KeyValStoreProxy(
            baseUrlStr=KEY_VAL_PUBLIC_BASE_URL_STR,
            namespaceStr="unit-test",
        )
        keyStr = "user_agent_pool_last_random_user_agent"
        self.assertEqual(
            "https://api.keyval.org/set",
            proxy.buildSetUrl(keyStr, "hello"),
        )
        self.assertEqual(
            "https://api.keyval.org/set",
            proxy.buildSafeSetUrlForLog(keyStr),
        )

    def testPublicKeyValBuildsNamespacedChunkGetUrls(self) -> None:
        namespaceStr = "unit-test"
        proxy = KeyValStoreProxy(
            baseUrlStr=KEY_VAL_PUBLIC_BASE_URL_STR,
            namespaceStr=namespaceStr,
        )
        keyStr = "user_agent_pool_last_random_user_agent"
        self.assertEqual(
            [
                f"https://api.keyval.org/get/{hashKeyValKey(keyStr + '_chunk_0', namespaceStr=namespaceStr)}",
                f"https://api.keyval.org/get/{hashKeyValKey(keyStr + '_chunk_1', namespaceStr=namespaceStr)}",
            ],
            proxy.buildSafeChunkGetUrlListForLog(keyStr, 2),
        )

    @patch("n_user_agent.core.proxy.key_val_store_proxy.openHappyEyeballsUrl")
    def testPublicKeyValWithoutNamespaceDoesNotCallHttp(self, urlOpenMock) -> None:
        proxy = KeyValStoreProxy(baseUrlStr=KEY_VAL_PUBLIC_BASE_URL_STR, namespaceStr="")
        self.assertIsNone(proxy.getValue("user_agent_pool_last_random_user_agent"))
        self.assertFalse(proxy.setValue("user_agent_pool_last_random_user_agent", "hello"))
        urlOpenMock.assert_not_called()

    @patch("n_user_agent.core.proxy.key_val_store_proxy.openHappyEyeballsUrl")
    def testPublicSetValueUsesPostSetApiWithJsonBody(self, urlOpenMock) -> None:
        namespaceStr = "unit-test"
        urlOpenMock.return_value = FakeHttpResponse('{"status":"SUCCESS"}')
        proxy = KeyValStoreProxy(
            baseUrlStr=KEY_VAL_PUBLIC_BASE_URL_STR,
            namespaceStr=namespaceStr,
        )
        keyStr = "user_agent_pool_last_random_user_agent"

        self.assertTrue(proxy.setValue(keyStr, "hello"))

        requestObject = urlOpenMock.call_args.args[0]
        payloadDict = json.loads(requestObject.data.decode("utf-8"))
        self.assertEqual("https://api.keyval.org/set", requestObject.full_url)
        self.assertEqual("POST", requestObject.get_method())
        self.assertEqual(hashKeyValKey(keyStr, namespaceStr=namespaceStr), payloadDict["key"])
        self.assertEqual("hello", payloadDict["val"])

    def testPublicJsonSaveAndReadUsesChunksForLargePayload(self) -> None:
        proxy = RecordingPublicKeyValStoreProxy()
        keyStr = "user_agent_pool_latest_user_agent_list"
        payloadDict = {"userAgentList": ["x" * 180]}

        self.assertTrue(proxy.setJson(keyStr, payloadDict))

        self.assertEqual("chunked:3", proxy.valueByKeyDict[keyStr])
        self.assertEqual(payloadDict, proxy.getJson(keyStr))

    def testMalformedChunkMarkerIsACacheMiss(self) -> None:
        proxy = RecordingPublicKeyValStoreProxy()
        # "²" and "٣" are digits to str.isdigit(), and int() rejects a number this long.
        for markerStr in (
            "chunked:",
            "chunked:abc",
            "chunked:-1",
            "chunked: 2",
            "chunked:²",
            "chunked:٣",
            "chunked:" + "9" * 5000,
        ):
            with self.subTest(marker=markerStr[:20]):
                proxy.valueByKeyDict["key"] = markerStr
                self.assertIsNone(proxy.getLargeValue("key"))
                self.assertIsNone(proxy.getJson("key"))

    def testChunkMarkerWithAMissingChunkIsACacheMiss(self) -> None:
        proxy = RecordingPublicKeyValStoreProxy()
        proxy.setLargeValue("key", "x" * 300)
        del proxy.valueByKeyDict["key_chunk_1"]
        self.assertIsNone(proxy.getLargeValue("key"))

    @patch("n_user_agent.core.proxy.key_val_store_proxy.openHappyEyeballsUrl")
    def testPublicResponseThatIsNotAnObjectRaisesProxyError(self, urlOpenMock) -> None:
        proxy = KeyValStoreProxy(
            baseUrlStr=KEY_VAL_PUBLIC_BASE_URL_STR, authTokenStr="", namespaceStr="unit-test"
        )
        for responseStr in ("[1, 2]", '"text"', "7", "null", "{not json"):
            with self.subTest(response=responseStr):
                urlOpenMock.return_value = FakeHttpResponse(responseStr)
                with self.assertRaises(KeyValStoreProxyError):
                    proxy.getValue("key")
                with self.assertRaises(KeyValStoreProxyError):
                    proxy.setValue("key", "value")

    @patch("n_user_agent.core.proxy.key_val_store_proxy.json.dumps")
    def testJsonIsNotSerializedForAStoreThatIsOff(self, dumpsMock) -> None:
        for proxy in (
            KeyValStoreProxy(baseUrlStr="", authTokenStr=""),
            KeyValStoreProxy(
                baseUrlStr=KEY_VAL_PUBLIC_BASE_URL_STR, authTokenStr="", namespaceStr=""
            ),
        ):
            with self.subTest(baseUrl=proxy.baseUrlStr):
                self.assertFalse(proxy.isConfigured())
                self.assertFalse(proxy.setJson("key", {"userAgentList": ["value"]}))
        dumpsMock.assert_not_called()
        self.assertTrue(RecordingPublicKeyValStoreProxy().isConfigured())
        self.assertTrue(
            KeyValStoreProxy(
                baseUrlStr="https://keyval.example.invalid", authTokenStr="", namespaceStr=""
            ).isConfigured()
        )

    def testSubclassThatKeepsValuesItselfStillGetsJsonWrites(self) -> None:
        class MemoryKeyValStoreProxy(KeyValStoreProxy):
            def __init__(self) -> None:
                super().__init__(baseUrlStr="", authTokenStr="")
                self.valueByKeyDict: dict[str, str] = {}

            def getValue(self, keyStr):
                return self.valueByKeyDict.get(keyStr)

            def setValue(self, keyStr, valueStr):
                self.valueByKeyDict[keyStr] = valueStr
                return True

        proxy = MemoryKeyValStoreProxy()
        self.assertFalse(proxy.isConfigured())
        self.assertTrue(proxy.setJson("key", {"userAgentList": ["value"]}))
        self.assertEqual({"userAgentList": ["value"]}, proxy.getJson("key"))

    def testRejectedChunkStopsTheWriteBeforeTheMarker(self) -> None:
        proxy = RecordingPublicKeyValStoreProxy()
        with patch.object(proxy, "setValue", side_effect=[True, False]) as setValueMock:
            self.assertFalse(proxy.setLargeValue("key", "x" * 300))
        self.assertEqual(
            ["key_chunk_0", "key_chunk_1"],
            [callObject.args[0] for callObject in setValueMock.call_args_list],
        )

    def testInterruptedOrUnreadableResponseRaisesProxyError(self) -> None:
        for errorObject in (IncompleteRead(b"ab", 9), BadStatusLine("?"), TimeoutError()):
            with self.subTest(error=type(errorObject).__name__), patch(
                "n_user_agent.core.proxy.key_val_store_proxy.openHappyEyeballsUrl",
                side_effect=errorObject,
            ):
                self.assertProxyErrorOnReadAndWrite("https://keyval.example.invalid/store")

    def testMalformedBaseUrlRaisesProxyError(self) -> None:
        for baseUrlStr in ("keyval.example.invalid/store", "https://keyval.example.invalid:port"):
            with self.subTest(baseUrl=baseUrlStr):
                self.assertProxyErrorOnReadAndWrite(baseUrlStr)

    def assertProxyErrorOnReadAndWrite(self, baseUrlStr) -> None:
        proxy = KeyValStoreProxy(baseUrlStr=baseUrlStr, authTokenStr="", namespaceStr="")
        with self.assertRaises(KeyValStoreProxyError):
            proxy.getValue("key")
        with self.assertRaises(KeyValStoreProxyError):
            proxy.setValue("key", "value")

    def testMissingValueOnARealServerIsACacheMiss(self) -> None:
        class MissingHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_error(404)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), MissingHandler)
        # Stopping the server waits for its next poll, by default up to 0.5 seconds.
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        proxy = KeyValStoreProxy(
            baseUrlStr=f"http://127.0.0.1:{server.server_address[1]}", authTokenStr="", namespaceStr=""
        )
        self.assertIsNone(proxy.getValue("key"))


if __name__ == "__main__":
    unittest.main()
