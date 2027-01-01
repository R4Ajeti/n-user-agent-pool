CORE_LOGGER_NAME_STR = "n-user-agent"
PACKAGE_VERSION_STR = "1.0.11"
PACKAGE_USER_AGENT_STR = "n-user-agent-pool/1.0.11"
LOGGER_LEVEL_ENV_STR = "LOGGER"
DEBUGGING_ENV_STR = "DEBUGGING"

CHROME_FOR_TESTING_LATEST_PATCH_VERSION_URL_STR = (
    "https://googlechromelabs.github.io/chrome-for-testing/"
    "latest-patch-versions-per-build.json"
)
CHROME_FOR_TESTING_LAST_KNOWN_GOOD_VERSION_URL_STR = (
    "https://googlechromelabs.github.io/chrome-for-testing/"
    "last-known-good-versions.json"
)

DEFAULT_TIMEOUT_SECOND_INT = 10
# RFC 8305 Connection Attempt Delay: start the next address after this long. The RFC
# recommends 0.25 and no less than 0.1. Where IPv6 is dead, the first connection to
# each host waits this long, so the minimum is used.
HAPPY_EYEBALLS_ATTEMPT_DELAY_SECOND_FLOAT = 0.1
# A feed response is never reused for longer, whatever lifetime the server gives it.
CHROME_FOR_TESTING_MAX_REUSE_SECOND_INT = 600
# Timing and history records one service keeps; the oldest are dropped first.
MAX_RECORD_COUNT_INT = 10_000
DEFAULT_USER_AGENT_COUNT_INT = 1
MAX_CHROME_VERSION_COUNT_INT = 24
VERBOSE_RANKED_USER_AGENT_COUNT_INT = 5

CHROME_FOR_TESTING_BUILDS_KEY_STR = "builds"
CHROME_FOR_TESTING_CHANNELS_KEY_STR = "channels"
CHROME_FOR_TESTING_VERSION_KEY_STR = "version"

CHROME_RELEASE_CHANNEL_LIST = ["Stable", "Beta", "Dev", "Canary"]
DEFAULT_CHROME_RELEASE_CHANNEL_STR = "Stable"

CHROME_USER_AGENT_TEMPLATE_STR = (
    "Mozilla/5.0 ({platformFragment}) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/{chromeVersion} Safari/537.36"
)

SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_BY_FAMILY_DICT = {
    "Windows": [
        "Windows NT 10.0; Win64; x64",
        "Windows NT 10.0; WOW64",
        "Windows NT 10.0; ARM64",
    ],
    "macOS": [
        "Macintosh; Intel Mac OS X 10_15_7",
        "Macintosh; Intel Mac OS X 11_7_10",
        "Macintosh; Intel Mac OS X 12_7_6",
        "Macintosh; Intel Mac OS X 13_6_9",
        "Macintosh; Intel Mac OS X 14_7_1",
        "Macintosh; Intel Mac OS X 15_2",
    ],
    "Linux": [
        "X11; Linux x86_64",
        "X11; Ubuntu; Linux x86_64",
        "X11; Fedora; Linux x86_64",
        "X11; Debian; Linux x86_64",
        "X11; Linux aarch64",
        "X11; Linux armv7l",
    ],
}

SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_LIST = [
    "Windows NT 10.0; Win64; x64",
    "Windows NT 10.0; WOW64",
    "Windows NT 10.0; ARM64",
    "Macintosh; Intel Mac OS X 10_15_7",
    "Macintosh; Intel Mac OS X 11_7_10",
    "Macintosh; Intel Mac OS X 12_7_6",
    "Macintosh; Intel Mac OS X 13_6_9",
    "Macintosh; Intel Mac OS X 14_7_1",
    "Macintosh; Intel Mac OS X 15_2",
    "X11; Linux x86_64",
    "X11; Ubuntu; Linux x86_64",
    "X11; Fedora; Linux x86_64",
    "X11; Debian; Linux x86_64",
    "X11; Linux aarch64",
    "X11; Linux armv7l",
]

KEY_VAL_BASE_URL_ENV_STR = "KEY_VAL_BASE_URL"
KEY_VAL_AUTH_TOKEN_ENV_STR = "KEY_VAL_AUTH_TOKEN"
KEY_VAL_NAMESPACE_ENV_STR = "USER_AGENT_POOL_NAMESPACE"
KEY_VAL_DEFAULT_BASE_URL_STR = ""
KEY_VAL_PUBLIC_BASE_URL_STR = "https://api.keyval.org"
KEY_VAL_GET_PATH_STR = "get"
KEY_VAL_SET_PATH_STR = "set"
KEY_VAL_PUBLIC_VALUE_MAX_LENGTH_INT = 100
KEY_VAL_PUBLIC_VALUE_CHUNK_SIZE_INT = 90
KEY_VAL_PUBLIC_CHUNK_MARKER_PREFIX_STR = "chunked:"
KEY_VAL_HTTP_GET_METHOD_STR = "GET"
KEY_VAL_HTTP_POST_METHOD_STR = "POST"
KEY_VAL_HTTP_PUT_METHOD_STR = "PUT"
KEY_VAL_JSON_CONTENT_TYPE_STR = "application/json"
KEY_VAL_TEXT_CONTENT_TYPE_STR = "text/plain; charset=utf-8"
KEY_VAL_AUTHORIZATION_HEADER_STR = "Authorization"
KEY_VAL_KEY_HASH_ALGORITHM_STR = "sha256"

KEY_VAL_USER_AGENT_LIST_KEY_STR = "user_agent_pool_latest_user_agent_list"
KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR = "user_agent_pool_last_random_user_agent"
KEY_VAL_CHANNEL_VERSION_MAP_KEY_STR = "user_agent_pool_channel_version_map"

USER_AGENT_HISTORY_BACKEND_ENV_STR = "USER_AGENT_HISTORY_BACKEND"
USER_AGENT_HISTORY_MEMORY_BACKEND_STR = "memory"
USER_AGENT_HISTORY_KEY_VAL_BACKEND_STR = "keyval"
USER_AGENT_HISTORY_FIREBASE_REALTIME_DATABASE_BACKEND_STR = "firebase_realtime_database"
USER_AGENT_HISTORY_FIREBASE_FIRESTORE_BACKEND_STR = "firebase_firestore"
USER_AGENT_HISTORY_DEFAULT_BACKEND_STR = USER_AGENT_HISTORY_MEMORY_BACKEND_STR
USER_AGENT_HISTORY_COLLECTION_PATH_STR = "userAgentHistory"

USER_AGENT_POOL_CACHE_BACKEND_ENV_STR = "USER_AGENT_POOL_CACHE_BACKEND"
USER_AGENT_POOL_CACHE_FILE_BACKEND_STR = "file"
USER_AGENT_POOL_CACHE_MEMORY_BACKEND_STR = "memory"
USER_AGENT_POOL_CACHE_DEFAULT_BACKEND_STR = USER_AGENT_POOL_CACHE_FILE_BACKEND_STR
USER_AGENT_POOL_CACHE_FILE_ENV_STR = "USER_AGENT_POOL_CACHE_FILE"
USER_AGENT_POOL_CACHE_DIRECTORY_NAME_STR = "n-user-agent"
USER_AGENT_POOL_CACHE_FILE_NAME_STR = "chrome_user_agent_pool_cache.json"

FIREBASE_REALTIME_DATABASE_CREDENTIAL_BASE64_ENV_STR = (
    "FIREBASE_REALTIME_DATABASE_CREDENTIAL_BASE64"
)
FIREBASE_REALTIME_DATABASE_URL_ENV_STR = "FIREBASE_REALTIME_DATABASE_URL"
FIREBASE_FIRESTORE_CREDENTIAL_BASE64_ENV_STR = "FIREBASE_FIRESTORE_CREDENTIAL_BASE64"
FIREBASE_FIRESTORE_PROJECT_ID_ENV_STR = "FIREBASE_FIRESTORE_PROJECT_ID"
FIREBASE_AUTHORIZATION_HEADER_STR = "Authorization"
FIREBASE_JSON_CONTENT_TYPE_STR = "application/json"
FIREBASE_HTTP_POST_METHOD_STR = "POST"
FIREBASE_FIRESTORE_BASE_URL_STR = "https://firestore.googleapis.com/v1"

USER_AGENT_LIST_JSON_KEY_STR = "userAgentList"
USER_AGENT_JSON_KEY_STR = "userAgent"
CHANNEL_VERSION_MAP_JSON_KEY_STR = "channelVersionMap"
USER_AGENT_HISTORY_USER_AGENT_JSON_KEY_STR = "userAgent"
USER_AGENT_HISTORY_CHROME_VERSION_JSON_KEY_STR = "chromeVersion"
USER_AGENT_HISTORY_PLATFORM_FAMILY_JSON_KEY_STR = "platformFamily"
USER_AGENT_HISTORY_SOURCE_METHOD_JSON_KEY_STR = "sourceMethod"
USER_AGENT_HISTORY_CREATED_AT_UNIX_SECOND_JSON_KEY_STR = "createdAtUnixSecond"

TIMING_OPERATION_JSON_KEY_STR = "operation"
TIMING_DURATION_SECOND_JSON_KEY_STR = "durationSecond"
TIMING_DURATION_MILLISECOND_JSON_KEY_STR = "durationMillisecond"
TIMING_SUCCESS_BOOL_JSON_KEY_STR = "success"
TIMING_ERROR_TYPE_JSON_KEY_STR = "errorType"
TIMING_FINISHED_AT_UNIX_SECOND_JSON_KEY_STR = "finishedAtUnixSecond"
TIMING_RESULT_JSON_KEY_STR = "result"
TIMING_TIMING_JSON_KEY_STR = "timing"
