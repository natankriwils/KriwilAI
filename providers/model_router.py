import os
import time
import json

from urllib.request import Request, urlopen
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    from litellm import completion
except ImportError:
    completion = None

PROVIDERS = [
    {
        "name": "Gemini",
        "model": os.getenv(
            "GEMINI_MODEL",
            "gemini/gemini-flash-lite-latest"
        ),
        "api_key": os.getenv("GEMINI_API_KEY"),
        "free": True,
    },
    {
        "name": "FreeLLMAPI",
        "model": "openai/auto",
        "api_key": os.getenv("FREELLMAPI_API_KEY"),
        "api_base": os.getenv("FREELLMAPI_BASE_URL"),
        "free": True,
    },
]

MAX_RETRIES = 3

def is_temporary_error(error):
    temporary_errors = (
        "ServiceUnavailableError",
        "RateLimitError",
        "Timeout",
        "TimeoutError",
        "APIConnectionError",
        "ConnectionError",
    )

    return type(error).__name__ in temporary_errors

def generate_local_response(messages, task="general"):

    token_limits = {
        "general": 256,
        "coding": 2048,
        "structured": 512,
        "planning": 2048
    }

    num_predict = token_limits.get(task, 256)

    payload = {
        "model": "qwen3:4b-instruct",
        "messages": [
            {
                "role": "system",
                "content": (
                    "/no_think\n"
                    "Jawab secara natural, ringkas, dan langsung ke inti."
                )
            },
            *messages
        ],
        "stream": False,
        "think": False,
        "options": {
            "num_ctx": 8192 if task == "planning" else 4096,
            "num_predict": num_predict,
            "temperature": 0.7
        }
    }

    request = Request(
        "http://localhost:11434/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    with urlopen(request, timeout=300) as response:
        result = json.loads(response.read().decode("utf-8"))

    content = result["message"]["content"]

    if not content:
        raise ValueError("Ollama menghasilkan respons kosong.")

    return content

def detect_task(messages):
    """
    Mendeteksi jenis tugas berdasarkan pesan terbaru.
    """

    if not messages:
        return "general"

    user_message = next(
        (
            message["content"]
            for message in reversed(messages)
            if message.get("role") == "user"
        ),
        ""
    ).lower()

    coding_keywords = (
        "python", "java", "javascript", "coding",
        "programming", "program", "debug", "error",
        "traceback", "function", "class", "database",
        "sql", "html", "css", "api", "kode", "bug"
    )

    if any(keyword in user_message for keyword in coding_keywords):
        return "coding"

    return "general"

def get_provider_priority(task):
    priorities = {
        "general": ["Gemini", "FreeLLMAPI"],
        "coding": ["Gemini", "FreeLLMAPI"],
        "structured": ["Gemini", "FreeLLMAPI"],
        "planning": ["Gemini", "FreeLLMAPI"]
    }

    return priorities.get(task, priorities["general"])

def generate_response(messages, task="auto"):

    if task == "planning_local":
        # Workspace source snapshots are local-only unless the user explicitly opts in.
        return generate_local_response(messages, task="planning")

    if task == "auto":
        task = detect_task(messages)

    provider_priority = get_provider_priority(task)

    available_providers = [
        provider
        for name in provider_priority
        for provider in PROVIDERS
        if provider["name"] == name
        and provider["api_key"]
        and provider["free"]
    ]

    errors = []

    for provider in available_providers:

        if completion is None:
            errors.append("LiteLLM: paket tidak terpasang; provider cloud dilewati.")
            break

        name = provider["name"]
        model = provider["model"]
        api_key = provider["api_key"]

        for attempt in range(MAX_RETRIES):

            try:
                request_options = {}
                if task == "planning":
                    request_options["max_tokens"] = 4096

                response = completion(
                    model=model,
                    messages=messages,
                    api_key=api_key,
                    api_base=provider.get("api_base"),
                    **request_options,
                )

                content = response.choices[0].message.content

                if not content:
                    raise ValueError(
                        f"{name} menghasilkan respons kosong."
                    )

                return content

            except Exception as error:

                errors.append(
                    f"{name}: {type(error).__name__}: {error}"
                )

                if (
                    is_temporary_error(error)
                    and attempt < MAX_RETRIES - 1
                ):
                    wait_time = 2 ** (attempt + 1)
                    time.sleep(wait_time)
                    continue

                break

    try:
        return generate_local_response(messages, task=task)

    except Exception as error:
        errors.append(
            f"Ollama: {type(error).__name__}: {error}"
        )

    raise RuntimeError(
        "Semua provider AI gagal memberikan respons:\n"
        + "\n".join(errors)
    )

def test_providers():

    results = []

    test_messages = [
        {
            "role": "user",
            "content": "Reply with exactly: OK"
        }
    ]

    for provider in PROVIDERS:

        name = provider["name"]
        model = provider["model"]
        api_key = provider["api_key"]

        if not provider["free"]:
            results.append({
                "name": name,
                "status": "DISABLED",
                "model": model
            })
            continue

        if not api_key:
            results.append({
                "name": name,
                "status": "NOT CONFIGURED",
                "model": model
            })
            continue

        if completion is None:
            results.append({
                "name": name,
                "status": "UNAVAILABLE",
                "model": model,
                "detail": "LiteLLM belum terpasang.",
            })
            continue

        try:
            response = completion(
                model=model,
                messages=test_messages,
                api_key=api_key,
                api_base=provider.get("api_base"),
                max_tokens=16,
                timeout=30
            )

            content = response.choices[0].message.content

            if not content:
                raise ValueError("Empty response")

            results.append({
                "name": name,
                "status": "ONLINE",
                "model": model
            })

        except Exception as error:
            results.append({
                "name": name,
                "status": "OFFLINE",
                "model": model,
                "error": type(error).__name__,
                "detail": str(error)[:500]
            })

    local_model = "qwen3:4b-instruct"

    try:
        request = Request(
            "http://localhost:11434/api/tags",
            method="GET"
        )

        with urlopen(request, timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))

        installed_models = [
            item["name"] for item in data.get("models", [])
        ]

        if local_model in installed_models:
            local_result = {
                "name": "Ollama",
                "status": "ONLINE",
                "model": local_model
            }
        else:
            local_result = {
                "name": "Ollama",
                "status": "NOT INSTALLED",
                "model": local_model
            }

    except Exception as error:
        local_result = {
            "name": "Ollama",
            "status": "OFFLINE",
            "model": local_model,
            "error": type(error).__name__,
            "detail": str(error)[:500]
        }

    results.append(local_result)

    return results