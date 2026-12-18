
from providers.model_router import (
    generate_response,
    PROVIDERS
)

# Simpan konfigurasi asli
original_key = None

for provider in PROVIDERS:
    if provider["name"] == "FreeLLMAPI":
        original_key = provider["api_key"]

        # Simulasikan API tidak tersedia
        provider["api_key"] = None
        break

try:
    print("Testing automatic fallback...\n")

    messages = [
        {
            "role": "user",
            "content": "Jelaskan apa itu artificial intelligence."
        }
    ]

    response = generate_response(messages)

    print("Response from fallback:")
    print(response)

except Exception as error:
    print("Fallback failed:")
    print(error)

finally:
    # Pulihkan konfigurasi asli
    for provider in PROVIDERS:
        if provider["name"] == "FreeLLMAPI":
            provider["api_key"] = original_key
            break
