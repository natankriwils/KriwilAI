
import json
import re
import time

from litellm import completion

from providers.model_router import (
    PROVIDERS,
    generate_local_response
)


TESTS = {
    "COMPLEX CODING": [
        {
            "role": "user",
            "content": """
Buat fungsi Python bernama summarize_scores(scores).

Setiap elemen scores berbentuk dictionary:
{"name": "Andi", "score": 85}

Persyaratan:
1. Abaikan data yang tidak valid.
2. Nama harus berupa string yang tidak kosong.
3. Score harus berupa angka antara 0 sampai 100.
4. Boolean tidak boleh dianggap sebagai angka.
5. Hitung rata-rata nilai.
6. Tentukan nilai tertinggi dan terendah.
7. Hitung jumlah siswa yang lulus (nilai >= 75).
8. Hitung jumlah siswa yang tidak lulus.
9. Urutkan data siswa berdasarkan nilai tertinggi.
10. Kembalikan hasil dalam dictionary.

Berikan kode Python lengkap dan contoh penggunaannya.
"""
        }
    ],

    "DEBUGGING": [
        {
            "role": "user",
            "content": """
Periksa kode Python berikut:

def find_duplicates(items):
    duplicates = []

    for i in range(len(items)):
        for j in range(i + 1, len(items) + 1):
            if items[i] == items[j]:
                duplicates.append(items[i])

    return duplicates

Tugas:
1. Temukan penyebab error.
2. Perbaiki kode tersebut.
3. Pastikan setiap nilai duplikat hanya muncul satu kali.
4. Urutan hasil harus mengikuti kemunculan pertama.
5. Jelaskan perbaikannya secara singkat.

Berikan kode yang sudah diperbaiki.
"""
        }
    ],

    "STRUCTURED JSON": [
        {
            "role": "user",
            "content": """
Balas hanya dengan JSON valid.
Jangan gunakan markdown atau penjelasan tambahan.

Gunakan struktur persis berikut:

{
    "status": "in_progress",
    "project": "Kriwil AI",
    "metrics": {
        "completed": 3,
        "remaining": 2
    },
    "tags": [
        "python",
        "ai",
        "router"
    ]
}

Semua key dan value harus sesuai contoh.
"""
        }
    ]
}


def clean_json(response):
    response = response.strip()

    response = re.sub(
        r"^```(?:json)?\s*",
        "",
        response
    )

    response = re.sub(
        r"\s*```$",
        "",
        response
    )

    return response.strip()


def validate_json(response):
    try:
        data = json.loads(clean_json(response))
    except (json.JSONDecodeError, TypeError):
        return False, "JSON tidak valid"

    if not isinstance(data, dict):
        return False, "Output bukan dictionary"

    if set(data.keys()) != {
        "status", "project", "metrics", "tags"
    }:
        return False, "Struktur key tidak sesuai"

    if data["status"] != "in_progress":
        return False, "Status tidak sesuai"

    if data["project"] != "Kriwil AI":
        return False, "Nama project tidak sesuai"

    metrics = data["metrics"]

    if not isinstance(metrics, dict):
        return False, "Metrics bukan object"

    if metrics != {"completed": 3, "remaining": 2}:
        return False, "Isi metrics tidak sesuai"

    if data["tags"] != ["python", "ai", "router"]:
        return False, "Tags tidak sesuai"

    return True, "JSON valid dan sesuai struktur"


def run_test(provider_name, task_name, messages):

    start_time = time.perf_counter()

    try:
        if provider_name == "Ollama":
            response = generate_local_response(messages)

        else:
            provider = next(
                p for p in PROVIDERS
                if p["name"] == provider_name
            )

            result = completion(
                model=provider["model"],
                messages=messages,
                api_key=provider["api_key"],
                api_base=provider.get("api_base"),
                timeout=120
            )

            response = result.choices[0].message.content

        elapsed = time.perf_counter() - start_time

        if not response:
            raise ValueError("Respons kosong")

        print(f"\nWaktu respons: {elapsed:.2f} detik")

        if task_name == "STRUCTURED JSON":
            valid, detail = validate_json(response)

            print(f"Validasi: {'PASS' if valid else 'FAIL'}")
            print(f"Detail: {detail}")

        print("\nRespons model:")
        print(response)

    except Exception as error:
        elapsed = time.perf_counter() - start_time

        print(f"\nERROR: {type(error).__name__}: {error}")
        print(f"Waktu sebelum gagal: {elapsed:.2f} detik")


def main():

    for provider in PROVIDERS:

        if provider["name"] == "FreeLLMAPI":
            if not provider["api_key"]:
                print("FreeLLMAPI belum dikonfigurasi.")
                continue

            provider_name = "FreeLLMAPI"

        else:
            continue

        for task_name, messages in TESTS.items():
            print("\n" + "=" * 60)
            print(f"PROVIDER: {provider_name}")
            print(f"TASK: {task_name}")
            print("=" * 60)

            run_test(provider_name, task_name, messages)

    for task_name, messages in TESTS.items():
        print("\n" + "=" * 60)
        print("PROVIDER: Ollama")
        print(f"TASK: {task_name}")
        print("=" * 60)

        run_test("Ollama", task_name, messages)


if __name__ == "__main__":
    main()
