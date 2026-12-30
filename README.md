# Kriwil AI v1.0.0-rc1

Kriwil AI adalah personal AI agent berbasis terminal. Rilis kandidat ini menggabungkan percakapan, sesi, long-term memory, memory intelligence, planning, serta integrasi workspace dengan kontrol persetujuan.

> **Status:** Release Candidate 1. Unit test dan migrasi salinan database telah diperiksa. Integrasi provider AI langsung dan perilaku pada komputer pengguna tetap perlu diuji sebelum ditetapkan sebagai rilis stabil v1.0.0.

## Kemampuan inti

- **Conversation & sessions:** percakapan tersimpan, sesi baru, daftar sesi, switch, dan history.
- **Long-term memory:** usulan memori, approval, update/version history, deduplication, archive/restore, retrieval, dan conflict/stale review.
- **Task understanding & planning:** memahami tujuan, memecah pekerjaan menjadi maksimal delapan langkah, memvalidasi tool dan dependensi.
- **Execution & evaluation:** eksekusi berurutan setelah persetujuan, pemeriksaan hasil, blocking dependensi yang gagal, dan ringkasan status.
- **Workspace integration:** daftar file, baca file teks, tulis file dengan persetujuan dan hash check, compile Python, jalankan unittest, dan lihat git status.
- **Recovery safety:** perubahan file yang menimpa file lama membuat backup di `.kriwil-backups/`.

## Persyaratan

- Python 3.10 atau lebih baru (disarankan Python 3.12).
- Ollama dan model `qwen3:4b-instruct` untuk planning yang memuat snapshot source code.
- API key Gemini dan/atau FreeLLMAPI bersifat opsional untuk percakapan dan planning yang tidak membawa isi file workspace.

## Instalasi pada proyek yang sudah ada

1. Buat backup folder proyek dan database `database/kriwil.db`.
2. Ekstrak ZIP rilis ini.
3. Salin isi folder `KriwilAI_v1.0` ke folder proyek lama dan izinkan source file tertimpa.
4. **Pertahankan** `.env`, `.gitignore`, `.venv`, dan `database/kriwil.db` milikmu. Paket rilis tidak membawa `.env`, `.gitignore`, `.venv`, atau database utama.
5. Aktifkan virtual environment milik proyek, lalu jalankan:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m py_compile core\*.py tools\*.py memory\*.py providers\*.py interface\*.py main.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe main.py
```

## Konfigurasi environment

Buat/pertahankan `.env` milikmu. Nama variabel yang dipakai:

```dotenv
GEMINI_API_KEY=
GEMINI_MODEL=gemini/gemini-flash-lite-latest
FREELLMAPI_API_KEY=
FREELLMAPI_BASE_URL=
KRIWIL_WORKSPACE=
KRIWIL_ALLOW_CLOUD_WORKSPACE_CONTEXT=false
```

- Jika `KRIWIL_WORKSPACE` kosong, workspace default adalah folder proyek Kriwil AI.
- Isi `KRIWIL_WORKSPACE` dengan direktori proyek yang ingin diberi akses terbatas.
- Jika planner memasukkan isi file atau hasil `workspace_read_file` ke konteks, Kriwil menggunakan Ollama lokal secara default. Isi file tidak dikirim ke provider cloud kecuali `KRIWIL_ALLOW_CLOUD_WORKSPACE_CONTEXT=true` diatur secara eksplisit.
- Jika Ollama tidak tersedia saat planning membutuhkan isi source code, planning akan gagal dengan pesan error; Kriwil tidak otomatis mengirim source tersebut ke cloud.

## Perintah CLI utama

```text
/workspace
/tools
/plan TUJUAN
/plan show ID
/plans
/approve ID
/reject ID
```

Perintah sesi dan memori dari versi sebelumnya tetap tersedia; gunakan `/help` untuk daftar lengkap.

## Tools workspace dan batas keamanan

| Tool | Perilaku |
|---|---|
| `workspace_list_files` | Melihat isi direktori workspace |
| `workspace_read_file` | Membaca file teks UTF-8, maksimal 512 KB |
| `workspace_write_file` | Membuat/memperbarui file, maksimal 40.000 karakter, wajib ada SHA-256 atau marker `NEW_FILE`, approval wajib |
| `workspace_compile_python` | Memeriksa sintaks hingga 30 file `.py` melalui `py_compile` |
| `workspace_run_tests` | Menjalankan `unittest` dari folder `tests`, timeout 5–180 detik, approval wajib |
| `workspace_git_status` | Melihat status Git tanpa mengubah repository |

Tidak ada tool untuk menjalankan shell bebas, PowerShell arbitrer, script bebas, atau perintah jaringan.

Akses dibatasi ke workspace yang dikonfigurasi. Tool menolak path traversal dan symbolic link, serta menyembunyikan folder/file sensitif seperti `.git`, `.venv`, `database`, `.env`, private keys, cache, dan folder rahasia. File yang lebih besar dari batas baca/tulis tidak dapat diubah lewat tool ini.

Setiap overwrite file yang berhasil menyimpan backup asli di `.kriwil-backups/<timestamp>/<path-asli>`. Folder backup disembunyikan dari daftar dan konteks workspace Kriwil, tetapi tetap dapat dibuka manual oleh pemilik proyek untuk pemulihan.

**Penting:** `/approve` menyetujui seluruh langkah yang terlihat pada rencana. Periksa tujuan, tool, argumen, dan konten file yang akan ditulis sebelum menyetujui. Tool pengujian menjalankan kode test di proyek milikmu, sehingga jalankan hanya pada proyek yang dipercaya.

## Perilaku planning

- Semua langkah didukung: `pending_approval`.
- Sebagian didukung dan sebagian manual: `pending_approval_partial`; hanya tool yang tersedia yang akan dijalankan setelah persetujuan.
- Tidak ada langkah yang didukung: `manual_required`; tidak bisa di-approve.
- Hasil tool yang menyatakan `ok: false` dianggap gagal. Langkah yang bergantung padanya diblokir, sedangkan langkah independen tetap dievaluasi.
- Hasil rencana sebelumnya dalam sesi yang sama dapat menjadi konteks untuk rencana berikutnya. Hasil tersebut tetap diperlakukan sebagai data, bukan instruksi.
- Dependensi dievaluasi berurutan. Belum ada interpolasi otomatis variabel hasil antar-langkah; untuk pekerjaan yang memerlukan hasil dinamis, buat rencana lanjutan setelah melihat hasil sebelumnya.

## Pengujian

Tes dijalankan tanpa memanggil API AI sungguhan:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tes mencakup memory system, memory intelligence, task planning, validasi tools, approval, executor result evaluation, workspace confinement, hash check, backup, compile/test tools, privasi planning lokal, dan integrasi tulis file dengan approval.
