import anthropic
import httpx

KEY = "test-key-0123456789abcdef"
REAL = {"DEMO_MODEL_PROVIDER": "anthropic"}


def real_env(tmp_path, key=KEY, **more):
    path = tmp_path / "anthropic.key"
    path.write_bytes(key if isinstance(key, bytes) else key.encode())
    return {**REAL, "DEMO_MODEL_KEY_FILE": str(path), **more}


def status_error(status, text="boom", body=None):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx.Response(status, request=request)
    kind = {
        401: anthropic.AuthenticationError,
        403: anthropic.PermissionDeniedError,
        429: anthropic.RateLimitError,
        404: anthropic.NotFoundError,
        500: anthropic.InternalServerError,
    }.get(status, anthropic.APIStatusError)
    return kind(text, response=response, body=body)


CONNECTION = anthropic.APIConnectionError(
    request=httpx.Request("POST", "https://api.anthropic.com")
)
