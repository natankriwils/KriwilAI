
from providers.model_router import (
    generate_local_response,
    PROVIDERS
)
from litellm import completion


TESTS = {
    "GENERAL": [
        {
            "role": "user",
            "content": "Jelaskan apa itu artificial intelligence dalam 3 kalimat."
        }
    ],

    "CODING": [
        {
            "role": "user",
            "content": "Buat fungsi Python untuk memeriksa apakah sebuah angka adalah bilangan prima. Berikan penjelasan singkat."
        }
    ],

    "STRUCTURED": [
        {
            "role": "user",
            "content": (
                'Balas hanya dengan JSON valid tanpa markdown: '
                '{"status": "success", "count": 3}'
            )
        }
    ]
}


def test_cloud(provider):
    print(f"\nProvider: {provider['name']}")

    for task, messages in TESTS.items():
        print(f"\n--- {task} ---")

        try:
            response = completion(
                model=provider["model"],
                messages=messages,
                api_key=provider["api_key"],
                api_base=provider.get("api_base"),
                timeout=60
            )

            print(response.choices[0].message.content)

        except Exception as error:
            print(f"ERROR: {type(error).__name__}: {error}")


def test_ollama():
    print("\nProvider: Ollama")

    for task, messages in TESTS.items():
        print(f"\n--- {task} ---")

        try:
            print(generate_local_response(messages))

        except Exception as error:
            print(f"ERROR: {type(error).__name__}: {error}")


if __name__ == "__main__":

    for provider in PROVIDERS:
        if provider["name"] == "FreeLLMAPI":
            if provider["api_key"]:
                test_cloud(provider)
            else:
                print("FreeLLMAPI API key belum dikonfigurasi.")

    test_ollama()
