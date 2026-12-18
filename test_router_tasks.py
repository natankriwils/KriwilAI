
from providers.model_router import generate_local_response

tests = {
    "general": [
        {
            "role": "user",
            "content": "Jelaskan apa itu Python secara singkat."
        }
    ],
    "coding": [
        {
            "role": "user",
            "content": (
                "Buat fungsi Python untuk mengelola data mahasiswa. "
                "Fungsi harus memvalidasi nama, NIM, nilai, "
                "menghitung rata-rata, dan mengurutkan data. "
                "Berikan kode lengkap beserta contoh penggunaan."
            )
        }
    ],
    "structured": [
        {
            "role": "user",
            "content": (
                'Return JSON only: '
                '{"status":"success","project":"Kriwil AI"}'
            )
        }
    ]
}

for task, messages in tests.items():
    print("\n" + "=" * 50)
    print(f"TASK: {task.upper()}")
    print("=" * 50)

    try:
        response = generate_local_response(
            messages,
            task=task
        )
        print(response)

    except Exception as error:
        print(f"ERROR: {error}")
