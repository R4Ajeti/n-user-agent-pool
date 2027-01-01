import gzip
import unittest
from types import SimpleNamespace

from n_user_agent.core.helper.http_response_helper import (
    getHttpResponseFreshSecond,
    readHttpResponseBody,
)


def buildResponse(bodyByte, headerDict=None):
    return SimpleNamespace(read=lambda: bodyByte, headers=headerDict or {})


class HttpResponseHelperTest(unittest.TestCase):
    def testBodyIsReturnedOrUnzipped(self) -> None:
        self.assertEqual(b"{}", readHttpResponseBody(buildResponse(b"{}")))
        self.assertEqual(
            b"{}",
            readHttpResponseBody(buildResponse(gzip.compress(b"{}"), {"Content-Encoding": "GZIP"})),
        )

    def testDamagedGzipBodyRaisesAnOsError(self) -> None:
        completeByte = gzip.compress(b"x" * 1000)
        for damagedByte in (completeByte[:-12], b"plain text", completeByte[:10] + b"\xff" * 20):
            with self.subTest(damagedByte=damagedByte), self.assertRaises(OSError):
                readHttpResponseBody(buildResponse(damagedByte, {"Content-Encoding": "gzip"}))

    def testFreshSecondIsMaxAgeMinusAge(self) -> None:
        for headerDict, expectedSecondInt in (
            ({"Cache-Control": "max-age=600"}, 600),
            ({"Cache-Control": "public, Max-Age=600", "Age": "267"}, 333),
            ({"Cache-Control": 'max-age="60"'}, 60),
            ({"Cache-Control": "max-age=600", "Age": "601"}, 0),
            ({"Cache-Control": "max-age=600, no-cache"}, 0),
            ({"Cache-Control": "no-store, max-age=600"}, 0),
            ({"Cache-Control": "max-age=soon"}, 0),
            ({"Cache-Control": "max-age=-5"}, 0),
            ({"Age": "5"}, 0),
            ({}, 0),
        ):
            with self.subTest(headerDict=headerDict):
                self.assertEqual(expectedSecondInt, getHttpResponseFreshSecond(headerDict))


if __name__ == "__main__":
    unittest.main()
